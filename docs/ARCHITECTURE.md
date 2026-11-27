# Architecture Overview

## Project: SATIM Payment Anomaly Intelligence (TechnoCraft 2026)

### 1. Overview
The SATIM Payment Anomaly Intelligence system provides an operational monitoring and anomaly detection platform for payment transactions. The solution combines a modular FastAPI backend with a reactive Vite + React dashboard interface.

### 2. High-Level Architecture

```
+--------------------------------------------------------+
|                     Client Tier                        |
|   React + TypeScript + Vite Single-Page Application    |
|   (Interactive Dashboard, Metrics & Anomaly Views)     |
+---------------------------+----------------------------+
                            |
                     HTTP / JSON APIs
                     (Reverse Proxy in Dev)
                            |
+---------------------------v----------------------------+
|                     Backend Tier                       |
|   FastAPI Application (Modular Routers)                |
|   - Health & Metadata Router (/api/health)             |
|   - Detection & Analytics Services (Future)            |
|   - Config & Environment Management (pydantic-settings)|
+---------------------------+----------------------------+
                            |
                 SQLAlchemy Engine & Session
                            |
+---------------------------v----------------------------+
|                     Storage Tier                       |
|   SQLite Embedded Database (Local dev & test)          |
+--------------------------------------------------------+
```

### 3. Component Breakdown

- **Backend (`/backend`)**:
  - `app/main.py`: Application entrypoint, CORS configuration, router mounting.
  - `app/config.py`: Environment configuration via Pydantic Settings.
  - `app/db.py`: Database engine and session lifecycle management.
  - `app/schemas.py`: Pydantic response models for OpenAPI documentation and serialization.
  - `app/api/`: Thin FastAPI routers (`health.py`, `meta.py`, `analytics.py`, `merchants.py`, `transactions.py`, `anomalies.py`, `incidents.py`, `summary.py`, `export.py`, `forecast.py`, `replay.py`, `notify.py`, `deps.py`).
  - `app/services/`: Parameterized SQL query and aggregation layer (`common.py`, `meta.py`, `analytics.py`, `merchants.py`, `transactions.py`, `anomalies.py`, `incidents.py`, `incident_rules.py`, `health.py`, `summary.py`, `export.py`, `forecast.py`, `replay.py`, `notify.py`, `ids.py`).
  - `chat/`: Rule-based intent routing, bilingual templates, output checks, and tools that call the same `app/services/` functions used by API routes.
  - `tests/`: Automated unit and integration tests with Pytest and HTTPX.

### 3c. Chat Request Flow
`POST /api/chat` validates the question and language, injects the existing SQLAlchemy session and clock, then routes the question through `chat.router`. The router applies the safety checks, detects intent and language, and validates merchant/date entities. Supported tools call the shared functions in `app/services/`; templates format only returned values and the output guard verifies answer text against its evidence. Compare, cluster, and segment requests return a polite unavailable response until shared services are implemented. The API records the exchange in `chat_log`; no other request content is persisted. Chat does not call external services or a model. The optional rewording helper and the separate chat notification draft module are not wired.

### 3a. API Request Flow (`routers -> services -> SQL`)
1. **Routers (`app/api/*.py`)** parse and validate HTTP query/path parameters via `CommonFilters` (`deps.py`) and inject a SQLAlchemy `Session` via `get_db`.
2. **Services (`app/services/*.py`)** execute parameterized `sqlalchemy.text()` queries (with whitelisted sort/dimension mappings) and return plain dictionaries:
   - `services/meta.py`: reads `merchants`, `merchant_channel_day`, `merchant_day`, `pipeline_runs`, `config`.
   - `services/analytics.py`: reads `merchant_day`, `merchant_channel_day`, `network_day`, `transactions_clean`, `calendar`, `merchants`, `anomalies`.
   - `services/merchants.py`: reads `merchants`, `merchant_day`, `merchant_channel_day`, `anomalies`, `incidents`, `pipeline_runs`.
   - `services/transactions.py`: reads `transactions_clean`.
   - `services/anomalies.py`: reads `anomalies`, `merchants`, `incidents`, `calendar`, `merchant_day`, `merchant_channel_day`.
   - `services/incidents.py`: reads `incidents`, `anomalies`, `status_events`, `merchants`, `merchant_day`, `merchant_day_expected`; writes `status_events` and updates `incidents.status` on operator transitions.
   - `services/summary.py`: reads `incidents`, `merchant_day`, `merchant_channel_day`, `merchants`, `network_day`, `config`.
   - `services/export.py`: streams filtered records from `anomalies`, `merchants`, `incidents` into formatted CSVs.
3. **Schemas (`app/schemas.py`)** validate and serialize the returned dictionaries into typed JSON responses.

