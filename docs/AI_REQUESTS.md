# AI Team Requests (`docs/AI_REQUESTS.md`)

Living list of data exports and confirmations needed from the AI team to unlock remaining backend features.

---

## 1. `merchant_day_scores.csv` (All Merchant-Days)
- **Target File:** `data/processed/db/merchant_day_scores.csv`
- **Required Columns:** `merchant_id`, `date`, `split` (`train` | `test`), `anomaly_score` (`[0, 1]`), `is_anomaly` (`0` | `1`)
- **Optional / Recommended Columns:** `model_prob`, `rule_score`, `lower_count`, `upper_count` (normal range bands for UI charts), `baseline_window_start`, `baseline_window_end`, `ratio_count`, `ratio_amount`, `z_count`, `z_amount`, `z_rej`, `rej_delta`, `features_json`
- **Coverage:** One row for **every** merchant-day (all training days with out-of-fold scores, plus all 711 test rows matching `data/raw/y_pred_template.csv`).
- **Why Backend Needs It:** Powers the official submission `outputs/y_pred_anomalies.csv` (without inventing scores), normal reference bands (`lower`/`upper`) on `/api/merchants/{id}/series` and `/api/trends`, and full-population replay/heatmaps.

## 2. Watch Items (Near-Threshold Scores)
- **Target File:** `data/processed/db/anomalies.csv` (or `merchant_day_scores.csv`)
- **Details:** Include merchant-days scored between `threshold - 0.1` (i.e. `0.4`) and `threshold` (`0.5`) with `is_flagged = 0` and a plain-language `explanation` sentence.
- **Why Backend Needs It:** Enables the "Include watch items" filter (`include_watch=true`) on `/api/anomalies` and `/api/export/anomalies.csv`.

## 3. Evaluation Data (`eval_results`)
- **Target File:** JSON or CSV under `docs/reports/` (or `data/processed/db/eval_results.json`)
- **Existing Files Today in `docs/reports/`:** `clustering_dbscan.csv`, `clustering_kmeans_scores.csv`, `clustering_kmeans_vs_types.csv`, `forecast_backtest.csv`, `forecast_holdout.csv`, `forecast_interval_coverage.csv`, `look_ahead_accuracy.csv`, `look_ahead_alert_backtest.csv`, `model_comparison_full.csv`, `model_finalists_5seeds.csv`, `model_repeated_splits.csv`, `model_search_all.csv`, `model_validation.csv`, `signals_by_anomaly_type.csv`.
- **What Is Needed:** Structured summary payloads (model metrics, PR curve points, rejected-model comparison, blind spots, and unified forecast backtest payload) ready for `eval_results` ingestion into `/api/evaluation` and `/api/forecast.backtest`.

## 4. Data-Quality Counters (`cleaning_log`)
- **Target File:** `data/processed/db/cleaning_log.csv`
- **Columns:** `rule`, `description`, `action`, `rows_affected`
- **Why Backend Needs It:** Surfaces automated data-hygiene audit counts in `/api/inventory` and pipeline health views.

## 5. Signatures for Similar Cases
- **Target File:** `data/processed/db/signatures.csv` (or `anomalies.csv` / JSON)
- **Columns:** `anomaly_id` (matching `a_0001`), `vector_json` (normalized feature vector)
- **Why Backend Needs It:** Powers nearest-neighbor "Similar past cases" in `GET /api/anomalies/{id}/similar`.

## 6. Clusters, Segments, and Holiday Effect
- **Target Files:** `data/processed/db/anomaly_clusters.csv`, `merchant_segments.csv`, `holiday_effect.csv`
- **Why Backend Needs It:** Enables `/api/clusters`, `/api/inventory` behavioral segments, and `/api/holiday-effect` calendar lift analysis.

## 7. Confirmations Needed
1. **`expected_amount` Basis:** Confirm that `merchant_day.csv`'s `expected_amount` is modeled on the same gross basis as `total_amount` (all statuses, refunds excluded) rather than `success_amount`.
2. **Threshold Boundary:** Confirm whether the flagging rule is `score >= 0.5` or `score > 0.5`.
3. **`gradual_decline` `episode_start`:** Currently `anomalies.csv` has no `episode_start` column (`episode_start` is `NULL` for all 20 `gradual_decline` anomalies), so backend impact only covers 1 day instead of the multi-day drift window. Exporting `episode_start` (or start of the low run) will unlock cumulative drift impact.
