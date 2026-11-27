# Where to put every file

Paths start inside your `bright_craft` folder. The zip already has these folders, so extracting it into `bright_craft` puts everything in place.

You do **not** need to touch: `backend/app`, `backend/requirements.txt`, `backend/pytest.ini`, `frontend`, `.env.example`, `.gitignore`, `Makefile`, `README.md`.

## Folder `backend/pipeline/` (create it)

| # | File | What it is |
|---|---|---|
| 1 | `__init__.py` | makes the folder a Python package (empty file) |
| 2 | `clean.py` | step 1: cleaning |
| 3 | `clustering.py` | NEW: DBSCAN and K-means exploration |
| 4 | `compare_models.py` | NEW: model and hybrid comparison |
| 5 | `evaluate.py` | validation |
| 6 | `explain.py` | explainability |
| 7 | `export_db.py` | database tables |
| 8 | `features.py` | daily features for database and dashboard |
| 9 | `forecast.py` | forecasting methods |
| 10 | `look_ahead.py` | NEW: next 7 days, intervals, backtest, alerts |
| 11 | `model.py` | steps 4-5: model inputs and models |
| 12 | `predict.py` | predictions (used by the backend) |
| 13 | `requirements-ai.txt` | packages to install |
| 14 | `run_all.py` | runs everything |
| 15 | `run_notebooks.py` | runs notebooks without Jupyter |
| 16 | `signals.py` | steps 2-3: merchant-day table and 5 signals |
| 17 | `train.py` | trains and saves the model |

## Folder `backend/pipeline/models/` (create it)

| # | File | What it is |
|---|---|---|
| 18 | `anomaly_bundle.joblib` | saved model |
| 19 | `forecast_config.json` | saved forecast settings |

## Folder `backend/tests/` (already exists)

| # | File | What it is |
|---|---|---|
| 20 | `test_pipeline.py` | tests (sits next to your test_health.py) |

## Folder `docs/` (already exists)

| # | File | What it is |
|---|---|---|
| 21 | `AI_DECISIONS.md` | decisions |
| 22 | `AI_README.md` | how to run |
| 23 | `ANOMALY_INSIGHTS.md` | main signal per anomaly type |
| 24 | `BACKEND_HANDOFF.md` | for the backend developer |
| 25 | `CLUSTERING.md` | NEW: clusters |
| 26 | `LOOK_AHEAD.md` | NEW: the forecast feature |
| 27 | `MODEL_COMPARISON.md` | NEW: all ML models and hybrids |
| 28 | `PROJECT_DOCUMENTATION.md` | NEW: everything explained |
| 29 | `WHERE_TO_PUT_FILES.md` | this guide |
| 30 | `feature_dictionary.csv` | feature definitions |

## Folder `docs/notebooks/` (create it if missing)

| # | File | What it is |
|---|---|---|
| 31 | `00_data_understanding.ipynb` | data exploration |
| 32 | `01_feature_engineering.ipynb` | daily features |
| 33 | `03_anomaly_detection.ipynb` | anomaly detection, insights, clusters |
| 34 | `06_activity_forecasting.ipynb` | forecasting |
| 35 | `09_final_pipeline.ipynb` | final pipeline |
| 36 | `10_look_ahead.ipynb` | NEW: Look Ahead |

## Folder `docs/reports/` (create it if missing)

| # | File | What it is |
|---|---|---|
| 37 | `clustering_dbscan.csv` | result table |
| 38 | `clustering_kmeans_scores.csv` | result table |
| 39 | `clustering_kmeans_vs_types.csv` | result table |
| 40 | `forecast_backtest.csv` | result table |
| 41 | `forecast_holdout.csv` | result table |
| 42 | `forecast_interval_coverage.csv` | result table |
| 43 | `look_ahead_accuracy.csv` | result table |
| 44 | `look_ahead_alert_backtest.csv` | result table |
| 45 | `model_comparison_full.csv` | result table |
| 46 | `model_repeated_splits.csv` | result table |
| 47 | `model_finalists_5seeds.csv` | result table |
| 48 | `model_search_all.csv` | result table |
| 49 | `model_validation.csv` | result table |
| 50 | `signals_by_anomaly_type.csv` | result table |

## Folder `outputs/` (already exists)

| # | File | What it is |
|---|---|---|
| 51 | `anomaly_explanations.json` | explanations |
| 52 | `forecast_next_7_days.csv` | 7-day forecast |
| 53 | `look_ahead.csv` | NEW: 7-day alerts |
| 54 | `y_pred_anomalies.csv` | your submission (machine learning) |
| 55 | `y_pred_rules.csv` | second model predictions |

## Folder `data/raw/` (already exists): you add these 4 yourself

`X_train_transactions.csv`, `y_train_labels.csv`, `X_test_transactions.csv`, `y_pred_template.csv`. Keep these exact names.

## Created automatically when you run the code

`data/processed/db/*.csv` (database tables).
