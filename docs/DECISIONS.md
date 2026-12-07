# GridSentinel Architectural Decisions Log

## 1. Monorepo & Local-First Stack
- **Decision**: All services (`sim`, `ingest`, `analytics`, `api`, `worker`, `web`, `mobile`, `db`) live in `gridsentinel/` and run via `docker-compose.yml` or local virtualenvs.
- **Rationale**: Ensures zero dependency on external cloud/Wi-Fi during the live finale demo while keeping a clean modular boundary.

## 2. Database & Hypertables
- **Decision**: PostgreSQL 16 + TimescaleDB + PostGIS (`timescale/timescaledb-ha:pg16`).
- **Rationale**: Hypertables (`consumer_reading`, `dt_reading`) with 1-day chunks and 7-day compression keep 365 days of DT data and 60 days of consumer data laptop-sized while supporting fast continuous aggregates (`dt_load_hourly`, `dt_load_daily`) and PostGIS spatial queries for MapLibre.

## 3. Thermal Ageing Presets (IEC 60076-7 vs IS 1180)
- **Decision**: Implemented the IEC 60076-7 difference-equation model with 1-minute sub-steps (`Dt <= tau_w / 2`, where `tau_w = 4 min`). Two selectable presets per DT: `IEC60076` (55 K top-oil rise, 23 K hot-spot gradient, 20 °C ref) and `IS1180` (35 K top-oil rise, 13 K hot-spot gradient derived from 40 K average winding rise, 50 °C max ambient).
- **Rationale**: 98 °C is the normal-ageing reference (`V = 1`), whereas `120 °C` hot-spot / `105 °C` top-oil (IEC 60076-7 normal cyclic loading limits) is the red threshold.

## 4. OpenDSS Network Simulation & GIS Error Injection
- **Decision**: `OpenDSSDirect.py` runs unbalanced 3-phase 4-wire radial LT networks with explicit neutral, grounded at the DT neutral and pole earths. Ground truth (`dt_id_true`, `phase_true`) is stored separately from GIS (`dt_id_gis`, `phase_gis`), which has 12% wrong phase and 4% wrong DT injected.
- **Rationale**: Provides realistic per-consumer voltage swings (`ΔV`) for Pezeshki & Wolfs phase identification and true neutral currents for imbalance verification.

## 5. Action Optimiser Two-Stage Solver
- **Decision**: Stage 1 runs OR-Tools CP-SAT for phase rebalancing (minimizing moves, tie-breaking on poles visited, keeping evening and midday phases within ±10% of mean). Stage 2 runs OR-Tools MILP (`SCIP` / `CBC`) for household load-shifting only if the post-rebalance peak still exceeds 100% of rating or the hot-spot limit.
- **Rationale**: Phase rebalancing requires zero consumer behavior change; demand response covers only the remaining thermal/capacity gap.
