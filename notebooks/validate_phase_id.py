"""Validation script / notebook equivalent producing deck metrics & accuracy curves."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from analytics.phase_id import identify_phases_with_dt_meter
from sim.load_profiles import generate_consumer_loads
from sim.network_gen import generate_circle_topology
from sim.opendss_runner import simulate_dt_opendss
from sim.weather_pv import generate_synthetic_chennai_weather


def run_phase_id_accuracy_curve(out_path: Path | None = None) -> pd.DataFrame:
    """Score phase ID against ground truth for 7/14/28-day windows, 15 vs 30 min, two noise levels."""
    _, dts, consumers = generate_circle_topology(n_feeders=1, dts_per_feeder=1, seed=42)
    dt_meta = dts[0]
    dt_cons = [c for c in consumers if c["dt_id_true"] == dt_meta["id"]]

    weather_df = generate_synthetic_chennai_weather("2026-05-18", "2026-06-14", seed=42)
    kw_mat, kvar_mat = generate_consumer_loads(
        dt_cons, weather_df, evening_scale=1.1, kva_rating=dt_meta["kva_rating"], seed=42
    )
    cons_df, dt_df = simulate_dt_opendss(dt_meta, dt_cons, kw_mat, kvar_mat, weather_df, seed=42, apply_noise=False)

    dt_v_full = dt_df.set_index("ts")[["v_r", "v_y", "v_b"]]
    cons_v_full = cons_df.pivot(index="ts", columns="consumer_id", values="v")

    rng = np.random.default_rng(42)
    results = []
    for noise_pct in [0.25, 0.50]:
        noisy_cons_v = cons_v_full * (1.0 + rng.normal(0.0, noise_pct / 200.0, size=cons_v_full.shape))
        noisy_cons_v = noisy_cons_v.round(1)
        for interval_min in [15, 30]:
            step = 1 if interval_min == 15 else 2
            for days in [7, 14, 28]:
                n_pts = days * 96
                sub_dt = dt_v_full.iloc[-n_pts::step]
                sub_cons = noisy_cons_v.iloc[-n_pts::step]
                res = identify_phases_with_dt_meter(sub_cons, sub_dt, dt_cons)
                true_ph = [c["phase_true"] for c in dt_cons]
                acc = float((res["phase_inferred"] == true_ph).mean() * 100.0)
                results.append({
                    "window_days": days,
                    "interval_min": interval_min,
                    "noise_pct": noise_pct,
                    "accuracy_pct": round(acc, 2),
                })

    df = pd.DataFrame(results)
    if out_path:
        out_path.write_text(df.to_json(orient="records", indent=2))
    return df


if __name__ == "__main__":
    df = run_phase_id_accuracy_curve(Path(__file__).parent / "phase_id_accuracy.json")
    print(df.to_string(index=False))
