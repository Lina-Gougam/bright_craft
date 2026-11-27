# AI pipeline (anomaly detection and forecasting)

## Run
1. Copy the four official CSVs into `data/raw/` with their original names.
2. `cd backend`
3. `python -m pip install -r pipeline/requirements-ai.txt pytest`
4. `python -m pipeline.train`    retrains, saves the model, writes validation reports
5. `python -m pipeline.run_all`  writes predictions, explanations and database tables
6. `python -m pytest tests/test_pipeline.py -q`

## One file per step (`backend/pipeline`)
| Step | File |
|---|---|
| 1. Preprocessing (cleaning) | `clean.py` |
| 2. Daily aggregation, 3. five signals (feature engineering) | `signals.py` |
| 4. Model inputs, 5. models and thresholds | `model.py` |
| 6. Explainability | `explain.py` |
| Validation, signals by anomaly type | `evaluate.py`, `train.py` |
| Predict (backend entry point) | `predict.py` |
| Database tables | `export_db.py` (daily dashboard features: `features.py`) |
| Forecasting | `forecast.py` |
| Next 7 days with alerts (Look Ahead) | `look_ahead.py` |
| Model comparison (optional, several minutes) | `compare_models.py` |
| Clustering exploration (optional) | `clustering.py` |

## Outputs
- `outputs/y_pred_anomalies.csv`: submission from the ML model (One-Class SVM)
- `outputs/y_pred_rules.csv`: same format from the rule model
- `outputs/anomaly_explanations.json`: one explanation per ML flag
- `outputs/look_ahead.csv`: next 7 days with intervals and alerts
- `data/processed/db/*.csv`: database tables (see BACKEND_HANDOFF.md)

Notebooks `docs/notebooks` (00, 01, 03, 06, 09, 10) were executed with `pipeline/run_notebooks.py`.
The saved bundle needs scikit-learn 1.9.1; with another version, run `pipeline.train` first.
More: PROJECT_DOCUMENTATION.md, MODEL_COMPARISON.md, CLUSTERING.md, LOOK_AHEAD.md, ANOMALY_INSIGHTS.md,
WHERE_TO_PUT_FILES.md.
Not built: incident grouping, similarity search.
