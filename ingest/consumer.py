"""Module 2: Redpanda ingest consumer -> Pydantic validation -> dedup -> gap fill -> TimescaleDB."""
from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Iterable

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field, field_validator


class ConsumerReadingMsg(BaseModel):
    consumer_id: str
    ts: datetime
    v: float = Field(ge=120.0, le=300.0)
    i: float = Field(ge=0.0, le=200.0)
    kw: float = Field(ge=-20.0, le=50.0)
    kvar: float = Field(ge=-20.0, le=50.0)
    kwh_imp: float = Field(ge=0.0, le=20.0)
    kwh_exp: float = Field(ge=0.0, le=20.0)
    quality: int = 0

    @field_validator("v")
    @classmethod
    def check_v_range(cls, val: float) -> float:
        if not np.isfinite(val):
            raise ValueError("Non-finite voltage")
        return round(val, 1)


class DTReadingMsg(BaseModel):
    dt_id: str
    ts: datetime
    source: str = "meter"
    v_r: float = Field(ge=120.0, le=300.0)
    v_y: float = Field(ge=120.0, le=300.0)
    v_b: float = Field(ge=120.0, le=300.0)
    i_r: float = Field(ge=0.0, le=600.0)
    i_y: float = Field(ge=0.0, le=600.0)
    i_b: float = Field(ge=0.0, le=600.0)
    kw_r: float
    kw_y: float
    kw_b: float
    kvar_r: float
    kvar_y: float
    kvar_b: float
    i_neutral: float = Field(ge=0.0, le=600.0)


def validate_and_dedup_consumer_batch(raw_messages: Iterable[dict]) -> pd.DataFrame:
    """Validate via Pydantic, drop out-of-range/malformed, and deduplicate on (consumer_id, ts)."""
    valid = []
    for msg in raw_messages:
        try:
            m = ConsumerReadingMsg(**msg)
            valid.append(m.model_dump())
        except Exception:
            continue
    if not valid:
        return pd.DataFrame(columns=["consumer_id", "ts", "v", "i", "kw", "kvar", "kwh_imp", "kwh_exp", "quality"])
    df = pd.DataFrame(valid)
    df = df.drop_duplicates(subset=["consumer_id", "ts"], keep="last").reset_index(drop=True)
    return df


def gap_fill_consumer_series(df: pd.DataFrame) -> pd.DataFrame:
    """
    Reindex each consumer's 15-min series; linear interpolation for gaps of 1-2 intervals (quality=1),
    same-slot median fill for longer gaps (quality=2).
    """
    if df.empty:
        return df

    filled_parts = []
    for cid, grp in df.groupby("consumer_id"):
        g = grp.sort_values("ts").set_index("ts")
        full_idx = pd.date_range(g.index.min(), g.index.max(), freq="15min")
        g = g.reindex(full_idx)
        g["consumer_id"] = cid
        is_missing = g["v"].isna()

        if not is_missing.any():
            g["quality"] = g["quality"].fillna(0).astype(int)
            filled_parts.append(g.reset_index().rename(columns={"index": "ts"}))
            continue

        # Identify contiguous gap lengths
        gap_group = (is_missing != is_missing.shift()).cumsum()
        gap_lens = is_missing.groupby(gap_group).transform("sum")

        num_cols = ["v", "i", "kw", "kvar", "kwh_imp", "kwh_exp"]
        g_lin = g[num_cols].interpolate(method="linear", limit=2)

        # Same-slot median fallback for longer gaps
        slot = g.index.hour * 4 + g.index.minute // 15
        for col in num_cols:
            slot_med = g.groupby(slot)[col].transform("median")
            g[col] = np.where(
                ~is_missing,
                g[col],
                np.where(gap_lens <= 2, g_lin[col], slot_med.fillna(g[col].median())),
            )

        g["quality"] = np.where(~is_missing, 0, np.where(gap_lens <= 2, 1, 2))
        filled_parts.append(g.reset_index().rename(columns={"index": "ts"}))

    return pd.concat(filled_parts, ignore_index=True)


def run_kafka_ingest_loop(batch_size: int = 5000) -> None:
    """Long-running Redpanda consumer writing batches of 5,000-10,000 rows to TimescaleDB."""
    from confluent_kafka import Consumer
    from sqlalchemy import text

    from db.session import SessionLocal

    bootstrap = os.getenv("KAFKA_BOOTSTRAP", "redpanda:29092")
    consumer = Consumer({
        "bootstrap.servers": bootstrap,
        "group.id": "gridsentinel-ingest",
        "auto.offset.reset": "earliest",
    })
    consumer.subscribe(["meter.consumer.15min", "meter.dt.15min"])

    cons_buf: list[dict] = []
    dt_buf: list[dict] = []

    try:
        while True:
            msg = consumer.poll(timeout=1.0)
            if msg is not None and not msg.error():
                payload = json.loads(msg.value().decode("utf-8"))
                if msg.topic() == "meter.consumer.15min":
                    cons_buf.append(payload)
                elif msg.topic() == "meter.dt.15min":
                    dt_buf.append(payload)

            if len(cons_buf) >= batch_size or (msg is None and len(cons_buf) > 0):
                df = gap_fill_consumer_series(validate_and_dedup_consumer_batch(cons_buf))
                if not df.empty:
                    with SessionLocal() as db:
                        records = df.to_dict(orient="records")
                        db.execute(
                            text(
                                """
                                INSERT INTO consumer_reading (consumer_id, ts, v, i, kw, kvar, kwh_imp, kwh_exp, quality)
                                VALUES (:consumer_id, :ts, :v, :i, :kw, :kvar, :kwh_imp, :kwh_exp, :quality)
                                ON CONFLICT (consumer_id, ts) DO NOTHING
                                """
                            ),
                            records,
                        )
                        db.commit()
                cons_buf.clear()

            if len(dt_buf) >= 500 or (msg is None and len(dt_buf) > 0):
                valid_dt = []
                for item in dt_buf:
                    try:
                        valid_dt.append(DTReadingMsg(**item).model_dump())
                    except Exception:
                        continue
                if valid_dt:
                    with SessionLocal() as db:
                        db.execute(
                            text(
                                """
                                INSERT INTO dt_reading (dt_id, ts, source, v_r, v_y, v_b, i_r, i_y, i_b, kw_r, kw_y, kw_b, kvar_r, kvar_y, kvar_b, i_neutral)
                                VALUES (:dt_id, :ts, :source, :v_r, :v_y, :v_b, :i_r, :i_y, :i_b, :kw_r, :kw_y, :kw_b, :kvar_r, :kvar_y, :kvar_b, :i_neutral)
                                ON CONFLICT (dt_id, ts, source) DO NOTHING
                                """
                            ),
                            valid_dt,
                        )
                        db.commit()
                dt_buf.clear()
    finally:
        consumer.close()
