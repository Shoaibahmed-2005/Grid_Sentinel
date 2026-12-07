"""Module 5b: 24-hour DT risk score (0-100), bands, confidence, and top-3 drivers."""
from __future__ import annotations

import numpy as np
import pandas as pd

from analytics.thermal import run_thermal_model


def compute_p_overload(p10: np.ndarray, p50: np.ndarray, p90: np.ndarray, kva_rating: float) -> float:
    """
    Estimate probability that load exceeds 100% of rating in the 6-11 PM window
    by interpolating the P10/P50/P90 quantile distribution at each evening slot
    and taking the maximum exceedance probability across evening slots.
    """
    if len(p50) == 0:
        return 0.0
    probs = []
    for lo, med, hi in zip(p10, p50, p90):
        if kva_rating <= lo:
            p = 0.95
        elif kva_rating <= med:
            frac = (kva_rating - lo) / max(1e-6, med - lo)
            p = 0.90 - 0.40 * frac
        elif kva_rating <= hi:
            frac = (kva_rating - med) / max(1e-6, hi - med)
            p = 0.50 - 0.40 * frac
        else:
            # Exponential tail above P90
            excess = (kva_rating - hi) / max(1.0, hi - med)
            p = max(0.01, 0.10 * np.exp(-excess))
        probs.append(float(np.clip(p, 0.0, 1.0)))
    return float(np.max(probs))


def compute_dt_risk_score(
    dt_meta: dict,
    forecast_df: pd.DataFrame,
    ambient_fcst: np.ndarray,
    consumers_meta: list[dict],
    recent_imbalance_pct: float = 0.0,
    gap_fill_share: float = 0.0,
    avg_map_confidence: float = 0.85,
) -> dict:
    """
    Compute 0-100 risk score for a single DT:
    Risk = P(overload 6-11 PM) x ageing_factor x weighted_consumers, normalised.
    """
    rating = float(dt_meta["kva_rating"])
    ts = pd.to_datetime(forecast_df["ts"], utc=True)
    ist = ts + pd.Timedelta(hours=5, minutes=30)
    evening_mask = (ist.dt.hour >= 18) & (ist.dt.hour < 23)

    p10 = forecast_df["p10_kva"].to_numpy(dtype=float)
    p50 = forecast_df["p50_kva"].to_numpy(dtype=float)
    p90 = forecast_df["p90_kva"].to_numpy(dtype=float)

    if evening_mask.any():
        p_ov = compute_p_overload(p10[evening_mask], p50[evening_mask], p90[evening_mask], rating)
    else:
        p_ov = compute_p_overload(p10, p50, p90, rating)

    # Thermal ageing on P50 and P90 trajectories
    preset = dt_meta.get("design_std", "IS1180")
    th_p50 = run_thermal_model(p50 / rating, ambient_fcst, preset_name=preset)
    th_p90 = run_thermal_model(p90 / rating, ambient_fcst, preset_name=preset)

    lol_p50 = float(th_p50["lol_min"][-1])
    lol_p90 = float(th_p90["lol_min"][-1])
    normal_day_lol = max(1.0, len(p50) * 15.0)
    ageing_factor = float(np.clip((0.6 * lol_p50 + 0.4 * lol_p90) / normal_day_lol, 0.2, 5.0))

    # Weighted consumers (critical loads weight 3x)
    n_normal = sum(1 for c in consumers_meta if not c.get("critical", False))
    n_crit = sum(1 for c in consumers_meta if c.get("critical", False))
    consumers_weighted = float(n_normal + 3.0 * n_crit)
    cons_norm = float(np.clip(consumers_weighted / 75.0, 0.5, 1.5))

    # Raw risk -> 0-100 calibrated so heatwave overload (~124% + 38% imbalance) lands > 75 (red)
    imbalance_boost = 1.0 + max(0.0, recent_imbalance_pct - 10.0) / 60.0
    raw = p_ov * (0.55 + 0.35 * min(ageing_factor, 2.5)) * cons_norm * imbalance_boost * 100.0
    score = float(np.clip(round(raw, 1), 0.0, 100.0))

    band = "red" if score > 70.0 else ("amber" if score >= 40.0 else "green")

    if gap_fill_share > 0.15 or avg_map_confidence < 0.15:
        confidence = "low"
    elif gap_fill_share > 0.05 or avg_map_confidence < 0.30:
        confidence = "medium"
    else:
        confidence = "high"

    # Top-3 drivers
    drivers = []
    peak_p90_pct = float(np.max(p90) / rating * 100.0)
    if recent_imbalance_pct > 15.0:
        drivers.append(f"{recent_imbalance_pct:.1f}% phase imbalance")
    if peak_p90_pct > 100.0:
        drivers.append(f"Forecast evening peak {peak_p90_pct:.0f}% of rating")
    if float(np.max(ambient_fcst)) > 36.0:
        drivers.append(f"Ambient +{float(np.max(ambient_fcst)) - 34.0:.1f} °C vs normal")
    if float(np.max(th_p90["hotspot_c"])) > 110.0:
        drivers.append(f"Hot-spot projected {float(np.max(th_p90['hotspot_c'])):.1f} °C")
    if n_crit > 0:
        drivers.append(f"{n_crit} critical load(s) on DT")
    drivers = drivers[:3] if drivers else ["Normal operating profile"]

    if recent_imbalance_pct > 15.0 and peak_p90_pct > 100.0:
        rec = "Rebalance phases + Evening load-shift"
    elif recent_imbalance_pct > 15.0:
        rec = "Rebalance phases"
    elif peak_p90_pct > 100.0:
        rec = "Shift evening load"
    else:
        rec = "Monitor"

    return {
        "dt_id": dt_meta["id"],
        "score": score,
        "band": band,
        "p_overload": round(p_ov, 3),
        "ageing_factor": round(ageing_factor, 2),
        "consumers_weighted": round(consumers_weighted, 1),
        "confidence": confidence,
        "drivers": drivers,
        "recommended_action": rec,
        "hotspot_p50": th_p50["hotspot_c"],
        "hotspot_p90": th_p90["hotspot_c"],
    }
