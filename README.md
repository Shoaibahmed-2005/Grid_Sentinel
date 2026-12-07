<p align="center">
  <img src="docs/assets/gridsentinel-banner.png" alt="GridSentinel Brand Banner" width="520" />
</p>

# ⚡ GridSentinel

**A zero-hardware guardian for every distribution transformer, built on India's smart meters.**

> **Team LedgerHawk** · Yuva Yodha Energy Tech Hackathon 2026 (Schneider Electric) · Challenge 03: Grid Reliability & Renewable Intermittency

---

## 🌐 Live Demo & Links

- **Control Room Dashboard (Vercel):** https://grid-sentinel-three.vercel.app/
- **Backend API & OpenAPI Docs (Render):** https://gridsentinel-api.onrender.com/docs (`https://gridsentinel-api.onrender.com`)
- **Demo Video (3–5 min):** _Pending upload_

---

## 🎯 The Problem & Why GridSentinel

- **~13 lakh distribution transformers (DTs) fail every year in India** (~10% national failure rate vs ~0.5% in best-run utilities—a 20× operational gap).
- **7.24 crore smart meters** are already deployed for billing, while only **~18.5 lakh of 52.5 lakh** sanctioned DT meters are installed under RDSS.
- **7.1 GW of new rooftop solar** (+123% YoY) adds midday reverse power flow, voltage rise, and single-phase bunching—followed by a sharp sunset drop right as evening AC and EV loads peak.
- **Zero-hardware advantage:** GridSentinel turns existing 15-minute smart-meter data into a live virtual DT meter, thermal twin, 24-hour overload forecast, and closed-loop action engine at **~₹500/DT/year** (vs ₹15,000–₹25,000 capex for physical sensor retrofits), complementing Schneider Electric's **EcoStruxure Transformer Expert** and **ADMS/DERMS**.

---

## 🏗️ Architecture — Closed-Loop `Sense → Map → Predict → Act → Verify`

```mermaid
flowchart LR
    A["Smart Meters & Weather<br/>(OpenDSS 15-min + Open-Meteo + pvlib)"] --> B["Ingestion<br/>(Redpanda + Pydantic + Gap Fill)"]
    B --> C["TimescaleDB + PostGIS<br/>(Hypertables & Aggregates)"]
    C --> D["Analytics Engine<br/>(Phase ID · Virtual DT · IEC 60076-7 · LightGBM · OR-Tools)"]
    D --> E["Action Layer<br/>(Work Orders · DR Credits · ta/hi/en Alerts)"]
    E --> F["Interfaces<br/>(React Control Room · Flutter App · CIM & OpenADR APIs)"]
    F -. "Closed-loop next-day verify & retrain" .-> A
```

---

## ✨ Key Capabilities Built

| Layer | Implementation |
|---|---|
| **1. Physics Simulator (`sim/`)** | Unbalanced 3-phase 4-wire LT network in `OpenDSSDirect.py` (10 feeders × 12 DTs = 120 DTs, 40–80 consumers/DT around Anna Nagar, Chennai), Prayas eMARC-style residential shapes, `pvlib` rooftop PV, Open-Meteo weather, 12% phase / 4% DT GIS error injection, and closed-loop re-run (`rerun_dt_with_rebalance`). |
| **2. Ingestion & Storage (`ingest/`, `db/`)** | Redpanda Kafka consumer with Pydantic validation, deduplication, linear/median gap-filling with quality flags, and PostgreSQL 16 + TimescaleDB + PostGIS Alembic migrations (1-day chunk hypertables, 7-day compression, hourly/daily continuous aggregates). |
| **3. Phase ID & Virtual DT (`analytics/`)** | Pezeshki & Wolfs `ΔV` voltage-correlation phase ID (with DT meter) and spectral clustering + anchor labeling (without DT meter), GIS diffing, and Virtual DT Meter (per-phase kVA, imbalance %, phasor neutral current, reverse-flow & over-voltage minutes). |
| **4. Thermal & Forecast (`analytics/`)** | IEC 60076-7 1-minute sub-stepped dynamic thermal ageing model (`IEC60076` and Indian `IS1180` presets) + global LightGBM P10/P50/P90 24-hour load forecast + `pvlib` solar + 0–100 risk scoring with top-3 drivers. |
| **5. Action Optimiser (`analytics/`)** | Two-stage OR-Tools solver: CP-SAT minimum-move phase rebalancing (`<10%` imbalance) + MILP household load-shift (`≤90%` rating) with before/after thermal re-simulation. |
| **6. API & Worker (`api/`, `worker/`)** | FastAPI matching `docs/openapi.yaml`, JWT RBAC (`engineer`, `lineman`, `consumer`, `admin`), audit log, WebSocket `/live`, APScheduler jobs, work-order state machine, Tamil/English/Hindi alerts, Twilio WhatsApp integration, IEC CIM `PowerTransformer`, and OpenADR events. |
| **7. Control Room & Mobile (`web/`, `mobile/`)** | React 18 + Vite + TypeScript + Tailwind + MapLibre GL + Apache ECharts + TanStack Query (Overview, DT Detail with Before/After Plan, Work Orders, GIS Corrections, Reports with Live Preview & CSV export, Demo Director) + Flutter 3 Lineman & Consumer app with Riverpod, Hive offline queue, and `ta/hi/en` localization. |

---

## 📁 Repository Structure

```text
gridsentinel/
├── sim/                  # OpenDSS 3-phase 4-wire feeder simulator, weather/PV, replay
├── ingest/               # Redpanda consumer, Pydantic validation, dedup & gap-fill
├── analytics/            # phase_id, virtual_meter, thermal, forecast, risk, optimiser + tests
├── api/                  # FastAPI app, JWT auth, state store, alerts, WebSocket /live + tests
├── worker/               # APScheduler periodic virtual meter, forecast, verify & retrain jobs
├── db/                   # SQLAlchemy models & Alembic TimescaleDB + PostGIS migrations
├── web/                  # React 18 + Vite + MapLibre GL + ECharts Control Room & Demo Director
├── mobile/               # Flutter 3 Lineman & Consumer app (Riverpod, Hive, ta/hi/en)
├── notebooks/            # Validation scripts (Phase-ID accuracy curve across windows & noise)
├── docs/                 # openapi.yaml, schema.md, DECISIONS.md, mock JSON fixtures
├── docker-compose.yml    # Full local stack (TimescaleDB, Redpanda, API, Ingest, Worker, Web)
└── Makefile              # `make up`, `make seed`, `make test`, `make lint`
```

---

## 🚀 Quick Start

### 1. Run Backend & Tests (Python 3.11+)
```bash
cd gridsentinel
pip install -e ".[dev]"
pytest -v
ruff check .
uvicorn api.main:app --host 0.0.0.0 --port 8000
```

### 2. Run Control Room UI (Node 20+)
```bash
cd gridsentinel/web
npm install
npm run dev
```
Open **http://localhost:5173/** (and **http://localhost:8000/docs** for interactive OpenAPI docs).

### 3. Full Docker Stack (TimescaleDB + Redpanda + All Services)
```bash
cd gridsentinel
make up
make seed
```

---

## ✅ Verification

- `pytest -v`: **12/12 tests passing** (OpenDSS 3-phase 4-wire power flow & closed-loop re-run, IEC 60076-7 thermal steady-state & 180-min step response, ≥95% Phase-ID accuracy, LightGBM forecast vs naive baseline, OR-Tools/MILP optimiser, ingest gap-fill, and end-to-end `DT-0457` API closed loop).
- `ruff check .`: **0 lint errors**.
- `cd web && npm run build`: **TypeScript & Vite production build passing**.
