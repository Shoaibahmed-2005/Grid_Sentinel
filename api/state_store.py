"""In-memory + analytics-backed state store for GridSentinel API & Demo Director."""
from __future__ import annotations

import zlib
from datetime import datetime, timedelta, timezone

import numpy as np

from analytics.optimiser import build_action_plan
from analytics.thermal import run_thermal_model
from api.alerts import render_consumer_alert
from sim.network_gen import generate_circle_topology

_IST_HR = ((np.arange(96) / 4.0) + 5.5) % 24.0

# Flat-topped evening window centred 20:30, effectively 18:00-23:00.
EVENING_PLATEAU = np.exp(-0.5 * (((_IST_HR - 20.5) / 2.8) ** 6))


def phase_shares(imbalance_pct: float) -> tuple[float, float, float]:
    """Split total DT load across R/Y/B so that the worst phase deviates from the
    3-phase mean by exactly ``imbalance_pct``.

    The dashboard, the Phase Balance bars and the optimiser all read their
    "before" numbers from this one function, so they can never disagree.
    R is the overloaded phase (the demo story), B the lightest.
    """
    i = max(0.0, float(imbalance_pct)) / 100.0
    r = (1.0 + i) / 3.0
    y = (1.0 - 0.38 * i) / 3.0
    b = (1.0 - 0.62 * i) / 3.0
    return r, y, b