### 3b. Pipeline Execution Order & Engine Layer
Two sequential pipelines keep AI modeling decoupled from the application database:
1. **`make ai`** (`backend/pipeline/ai_run_all.py`, owned by AI team): reads `data/raw/*.csv`, runs cleaning, One-Class SVM detection, forecasting, and Look-Ahead, and exports normalized CSVs into `data/processed/db/` (`transactions_clean.csv`, `merchant_day.csv`, `merchant_channel_day.csv`, `network_day.csv`, `anomalies.csv`, `forecasts.csv`, `look_ahead.csv`, `config.csv`).
2. **`make scores`** (`backend/pipeline/export_scores.py`, owned by Backend): calls `predict.score_days` read-only with the saved bundle (no training) to export all 711 test-day scores to `data/processed/db/merchant_day_scores.csv`.
3. **`make pipeline`** (`backend/pipeline/run_all.py`, owned by Backend team): rebuilds `data/processed/satim.db` from scratch in sequential, transactional steps:
   - `init_db` -> `load_all` -> `compute_cleaning_log` (`cleaning_stats.py`) -> `load_eval_reports` (`load_reports.py`) -> `populate_holiday_calendar` (`holiday_calendar.py`) -> `enrich_anomalies` -> `compute_holiday_effect` (`holiday_effect.py`) -> `build_incidents` -> `compute_health` -> `verify` -> `generate_predictions` (`predictions.py`).
1. `init_db`: executes `schema_sqlite.sql` and `config_seed.sql`.
2. `load_all` (`pipeline/load_db.py`): reads AI export CSVs and writes `merchants`, `calendar`, `merchant_day`, `merchant_day_expected`, `transactions_clean`, `merchant_channel_day`, `network_day`, `config`, `forecasts`, `anomalies`, and `pipeline_runs`.
3. `populate_holiday_calendar` (`pipeline/holiday_calendar.py`): loads `config/holidays_dz.json` into `calendar` and propagates holiday context to `merchant_day`.
4. `enrich_anomalies` (`pipeline/enrich.py`): reads `anomalies`, `merchant_day`, `merchant_day_expected`, `merchant_channel_day`, `merchants`, `calendar`, `config`; writes computed `change_pct`, `impact_*`, `confidence*`, `dominant_channel`, `day_type`, `month_bucket`, `holiday_window`, `peer_share_deviating`, and `level` back to `anomalies`.
5. `compute_holiday_effect` (`pipeline/holiday_effect.py`): computes weekday-matched `holiday_effect` rows, tags `anomalies.holiday_related`, applies one-step criticality reduction (with `level_before_adjust`), appends holiday explanation sentences, and updates `eval_results` (`holiday_effect` and `blind_spots`).
6. `build_incidents` (`pipeline/incidents.py`): reads `anomalies`, `merchants`, `merchant_day`, `merchant_day_expected`, `network_day`, `config`; writes `incidents` (including `holiday_related`, `level_before_adjust`, and `holiday_related` playbook) and updates `anomalies.incident_id`, `duration_days`, and systemic confidence bumps.
7. `compute_health` (`pipeline/health.py`): reads `merchant_day`, `merchant_day_expected`, `anomalies`, `network_day`, `config`; writes `merchant_health_daily` and updates `merchants.health_score` and `health_band`.
8. `verify` (`pipeline/load_db.py`): verifies row counts, foreign keys, template coverage, and engine invariants.
9. `generate_predictions` (`pipeline/predictions.py`): writes `outputs/y_pred_anomalies.csv` from `merchant_day_scores` matching `y_pred_template.csv` (or logs `NOT WRITTEN` when scores are absent).

Pure rule logic (`app/services/incident_rules.py` and `app/services/health.py`) lives inside `app/services/` with zero `pandas` dependencies so both the batch pipeline and upcoming API/chat endpoints (such as `/incidents?date=`, `/replay`, and `/summary`) execute identical priority, status, playbook, and network health calculations.

- **Frontend (`/frontend`)**:
  - React 18+ with TypeScript and Vite.
  - Development proxy configured to forward `/api` requests to backend on port 8000.
  - Simple, robust API communication layer with error and loading boundaries.

- **Data & Outputs (`/data`, `/outputs`)**:
  - `data/raw/`: Storage for incoming transaction datasets (git-ignored).
  - `data/processed/`: Storage for cleaned, normalized datasets (git-ignored).
  - `outputs/`: Model artifacts, evaluation reports, and export files (git-ignored).

### 4. Security & Compliance
- No sensitive payment instrument details (e.g. cardholder personal primary account numbers, validation codes, or secret credentials) are stored or logged.
- Environment variables control operational toggles and origins.
