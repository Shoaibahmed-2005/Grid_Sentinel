"""Prayas eMARC-style Indian residential load shapes + Chennai AC/EV/appliance overlays."""
from __future__ import annotations

import numpy as np
import pandas as pd


def base_indian_residential_shape(ist_hours: np.ndarray) -> np.ndarray:
    """Normalized 24-h Indian household load shape (morning water/cooking + evening AC/lighting peak)."""
    morning = 0.55 * np.exp(-0.5 * ((ist_hours - 7.5) / 1.4) ** 2)
    midday = 0.35 * np.exp(-0.5 * ((ist_hours - 13.0) / 2.2) ** 2)
    evening = 1.00 * np.exp(-0.5 * ((ist_hours - 20.5) / 1.8) ** 2)
    baseload = 0.25
    return baseload + morning + midday + evening


def generate_consumer_loads(
    consumers: list[dict],
    weather_df: pd.DataFrame,
    evening_scale: float = 1.0,
    kva_rating: float = 100.0,
    seed: int = 42,
    dr_shifts: dict[str, dict] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Generate net active (kw) and reactive (kvar) load matrices of shape (T, N_consumers).
    Includes Prayas eMARC residential shapes, temperature-sensitive AC load,
    shiftable appliances, and rooftop PV subtraction.
    """
    rng = np.random.default_rng(seed)
    n_steps = len(weather_df)
    n_cons = len(consumers)
    ts = pd.to_datetime(weather_df["ts"], utc=True)
    ist_hour = ((ts.dt.hour + ts.dt.minute / 60.0) + 5.5) % 24.0
    ist_arr = ist_hour.to_numpy()
    temp_arr = weather_df["temp_c"].to_numpy(dtype=float)

    base_shape = base_indian_residential_shape(ist_arr)
    # Temperature sensitivity above 30C (ACs drive Chennai evening peak)
    temp_mult = 1.0 + 0.035 * np.maximum(0.0, temp_arr - 30.0)

    # Target per-consumer base kW scaled to DT rating and evening_scale
    target_avg_peak_kw = (kva_rating * 0.92 * evening_scale) / max(1, n_cons)

    kw_mat = np.zeros((n_steps, n_cons), dtype=float)
    from sim.weather_pv import compute_pv_profile
    unit_pv = compute_pv_profile(weather_df, installed_kw=1.0)

    n_days = max(1, n_steps // 96)
    for j, c in enumerate(consumers):
        is_3p = c["phase_true"] == "3P"
        scale = target_avg_peak_kw * (2.6 if is_3p else rng.uniform(0.65, 1.35))
        # Individual household diversity noise
        hh_noise = rng.normal(1.0, 0.08, size=n_steps)
        load_j = (base_shape / 1.25) * scale * temp_mult * hh_noise

        # Overlay shiftable appliances
        flex = c.get("flex_loads", [])
        shift_info = (dr_shifts or {}).get(c["id"])
        for d in range(n_days):
            d0 = d * 96
            d1 = min(n_steps, (d + 1) * 96)
            day_ist = ist_arr[d0:d1]

            if "washing_machine" in flex:
                wm_start = 13.5 if (shift_info and shift_info.get("appliance") == "washing_machine") else rng.uniform(18.5, 20.5)
                mask = (day_ist >= wm_start) & (day_ist < wm_start + 1.0)
                load_j[d0:d1][mask] += 0.50

            if "pump" in flex:
                p_start = 14.0 if (shift_info and shift_info.get("appliance") == "pump") else rng.uniform(19.0, 21.0)
                mask = (day_ist >= p_start) & (day_ist < p_start + 0.5)
                load_j[d0:d1][mask] += 0.75

            if "ev" in flex:
                ev_start = 23.0 if (shift_info and shift_info.get("appliance") == "ev") else rng.uniform(19.0, 21.0)
                mask = (day_ist >= ev_start) | (day_ist < (ev_start + 2.5) % 24.0 if ev_start >= 22.0 else False)
                if ev_start < 22.0:
                    mask = (day_ist >= ev_start) & (day_ist < ev_start + 2.0)
                load_j[d0:d1][mask] += 3.30

            if "ac" in flex:
                ac_mult = 0.75 if (shift_info and shift_info.get("appliance") == "ac") else 1.0
                mask = (day_ist >= 18.0) & (day_ist <= 23.0)
                load_j[d0:d1][mask] += 1.20 * ac_mult

        # Subtract rooftop PV
        pv_kw = float(c.get("pv_kw", 0.0))
        if pv_kw > 0:
            load_j = load_j - unit_pv * pv_kw

        kw_mat[:, j] = np.round(load_j, 3)

    # Power factor ~0.95 lagging for consumption
    kvar_mat = np.round(np.maximum(0.0, kw_mat) * 0.328, 3)
    return kw_mat, kvar_mat
