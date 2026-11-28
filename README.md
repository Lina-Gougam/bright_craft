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

- **Python**: 3.11 or higher (tested with Python 3.14)
- **Backend Python packages** (`backend/requirements.txt`):
  - `fastapi>=0.115.0`, `uvicorn[standard]>=0.30.0`, `pydantic-settings>=2.4.0`, `sqlalchemy>=2.0.30`
  - `pytest>=8.0.0`, `httpx>=0.27.0`
  - `numpy`, `pandas`, `scipy`, `scikit-learn==1.9.1`, `joblib`, `matplotlib`
- **Node.js**: 18.0 or higher (`npm` included)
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

Copy the environment configuration template:
```bash
# On Linux/macOS
cp .env.example .env

# On Windows PowerShell
Copy-Item .env.example .env
```

Install dependencies:
```bash
# Using Makefile
make setup

# Or manually:
python -m pip install -r backend/requirements.txt
cd frontend && npm install && cd ..
```

### 2. Build / Verify the Database (if `data/processed/satim.db` is not present)

```bash
# 1. Run AI pipeline (generates CSV exports under data/processed/db/)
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

The four steps must be run in sequence. Skipping or reordering steps will produce an empty or incomplete database.

| # | Make target | PowerShell / direct command | What it does |
|---|-------------|----------------------------|--------------|
| 1 | `make ai` | `python -m pipeline.ai_run_all` | Processes raw CSVs, trains/scores anomalies, generates forecasts and look-ahead, writes `data/processed/db/*.csv` |
| 2 | `make scores` | `python -m pipeline.export_scores` | Scores every test-day pair and writes `data/processed/db/merchant_day_scores.csv` |
| 3 | `make pipeline` | `python -m pipeline.run_all` | Rebuilds `satim.db` from the schema, ingests all CSVs, runs the engine (enrich → incidents → health), and verifies integrity |
| 4 | `make predictions-check` | `python -m pipeline.predictions --check` | Validates `outputs/y_pred_anomalies.csv` against `y_pred_template.csv` |

**On Windows (no `make`):** run all four steps in order with the included PowerShell script from the repository root:

```powershell
.\run_pipeline.ps1
```

The script stops on the first failure and prints a clear error message.

---

## Known Limitations

- **`run_all` wipes status events (ADR-027).** `pipeline.run_all` rebuilds the SQLite database from source CSV files, which resets the `status_events` table. Any manually set incident statuses are captured before the rebuild and restored afterwards, but this behaviour is by design and documented in `docs/DECISIONS.md` (ADR-027).

- **Completeness was verified against the project's template only.** Coverage checks in `load_db.verify` confirm that every `(merchant_id, date)` pair in `y_pred_template.csv` is present in `merchant_day`. They do **not** compare against an external dataset manifest, because no such manifest is included in this repository.

- **`merchant_day_scores` must be generated before `run_all`.** `pipeline.run_all` now fails with a clear error if `merchant_day_scores.csv` is missing or empty. Run `python -m pipeline.ai_run_all` and `python -m pipeline.export_scores` first.

---

## Chatbot setup

The **"Ask the Dashboard"** read-only assistant (`POST /api/chat`) supports Gemini, optional local Ollama, and deterministic template answers. In Automatic mode it tries `GeminiProvider` → `LocalProvider` → `TemplateProvider`, so it can still answer supported questions when no API key is configured and Ollama is not running. Ollama is optional; you do not need to install or run it for the dashboard or chatbot to work.

### Configuration (`.env`)
Copy `.env.example` to `.env` (never commit `.env`):
```env
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.0-flash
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
