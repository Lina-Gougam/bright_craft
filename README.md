# SATIM Payment Anomaly Intelligence — TechnoCraft 2026

Operational monitoring and anomaly detection monorepo for the TechnoCraft 2026 hackathon.

---

## Architecture & Quick Tour

This repository contains an end-to-end foundation designed for parallel development across backend services and frontend visualization:

- **Backend**: FastAPI with Python 3.11+, Pydantic Settings, Uvicorn, and SQLite with SQLAlchemy.
- **AI Pipeline**: One-Class SVM anomaly detection, template explainability, 7-day forecasting, and Look-Ahead (`make ai`).
- **Frontend**: Single-page application using React, Vite, and TypeScript with an integrated development proxy.
- **Data & Outputs**: Segregated directories for raw/processed datasets and export artifacts.

### How the AI Pipeline and Backend Fit Together
1. Run `make ai` (`python -m pipeline.ai_run_all` in `backend/`) to process `data/raw/*.csv`, score anomalies, generate forecasts/look-ahead, and export CSV tables to `data/processed/db/`.
2. Run `make scores` (`python -m pipeline.export_scores` in `backend/`) to export AI test-day scores to `data/processed/db/merchant_day_scores.csv`.
3. Run `make pipeline` (`python -m pipeline.run_all` in `backend/`) to rebuild `data/processed/satim.db` from `schema_sqlite.sql`, ingest `data/processed/db/*.csv`, compute financial impact, severity, incidents, and health scores, and verify integrity.
4. Run `make predictions-check` (`python -m pipeline.predictions --check` in `backend/`) to validate `outputs/y_pred_anomalies.csv` against the submission template.

---

## Repository Structure

```text
satim/
├── README.md               # Monorepo overview and developer guide
├── .gitignore              # Git ignore rules for Python, Node, data, and cache
├── .env.example            # Environment configuration template
├── Makefile                # Standard developer commands (setup, run, test, clean)
├── docs/
│   ├── ARCHITECTURE.md     # System architecture design and component diagrams
│   ├── API_CONTRACT.md     # HTTP API specifications and schemas
│   └── DECISIONS.md        # Architectural Decision Records (ADRs)
├── data/
│   ├── raw/                # Raw transaction inputs (kept out of git)
│   └── processed/          # Cleaned/transformed data (kept out of git)
├── outputs/                # Model artifacts and export files (kept out of git)
├── backend/
│   ├── requirements.txt    # Python dependencies
│   ├── pytest.ini          # Pytest configuration
│   ├── app/
│   │   ├── __init__.py     # Package declaration
│   │   ├── main.py         # FastAPI application entrypoint & CORS setup
│   │   ├── config.py       # Pydantic Settings environment configuration
│   │   ├── db.py           # SQLAlchemy SQLite connection & session management
│   │   ├── schema.sql      # Database schema definition placeholder
│   │   └── api/
│   │       ├── __init__.py # API package declaration
│   │       └── health.py   # Health status endpoint (GET /api/health)
│   └── tests/
│       └── test_health.py  # Health endpoint unit/integration test
└── frontend/
    ├── package.json        # Frontend scripts and dependencies
    ├── vite.config.ts      # Vite configuration with /api reverse proxy
    ├── index.html          # HTML entry point
    └── src/
        ├── api/
        │   └── client.ts   # Typed API client for /api/health
        ├── App.tsx         # Home view with loading, error & operational status
        ├── App.css         # Styling for health indicator & layout
        └── main.tsx        # React root mounting
```

---

## Prerequisites & Dependencies

- **Python**: 3.12 or higher (verified environment: Python 3.12.0)
- **Backend Python packages** (`backend/requirements.txt`):
  - `fastapi>=0.115.0`, `uvicorn[standard]>=0.30.0`, `pydantic-settings>=2.4.0`, `sqlalchemy>=2.0.30`
  - `pytest>=8.0.0`, `httpx>=0.27.0`
  - `numpy`, `pandas`, `scipy`, `scikit-learn==1.9.1`, `joblib`, `matplotlib`
