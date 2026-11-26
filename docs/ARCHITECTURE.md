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
  - `app/api/`: Versioned API endpoints (starting with `/health`).
  - `tests/`: Automated unit and integration tests with Pytest and HTTPX.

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
