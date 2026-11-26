# Architecture Decision Records (ADRs)

## ADR-001: Monorepo Organization
- **Status:** Accepted
- **Context:** The hackathon requires rapid simultaneous development across backend services and frontend visualization with clear version alignment.
- **Decision:** Use a single monorepo containing `/backend`, `/frontend`, `/docs`, `/data`, and `/outputs`.
- **Consequences:** Simplified cross-stack developer workflows, unified documentation, and direct end-to-end integration testing.

## ADR-002: Backend Framework Selection (FastAPI)
- **Status:** Accepted
- **Context:** Need high-performance asynchronous API endpoints, automatic OpenAPI documentation, and strict schema validation.
- **Decision:** Use FastAPI with `pydantic-settings` and Uvicorn.
- **Consequences:** Clear typed data contracts, interactive `/docs` documentation out-of-the-box, fast prototyping for future ML/anomaly modules.

## ADR-003: Persistence Layer (SQLite + SQLAlchemy)
- **Status:** Accepted
- **Context:** Zero-configuration local development is vital for hackathon evaluation and onboarding teammates without managing external database instances.
- **Decision:** Use SQLite managed via SQLAlchemy 2.0 ORM engine.
- **Consequences:** Embedded file-based database requiring zero external services; easy migration to PostgreSQL if required in later stages.

## ADR-004: Frontend Framework (React + Vite + TypeScript)
- **Status:** Accepted
- **Context:** Need quick build times, type safety across API interactions, and a reactive UI foundation.
- **Decision:** Use React with Vite and TypeScript, configured with a development proxy to the backend.
- **Consequences:** Instant Hot Module Replacement (HMR), strong type checking, seamless API consumption without CORS friction in development.
