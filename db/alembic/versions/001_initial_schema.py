"""Initial GridSentinel schema with TimescaleDB hypertables and continuous aggregates

Revision ID: 001_initial_schema
Revises:
Create Date: 2026-12-07
"""
from alembic import op

revision = "001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;")
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis CASCADE;")

    op.execute("""
    CREATE TABLE IF NOT EXISTS feeder (
        id TEXT PRIMARY KEY,
        substation TEXT NOT NULL,
        name TEXT NOT NULL,
        geom GEOMETRY(LINESTRING, 4326)
    );

    CREATE TABLE IF NOT EXISTS dt (
        id TEXT PRIMARY KEY,
        feeder_id TEXT NOT NULL REFERENCES feeder(id),
        kva_rating DOUBLE PRECISION NOT NULL,
        cooling TEXT NOT NULL DEFAULT 'ONAN',
        design_std TEXT NOT NULL DEFAULT 'IS1180',
        install_year INTEGER NOT NULL DEFAULT 2018,
        geom GEOMETRY(POINT, 4326) NOT NULL,
        has_dt_meter BOOLEAN NOT NULL DEFAULT FALSE,
        is_control BOOLEAN NOT NULL DEFAULT FALSE
    );

    CREATE TABLE IF NOT EXISTS consumer (
        id TEXT PRIMARY KEY,
        dt_id_gis TEXT NOT NULL REFERENCES dt(id),
        phase_gis TEXT NOT NULL,
        dt_id_inferred TEXT REFERENCES dt(id),
        phase_inferred TEXT,
        dt_id_true TEXT,
        phase_true TEXT,
        pole_id TEXT NOT NULL,
        available_phases TEXT NOT NULL DEFAULT 'RYB',
        map_confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
        gis_status TEXT NOT NULL DEFAULT 'matched',
        pv_kw DOUBLE PRECISION NOT NULL DEFAULT 0.0,
        flex_loads JSONB NOT NULL DEFAULT '[]'::jsonb,
        critical BOOLEAN NOT NULL DEFAULT FALSE,
        language TEXT NOT NULL DEFAULT 'ta',
        phone_hash TEXT,
        consent BOOLEAN NOT NULL DEFAULT TRUE,
        lat DOUBLE PRECISION,
        lon DOUBLE PRECISION
    );

    CREATE TABLE IF NOT EXISTS consumer_reading (
        consumer_id TEXT NOT NULL,
        ts TIMESTAMPTZ NOT NULL,
        v DOUBLE PRECISION,
        i DOUBLE PRECISION,
        kw DOUBLE PRECISION,
        kvar DOUBLE PRECISION,
        kwh_imp DOUBLE PRECISION,
        kwh_exp DOUBLE PRECISION,
        quality SMALLINT NOT NULL DEFAULT 0,
        PRIMARY KEY (consumer_id, ts)
    );

    CREATE TABLE IF NOT EXISTS dt_reading (
        dt_id TEXT NOT NULL,
        ts TIMESTAMPTZ NOT NULL,
        source TEXT NOT NULL DEFAULT 'meter',
        v_r DOUBLE PRECISION,
        v_y DOUBLE PRECISION,
        v_b DOUBLE PRECISION,
        i_r DOUBLE PRECISION,
        i_y DOUBLE PRECISION,
        i_b DOUBLE PRECISION,
        kw_r DOUBLE PRECISION,
        kw_y DOUBLE PRECISION,
        kw_b DOUBLE PRECISION,
        kvar_r DOUBLE PRECISION,
        kvar_y DOUBLE PRECISION,
        kvar_b DOUBLE PRECISION,
        i_neutral DOUBLE PRECISION,
        PRIMARY KEY (dt_id, ts, source)
    );

    CREATE TABLE IF NOT EXISTS weather (
        ts TIMESTAMPTZ NOT NULL,
        kind TEXT NOT NULL DEFAULT 'obs',
        issued_at TIMESTAMPTZ NOT NULL,
        temp_c DOUBLE PRECISION,
        rh DOUBLE PRECISION,
        ghi DOUBLE PRECISION,
        cloud DOUBLE PRECISION,
        PRIMARY KEY (ts, kind, issued_at)
    );

    CREATE TABLE IF NOT EXISTS virtual_dt (
        dt_id TEXT NOT NULL,
        ts TIMESTAMPTZ NOT NULL,
        kva_r DOUBLE PRECISION,
        kva_y DOUBLE PRECISION,
        kva_b DOUBLE PRECISION,
        total_kva DOUBLE PRECISION,
        pct_rating DOUBLE PRECISION,
        imbalance_pct DOUBLE PRECISION,
        reverse_flow_min INTEGER DEFAULT 0,
        over_voltage_min INTEGER DEFAULT 0,
        loss_est_kw DOUBLE PRECISION DEFAULT 0.0,
        PRIMARY KEY (dt_id, ts)
    );

    CREATE TABLE IF NOT EXISTS thermal_state (
        dt_id TEXT NOT NULL,
        ts TIMESTAMPTZ NOT NULL,
        top_oil_c DOUBLE PRECISION,
        hotspot_c DOUBLE PRECISION,
        ageing_v DOUBLE PRECISION,
        lol_min DOUBLE PRECISION,
        PRIMARY KEY (dt_id, ts)
    );

    CREATE TABLE IF NOT EXISTS forecast (
        dt_id TEXT NOT NULL,
        issued_at TIMESTAMPTZ NOT NULL,
        ts TIMESTAMPTZ NOT NULL,
        p10_kva DOUBLE PRECISION,
        p50_kva DOUBLE PRECISION,
        p90_kva DOUBLE PRECISION,
        pv_kw DOUBLE PRECISION,
        hotspot_p50 DOUBLE PRECISION,
        hotspot_p90 DOUBLE PRECISION,
        PRIMARY KEY (dt_id, issued_at, ts)
    );

    CREATE TABLE IF NOT EXISTS risk_score (
        dt_id TEXT NOT NULL,
        for_date DATE NOT NULL,
        score DOUBLE PRECISION NOT NULL,
        band TEXT NOT NULL,
        p_overload DOUBLE PRECISION,
        ageing_factor DOUBLE PRECISION,
        consumers_weighted DOUBLE PRECISION,
        confidence TEXT NOT NULL DEFAULT 'high',
        drivers JSONB NOT NULL DEFAULT '[]'::jsonb,
        recommended_action TEXT,
        PRIMARY KEY (dt_id, for_date)
    );

    CREATE TABLE IF NOT EXISTS work_order (
        id TEXT PRIMARY KEY,
        dt_id TEXT NOT NULL REFERENCES dt(id),
        type TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'draft',
        payload JSONB NOT NULL DEFAULT '{}'::jsonb,
        assignee TEXT,
        photo_url TEXT,
        gps_lat DOUBLE PRECISION,
        gps_lon DOUBLE PRECISION,
        created_at TIMESTAMPTZ DEFAULT NOW(),
        approved_at TIMESTAMPTZ,
        completed_at TIMESTAMPTZ,
        verified_at TIMESTAMPTZ,
        outcome JSONB
    );

    CREATE TABLE IF NOT EXISTS dr_event (
        id TEXT PRIMARY KEY,
        dt_id TEXT NOT NULL REFERENCES dt(id),
        window_start TIMESTAMPTZ NOT NULL,
        window_end TIMESTAMPTZ NOT NULL,
        target_kw DOUBLE PRECISION NOT NULL,
        status TEXT NOT NULL DEFAULT 'scheduled',
        openadr_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS dr_participation (
        id SERIAL PRIMARY KEY,
        dr_event_id TEXT NOT NULL REFERENCES dr_event(id),
        consumer_id TEXT NOT NULL REFERENCES consumer(id),
        sent_at TIMESTAMPTZ,
        acked_at TIMESTAMPTZ,
        ack_status TEXT,
        delivered_kwh DOUBLE PRECISION DEFAULT 0.0,
        credit_inr DOUBLE PRECISION DEFAULT 0.0
    );

    CREATE TABLE IF NOT EXISTS app_user (
        id TEXT PRIMARY KEY,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL,
        consumer_id TEXT,
        language TEXT DEFAULT 'en'
    );

    CREATE TABLE IF NOT EXISTS alert_log (
        id TEXT PRIMARY KEY,
        consumer_id TEXT NOT NULL REFERENCES consumer(id),
        dr_event_id TEXT,
        channel TEXT NOT NULL,
        language TEXT NOT NULL,
        message TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'sent',
        sent_at TIMESTAMPTZ DEFAULT NOW(),
        acked_at TIMESTAMPTZ
    );

    CREATE TABLE IF NOT EXISTS audit_log (
        id BIGSERIAL PRIMARY KEY,
        ts TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        username TEXT,
        role TEXT,
        action TEXT NOT NULL,
        entity_type TEXT,
        entity_id TEXT,
        details JSONB
    );
    """)

    # Hypertables with 1-day chunks
    op.execute("SELECT create_hypertable('consumer_reading', 'ts', chunk_time_interval => INTERVAL '1 day', if_not_exists => TRUE);")
    op.execute("SELECT create_hypertable('dt_reading', 'ts', chunk_time_interval => INTERVAL '1 day', if_not_exists => TRUE);")
    op.execute("SELECT create_hypertable('virtual_dt', 'ts', chunk_time_interval => INTERVAL '7 days', if_not_exists => TRUE);")

    # Compression after 7 days
    op.execute("ALTER TABLE consumer_reading SET (timescaledb.compress, timescaledb.compress_segmentby = 'consumer_id', timescaledb.compress_orderby = 'ts DESC');")
    op.execute("SELECT add_compression_policy('consumer_reading', INTERVAL '7 days', if_not_exists => TRUE);")

    op.execute("ALTER TABLE dt_reading SET (timescaledb.compress, timescaledb.compress_segmentby = 'dt_id, source', timescaledb.compress_orderby = 'ts DESC');")
    op.execute("SELECT add_compression_policy('dt_reading', INTERVAL '7 days', if_not_exists => TRUE);")

    # Continuous aggregates for hourly and daily DT load
    op.execute("""
    CREATE MATERIALIZED VIEW IF NOT EXISTS dt_load_hourly
    WITH (timescaledb.continuous) AS
    SELECT
        dt_id,
        time_bucket('1 hour', ts) AS bucket,
        AVG(total_kva) AS avg_kva,
        MAX(pct_rating) AS max_pct_rating,
        AVG(imbalance_pct) AS avg_imbalance_pct
    FROM virtual_dt
    GROUP BY dt_id, time_bucket('1 hour', ts)
    WITH NO DATA;
    """)

    op.execute("""
    CREATE MATERIALIZED VIEW IF NOT EXISTS dt_load_daily
    WITH (timescaledb.continuous) AS
    SELECT
        dt_id,
        time_bucket('1 day', ts) AS bucket,
        MAX(kva_r) AS max_kva_r,
        MAX(kva_y) AS max_kva_y,
        MAX(kva_b) AS max_kva_b,
        MAX(pct_rating) AS max_pct_rating,
        AVG(imbalance_pct) AS avg_imbalance_pct
    FROM virtual_dt
    GROUP BY dt_id, time_bucket('1 day', ts)
    WITH NO DATA;
    """)


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW IF EXISTS dt_load_daily CASCADE;")
    op.execute("DROP MATERIALIZED VIEW IF EXISTS dt_load_hourly CASCADE;")
    for tbl in [
        "audit_log", "alert_log", "app_user", "dr_participation", "dr_event",
        "work_order", "risk_score", "forecast", "thermal_state", "virtual_dt",
        "weather", "dt_reading", "consumer_reading", "consumer", "dt", "feeder",
    ]:
        op.execute(f"DROP TABLE IF EXISTS {tbl} CASCADE;")
