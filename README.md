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
2. Run `make pipeline` (`python -m pipeline.run_all` in `backend/`) to rebuild `data/processed/satim.db` from `schema_sqlite.sql`, ingest `data/processed/db/*.csv`, compute financial impact, severity, incidents, and health scores, and verify integrity.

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

## Prerequisites

- **Python**: 3.11 or higher
- **Node.js**: 18.0 or higher
- **Package Managers**: `pip` and `npm`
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

### 2. Start Backend Service

```bash
# Using Makefile
make run-backend

# Or directly:
python -m uvicorn app.main:app --app-dir backend --reload --port 8000
```

- API Base: `http://localhost:8000/api`
- Interactive OpenAPI Docs: `http://localhost:8000/api/docs`
- Health Check: `http://localhost:8000/api/health`

### 3. Start Frontend Dashboard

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

---

## Automated Tests

Run backend tests using Pytest:
```bash
# Using Makefile
make test

# Or directly:
cd backend
pytest
```

---

## Design Principles & Security Rules

1. **Clean Separation of Concerns**: Feature routers and services can be introduced into `backend/app/api/` without altering core configuration or middleware.
2. **Zero Sensitive Cardholder Data**: No sensitive payment instrument details (such as primary account numbers, security codes, or secret credentials) may ever be ingested, logged, or retained.
3. **Reproducibility**: Environment files (`.env`) and raw transaction datasets remain outside version control.
