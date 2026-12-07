"""CLI runner to generate the synthetic Chennai feeder circle dataset & seed TimescaleDB."""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from sim.load_profiles import generate_consumer_loads
from sim.network_gen import generate_circle_topology
from sim.opendss_runner import simulate_dt_opendss
from sim.weather_pv import fetch_chennai_weather

DATA_DIR = Path(__file__).parent / "data"


def _run_one_dt(args: tuple) -> tuple[str, pd.DataFrame, pd.DataFrame]:
    dt_meta, dt_cons, weather_df, seed = args
    kw_mat, kvar_mat = generate_consumer_loads(
        dt_cons,
        weather_df,
        evening_scale=float(dt_meta.get("evening_scale", 1.0)),
        kva_rating=float(dt_meta["kva_rating"]),
        seed=seed,
    )
    cons_df, dt_df = simulate_dt_opendss(
        dt_meta, dt_cons, kw_mat, kvar_mat, weather_df, seed=seed
    )
    return dt_meta["id"], cons_df, dt_df


def generate_dataset(
    n_feeders: int = 10,
    dts_per_feeder: int = 12,
    days_dt: int = 365,
    days_consumer: int = 60,
    seed: int = 42,
    max_workers: int = 4,
    out_dir: Path = DATA_DIR,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    end_dt = datetime(2026, 6, 15, tzinfo=timezone.utc).date()
    start_dt = end_dt - timedelta(days=days_dt - 1)
    cons_cutoff = pd.Timestamp(end_dt - timedelta(days=days_consumer - 1), tz="UTC")

    print(f"Generating topology ({n_feeders}x{dts_per_feeder} DTs)...")
    feeders, dts, consumers = generate_circle_topology(n_feeders, dts_per_feeder, seed=seed)

    print(f"Fetching/generating Chennai weather ({start_dt} to {end_dt})...")
    weather_df = fetch_chennai_weather(start_dt.isoformat(), end_dt.isoformat())
    weather_df.to_parquet(out_dir / "weather.parquet", index=False)

    (out_dir / "feeders.json").write_text(json.dumps(feeders, indent=2))
    (out_dir / "dts.json").write_text(json.dumps(dts, indent=2))
    (out_dir / "consumers.json").write_text(json.dumps(consumers, indent=2))

    cons_by_dt: dict[str, list[dict]] = {}
    for c in consumers:
        cons_by_dt.setdefault(c["dt_id_true"], []).append(c)

    tasks = [
        (dt_meta, cons_by_dt.get(dt_meta["id"], []), weather_df, seed + i)
        for i, dt_meta in enumerate(dts)
    ]

    dt_frames = []
    cons_frames = []
    print(f"Running OpenDSS 15-min simulation across {len(tasks)} DTs...")
    with ProcessPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_run_one_dt, t) for t in tasks]
        for fut in as_completed(futures):
            dt_id, c_df, d_df = fut.result()
            dt_frames.append(d_df)
            if len(c_df) > 0:
                c_df = c_df[c_df["ts"] >= cons_cutoff]
                cons_frames.append(c_df)

    all_dt = pd.concat(dt_frames, ignore_index=True)
    all_cons = pd.concat(cons_frames, ignore_index=True) if cons_frames else pd.DataFrame()
    all_dt.to_parquet(out_dir / "dt_readings.parquet", index=False)
    all_cons.to_parquet(out_dir / "consumer_readings.parquet", index=False)
    print(f"Saved {len(all_dt)} DT rows and {len(all_cons)} consumer rows to {out_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--feeders", type=int, default=10)
    parser.add_argument("--dts-per-feeder", type=int, default=12)
    parser.add_argument("--days-dt", type=int, default=30)
    parser.add_argument("--days-consumer", type=int, default=30)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    generate_dataset(
        n_feeders=args.feeders,
        dts_per_feeder=args.dts_per_feeder,
        days_dt=args.days_dt,
        days_consumer=args.days_consumer,
        seed=args.seed,
        max_workers=args.workers,
    )
