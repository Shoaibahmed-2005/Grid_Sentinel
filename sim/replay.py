"""Replay service: publishes simulated 15-min readings to Redpanda at controllable speed."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pandas as pd

KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")


def _get_producer():
    from confluent_kafka import Producer
    return Producer({"bootstrap.servers": KAFKA_BOOTSTRAP})


def replay_day(
    data_dir: Path,
    speed: int = 60,
    dt_filter: str | None = "DT-0457",
    dry_run: bool = False,
) -> int:
    """Publish simulated consumer & DT readings for 1 day to Redpanda topics."""
    dt_df = pd.read_parquet(data_dir / "dt_readings.parquet")
    cons_df = pd.read_parquet(data_dir / "consumer_readings.parquet")

    if dt_filter:
        dt_df = dt_df[dt_df["dt_id"] == dt_filter]
        consumers = json.loads((data_dir / "consumers.json").read_text())
        cids = {c["id"] for c in consumers if c["dt_id_true"] == dt_filter}
        cons_df = cons_df[cons_df["consumer_id"].isin(cids)]

    producer = None if dry_run else _get_producer()
    interval_sleep = max(0.01, (15 * 60) / max(1, speed))
    published = 0

    for ts, grp in dt_df.groupby("ts"):
        for row in grp.to_dict(orient="records"):
            row["ts"] = pd.Timestamp(row["ts"]).isoformat()
            if producer:
                producer.produce("meter.dt.15min", json.dumps(row).encode("utf-8"))
            published += 1

        c_grp = cons_df[cons_df["ts"] == ts]
        for row in c_grp.to_dict(orient="records"):
            row["ts"] = pd.Timestamp(row["ts"]).isoformat()
            if producer:
                producer.produce("meter.consumer.15min", json.dumps(row).encode("utf-8"))
            published += 1

        if producer:
            producer.flush()
        time.sleep(interval_sleep)

    return published
