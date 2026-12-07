import numpy as np
import pandas as pd

from analytics.forecast import (
    GlobalQuantileForecaster,
    build_forecast_features,
    evaluate_forecast_metrics,
)
from analytics.optimiser import build_action_plan
from analytics.risk import compute_dt_risk_score


def test_forecast_beats_naive_baseline():
    # Generate 60 days of synthetic DT load with varying daily temperatures
    n_days = 60
    n_steps = n_days * 96
    idx = pd.date_range("2026-04-15", periods=n_steps, freq="15min", tz="UTC")
    ist = idx + pd.Timedelta(hours=5, minutes=30)
    hr = (ist.hour + ist.minute / 60.0).to_numpy()
    day_idx = np.arange(n_steps) // 96

    rng = np.random.default_rng(42)
    daily_anom = rng.uniform(-3.0, 5.0, size=n_days)[day_idx]
    temp_c = 32.0 + daily_anom + 5.0 * np.sin(2 * np.pi * (hr - 9.0) / 24.0) + rng.normal(0, 0.4, n_steps)
    rh = 65.0 - 1.5 * (temp_c - 30.0)
    base = 45.0 + 40.0 * np.exp(-0.5 * ((hr - 20.0) / 1.8) ** 2)
    gross = base * (1.0 + 0.05 * np.maximum(0.0, temp_c - 32.0)) + rng.normal(0, 1.5, n_steps)

    df = pd.DataFrame({
        "dt_id": "DT-0457",
        "ts": idx,
        "gross_kva": gross,
        "temp_c": temp_c,
        "rh": rh,
        "kva_rating": 100.0,
        "consumer_count": 70,
        "pv_kw_installed": 20.0,
        "recent_imbalance_pct": 38.0,
    })

    feat = build_forecast_features(df)
    train = feat.iloc[:-3 * 96]
    test = feat.iloc[-3 * 96:]

    model = GlobalQuantileForecaster()
    model.fit(train)
    pred = model.predict(test)

    metrics = evaluate_forecast_metrics(
        test["gross_kva"].to_numpy(),
        pred,
        test["lag_1d"].to_numpy(),
        test["kva_rating"].to_numpy(),
        test["slot_of_day"].to_numpy(),
    )
    assert metrics["evening_mae_kva"] < metrics["naive_evening_mae_kva"]
    assert metrics["p10_p90_coverage"] >= 0.45


def test_risk_score_and_optimiser():
    # Create 70 consumers, heavily bunched on R-phase
    consumers = []
    for i in range(70):
        ph = "R" if i < 40 else ("Y" if i < 55 else "B")
        consumers.append({
            "id": f"KSN{1001 + i}",
            "pole_id": f"P-{(i // 5) + 1:02d}",
            "phase_inferred": ph,
            "phase_gis": ph,
            "available_phases": "RYB",
            "flex_loads": ["washing_machine", "ev"] if i % 3 == 0 else [],
            "critical": i == 0,
        })

    n_steps = 96
    idx = pd.date_range("2026-06-15", periods=n_steps, freq="15min", tz="UTC")
    hr = ((idx.hour + idx.minute / 60.0) + 5.5) % 24.0
    shape = 0.5 + 1.15 * np.exp(-0.5 * ((hr - 20.0) / 1.8) ** 2)
    cons_kw = np.outer(shape, np.full(70, 1.05))
    ambient = 33.0 + 4.0 * np.sin(2 * np.pi * (hr - 9.0) / 24.0)

    evening_slots = [t for t in range(n_steps) if 18.0 <= hr[t] < 23.0]
    midday_slots = [t for t in range(n_steps) if 11.0 <= hr[t] < 15.0]

    plan = build_action_plan(
        dt_meta={"id": "DT-0457", "kva_rating": 100.0, "design_std": "IS1180"},
        consumers=consumers,
        consumer_p90_kw=cons_kw,
        ambient_c=ambient,
        timestamps=[t.isoformat() for t in idx],
        evening_slots=evening_slots,
        midday_slots=midday_slots,
    )
    assert len(plan["rebalance_moves"]) > 0
    assert plan["imbalance_after_pct"] < 10.0
    assert plan["peak_after_pct"] <= 100.0

    # Also test risk score
    fcst_df = pd.DataFrame({
        "ts": idx,
        "p10_kva": cons_kw.sum(axis=1) * 0.90,
        "p50_kva": cons_kw.sum(axis=1) * 1.00,
        "p90_kva": cons_kw.sum(axis=1) * 1.08,
    })
    risk = compute_dt_risk_score(
        dt_meta={"id": "DT-0457", "kva_rating": 100.0, "design_std": "IS1180"},
        forecast_df=fcst_df,
        ambient_fcst=ambient,
        consumers_meta=consumers,
        recent_imbalance_pct=38.0,
    )
    assert risk["band"] == "red"
    assert risk["score"] > 70.0
    assert len(risk["drivers"]) >= 1
