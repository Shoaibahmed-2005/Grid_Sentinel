"""IEC 60076-7 dynamic thermal ageing model with IEC and Indian (IS 1180) presets."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class ThermalPreset:
    name: str
    delta_theta_or: float  # Top-oil rise at rated load (K)
    delta_theta_hr: float  # Hot-spot to top-oil gradient at rated load (K)
    R: float               # Load-loss to no-load-loss ratio
    x: float               # Oil exponent
    y: float               # Winding exponent
    tau_o: float           # Oil time constant (min)
    tau_w: float           # Winding time constant (min)
    k11: float
    k21: float
    k22: float
    design_ambient_c: float


THERMAL_PRESETS: dict[str, ThermalPreset] = {
    "IEC60076": ThermalPreset(
        name="IEC60076",
        delta_theta_or=55.0,
        delta_theta_hr=23.0,
        R=5.0,
        x=0.8,
        y=1.6,
        tau_o=180.0,
        tau_w=4.0,
        k11=1.0,
        k21=1.0,
        k22=2.0,
        design_ambient_c=20.0,
    ),
    "IS1180": ThermalPreset(
        name="IS1180",
        delta_theta_or=35.0,
        delta_theta_hr=13.0,  # Derived from 40 K average winding rise limit
        R=5.0,
        x=0.8,
        y=1.6,
        tau_o=180.0,
        tau_w=4.0,
        k11=1.0,
        k21=1.0,
        k22=2.0,
        design_ambient_c=50.0,
    ),
}

HOTSPOT_RED_LIMIT_C = 120.0
TOP_OIL_RED_LIMIT_C = 105.0


def run_thermal_model(
    k_load: np.ndarray,
    ambient_c: np.ndarray,
    preset_name: str = "IS1180",
    step_minutes: int = 15,
    substep_minutes: float = 1.0,
    theta_o_init: float | np.ndarray | None = None,
) -> dict[str, np.ndarray]:
    """
    Run IEC 60076-7 difference-equation thermal model.
    Supports 1D arrays of shape (T,) for a single DT, or 2D arrays of shape (T, N_dts)
    vectorised over N DTs.
    """
    p = THERMAL_PRESETS[preset_name]
    k_arr = np.asarray(k_load, dtype=float)
    amb_arr = np.asarray(ambient_c, dtype=float)
    is_1d = k_arr.ndim == 1
    if is_1d:
        k_arr = k_arr[:, None]
        amb_arr = amb_arr[:, None] if amb_arr.ndim == 1 else amb_arr

    n_steps, n_dts = k_arr.shape
    if amb_arr.shape[1] == 1 and n_dts > 1:
        amb_arr = np.broadcast_to(amb_arr, (n_steps, n_dts))

    dt = float(substep_minutes)
    n_sub = max(1, int(round(step_minutes / dt)))

    # Initial steady-state at t=0
    k0 = k_arr[0]
    a0 = amb_arr[0]
    if theta_o_init is None:
        theta_o = a0 + ((1.0 + k0**2 * p.R) / (1.0 + p.R)) ** p.x * p.delta_theta_or
    else:
        theta_o = np.broadcast_to(np.asarray(theta_o_init, dtype=float), (n_dts,)).copy()

    delta_h1 = p.k21 * p.delta_theta_hr * (k0**p.y)
    delta_h2 = (p.k21 - 1.0) * p.delta_theta_hr * (k0**p.y)

    top_oil_out = np.zeros((n_steps, n_dts), dtype=float)
    hotspot_out = np.zeros((n_steps, n_dts), dtype=float)
    ageing_v_out = np.zeros((n_steps, n_dts), dtype=float)
    lol_min_out = np.zeros((n_steps, n_dts), dtype=float)

    cum_lol = np.zeros(n_dts, dtype=float)

    for t in range(n_steps):
        kt = np.maximum(0.0, k_arr[t])
        at = amb_arr[t]
        oil_target = ((1.0 + (kt**2) * p.R) / (1.0 + p.R)) ** p.x * p.delta_theta_or
        grad_target = p.delta_theta_hr * (kt**p.y)

        step_lol = np.zeros(n_dts, dtype=float)
        for _ in range(n_sub):
            d_theta_o = (dt / (p.k11 * p.tau_o)) * (oil_target - (theta_o - at))
            d_h1 = (dt / (p.k22 * p.tau_w)) * (p.k21 * grad_target - delta_h1)
            d_h2 = (dt / (p.tau_o / p.k22)) * ((p.k21 - 1.0) * grad_target - delta_h2)

            theta_o = theta_o + d_theta_o
            delta_h1 = delta_h1 + d_h1
            delta_h2 = delta_h2 + d_h2

            theta_h = theta_o + delta_h1 - delta_h2
            v_sub = 2.0 ** ((theta_h - 98.0) / 6.0)
            step_lol += v_sub * dt

        theta_h_end = theta_o + delta_h1 - delta_h2
        v_end = 2.0 ** ((theta_h_end - 98.0) / 6.0)
        cum_lol += step_lol

        top_oil_out[t] = theta_o
        hotspot_out[t] = theta_h_end
        ageing_v_out[t] = v_end
        lol_min_out[t] = cum_lol

    if is_1d:
        return {
            "top_oil_c": top_oil_out[:, 0],
            "hotspot_c": hotspot_out[:, 0],
            "ageing_v": ageing_v_out[:, 0],
            "lol_min": lol_min_out[:, 0],
        }
    return {
        "top_oil_c": top_oil_out,
        "hotspot_c": hotspot_out,
        "ageing_v": ageing_v_out,
        "lol_min": lol_min_out,
    }
