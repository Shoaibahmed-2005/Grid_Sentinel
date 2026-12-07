
from sim.load_profiles import generate_consumer_loads
from sim.network_gen import generate_circle_topology
from sim.opendss_runner import rerun_dt_with_rebalance, simulate_dt_opendss
from sim.weather_pv import generate_synthetic_chennai_weather


def test_topology_and_gis_errors():
    feeders, dts, consumers = generate_circle_topology(n_feeders=10, dts_per_feeder=12, seed=42)
    assert len(feeders) == 10
    assert len(dts) == 120
    assert len(consumers) > 5000

    hero_ids = {d["id"] for d in dts}
    assert {"DT-0457", "DT-0912", "DT-0318", "DT-0105"}.issubset(hero_ids)

    wrong_phase = sum(1 for c in consumers if c["phase_gis"] != c["phase_true"])
    wrong_dt = sum(1 for c in consumers if c["dt_id_gis"] != c["dt_id_true"])
    assert 0.09 <= wrong_phase / len(consumers) <= 0.15
    assert 0.02 <= wrong_dt / len(consumers) <= 0.06


def test_opendss_dt0457_and_closed_loop_rerun():
    _, dts, consumers = generate_circle_topology(n_feeders=10, dts_per_feeder=12, seed=42)
    dt_meta = next(d for d in dts if d["id"] == "DT-0457")
    dt_cons = [c for c in consumers if c["dt_id_true"] == "DT-0457"]

    weather_df = generate_synthetic_chennai_weather("2026-06-15", "2026-06-15", seed=42)
    kw_mat, kvar_mat = generate_consumer_loads(
        dt_cons,
        weather_df,
        evening_scale=dt_meta["evening_scale"],
        kva_rating=dt_meta["kva_rating"],
        seed=42,
    )
    cons_df, dt_df = simulate_dt_opendss(dt_meta, dt_cons, kw_mat, kvar_mat, weather_df, seed=42)

    assert len(dt_df) == 96
    assert len(cons_df) > 96 * 60
    # Verify secondary voltages are around 230-245V (LN) and powers are positive at evening peak
    assert 200.0 <= dt_df["v_r"].mean() <= 265.0
    peak_kw = (dt_df["kw_r"] + dt_df["kw_y"] + dt_df["kw_b"]).max()
    assert peak_kw > 90.0  # DT-0457 100 kVA overloaded in evening

    # Check phase imbalance at peak
    peak_row = dt_df.loc[(dt_df["kw_r"] + dt_df["kw_y"] + dt_df["kw_b"]).idxmax()]
    i_vals = [peak_row["i_r"], peak_row["i_y"], peak_row["i_b"]]
    mean_i = sum(i_vals) / 3.0
    imbalance = max(abs(x - mean_i) for x in i_vals) / mean_i * 100.0
    assert imbalance > 20.0

    # Closed-loop re-run: balance R->B on 8 single-phase consumers
    r_cons = [c["id"] for c in dt_cons if c["phase_true"] == "R"][:8]
    new_map = {cid: "B" for cid in r_cons}
    _, dt_df_after = rerun_dt_with_rebalance(dt_meta, dt_cons, new_map, {}, weather_df, seed=42)
    peak_after = dt_df_after.loc[(dt_df_after["kw_r"] + dt_df_after["kw_y"] + dt_df_after["kw_b"]).idxmax()]
    i_after = [peak_after["i_r"], peak_after["i_y"], peak_after["i_b"]]
    mean_after = sum(i_after) / 3.0
    imbalance_after = max(abs(x - mean_after) for x in i_after) / mean_after * 100.0
    assert imbalance_after < imbalance
