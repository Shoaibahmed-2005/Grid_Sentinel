"""Module 5a: Global LightGBM quantile forecast (P10, P50, P90) + pvlib PV net load."""
from __future__ import annotations

import holidays
import lightgbm as lgb
import numpy as np
import pandas as pd

TN_HOLIDAYS = holidays.country_holidays("IN", subdiv="TN")

FEATURE_COLS = [
    "lag_1d",
    "lag_2d",
    "lag_7d",
    "rolling_7d_slot_mean",
    "slot_of_day",
    "weekday",
    "is_tn_holiday",
    "temp_c",
    "rh",
    "kva_rating",
    "consumer_count",
    "pv_kw_installed",
    "recent_imbalance_pct",
]


def build_forecast_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Build lag and calendar/weather features for gross DT load forecasting.
    Expects columns: ['dt_id', 'ts', 'gross_kva', 'temp_c', 'rh', 'kva_rating',
                      'consumer_count', 'pv_kw_installed', 'recent_imbalance_pct']
    sorted by (dt_id, ts).
    """
    out = df.sort_values(["dt_id", "ts"]).copy()
    ts = pd.to_datetime(out["ts"], utc=True)
    ist = ts + pd.Timedelta(hours=5, minutes=30)

    out["slot_of_day"] = ist.dt.hour * 4 + (ist.dt.minute // 15)
    out["weekday"] = ist.dt.weekday
    out["is_tn_holiday"] = ist.dt.date.map(lambda d: 1 if d in TN_HOLIDAYS else 0)

    grp = out.groupby("dt_id")["gross_kva"]
    out["lag_1d"] = grp.shift(96)
    out["lag_2d"] = grp.shift(96 * 2)
    out["lag_7d"] = grp.shift(96 * 7)

    # 7-day rolling mean for the same slot of day
    out["rolling_7d_slot_mean"] = (
        out.groupby(["dt_id", "slot_of_day"])["gross_kva"]
        .transform(lambda s: s.shift(1).rolling(7, min_periods=1).mean())
    )
    return out


class GlobalQuantileForecaster:
    """Trains three global LightGBM quantile regressors (P10, P50, P90)."""

    def __init__(self, random_state: int = 42):
        self.models: dict[str, lgb.LGBMRegressor] = {}
        self.random_state = random_state

    def fit(self, train_df: pd.DataFrame) -> None:
        clean = train_df.dropna(subset=FEATURE_COLS + ["gross_kva"])
        X = clean[FEATURE_COLS]
        y = clean["gross_kva"]
        for label, alpha in [("p10", 0.10), ("p50", 0.50), ("p90", 0.90)]:
            model = lgb.LGBMRegressor(
                objective="quantile",
                alpha=alpha,
                n_estimators=120,
                learning_rate=0.06,
                num_leaves=31,
                random_state=self.random_state,
                verbose=-1,
            )
            model.fit(X, y)
            self.models[label] = model

    def predict(self, df: pd.DataFrame, pv_fcst_kw: np.ndarray | None = None) -> pd.DataFrame:
        X = df[FEATURE_COLS].ffill().bfill().fillna(0.0)
        p10 = self.models["p10"].predict(X)
        p50 = self.models["p50"].predict(X)
        p90 = self.models["p90"].predict(X)

        # Enforce quantile ordering
        p10_s = np.minimum(p10, p50)
        p90_s = np.maximum(p90, p50)

        pv = pv_fcst_kw if pv_fcst_kw is not None else np.zeros(len(df))
        return pd.DataFrame({
            "dt_id": df["dt_id"].to_numpy(),
            "ts": df["ts"].to_numpy(),
            "p10_kva": np.round(p10_s - pv, 2),
            "p50_kva": np.round(p50 - pv, 2),
            "p90_kva": np.round(p90_s - pv, 2),
            "pv_kw": np.round(pv, 2),
        })


def evaluate_forecast_metrics(
    actual_net_kva: np.ndarray,
    pred_df: pd.DataFrame,
    lag_1d_net: np.ndarray,
    kva_rating: np.ndarray,
    slot_of_day: np.ndarray,
) -> dict[str, float]:
    """Compute evening-peak MAE (6-11 PM = slots 72..92), pinball loss, and overload alert P/R."""
    evening_mask = (slot_of_day >= 72) & (slot_of_day <= 92)
    p50 = pred_df["p50_kva"].to_numpy()
    p10 = pred_df["p10_kva"].to_numpy()
    p90 = pred_df["p90_kva"].to_numpy()

    model_ev_mae = float(np.mean(np.abs(actual_net_kva[evening_mask] - p50[evening_mask])))
    naive_ev_mae = float(np.mean(np.abs(actual_net_kva[evening_mask] - lag_1d_net[evening_mask])))
    improvement_pct = ((naive_ev_mae - model_ev_mae) / max(1e-6, naive_ev_mae)) * 100.0

    def pinball(y, q_hat, q):
        e = y - q_hat
        return float(np.mean(np.maximum(q * e, (q - 1.0) * e)))

    pinball_avg = (pinball(actual_net_kva, p10, 0.1) + pinball(actual_net_kva, p50, 0.5) + pinball(actual_net_kva, p90, 0.9)) / 3.0
    coverage = float(np.mean((actual_net_kva >= p10) & (actual_net_kva <= p90)))

    # Overload classification (> 100% of rating)
    y_true = actual_net_kva > kva_rating
    y_pred = p90 > kva_rating
    tp = int(np.sum(y_true & y_pred))
    fp = int(np.sum(~y_true & y_pred))
    fn = int(np.sum(y_true & ~y_pred))
    precision = tp / max(1, tp + fp)
    recall = tp / max(1, tp + fn)

    return {
        "evening_mae_kva": round(model_ev_mae, 3),
        "naive_evening_mae_kva": round(naive_ev_mae, 3),
        "error_reduction_pct": round(improvement_pct, 2),
        "pinball_loss": round(pinball_avg, 3),
        "p10_p90_coverage": round(coverage, 3),
        "overload_precision": round(precision, 3),
        "overload_recall": round(recall, 3),
    }
