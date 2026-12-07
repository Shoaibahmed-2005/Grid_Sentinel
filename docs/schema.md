# GridSentinel Database Schema (PostgreSQL 16 + TimescaleDB + PostGIS)

## Extensions
- `timescaledb`
- `postgis`

## Core Tables

### 1. `feeder`
| Column | Type | Notes |
|---|---|---|
| `id` | `TEXT PRIMARY KEY` | e.g., `FDR-01` |
| `substation` | `TEXT NOT NULL` | e.g., `SS-ANNA-NAGAR-01` |
| `name` | `TEXT NOT NULL` | Human-readable feeder name |
| `geom` | `GEOMETRY(LINESTRING, 4326)` | Feeder route geometry |

### 2. `dt`
| Column | Type | Notes |
|---|---|---|
| `id` | `TEXT PRIMARY KEY` | e.g., `DT-0457` |
| `feeder_id` | `TEXT REFERENCES feeder(id)` | Parent feeder |
| `kva_rating` | `DOUBLE PRECISION NOT NULL` | 63, 100, or 160 kVA |
| `cooling` | `TEXT NOT NULL DEFAULT 'ONAN'` | Cooling class |
| `design_std` | `TEXT NOT NULL DEFAULT 'IS1180'` | `'IS1180'` (Indian preset) or `'IEC60076'` |
| `install_year` | `INTEGER NOT NULL DEFAULT 2018` | Year installed |
| `geom` | `GEOMETRY(POINT, 4326) NOT NULL` | PostGIS point in Anna Nagar, Chennai |
| `has_dt_meter` | `BOOLEAN NOT NULL DEFAULT FALSE` | Whether physical DT meter exists |
| `is_control` | `BOOLEAN NOT NULL DEFAULT FALSE` | A/B control group flag |

### 3. `consumer`
| Column | Type | Notes |
|---|---|---|
| `id` | `TEXT PRIMARY KEY` | e.g., `KSN1001` |
| `dt_id_gis` | `TEXT REFERENCES dt(id)` | GIS-recorded DT (may have injected error) |
| `phase_gis` | `TEXT NOT NULL` | `'R'`, `'Y'`, `'B'`, or `'3P'` |
| `dt_id_inferred` | `TEXT REFERENCES dt(id)` | Analytics-inferred DT |
| `phase_inferred` | `TEXT` | `'R'`, `'Y'`, `'B'`, or `'3P'` |
| `dt_id_true` | `TEXT` | Ground-truth DT (simulator only, hidden from analytics) |
| `phase_true` | `TEXT` | Ground-truth phase (simulator only) |
| `pole_id` | `TEXT NOT NULL` | e.g., `P-12` |
| `available_phases` | `TEXT NOT NULL DEFAULT 'RYB'` | Phases present at pole |
| `map_confidence` | `DOUBLE PRECISION DEFAULT 0.0` | Correlation gap confidence |
| `gis_status` | `TEXT NOT NULL DEFAULT 'matched'` | `'matched'`, `'auto_corrected'`, `'field_check'`, `'accepted'` |
| `pv_kw` | `DOUBLE PRECISION NOT NULL DEFAULT 0.0` | Installed rooftop solar kW |
| `flex_loads` | `JSONB NOT NULL DEFAULT '[]'` | Shiftable appliances (`washing_machine`, `pump`, `ev`, `ac`) |
| `critical` | `BOOLEAN NOT NULL DEFAULT FALSE` | Clinic / water pump priority flag |
| `language` | `TEXT NOT NULL DEFAULT 'ta'` | `'ta'`, `'en'`, or `'hi'` |
| `phone_hash` | `TEXT` | SHA-256 hashed phone number (DPDP Act 2023) |
| `consent` | `BOOLEAN NOT NULL DEFAULT TRUE` | Alert consent flag |
| `lat` | `DOUBLE PRECISION` | Consumer latitude |
| `lon` | `DOUBLE PRECISION` | Consumer longitude |

### 4. `consumer_reading` (TimescaleDB Hypertable)
- Chunk interval: `1 day`
- Compression: enabled after `7 days`, segmented by `consumer_id`, ordered by `ts DESC`
- Columns: `consumer_id TEXT NOT NULL`, `ts TIMESTAMPTZ NOT NULL`, `v DOUBLE PRECISION`, `i DOUBLE PRECISION`, `kw DOUBLE PRECISION`, `kvar DOUBLE PRECISION`, `kwh_imp DOUBLE PRECISION`, `kwh_exp DOUBLE PRECISION`, `quality SMALLINT NOT NULL DEFAULT 0` (`0=raw, 1=linear_interp, 2=median_fill, 3=dead_or_outlier`). Primary key `(consumer_id, ts)`.

### 5. `dt_reading` (TimescaleDB Hypertable)
- Chunk interval: `1 day`
- Compression: enabled after `7 days`, segmented by `dt_id`, ordered by `ts DESC`
- Columns: `dt_id TEXT NOT NULL`, `ts TIMESTAMPTZ NOT NULL`, `v_r`, `v_y`, `v_b`, `i_r`, `i_y`, `i_b`, `kw_r`, `kw_y`, `kw_b`, `kvar_r`, `kvar_y`, `kvar_b`, `i_neutral`, `source TEXT NOT NULL` (`'meter'` or `'virtual'`). Primary key `(dt_id, ts, source)`.

