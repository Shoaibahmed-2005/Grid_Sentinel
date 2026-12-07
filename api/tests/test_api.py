import asyncio
from datetime import datetime, timedelta, timezone

import httpx

from api.main import app
from api.state_store import STORE
from ingest.consumer import gap_fill_consumer_series, validate_and_dedup_consumer_batch


async def _get_admin_headers(client: httpx.AsyncClient) -> dict:
    resp = await client.post("/auth/login", json={"username": "admin", "password": "gs"})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_ingest_validation_dedup_and_gap_fill():
    t0 = datetime(2026, 6, 15, 0, 0, tzinfo=timezone.utc)
    msgs = [
        {"consumer_id": "KSN1001", "ts": t0.isoformat(), "v": 238.1, "i": 4.2, "kw": 0.9, "kvar": 0.3, "kwh_imp": 0.22, "kwh_exp": 0.0},
        # Duplicate
        {"consumer_id": "KSN1001", "ts": t0.isoformat(), "v": 238.2, "i": 4.2, "kw": 0.9, "kvar": 0.3, "kwh_imp": 0.22, "kwh_exp": 0.0},
        # Out-of-range voltage (dropped)
        {"consumer_id": "KSN1001", "ts": (t0 + timedelta(minutes=15)).isoformat(), "v": 999.0, "i": 4.2, "kw": 0.9, "kvar": 0.3, "kwh_imp": 0.22, "kwh_exp": 0.0},
        # Valid at +30 min (leaves 15-min gap to fill)
        {"consumer_id": "KSN1001", "ts": (t0 + timedelta(minutes=30)).isoformat(), "v": 236.2, "i": 4.0, "kw": 0.85, "kvar": 0.28, "kwh_imp": 0.21, "kwh_exp": 0.0},
    ]
    df = validate_and_dedup_consumer_batch(msgs)
    assert len(df) == 2
    filled = gap_fill_consumer_series(df)
    assert len(filled) == 3
    assert filled.loc[1, "quality"] == 1  # linear interpolated


def test_dt0457_closed_loop_end_to_end():
    async def _run():
        STORE.reset()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            headers = await _get_admin_headers(client)

            # 1. Overview & KPIs
            kpis = (await client.get("/kpis")).json()
            assert kpis["dts_monitored"] == 120
            assert kpis["phase_id_accuracy_pct"] >= 95.0

            # 2. DT-0457 starts red
            dt = (await client.get("/dts/DT-0457")).json()
            assert dt["band"] == "red"
            assert dt["imbalance_pct"] == 38.0

            # 3. Series & phase-map & CIM
            series = (await client.get("/dts/DT-0457/series")).json()
            assert len(series) == 96
            pmap = (await client.get("/dts/DT-0457/phase-map")).json()
            assert len(pmap) == 70
            cim = (await client.get("/cim/PowerTransformer/DT-0457")).json()
            assert cim["cim:IdentifiedObject.name"] == "DT-0457"

            # 4. Generate action plan
            plan = (await client.post("/dts/DT-0457/plan")).json()
            assert len(plan["rebalance_moves"]) > 0
            assert plan["imbalance_after_pct"] < 10.0

            # 5. Create & approve & complete work order
            wo = (await client.post(
                "/workorders",
                json={"dt_id": "DT-0457", "type": "phase_rebalance", "payload": {"moves": plan["rebalance_moves"]}},
                headers=headers,
            )).json()
            assert wo["status"] == "draft"

            wo_app = (await client.patch(f"/workorders/{wo['id']}", json={"status": "approved"}, headers=headers)).json()
            assert wo_app["status"] == "approved"

            wo_comp = (await client.patch(
                f"/workorders/{wo['id']}",
                json={"status": "completed", "photo_url": "https://local/wo.jpg", "gps_lat": 13.085, "gps_lon": 80.210},
                headers=headers,
            )).json()
            assert wo_comp["status"] == "completed"

            # 6. DR event & consumer alert ack
            dr = await client.post(
                "/dr-events",
                json={
                    "dt_id": "DT-0457",
                    "window_start": "2026-06-15T13:30:00+00:00",
                    "window_end": "2026-06-15T16:30:00+00:00",
                    "target_kw": 12.0,
                    "consumer_ids": ["KSN1019"],
                },
                headers=headers,
            )
            assert dr.status_code == 201
            openadr = (await client.get("/openadr/events")).json()
            assert len(openadr) >= 1

            alerts = (await client.get("/consumers/KSN1019/alerts")).json()
            assert len(alerts["alerts"]) >= 1
            alt_id = alerts["alerts"][-1]["id"]
            ack = (await client.post(f"/consumers/KSN1019/alerts/{alt_id}/ack?action=got_it")).json()
            assert ack["credits_month_inr"] > 30.0

            # 7. Fast-forward to next morning -> work order verified & DT-0457 green
            clk = await client.post("/sim/clock", json={"action": "jump", "target_time": "next_morning"}, headers=headers)
            assert clk.status_code == 200

            wos = (await client.get("/workorders")).json()
            target_wo = next(w for w in wos if w["id"] == wo["id"])
            assert target_wo["status"] == "verified"

            dt_after = (await client.get("/dts/DT-0457")).json()
            assert dt_after["band"] == "green"
            assert dt_after["imbalance_pct"] < 10.0

            # 8. Audit log populated
            audit = (await client.get("/audit-log", headers=headers)).json()
            assert len(audit) >= 4

    asyncio.run(_run())
