.PHONY: help setup run run-backend run-frontend test test-backend build-frontend clean

help:
	@echo "SATIM Payment Anomaly Intelligence - Development Commands"
	@echo "  make setup         - Install backend and frontend dependencies"
	@echo "  make run-backend   - Start FastAPI backend with Uvicorn (port 8000)"
	@echo "  make run-frontend  - Start React Vite frontend dev server (port 5173)"
	@echo "  make test          - Run backend automated test suite"
	@echo "  make build-frontend- Build production frontend bundle"
	@echo "  make clean         - Remove caches, temporary files, and build artifacts"

setup:
	python -m pip install -r backend/requirements.txt
	cd frontend && npm install

run-backend:
	uvicorn app.main:app --app-dir backend --reload --port 8000

run-frontend:
	cd frontend && npm run dev

test: test-backend

test-backend:
	cd backend && pytest

build-frontend:
	cd frontend && npm run build

clean:
	python -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('__pycache__')]"
	python -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('.pytest_cache')]"
	python -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').glob('frontend/dist')]"
