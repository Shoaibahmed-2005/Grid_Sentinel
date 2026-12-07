import numpy as np
import pandas as pd

from analytics.phase_id import (
    identify_phases_with_dt_meter,
    identify_phases_without_dt_meter,
)
from analytics.thermal import THERMAL_PRESETS, run_thermal_model
from analytics.virtual_meter import compute_virtual_dt


def test_thermal_steady_state_convergence():
    # Constant K=1.0, ambient=20C under IEC60076 -> theta_o = 20 + 55 = 75C, theta_h = 75 + 23 = 98C, V=1.0
    n_steps = 120  # 30 hours
    k = np.ones(n_steps)
    amb = np.full(n_steps, 20.0)
    res = run_thermal_model(k, amb, preset_name="IEC60076", theta_o_init=20.0)
    assert abs(res["top_oil_c"][-1] - 75.0) < 0.2
    assert abs(res["hotspot_c"][-1] - 98.0) < 0.2
    assert abs(res["ageing_v"][-1] - 1.0) < 0.03


def test_thermal_indian_preset_normal_ageing_at_50c():
    # IS1180 at K=1.0, ambient=50C -> 50 + 35 + 13 = 98C (V=1.0)
    k = np.ones(10)
    amb = np.full(10, 50.0)
    res = run_thermal_model(k, amb, preset_name="IS1180")
    assert abs(res["hotspot_c"][-1] - 98.0) < 0.1
    assert abs(res["ageing_v"][-1] - 1.0) < 0.02


def test_thermal_step_response_time_constant():
    # Step from K=0 to K=1.0 at t=0; after tau_o=180 min (12 steps of 15 min),
    # top-oil should reach ~63.2% of steady-state rise (delta_theta_or)
    p = THERMAL_PRESETS["IEC60076"]
    n_steps = 40
    k = np.ones(n_steps)
    amb = np.full(n_steps, 20.0)
    # Start cold at ambient (20C) with K=0 initial
    # Step index 0..11 is 180 min
    res = run_thermal_model(k, amb, preset_name="IEC60076", theta_o_init=20.0)
    rise_at_tau = res["top_oil_c"][11] - 20.0
    expected = (1.0 - np.exp(-1.0)) * p.delta_theta_or
    assert abs(rise_at_tau - expected) < 1.5


def test_thermal_vectorised_over_dts():
    k = np.column_stack([np.ones(20) * 0.8, np.ones(20) * 1.24])
    amb = np.full((20, 1), 35.0)
    res = run_thermal_model(k, amb, preset_name="IS1180")
    assert res["hotspot_c"].shape == (20, 2)
    assert res["hotspot_c"][-1, 1] > res["hotspot_c"][-1, 0]


def test_phase_id_with_and_without_dt_meter():
    rng = np.random.default_rng(7)
    n_steps = 96 * 14  # 14 days
    idx = pd.date_range("2026-06-01", periods=n_steps, freq="15min", tz="UTC")

    # Independent phase voltage swings
    v_r = 240.0 + np.cumsum(rng.normal(0, 0.6, n_steps))
    v_y = 240.0 + np.cumsum(rng.normal(0, 0.6, n_steps))
    v_b = 240.0 + np.cumsum(rng.normal(0, 0.6, n_steps))
    dt_v = pd.DataFrame({"v_r": v_r, "v_y": v_y, "v_b": v_b}, index=idx)

    cons_meta = []
    cons_cols = {}
    true_phases = ["R", "Y", "B"] * 10
    for i, ph in enumerate(true_phases):
        cid = f"C{i:03d}"
        base = {"R": v_r, "Y": v_y, "B": v_b}[ph]
        cons_cols[cid] = np.round(base - rng.uniform(0.5, 2.5) + rng.normal(0, 0.15, n_steps), 1)
        gis_ph = ph if i % 5 != 0 else {"R": "Y", "Y": "B", "B": "R"}[ph]
        cons_meta.append({
            "id": cid,
            "dt_id_gis": "DT-1",
            "phase_gis": gis_ph,
            "dt_id_true": "DT-1",
            "phase_true": ph,
        })

    cons_v = pd.DataFrame(cons_cols, index=idx)

    # With DT meter
    res_with = identify_phases_with_dt_meter(cons_v, dt_v, cons_meta)
    acc_with = (res_with["phase_inferred"] == [c["phase_true"] for c in cons_meta]).mean()
    assert acc_with >= 0.95

    # Without DT meter (spectral clustering + anchors)
    anchors = {"C000": "R", "C001": "Y", "C002": "B"}
    res_no = identify_phases_without_dt_meter(cons_v, cons_meta, anchors=anchors)
    acc_no = (res_no["phase_inferred"] == [c["phase_true"] for c in cons_meta]).mean()
    assert acc_no >= 0.95


def test_virtual_dt_meter_imbalance_and_neutral():
    idx = pd.date_range("2026-06-15", periods=4, freq="15min", tz="UTC")
    rows = [
        {"consumer_id": "C1", "ts": idx[0], "v": 235.0, "i": 40.0, "kw": 9.4, "kvar": 0.0},
        {"consumer_id": "C2", "ts": idx[0], "v": 240.0, "i": 20.0, "kw": 4.8, "kvar": 0.0},
        {"consumer_id": "C3", "ts": idx[0], "v": 240.0, "i": 20.0, "kw": 4.8, "kvar": 0.0},
        {"consumer_id": "C1", "ts": idx[1], "v": 256.0, "i": 10.0, "kw": -2.5, "kvar": 0.0},
    ]
    df = pd.DataFrame(rows)
    pmap = {"C1": "R", "C2": "Y", "C3": "B"}
    vdt = compute_virtual_dt(df, pmap, kva_rating=100.0)
    assert len(vdt) == 2
    assert vdt.loc[0, "imbalance_pct"] > 30.0
    assert vdt.loc[0, "i_neutral"] > 10.0
    assert vdt.loc[1, "reverse_flow_min"] == 15
    assert vdt.loc[1, "over_voltage_min"] == 15
