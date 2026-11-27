.PHONY: help setup run-backend run-frontend scores pipeline pipeline-stub predictions predictions-check ai ai-train check test test-backend build-frontend clean

help:
	@echo "SATIM Payment Anomaly Intelligence - Development Commands"
	@echo "  make setup             - Install backend and frontend dependencies"
	@echo "  make ai                - Run AI anomaly detection, forecasting, and export CSVs to data/processed/db/"
	@echo "  make ai-train          - Retrain AI anomaly detection model"
	@echo "  make scores            - Export AI test-day scores to data/processed/db/merchant_day_scores.csv (no training)"
	@echo "  make pipeline          - Run database creation, CSV ingestion, and verification"
	@echo "  make pipeline-stub     - Run pipeline with anomaly stubbing enabled (--stub-anomalies)"
	@echo "  make predictions       - Generate outputs/y_pred_anomalies.csv from merchant_day_scores"
	@echo "  make predictions-check - Validate outputs/y_pred_anomalies.csv against y_pred_template.csv"
	@echo "  make check         - Scan repository for forbidden terms"
	@echo "  make test          - Run backend automated test suite"
	@echo "  make run-backend   - Start FastAPI backend with Uvicorn (port 8000)"
	@echo "  make run-backend-qwen - Start FastAPI backend with local Ollama Qwen2.5:3b enabled"
	@echo "  make run-frontend  - Start React Vite frontend dev server (port 5173)"
	@echo "  make build-frontend- Build production frontend bundle"
	@echo "  make clean         - Remove caches, temporary files, and build artifacts"

setup:
	python -m pip install -r backend/requirements.txt
	cd frontend && npm install

ai:
	cd backend && python -m pipeline.ai_run_all

ai-train:
	cd backend && python -m pipeline.train

scores:
	cd backend && python -m pipeline.export_scores

pipeline:
	cd backend && python -m pipeline.run_all

pipeline-stub:
	cd backend && python -m pipeline.run_all --stub-anomalies

predictions:
	cd backend && python -m pipeline.predictions

predictions-check:
	cd backend && python -m pipeline.predictions --check

check:
	cd backend && python -m pipeline.check_forbidden

test: test-backend

test-backend:
	cd backend && python -m pytest

run-backend:
	cd backend && python -m uvicorn app.main:app --reload --port 8000

run-backend-qwen:
	cd backend && CHAT_LLM=1 CHAT_REPHRASE=1 CHAT_LLM_MODEL=qwen2.5:3b CHAT_REPHRASE_MODEL=qwen2.5:3b python -m uvicorn app.main:app --reload --port 8000

run-frontend:
	cd frontend && npm run dev

build-frontend:
	cd frontend && npm run build

clean:
	python -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('__pycache__')]"
	python -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('.pytest_cache')]"
	python -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').glob('frontend/dist')]"
