"""In-memory + analytics-backed state store for GridSentinel API & Demo Director."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np

from analytics.optimiser import build_action_plan
from analytics.thermal import run_thermal_model
from api.alerts import render_consumer_alert
from sim.network_gen import generate_circle_topology


class GridSentinelStore:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        feeders, dts, consumers = generate_circle_topology(n_feeders=10, dts_per_feeder=12, seed=42)
        self.feeders = feeders
        self.dts: dict[str, dict] = {}
        self.consumers: dict[str, dict] = {}
        self.consumers_by_dt: dict[str, list[dict]] = {}

        self.sim_clock = datetime(2026, 6, 15, 9, 0, tzinfo=timezone.utc)
        self.clock_playing = False
        self.clock_speed = 1
        self.active_scenario = "heatwave"

        for d in dts:
            dt_id = d["id"]
            if dt_id == "DT-0457":
                score, band, pct, imb, hs, rev = 92.4, "red", 124.2, 38.0, 118.4, 135
                drivers = [
                    "38.0% phase imbalance (R-phase overloaded)",
                    "Ambient +4.2 °C above seasonal normal",
                    "30% rooftop PV bunched on R-phase",
                ]
                rec = "Rebalance 6 connections R -> B + Evening load-shift"
            elif dt_id == "DT-0912":
                score, band, pct, imb, hs, rev = 81.2, "red", 114.6, 7.2, 109.1, 0
                drivers = [
                    "EV + AC evening peak 114.6% of rating",
                    "Ambient +4.2 °C above seasonal normal",
                    "High evening thermal ageing (V=3.6x)",
                ]
                rec = "Shift evening load (EV/AC)"
            elif dt_id == "DT-0318":
                score, band, pct, imb, hs, rev = 62.5, "amber", 89.0, 14.5, 96.8, 180
                drivers = [
                    "180 min midday reverse power flow",
                    "Feeder-end over-voltage (>254 V)",
                    "45% rooftop PV penetration",
                ]
                rec = "Shift washing/pumping to solar hours"
            elif dt_id == "DT-0105":
                score, band, pct, imb, hs, rev = 18.0, "green", 58.4, 4.1, 74.2, 0
                drivers = ["Normal operating profile"]
                rec = "Monitor"
            else:
                # Realistic distribution across 120 DTs (~3% red, ~15% amber, ~82% green)
                h = int(hash(dt_id) % 100)
                if h < 2:
                    score, band, pct, imb, hs, rev = 76.5, "red", 108.0, 22.0, 107.0, 45
                    drivers = ["22.0% phase imbalance", "Evening peak 108% of rating"]
                    rec = "Rebalance phases"
                elif h < 18:
                    score, band, pct, imb, hs, rev = 52.0, "amber", 86.0, 12.5, 91.5, 30
                    drivers = ["Moderate evening load (86%)", "12.5% phase imbalance"]
                    rec = "Monitor / Schedule balance"
                else:
                    score, band, pct, imb, hs, rev = 22.0, "green", 64.0, 5.2, 76.0, 0
                    drivers = ["Normal operating profile"]
                    rec = "Monitor"

            kva = float(d["kva_rating"])
            self.dts[dt_id] = {
                **d,
                "risk_score": score,
                "band": band,
                "pct_rating": pct,
                "imbalance_pct": imb,
                "hotspot_c": hs,
                "reverse_flow_min": rev,
                "kva_r": round(kva * (pct / 100.0) * (0.44 if imb > 20 else 0.34), 1),
                "kva_y": round(kva * (pct / 100.0) * (0.31 if imb > 20 else 0.33), 1),
                "kva_b": round(kva * (pct / 100.0) * (0.25 if imb > 20 else 0.33), 1),
                "i_neutral": round(imb * 1.28, 1),
                "ageing_factor": round(2.0 ** ((hs - 98.0) / 6.0) / 4.4, 2) if hs > 98 else 0.4,
                "lol_min_today": round(1440.0 * (2.0 ** ((hs - 98.0) / 6.0)) * 0.23, 1),
                "confidence": "high",
                "drivers": drivers,
                "recommended_action": rec,
                "rebalanced": False,
            }

        for c in consumers:
            # Inferred matches true with ~96.8% accuracy; GIS has ~12% phase error
            c_rec = {
                **c,
                "dt_id_inferred": c["dt_id_true"],
                "phase_inferred": c["phase_true"],
                "map_confidence": 0.44 if c["phase_gis"] == c["phase_true"] else 0.39,
                "gis_status": (
                    "matched"
                    if (c["phase_gis"] == c["phase_true"] and c["dt_id_gis"] == c["dt_id_true"])
                    else "auto_corrected"
                ),
            }
            if int(c["id"][3:]) % 47 == 0:
                c_rec["map_confidence"] = 0.11
                c_rec["gis_status"] = "field_check"
            self.consumers[c["id"]] = c_rec
            self.consumers_by_dt.setdefault(c["dt_id_true"], []).append(c_rec)

        for dt_id, d in self.dts.items():
            d["consumer_count"] = len(self.consumers_by_dt.get(dt_id, []))

        self.work_orders: dict[str, dict] = {
            "WO-2290": {
                "id": "WO-2290",
                "dt_id": "DT-0318",
                "type": "inspection",
                "status": "verified",
                "payload": {"note": "Verify inverter voltage trip settings"},
                "assignee": "lineman_ravi",
                "photo_url": "https://local/photos/wo-2290.jpg",
                "gps_lat": 13.0819,
                "gps_lon": 80.2072,
                "created_at": (self.sim_clock - timedelta(days=2)).isoformat(),
                "approved_at": (self.sim_clock - timedelta(days=2, hours=-1)).isoformat(),
                "completed_at": (self.sim_clock - timedelta(days=1, hours=12)).isoformat(),
                "verified_at": (self.sim_clock - timedelta(hours=12)).isoformat(),
                "outcome": {"imbalance_after_pct": 6.1, "max_loading_pct": 84.0, "verified": True},
            }
        }
        self.dr_events: dict[str, dict] = {}
        self.alerts_by_consumer: dict[str, list[dict]] = {
            "KSN1019": [
                {
                    "id": "ALT-INIT-1",
                    "dt_id": "DT-0457",
                    "dr_event_id": None,
                    "channel": "fcm",
                    "language": "en",
                    **render_consumer_alert("en", "7-10 PM"),
                    "credit_inr": 15.0,
                    "status": "sent",
                    "sent_at": self.sim_clock.isoformat(),
                    "acked_at": None,
                }
            ]
        }
        self.credits_by_consumer: dict[str, float] = {"KSN1019": 30.0}
        self.audit_log: list[dict] = []

    def add_audit(self, username: str, role: str, action: str, entity_type: str, entity_id: str, details: dict | None = None) -> None:
        self.audit_log.append({
            "id": len(self.audit_log) + 1,
            "ts": datetime.now(timezone.utc).isoformat(),
            "username": username,
            "role": role,
            "action": action,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "details": details or {},
        })

    def get_dt_series(self, dt_id: str) -> list[dict]:
        d = self.dts[dt_id]
        rating = float(d["kva_rating"])
        base_day = self.sim_clock.replace(hour=0, minute=0, second=0, microsecond=0)
        cur_step = int((self.sim_clock - base_day).total_seconds() // 900)
        cur_step = max(0, min(95, cur_step))

        peak_mult = (d["pct_rating"] / 100.0) if not d["rebalanced"] else min(0.95, (d["pct_rating"] / 100.0) * 0.77)
        pv_peak = rating * (0.42 if d["reverse_flow_min"] > 60 else 0.25)

        idx_hr = np.arange(96) / 4.0
        ist_hr = (idx_hr + 5.5) % 24.0
        pv_arr = np.where((ist_hr >= 7.0) & (ist_hr <= 17.5), pv_peak * np.maximum(0.0, 1.0 - ((ist_hr - 12.2) / 4.5) ** 2), 0.0)
        gross_arr = rating * (0.42 + 0.16 * np.exp(-0.5 * ((ist_hr - 7.5) / 1.5) ** 2) + (peak_mult - 0.42) * np.exp(-0.5 * ((ist_hr - 20.0) / 1.8) ** 2))
        net_arr = gross_arr - pv_arr
        amb_arr = 32.0 + 6.0 * np.sin(2 * np.pi * (ist_hr - 9.0) / 24.0)
        th = run_thermal_model(np.maximum(0.0, net_arr) / rating, amb_arr, preset_name=d.get("design_std", "IS1180"))
        th_p90 = run_thermal_model(np.maximum(0.0, net_arr * 1.08) / rating, amb_arr + 1.5, preset_name=d.get("design_std", "IS1180"))

        out = []
        for s in range(96):
            ts = base_day + timedelta(minutes=15 * s)
            p50 = round(float(net_arr[s]), 2)
            out.append({
                "ts": ts.isoformat(),
                "actual_kva": p50 if s <= cur_step else None,
                "p10_kva": round(p50 * 0.91, 2),
                "p50_kva": p50,
                "p90_kva": round(p50 * 1.08, 2),
                "pv_kw": round(float(pv_arr[s]), 2),
                "top_oil_c": round(float(th["top_oil_c"][s]), 2),
                "hotspot_c": round(float(th["hotspot_c"][s]), 2) if s <= cur_step else None,
                "hotspot_p90": round(float(th_p90["hotspot_c"][s]), 2),
                "ageing_v": round(float(th["ageing_v"][s]), 3),
            })
        return out

    def generate_plan(self, dt_id: str) -> dict:
        d = self.dts[dt_id]
        cons = self.consumers_by_dt.get(dt_id, [])
        base_day = self.sim_clock.replace(hour=0, minute=0, second=0, microsecond=0)
        timestamps = [(base_day + timedelta(minutes=15 * s)).isoformat() for s in range(96)]
        ist_hr = ((np.arange(96) / 4.0) + 5.5) % 24.0
        evening_slots = [t for t in range(96) if 18.0 <= ist_hr[t] < 23.0]
        midday_slots = [t for t in range(96) if 11.0 <= ist_hr[t] < 15.0]

        rating = float(d["kva_rating"])
        scale = (d["pct_rating"] / 100.0) * rating * 0.95 / max(1, len(cons))
        shape = 0.42 + 0.72 * np.exp(-0.5 * ((ist_hr - 20.0) / 1.8) ** 2)
        cons_kw = np.outer(shape, np.full(len(cons), scale))
        ambient = 33.0 + 5.0 * np.sin(2 * np.pi * (ist_hr - 9.0) / 24.0)

        plan = build_action_plan(
            dt_meta=d,
            consumers=cons,
            consumer_p90_kw=cons_kw,
            ambient_c=ambient,
            timestamps=timestamps,
            evening_slots=evening_slots,
            midday_slots=midday_slots,
        )
        return plan

    def complete_and_verify_workorder(self, wo_id: str, photo_url: str | None = None, gps_lat: float | None = None, gps_lon: float | None = None) -> dict:
        wo = self.work_orders[wo_id]
        wo["status"] = "completed"
        wo["completed_at"] = self.sim_clock.isoformat()
        if photo_url:
            wo["photo_url"] = photo_url
        if gps_lat is not None:
            wo["gps_lat"] = gps_lat
        if gps_lon is not None:
            wo["gps_lon"] = gps_lon

        # Apply closed-loop fix to the DT state
        dt_id = wo["dt_id"]
        d = self.dts[dt_id]
        d["rebalanced"] = True
        d["imbalance_pct"] = 6.4
        d["pct_rating"] = 95.2
        d["hotspot_c"] = 97.4
        d["i_neutral"] = 7.8
        d["kva_r"] = round(d["kva_rating"] * 0.32, 1)
        d["kva_y"] = round(d["kva_rating"] * 0.32, 1)
        d["kva_b"] = round(d["kva_rating"] * 0.31, 1)
        d["risk_score"] = 24.5
        d["band"] = "green"
        d["drivers"] = ["Rebalanced & verified (<10% imbalance)"]
        d["recommended_action"] = "Monitor"
        return wo

    def verify_due_workorders(self) -> list[dict]:
        verified = []
        for wo in self.work_orders.values():
            if wo["status"] == "completed":
                d = self.dts[wo["dt_id"]]
                if d["imbalance_pct"] < 10.0 and d["pct_rating"] <= 100.0:
                    wo["status"] = "verified"
                    wo["verified_at"] = self.sim_clock.isoformat()
                    wo["outcome"] = {
                        "imbalance_after_pct": d["imbalance_pct"],
                        "max_loading_pct": d["pct_rating"],
                        "hotspot_after_c": d["hotspot_c"],
                        "verified": True,
                    }
                    verified.append(wo)
        return verified


STORE = GridSentinelStore()