- **Node.js**: 20.20.2 or higher (npm 10.8.2 or compatible; `frontend/package-lock.json` is included)
- **Frontend Node packages** (`frontend/package.json`):
  - `react`, `react-dom`, `react-router-dom`, `@tanstack/react-query`
  - Dev/build: `vite`, `@vitejs/plugin-react`, `oxlint`
- **Optional Local LLM (Ollama)** *(not required to run the dashboard or chatbot; use it only for the local chat provider or optional `CHAT_REPHRASE=1` feature)*:
  - [Ollama](https://ollama.com/) running locally on `http://127.0.0.1:11434`
  - Model: `ollama pull qwen2.5:3b` (`CHAT_REPHRASE_MODEL=qwen2.5:3b`)
- **Git**: Installed and configured

---

## Quick Start

### 1. Setup Environment

For Windows PowerShell:

```bash
Copy-Item .env.example .env
python -m pip install -r backend\requirements.txt
cd frontend
npm ci
cd ..
```

On Linux/macOS:

```bash
cp .env.example .env
python -m pip install -r backend/requirements.txt
cd frontend && npm ci && cd ..
```

`make` can be used when installed on Windows or Linux. The direct commands above are the platform-independent fallback.

### 2. Build / Verify the Database (if `data/processed/satim.db` is not present)

```bash
# 1. Run AI pipeline using the saved model (generates CSV exports under data/processed/db/)
make ai

# 2. Export test-day scores to data/processed/db/merchant_day_scores.csv
make scores

# 3. Rebuild SQLite database from schema_sqlite.sql and processed CSVs
make pipeline

# 4. Validate the prediction output
make predictions-check
```

### 3. Start Backend Service

```bash
# Using Makefile
make run-backend

# Or directly (from repository root or backend/):
python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

- API Base: `http://localhost:8000/api`
- Interactive OpenAPI Docs: `http://localhost:8000/api/docs`
- Health Check: `http://localhost:8000/api/health`
- Chat Endpoints: `POST /api/chat` and `GET /api/chat/suggestions`

### 4. Start Frontend Dashboard & Chat Drawer

In a separate terminal window:
```bash
# Using Makefile
make run-frontend

# Or directly:
cd frontend
npm run dev
```

- Web UI: `http://localhost:5173`
- The Vite dev server automatically proxies `/api/*` calls to `http://localhost:8000/api/*`.
- **Chat Drawer Integration**: `ChatDrawer.jsx` (`postChat` and `getChatSuggestions` in `frontend/src/api/home.js`) is wired directly to `POST /api/chat` and `GET /api/chat/suggestions` against the running FastAPI backend. Set `VITE_CHAT_USE_MOCK=true` in `frontend/.env` only if you want static mock chat replies without the backend.

### 5. Local Ollama (`qwen2.5:3b`) AI Assistant Mode

By default (`CHAT_LLM=0`, `CHAT_REPHRASE=0`), `/api/chat` uses deterministic rule-based routing and templates with zero external calls. To enable the guarded local `qwen2.5:3b` integration (intent/slot fallback for natural phrasing + evidence-checked wording polish):
```powershell
ollama pull qwen2.5:3b

# PowerShell (from backend/):
$env:CHAT_LLM="1"
$env:CHAT_REPHRASE="1"
$env:CHAT_LLM_MODEL="qwen2.5:3b"
$env:CHAT_REPHRASE_MODEL="qwen2.5:3b"
python -m uvicorn app.main:app --reload --port 8000
```
Safety invariants remain enforced even with Qwen enabled: the input safety gate blocks prohibited requests before calling Qwen, Qwen can only select from allowlisted read-only tools, and `verify_output` rejects any reworded response whose numbers, dates, or merchant IDs are not grounded in database evidence.

---

## Automated Tests & Hand-Test Script

Run backend tests, forbidden-word scan, and chat hand-test script:
```bash
# Using Makefile
make test
make check

# Or directly:
cd backend
python -m pytest
python -m pipeline.check_forbidden
python hand_test_chat.py
```

---

## Design Principles & Security Rules

1. **Clean Separation of Concerns**: Feature routers and services can be introduced into `backend/app/api/` without altering core configuration or middleware.
2. **Zero Sensitive Cardholder Data**: No sensitive payment instrument details (such as primary account numbers, security codes, or secret credentials) may ever be ingested, logged, or retained.
3. **Reproducibility**: Environment files (`.env`) and raw transaction datasets remain outside version control.

---

## Pipeline Order

The main pipeline steps must be run in sequence after preparing the raw CSV files. Skipping or reordering steps will produce an empty or incomplete database.

| # | Make target | PowerShell / direct command | What it does |
|---|-------------|----------------------------|--------------|
| 1 | `make ai` | `python -m pipeline.ai_run_all` | Uses the saved trained model bundle to score anomalies and generate forecasts/look-ahead exports under `data/processed/db/*.csv` |
| 2 | `make scores` | `python -m pipeline.export_scores` | Scores every test-day pair and writes `data/processed/db/merchant_day_scores.csv` |
| 3 | `make pipeline` | `python -m pipeline.run_all` | Rebuilds `satim.db` from the schema, ingests all CSVs, runs the engine (enrich → incidents → health), and verifies integrity |
| 4 | `make predictions-check` | `python -m pipeline.predictions --check` | Validates `outputs/y_pred_anomalies.csv` against `y_pred_template.csv` |

If the model bundle must be retrained, run `make ai-train` before `make ai`. Retraining uses `X_train_transactions.csv` and `y_train_labels.csv`.

**On Windows (no `make`):** run all four steps in order with the included PowerShell script from the repository root:

```powershell
.\run_pipeline.ps1
```

The script stops on the first failure and prints a clear error message.

---

## Jury Test: Replace the Raw Dataset

The jury repository clone does not include `data/raw/`, `data/processed/`, or `outputs/` contents because these paths are excluded by `.gitignore`. The jury must add their CSV files, run the pipeline, and verify the generated artifacts.

### Step 1 — Clone and open the project

```powershell
git clone <repository-url>
cd bright_craft
```

Open PowerShell in the repository root. Confirm that [Makefile](Makefile), [backend/](backend), [frontend/](frontend), [data/](data), and [outputs/](outputs) exist.

### Step 2 — Create the required directories

```powershell
New-Item -ItemType Directory -Force data\raw
New-Item -ItemType Directory -Force data\processed\db
New-Item -ItemType Directory -Force outputs
```

The directory roles are:

```text
data/raw/                    Jury-provided input CSV files
data/processed/db/           Generated AI export CSV files
data/processed/satim.db      Generated dashboard database
outputs/                     Generated submission and explanation files
backend/pipeline/models/     Saved or retrained model bundle
```

### Step 3 — Copy the jury CSV files

Copy the jury files into `data/raw/` and use exactly these names:

| File | Required |
|---|---|
| `X_train_transactions.csv` | Required for retraining |
| `X_test_transactions.csv` | Required for test scoring |
| `y_train_labels.csv` | Required for retraining |
| `y_pred_template.csv` | Required for submission pairs and header |

Example for test-only mode:

```powershell
Copy-Item "<jury-folder>\X_test_transactions.csv" "data\raw\X_test_transactions.csv" -Force
Copy-Item "<jury-folder>\y_pred_template.csv" "data\raw\y_pred_template.csv" -Force
```

Example for retraining mode:

```powershell
Copy-Item "<jury-folder>\X_train_transactions.csv" "data\raw\X_train_transactions.csv" -Force
Copy-Item "<jury-folder>\y_train_labels.csv" "data\raw\y_train_labels.csv" -Force
Copy-Item "<jury-folder>\X_test_transactions.csv" "data\raw\X_test_transactions.csv" -Force
Copy-Item "<jury-folder>\y_pred_template.csv" "data\raw\y_pred_template.csv" -Force
```

Do not create or rename `y_pred_anomalies.csv`; it is generated by the pipeline.

### Step 4 — Prepare each transaction CSV

Both `X_train_transactions.csv` and `X_test_transactions.csv` must contain these columns:

```text
merchant_id
masked_pan
transaction_date
amount
payment_channel
transaction_status
merchant_category
```

Additional requirements:

- `transaction_date` must use `YYYY-MM-DD HH:MM:SS`.
- `y_pred_template.csv` must contain `merchant_id,date,is_anomaly,anomaly_score`.
- Every `(merchant_id, date)` pair in `y_pred_template.csv` must exist in the test dataset.
- `y_train_labels.csv` must contain `merchant_id`, `date`, `is_anomaly`, and `anomaly_type`.
- Training and test periods should not overlap.
- Merchant IDs and dates do not need to match the original 2026 examples.
- Missing channels and categories are normalized by the pipeline.
- Negative amounts remain transactions but are excluded from monetary totals.
- Exact duplicate rows are removed.

### Step 5 — Install dependencies

Windows PowerShell:

```powershell
Copy-Item .env.example .env -Force
python -m pip install -r backend\requirements.txt
cd frontend
npm ci
cd ..
```

Linux/macOS:

```bash
cp .env.example .env
python -m pip install -r backend/requirements.txt
cd frontend && npm ci && cd ..
```

With `make` installed, `make setup` performs the same installation.

### Step 6 — Choose test mode

**Test-only mode:** Use the existing model bundle and replace only test data:

```text
backend/pipeline/models/anomaly_bundle.joblib
```

**Retraining mode:** Replace all four raw files and run `make ai-train`.

Do not run retraining unless replacement training data and labels are available.

### Step 7 — Retrain only if required

If replacement training data is provided:

```powershell
make ai-train
```

Equivalent direct command:

```powershell
cd backend
python -m pipeline.train
cd ..
```

This creates or refreshes:

```text
backend/pipeline/models/anomaly_bundle.joblib
docs/reports/model_validation.csv
docs/reports/pr_curve.csv
docs/reports/signals_by_anomaly_type.csv
```

### Step 8 — Generate the AI exports

Run:

```powershell
make ai
```

Equivalent direct command:

```powershell
cd backend
python -m pipeline.ai_run_all
cd ..
```

This reads `data/raw/`, uses the saved model, scores the test pairs, and generates files under `data/processed/db/`, including:

```text
data/processed/db/merchant_day_scores.csv
data/processed/db/anomalies.csv
data/processed/db/forecasts.csv
data/processed/db/look_ahead.csv
```

### Step 9 — Export test-day scores

```powershell
make scores
```

Equivalent direct command:

```powershell
cd backend
python -m pipeline.export_scores
cd ..
```

This creates:

```text
data/processed/db/merchant_day_scores.csv
```

### Step 10 — Rebuild the dashboard database

```powershell
make pipeline
```

Equivalent direct command:

```powershell
cd backend
python -m pipeline.run_all
cd ..
```

This rebuilds:

```text
data/processed/satim.db
```

It ingests the generated CSV exports and runs cleaning checks, anomaly enrichment, incidents, health, clustering, holiday calculations, and the output-generation step.

### Step 11 — Generate and verify the final submission

```powershell
make predictions
make predictions-check
```

Equivalent direct commands:

```powershell
cd backend
python -m pipeline.predictions
python -m pipeline.predictions --check
cd ..
```

The final submission is written to:

```text
outputs/y_pred_anomalies.csv
```

It must have this header:

```text
merchant_id,date,is_anomaly,anomaly_score
```

It must contain the same number and ordered `(merchant_id, date)` pairs as `data/raw/y_pred_template.csv`.

Verify its first rows:

```powershell
Get-Content outputs\y_pred_anomalies.csv -TotalCount 6
```

### Smoke test

After a successful replacement-data run, confirm all of these:

```powershell
cd backend
python -m pytest tests/test_predictions.py tests/test_pipeline.py
python -m pipeline.predictions --check
cd ..
Test-Path data\processed\satim.db
Test-Path outputs\y_pred_anomalies.csv
```

Expected success indicators:

```text
predictions --check:  OK: ... outputs/y_pred_anomalies.csv valid (...)
database check:       True
submission check:     True
```

Verified setup baseline:

- Python 3.12.0
- Node.js 20.20.2 / npm 10.8.2
- Focused cleaning/prediction/pipeline tests: 27 passed
- Frontend production build: successful
- Submission validation: 711 template pairs matched

### Step 12 — Start and test the platform

Start the backend in the first terminal:

```powershell
make run-backend
```

Direct equivalent:

```powershell
python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

Start the frontend in a second terminal:

```powershell
make run-frontend
```

Direct equivalent:

```powershell
cd frontend
npm run dev
```

Open:

```text
http://localhost:5173
```

Use the dashboard to confirm that the replacement merchant IDs, transaction totals, anomalies, incidents, and explanations correspond to the new `data/raw/` and `data/processed/satim.db` data.

### Step 13 — Windows one-command pipeline alternative

After replacing the raw files and installing dependencies, this Windows script runs AI exports, score export, database rebuild, and submission validation:

```powershell
.\run_pipeline.ps1
```

It does not retrain the model. Run `make ai-train` first if retraining is required.

---

## Known Limitations

- **`run_all` wipes status events (ADR-027).** `pipeline.run_all` rebuilds the SQLite database from source CSV files, which resets the `status_events` table. Any manually set incident statuses are captured before the rebuild and restored afterwards, but this behaviour is by design and documented in `docs/DECISIONS.md` (ADR-027).

- **Completeness was verified against the project's template only.** Coverage checks in `load_db.verify` confirm that every `(merchant_id, date)` pair in `y_pred_template.csv` is present in `merchant_day`. They do **not** compare against an external dataset manifest, because no such manifest is included in this repository.

- **`merchant_day_scores` must be generated before `run_all`.** `pipeline.run_all` now fails with a clear error if `merchant_day_scores.csv` is missing or empty. Run `python -m pipeline.ai_run_all` and `python -m pipeline.export_scores` first.

- Replacement data must keep the exact filenames and transaction/label/template column names documented above. The pipeline validates the template pair coverage and fails clearly for missing test pairs or prohibited card columns.

---

## Chatbot setup

The **"Ask the Dashboard"** read-only assistant (`POST /api/chat`) supports Gemini, optional local Ollama, and deterministic template answers. In Automatic mode it tries `GeminiProvider` → `LocalProvider` → `TemplateProvider`, so it can still answer supported questions when no API key is configured and Ollama is not running. Ollama is optional; you do not need to install or run it for the dashboard or chatbot to work.

### Configuration (`.env`)
Copy `.env.example` to `.env` (never commit `.env`):
```env
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.8-flash
LOCAL_LLM_URL=http://localhost:11434
LOCAL_LLM_MODEL=qwen2.5:3b
CHAT_MODE=hybrid        # hybrid | local_only | template_only
```

### Modes
1. **Zero-config (`TemplateProvider`)**: Leave `GEMINI_API_KEY=` empty and do not start Ollama (or set `CHAT_MODE=template_only`). Every supported intent is answered deterministically from computed backend metrics using FR/EN templates.
2. **Gemini primary (`CHAT_MODE=hybrid`)**: Set `GEMINI_API_KEY=<your_key>`. Gemini receives only the sanitized user question and small aggregated tool results (never `masked_pan` or raw transaction rows). If Gemini fails (including quota/rate-limit errors), Automatic mode tries Ollama when it is available, then falls back to templates. After 3 consecutive Gemini failures, a circuit breaker skips Gemini for 60s.
3. **Local Ollama (`CHAT_MODE=local_only`, or optional fallback in hybrid mode)**:
   ```bash
   # Install Ollama from https://ollama.com/, then pull the local model:
   ollama pull qwen2.5:3b
   ollama serve
   ```

### Provider failures and answer limitations

Gemini quota exhaustion or rate limiting can prevent Gemini from answering. In Automatic mode the chatbot then tries Ollama if it is running; otherwise it uses a deterministic template answer. If Gemini was selected explicitly, it falls back to a template rather than switching to Ollama. Template answers use computed backend metrics for supported question types, but are less flexible and may omit context or fail to answer questions outside those types. For important decisions, check the displayed evidence and underlying dashboard data; do not assume a fallback answer has the same completeness as a successful Gemini response.

### Note: 
in the platform you can click "use the demo account" so you can get the email and the password for the demo to log in.
