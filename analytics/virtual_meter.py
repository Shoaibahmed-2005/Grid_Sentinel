"""Module 3b: Virtual DT meter (per-phase P/Q/kVA, imbalance %, neutral current, reverse flow)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def compute_virtual_dt(
    cons_df: pd.DataFrame,
    phase_map: dict[str, str],
    kva_rating: float,
    lt_loss_frac: float = 0.04,
    v_nom_ln: float = 240.0,
    over_voltage_limit_v: float = 254.0,
) -> pd.DataFrame:
    """
    Aggregate consumer 15-min readings into a Virtual DT Meter per timestamp.
    cons_df columns: ['consumer_id', 'ts', 'v', 'i', 'kw', 'kvar']
    """
    df = cons_df.copy()
    df["phase"] = df["consumer_id"].map(phase_map).fillna("R")

    # Split 3P consumers equally across R, Y, B
    is_3p = df["phase"] == "3P"
    if is_3p.any():
        df_3p = df[is_3p].copy()
        df_1p = df[~is_3p].copy()
        parts = []
        for ph in ("R", "Y", "B"):
            p_df = df_3p.copy()
            p_df["phase"] = ph
            p_df["kw"] = p_df["kw"] / 3.0
            p_df["kvar"] = p_df["kvar"] / 3.0
            parts.append(p_df)
        df = pd.concat([df_1p] + parts, ignore_index=True)

    grp = df.groupby(["ts", "phase"], as_index=False).agg(
        kw=("kw", "sum"),
        kvar=("kvar", "sum"),
        v_mean=("v", "mean"),
        ov_count=("v", lambda x: int((x > over_voltage_limit_v).sum())),
    )

    piv_kw = grp.pivot(index="ts", columns="phase", values="kw").fillna(0.0)
    piv_kvar = grp.pivot(index="ts", columns="phase", values="kvar").fillna(0.0)
    piv_v = grp.pivot(index="ts", columns="phase", values="v_mean").fillna(v_nom_ln)
    ov_by_ts = grp.groupby("ts")["ov_count"].sum()

    for ph in ("R", "Y", "B"):
        if ph not in piv_kw.columns:
            piv_kw[ph] = 0.0
            piv_kvar[ph] = 0.0
            piv_v[ph] = v_nom_ln

    # Add LT technical loss estimate (4% default on positive power)
    loss_factor = 1.0 + lt_loss_frac
    p_r = piv_kw["R"] * np.where(piv_kw["R"] > 0, loss_factor, 1.0)
    p_y = piv_kw["Y"] * np.where(piv_kw["Y"] > 0, loss_factor, 1.0)
    p_b = piv_kw["B"] * np.where(piv_kw["B"] > 0, loss_factor, 1.0)

    q_r = piv_kvar["R"] * loss_factor
    q_y = piv_kvar["Y"] * loss_factor
    q_b = piv_kvar["B"] * loss_factor

    kva_r = np.hypot(p_r, q_r)
    kva_y = np.hypot(p_y, q_y)
    kva_b = np.hypot(p_b, q_b)
    total_kva = kva_r + kva_y + kva_b
    pct_rating = (total_kva / max(1.0, kva_rating)) * 100.0

    # Phase currents (A) and phasor neutral current (120 deg spacing)
    i_r_mag = (kva_r * 1000.0) / np.maximum(180.0, piv_v["R"])
    i_y_mag = (kva_y * 1000.0) / np.maximum(180.0, piv_v["Y"])
    i_b_mag = (kva_b * 1000.0) / np.maximum(180.0, piv_v["B"])

    i_mean = (i_r_mag + i_y_mag + i_b_mag) / 3.0
    max_dev = np.maximum.reduce([
        np.abs(i_r_mag - i_mean),
        np.abs(i_y_mag - i_mean),
        np.abs(i_b_mag - i_mean),
    ])
    imbalance_pct = np.where(i_mean > 1.0, (max_dev / i_mean) * 100.0, 0.0)

    # Phasor sum: I_n = I_r * e^{j0} + I_y * e^{-j120} + I_b * e^{+j120}
    ang_r = -np.arctan2(q_r, np.where(np.abs(p_r) > 1e-3, p_r, 1e-3))
    ang_y = -2.0 * np.pi / 3.0 - np.arctan2(q_y, np.where(np.abs(p_y) > 1e-3, p_y, 1e-3))
    ang_b = 2.0 * np.pi / 3.0 - np.arctan2(q_b, np.where(np.abs(p_b) > 1e-3, p_b, 1e-3))

    i_phasor = (
        i_r_mag * np.exp(1j * ang_r)
        + i_y_mag * np.exp(1j * ang_y)
        + i_b_mag * np.exp(1j * ang_b)
    )
    i_neutral = np.abs(i_phasor)

    rev_flow_min = ((p_r < 0) | (p_y < 0) | (p_b < 0)).astype(int) * 15
    ov_min = (ov_by_ts.reindex(piv_kw.index).fillna(0) > 0).astype(int) * 15
    loss_est_kw = np.maximum(0.0, (piv_kw["R"] + piv_kw["Y"] + piv_kw["B"]) * lt_loss_frac)

    out = pd.DataFrame({
        "ts": piv_kw.index,
        "kva_r": np.round(kva_r, 2),
        "kva_y": np.round(kva_y, 2),
        "kva_b": np.round(kva_b, 2),
        "total_kva": np.round(total_kva, 2),
        "pct_rating": np.round(pct_rating, 2),
        "imbalance_pct": np.round(imbalance_pct, 2),
        "i_neutral": np.round(i_neutral, 2),
        "reverse_flow_min": rev_flow_min.to_numpy(),
        "over_voltage_min": ov_min.to_numpy(),
        "loss_est_kw": np.round(loss_est_kw, 3),
    }).reset_index(drop=True)
    return out