### 6. `weather`
- Columns: `ts TIMESTAMPTZ NOT NULL`, `temp_c DOUBLE PRECISION`, `rh DOUBLE PRECISION`, `ghi DOUBLE PRECISION`, `cloud DOUBLE PRECISION`, `kind TEXT NOT NULL` (`'obs'` or `'fcst'`), `issued_at TIMESTAMPTZ NOT NULL`. Primary key `(ts, kind, issued_at)`.

### 7. `virtual_dt`
- Columns: `dt_id TEXT NOT NULL`, `ts TIMESTAMPTZ NOT NULL`, `kva_r`, `kva_y`, `kva_b`, `total_kva`, `pct_rating`, `imbalance_pct`, `reverse_flow_min INTEGER`, `over_voltage_min INTEGER`, `loss_est_kw DOUBLE PRECISION`. Primary key `(dt_id, ts)`.

### 8. `thermal_state`
- Columns: `dt_id TEXT NOT NULL`, `ts TIMESTAMPTZ NOT NULL`, `top_oil_c`, `hotspot_c`, `ageing_v`, `lol_min`. Primary key `(dt_id, ts)`.

### 9. `forecast`
- Columns: `dt_id TEXT NOT NULL`, `issued_at TIMESTAMPTZ NOT NULL`, `ts TIMESTAMPTZ NOT NULL`, `p10_kva`, `p50_kva`, `p90_kva`, `pv_kw`, `hotspot_p50`, `hotspot_p90`. Primary key `(dt_id, issued_at, ts)`.

### 10. `risk_score`
- Columns: `dt_id TEXT NOT NULL`, `for_date DATE NOT NULL`, `score DOUBLE PRECISION NOT NULL`, `band TEXT NOT NULL` (`'green'`, `'amber'`, `'red'`), `p_overload DOUBLE PRECISION`, `ageing_factor DOUBLE PRECISION`, `consumers_weighted DOUBLE PRECISION`, `confidence TEXT NOT NULL` (`'high'`, `'medium'`, `'low'`), `drivers JSONB NOT NULL DEFAULT '[]'`, `recommended_action TEXT`. Primary key `(dt_id, for_date)`.

### 11. `work_order`
- Columns: `id TEXT PRIMARY KEY`, `dt_id TEXT REFERENCES dt(id)`, `type TEXT NOT NULL` (`'phase_rebalance'`, `'load_shift'`, `'inspection'`), `status TEXT NOT NULL` (`'draft'`, `'approved'`, `'assigned'`, `'in_progress'`, `'completed'`, `'verified'`, `'reopened'`), `payload JSONB NOT NULL`, `assignee TEXT`, `photo_url TEXT`, `gps_lat DOUBLE PRECISION`, `gps_lon DOUBLE PRECISION`, `created_at TIMESTAMPTZ`, `approved_at TIMESTAMPTZ`, `completed_at TIMESTAMPTZ`, `verified_at TIMESTAMPTZ`, `outcome JSONB`.

### 12. `dr_event`
- Columns: `id TEXT PRIMARY KEY`, `dt_id TEXT REFERENCES dt(id)`, `window_start TIMESTAMPTZ`, `window_end TIMESTAMPTZ`, `target_kw DOUBLE PRECISION`, `status TEXT`, `openadr_json JSONB`, `created_at TIMESTAMPTZ`.

### 13. `dr_participation`
- Columns: `id SERIAL PRIMARY KEY`, `dr_event_id TEXT REFERENCES dr_event(id)`, `consumer_id TEXT REFERENCES consumer(id)`, `sent_at TIMESTAMPTZ`, `acked_at TIMESTAMPTZ`, `ack_status TEXT`, `delivered_kwh DOUBLE PRECISION DEFAULT 0.0`, `credit_inr DOUBLE PRECISION DEFAULT 0.0`.

### 14. `app_user`
- Columns: `id TEXT PRIMARY KEY`, `username TEXT UNIQUE NOT NULL`, `password_hash TEXT NOT NULL`, `role TEXT NOT NULL` (`'engineer'`, `'lineman'`, `'consumer'`, `'admin'`), `consumer_id TEXT`, `language TEXT DEFAULT 'en'`.

### 15. `alert_log`
- Columns: `id TEXT PRIMARY KEY`, `consumer_id TEXT REFERENCES consumer(id)`, `dr_event_id TEXT`, `channel TEXT` (`'fcm'`, `'whatsapp'`, `'sms'`), `language TEXT`, `message TEXT`, `status TEXT`, `sent_at TIMESTAMPTZ`, `acked_at TIMESTAMPTZ`.

### 16. `audit_log`
- Columns: `id BIGSERIAL PRIMARY KEY`, `ts TIMESTAMPTZ NOT NULL DEFAULT NOW()`, `username TEXT`, `role TEXT`, `action TEXT NOT NULL`, `entity_type TEXT`, `entity_id TEXT`, `details JSONB`.

## Continuous Aggregates
- `dt_load_hourly`: 1-hour time_bucket aggregate over `virtual_dt` (`avg(total_kva)`, `max(pct_rating)`, `avg(imbalance_pct)`).
- `dt_load_daily`: 1-day time_bucket aggregate over `virtual_dt` (`max(kva_r)`, `max(kva_y)`, `max(kva_b)`, `max(pct_rating)`, `avg(imbalance_pct)`).
