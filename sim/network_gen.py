"""Network topology generator for 10 feeders x 12 DTs around Anna Nagar, Chennai."""
from __future__ import annotations

import hashlib
from typing import Any

import numpy as np

# Anna Nagar, Chennai center
BASE_LAT = 13.0850
BASE_LON = 80.2101

HERO_DT_CONFIGS: dict[str, dict[str, Any]] = {
    "DT-0457": {
        "feeder_id": "FDR-11",
        "kva_rating": 100.0,
        "n_consumers": 70,
        "pv_share": 0.30,
        "pv_bunch_phase": "R",
        "imbalance_bias": (0.56, 0.24, 0.20),  # ~38% imbalance, R-phase heavy
        "evening_scale": 1.32,
        "has_dt_meter": False,
        "design_std": "IS1180",
        "lat": 13.0850,
        "lon": 80.2101,
    },
    "DT-0912": {
        "feeder_id": "FDR-04",
        "kva_rating": 100.0,
        "n_consumers": 64,
        "pv_share": 0.15,
        "pv_bunch_phase": None,
        "imbalance_bias": (0.34, 0.33, 0.33),  # balanced, EV + AC evening overload
        "evening_scale": 1.28,
        "has_dt_meter": True,
        "design_std": "IS1180",
        "lat": 13.0882,
        "lon": 80.2145,
    },
    "DT-0318": {
        "feeder_id": "FDR-02",
        "kva_rating": 63.0,
        "n_consumers": 48,
        "pv_share": 0.45,  # heavy midday reverse flow
        "pv_bunch_phase": "R",
        "imbalance_bias": (0.38, 0.32, 0.30),
        "evening_scale": 0.92,
        "has_dt_meter": False,
        "design_std": "IS1180",
        "lat": 13.0819,
        "lon": 80.2072,
    },
    "DT-0105": {
        "feeder_id": "FDR-01",
        "kva_rating": 160.0,
        "n_consumers": 78,
        "pv_share": 0.10,
        "pv_bunch_phase": None,
        "imbalance_bias": (0.34, 0.33, 0.33),
        "evening_scale": 0.72,  # healthy control DT
        "has_dt_meter": True,
        "design_std": "IS1180",
        "lat": 13.0904,
        "lon": 80.2050,
    },
}