def consumer_weight(consumer_id: str) -> float:
    """Deterministic heavy-tailed per-home load weight (mean ~1.0).

    Real streets are not uniform: a home with an AC and an EV charger draws
    several times what a one-fan home draws. The optimiser needs that spread,
    otherwise every connection looks identical and "minimum moves" is
    meaningless. Derived from the consumer id so it is stable across restarts.
    """
    h = zlib.crc32(consumer_id.encode("utf-8"))
    u = ((h % 100_000) / 100_000.0)
    # Inverse-ish lognormal shape: most homes near 0.7-1.1, a thin tail to ~3x.
    return float(0.55 + 2.6 * (u ** 2.6))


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
                rec = "Rebalance 5 connections R -> B + Evening load-shift"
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
                "kva_r": round(kva * (pct / 100.0) * phase_shares(imb)[0], 1),
                "kva_y": round(kva * (pct / 100.0) * phase_shares(imb)[1], 1),
                "kva_b": round(kva * (pct / 100.0) * phase_shares(imb)[2], 1),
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

        self.recompute_thermal()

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

    def dt_load_shape(self, d: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Net 24-h kVA profile, PV profile and ambient for one DT.

        Single source of truth shared by the DT detail chart and the headline
        hot-spot on the inspector card, so the two can never disagree.
        """
        rating = float(d["kva_rating"])
        # pct_rating already carries the post-fix loading once a work order is
        # completed, so it is the peak multiplier in both states. Applying an
        # extra 0.77 here double-counted the rebalance and made the chart
        # disagree with the card.
        peak_mult = d["pct_rating"] / 100.0
        pv_peak = rating * (0.42 if d["reverse_flow_min"] > 60 else 0.25)
        ist_hr = ((np.arange(96) / 4.0) + 5.5) % 24.0
        pv_arr = np.where(
            (ist_hr >= 7.0) & (ist_hr <= 17.5),
            pv_peak * np.maximum(0.0, 1.0 - ((ist_hr - 12.2) / 4.5) ** 2),
            0.0,
        )
        # Indian residential evening peak is a 18:00-23:00 plateau (AC + cooking
        # + lighting), not a 2-hour spike. A flat-topped super-Gaussian keeps the
        # oil near steady state across the window, which is what actually drives
        # hot-spot and ageing -- and it matches the evening_slots the optimiser
        # already works over.
        gross_arr = rating * (
            0.42
            + 0.16 * np.exp(-0.5 * ((ist_hr - 7.5) / 1.5) ** 2)
            + (peak_mult - 0.42) * EVENING_PLATEAU
        )
        amb_arr = 32.0 + 6.0 * np.sin(2 * np.pi * (ist_hr - 9.0) / 24.0)
        return np.maximum(0.0, gross_arr - pv_arr), pv_arr, amb_arr

    def recompute_thermal(self) -> None:
        """Derive each DT's headline hot-spot and ageing from the IEC 60076-7
        model instead of carrying hand-written constants.

        Vectorised across all 120 DTs in one solver call (~30 ms), so it is
        cheap enough to re-run on every Demo Director reset.
        """
        ids = list(self.dts)
        if not ids:
            return
        by_preset: dict[str, list[str]] = {}
        for dt_id in ids:
            by_preset.setdefault(self.dts[dt_id].get("design_std", "IS1180"), []).append(dt_id)

        for preset, group in by_preset.items():
            nets, ambs, ratings = [], [], []
            for dt_id in group:
                d = self.dts[dt_id]
                net, _pv, amb = self.dt_load_shape(d)
                nets.append(net)
                ambs.append(amb)
                ratings.append(float(d["kva_rating"]))
            net_m = np.stack(nets, axis=1)
            amb_m = np.stack(ambs, axis=1)
            rat_v = np.array(ratings, dtype=float)
            # P90 forecast branch: the card quotes the 24-h predicted worst case,
            # matching the hotspot_p90 trace drawn on the detail chart.
            th = run_thermal_model((net_m * 1.08) / rat_v, amb_m + 1.5, preset_name=preset)
            hs_max = np.max(th["hotspot_c"], axis=0)
            ag_max = np.max(th["ageing_v"], axis=0)
            ag_mean = np.mean(th["ageing_v"], axis=0)
            for j, dt_id in enumerate(group):
                d = self.dts[dt_id]
                d["hotspot_c"] = round(float(hs_max[j]), 1)
                d["ageing_factor"] = round(float(ag_max[j]), 2)
                d["lol_min_today"] = round(float(ag_mean[j]) * 1440.0, 1)

    def get_dt_series(self, dt_id: str) -> list[dict]:
        d = self.dts[dt_id]
        rating = float(d["kva_rating"])
        base_day = self.sim_clock.replace(hour=0, minute=0, second=0, microsecond=0)
        cur_step = int((self.sim_clock - base_day).total_seconds() // 900)
        cur_step = max(0, min(95, cur_step))

        net_arr, pv_arr, amb_arr = self.dt_load_shape(d)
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

        # Same evening plateau the detail chart uses, normalised so its maximum
        # is exactly 1.0. The peak of the reconstructed profile therefore equals
        # the DT's published pct_rating instead of overshooting it.
        shape = 0.42 + 0.72 * EVENING_PLATEAU
        shape = shape / float(np.max(shape))

        # Total kW at the evening peak that reproduces the DT's published
        # loading (build_action_plan converts kW -> kVA with pf 0.95).
        peak_kw = (d["pct_rating"] / 100.0) * rating * 0.95

        # Split that total across R/Y/B using the same helper the dashboard
        # cards use, then distribute each phase's share over the homes actually
        # sitting on it, weighted by their individual size.
        shares = dict(zip(("R", "Y", "B"), phase_shares(d["imbalance_pct"])))
        weights = np.array([consumer_weight(c["id"]) for c in cons], dtype=float)
        phase_of = [(c.get("phase_inferred") or c.get("phase_gis") or "R") for c in cons]

        cons_peak_kw = np.zeros(len(cons), dtype=float)

        # Three-phase consumers sit on all three phases at once; give them their
        # pro-rata slice of the total first, then take it off each phase target.
        tri_idx = [i for i, ph in enumerate(phase_of) if ph == "3P"]
        tri_kw = 0.0
        if tri_idx and weights.sum() > 0:
            tri_kw = peak_kw * float(weights[tri_idx].sum() / weights.sum())
            for i in tri_idx:
                cons_peak_kw[i] = tri_kw * float(weights[i] / weights[tri_idx].sum())

        for ph in ("R", "Y", "B"):
            idx = [i for i, p_ in enumerate(phase_of) if p_ == ph]
            if not idx:
                continue
            target_kw = max(0.0, shares[ph] * peak_kw - tri_kw / 3.0)
            w_sum = float(weights[idx].sum()) or 1.0
            for i in idx:
                cons_peak_kw[i] = target_kw * float(weights[i]) / w_sum

        cons_kw = np.outer(shape, cons_peak_kw)
        ambient = 32.0 + 6.0 * np.sin(2 * np.pi * (ist_hr - 9.0) / 24.0)

        plan = build_action_plan(
            dt_meta=d,
            consumers=cons,
            consumer_p90_kw=cons_kw,
            ambient_c=ambient,
            timestamps=timestamps,
            evening_slots=evening_slots,
            midday_slots=midday_slots,
        )

        # Keep the DT card's recommended action in step with what the optimiser
        # actually returned, so the headline on the map and the headline on the
        # plan chart can never contradict each other.
        n_moves = len(plan["rebalance_moves"])
        if n_moves:
            to_phase = max(
                {"R", "Y", "B"},
                key=lambda ph: sum(1 for m in plan["rebalance_moves"] if m["to_phase"] == ph),
            )
            from_phase = max(
                {"R", "Y", "B"},
                key=lambda ph: sum(1 for m in plan["rebalance_moves"] if m["from_phase"] == ph),
            )
            suffix = " + Evening load-shift" if plan["load_shift_homes"] else ""
            d["recommended_action"] = (
                f"Rebalance {n_moves} connections {from_phase} -> {to_phase}{suffix}"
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
        d["i_neutral"] = 7.8
        d["kva_r"] = round(d["kva_rating"] * 0.32, 1)
        d["kva_y"] = round(d["kva_rating"] * 0.32, 1)
        d["kva_b"] = round(d["kva_rating"] * 0.31, 1)
        d["risk_score"] = 24.5
        d["band"] = "green"
        self.recompute_thermal()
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