def generate_circle_topology(
    n_feeders: int = 10,
    dts_per_feeder: int = 12,
    seed: int = 42,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Generate feeders, DTs, and consumers with ground truth + injected GIS errors."""
    rng = np.random.default_rng(seed)
    feeders: list[dict] = []
    dts: list[dict] = []
    consumers: list[dict] = []

    hero_ids = list(HERO_DT_CONFIGS.keys())
    seen_dt_ids: set[str] = set(hero_ids)
    consumer_counter = 1001

    for f_idx in range(n_feeders):
        f_num = f_idx + 1
        feeder_id = f"FDR-{f_num:02d}"
        if f_idx == 9:
            feeder_id = "FDR-11"  # match slide 8 hero feeder
        angle = 2 * np.pi * f_idx / n_feeders
        feeders.append({
            "id": feeder_id,
            "substation": "SS-ANNA-NAGAR-01",
            "name": f"Anna Nagar Feeder {feeder_id.split('-')[1]}",
            "coords": [
                [BASE_LON, BASE_LAT],
                [BASE_LON + 0.018 * np.cos(angle), BASE_LAT + 0.014 * np.sin(angle)],
            ],
        })

        for d_idx in range(dts_per_feeder):
            # Assign hero IDs to deterministic slots
            hero_id = None
            if feeder_id == "FDR-11" and d_idx == 0:
                hero_id = "DT-0457"
            elif feeder_id == "FDR-04" and d_idx == 0:
                hero_id = "DT-0912"
            elif feeder_id == "FDR-02" and d_idx == 0:
                hero_id = "DT-0318"
            elif feeder_id == "FDR-01" and d_idx == 0:
                hero_id = "DT-0105"

            dt_id = hero_id or f"DT-{f_num:02d}{d_idx + 1:02d}"
            if hero_id is None and dt_id in seen_dt_ids:
                dt_id = f"DT-{f_num:02d}{d_idx + 21:02d}"
            seen_dt_ids.add(dt_id)
            if dt_id in HERO_DT_CONFIGS:
                cfg = HERO_DT_CONFIGS[dt_id]
                kva = cfg["kva_rating"]
                n_cons = cfg["n_consumers"]
                pv_share = cfg["pv_share"]
                pv_bunch = cfg["pv_bunch_phase"]
                bias = cfg["imbalance_bias"]
                evening_scale = cfg["evening_scale"]
                has_meter = cfg["has_dt_meter"]
                lat, lon = cfg["lat"], cfg["lon"]
            else:
                kva = float(rng.choice([63.0, 100.0, 160.0], p=[0.2, 0.65, 0.15]))
                n_cons = int(rng.integers(40, 81))
                is_stressed = rng.random() < 0.30
                pv_share = float(rng.uniform(0.15, 0.35)) if is_stressed else float(rng.uniform(0.05, 0.15))
                pv_bunch = "R" if (is_stressed and rng.random() < 0.7) else None
                bias = (0.50, 0.28, 0.22) if is_stressed else (0.34, 0.33, 0.33)
                evening_scale = float(rng.uniform(0.95, 1.15)) if is_stressed else float(rng.uniform(0.65, 0.92))
                has_meter = bool(rng.random() < 0.35)
                r_dist = 0.002 + 0.0012 * d_idx
                theta = angle + rng.uniform(-0.22, 0.22)
                lat = round(BASE_LAT + r_dist * np.sin(theta), 6)
                lon = round(BASE_LON + r_dist * np.cos(theta) * 1.15, 6)

            is_control = (d_idx % 2 == 1) and (dt_id not in hero_ids)
            dts.append({
                "id": dt_id,
                "feeder_id": feeder_id,
                "kva_rating": kva,
                "cooling": "ONAN",
                "design_std": "IS1180",
                "install_year": int(rng.integers(2012, 2024)),
                "lat": lat,
                "lon": lon,
                "has_dt_meter": has_meter,
                "is_control": is_control,
                "evening_scale": evening_scale,
            })

            n_circuits = int(rng.integers(3, 5))
            for c_i in range(n_cons):
                cid = f"KSN{consumer_counter}"
                consumer_counter += 1
                is_3p = (c_i < 2)  # 2 three-phase shops/pumps per DT
                if is_3p:
                    phase_true = "3P"
                else:
                    phase_true = str(rng.choice(["R", "Y", "B"], p=bias))

                circuit_idx = c_i % n_circuits
                pole_num = (c_i // 4) + 1
                pole_id = f"P-{pole_num:02d}"
                available_phases = "RYB"

                # Rooftop PV
                has_pv = rng.random() < pv_share
                if has_pv and pv_bunch and not is_3p and rng.random() < 0.75:
                    phase_true = pv_bunch
                pv_kw = round(float(rng.uniform(1.5, 4.5)), 2) if has_pv else 0.0

                # Shiftable appliances (20-40% of homes)
                flex = []
                if rng.random() < 0.32:
                    flex.append("washing_machine")
                if rng.random() < 0.25:
                    flex.append("pump")
                if rng.random() < 0.22:
                    flex.append("ev")
                if rng.random() < 0.35:
                    flex.append("ac")

                critical = bool(c_i == 0 or (c_i == 1 and rng.random() < 0.5))
                lang = str(rng.choice(["ta", "en", "hi"], p=[0.65, 0.25, 0.10]))
                phone_hash = hashlib.sha256(f"+9198400{consumer_counter:05d}".encode()).hexdigest()[:24]

                consumers.append({
                    "id": cid,
                    "dt_id_true": dt_id,
                    "phase_true": phase_true,
                    "dt_id_gis": dt_id,
                    "phase_gis": phase_true,
                    "pole_id": pole_id,
                    "circuit_idx": circuit_idx,
                    "pole_num": pole_num,
                    "available_phases": available_phases,
                    "pv_kw": pv_kw,
                    "flex_loads": flex,
                    "critical": critical,
                    "language": lang,
                    "phone_hash": phone_hash,
                    "consent": True,
                    "lat": round(lat + float(rng.uniform(-0.0008, 0.0008)), 6),
                    "lon": round(lon + float(rng.uniform(-0.0008, 0.0008)), 6),
                })

    # Inject GIS errors: 12% wrong phase, 4% wrong DT
    dt_ids = [d["id"] for d in dts]
    n_total = len(consumers)
    wrong_phase_idx = rng.choice(n_total, size=int(0.12 * n_total), replace=False)
    for idx in wrong_phase_idx:
        c = consumers[idx]
        if c["phase_true"] != "3P":
            others = [p for p in ["R", "Y", "B"] if p != c["phase_true"]]
            c["phase_gis"] = str(rng.choice(others))

    wrong_dt_idx = rng.choice(n_total, size=int(0.04 * n_total), replace=False)
    for idx in wrong_dt_idx:
        c = consumers[idx]
        other_dts = [d for d in dt_ids if d != c["dt_id_true"]]
        if other_dts:
            c["dt_id_gis"] = str(rng.choice(other_dts))

    return feeders, dts, consumers
