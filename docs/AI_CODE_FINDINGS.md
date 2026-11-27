# AI Code Findings for Backend Fixes (Read-Only Investigation)

Investigation of the AI pipeline modules (`backend/pipeline/`), `docs/reports/*.csv`, `data/raw/`, `data/processed/`, and `outputs/` on branch `backend` (without modifying any AI code, thresholds, or scores).

---

## A. Detector Score Flow (`merchant_day_scores.csv`)

1. **Where the anomaly score is computed:**
   - **Signals (`backend/pipeline/signals.py:9-88`):** **CONFIRMED.** Five daily signals (`surge`, `drop`, `amount`, `declined`, `run`) are computed per `(merchant_id, date)` from cleaned transactions (`signals.py:14-88`).
   - **7 Model Inputs (`backend/pipeline/model.py:18-26`):** **CONFIRMED.** Normal limits are the 98th percentile (`LIMIT_QUANTILE = 0.98`) of each signal on normal training days (`y == 0`), floored at `1e-6` (`model.py:15-19`). Ratios `z = S / limit` are sorted and transformed into 7 log features:
     ```python
     # backend/pipeline/model.py:24-26
     z = S / limit
     o = np.sort(z, 1)
     return np.column_stack([np.log1p(z), np.log1p(o[:, -1]), np.log1p(o[:, -1] + o[:, -2])])
     ```
   - **Detectors & Decision Function (`backend/pipeline/model.py:29-43`):** **CONFIRMED.** Two detectors are fitted:
     - `ocsvm` (default): `StandardScaler` + `OneClassSVM(nu=0.02, gamma="scale")` fitted on `y == 0` (`model.py:34-36`); raw score is `-svm.decision_function(scaler.transform(X))` (`model.py:43`).
     - `rules` (second opinion): `(S / limit).max(1)` (`model.py:42`).
   - **Threshold & Rescaling to `[0, 1]` (`backend/pipeline/model.py:46-73`):** **CONFIRMED.** Threshold `t` is the F1-optimal precision-recall cut on 5-fold merchant out-of-fold raw scores (`model.py:46-65`), and `width = oof[y == 0].std()` (`model.py:64`). `unit_score` maps `raw_score == t` to `0.5`:
     ```python
     # backend/pipeline/model.py:68-73
     if m["kind"] == "rules":
         return s / (s + t)
     return 1 / (1 + np.exp(-np.clip((s - t) / m["width"], -30, 30)))
     ```

2. **Test vs. Train Coverage:**
   - **Test period:** **CONFIRMED.** `predict.score_days` (`backend/pipeline/predict.py:41-69`) scores **every** merchant-day in `keys` (`y_pred_template.csv`, 711 rows) before flagging (`predict.py:58-63`).
   - **Train period:** **CONFIRMED.** `evaluate.held_out` (`backend/pipeline/evaluate.py:10-22`) and `model.fit_with_threshold` (`backend/pipeline/model.py:55-61`) compute 5-fold merchant out-of-fold raw scores during training/validation, **not** saved in `anomaly_bundle.joblib` (`predict.py:26-28`). Thus `predict.score_days` only scores `new_tx` (`test` period) and raises `ValueError("requested days overlap the training period")` if given training dates (`predict.py:56-57`).

3. **Where Scores Are Stored After Run:**
   - **CONFIRMED:** Per-day test scores are **not** persisted as a full table by `export_db.py`. `ai_run_all.py:16-18` writes `outputs/y_pred_anomalies.csv` (`22,678` bytes, 711 test rows with `is_anomaly`, `anomaly_score`) and `outputs/y_pred_rules.csv` (`22,515` bytes), while `export_db.py:72-84` writes `anomalies.csv` for **flagged rows only** (`scored[scored.is_anomaly == 1]`, 44 rows).
   - **Function signatures returning full test scores:**
     - `score_days(train_tx, new_tx, keys, bundle=None, model=DEFAULT_MODEL) -> pd.DataFrame` (`backend/pipeline/predict.py:41`)
     - `predict(train_tx, new_tx, template, bundle=None, model=DEFAULT_MODEL)` (`backend/pipeline/predict.py:72`) returning `(sub, scored)`.

4. **Exact Flag Rule (`AI_REQUESTS` 7.2):**
   - **CONFIRMED:** `>=` (greater than or equal to) against `m["threshold"]` on `raw_score` (`backend/pipeline/predict.py:63`):
     ```python
     table["is_anomaly"] = (table.raw_score >= m["threshold"]).astype(int)
     ```
     Since `unit_score(m, t) == 0.5` (`model.py:69-73`), this corresponds to `anomaly_score >= 0.5`. No extra agreement or minimum-history gate is applied to `is_anomaly`; two-model agreement only sets `both_models_flag` (`predict.py:66-68`) -> `confidence = "high"` vs `"review"` (`explain.py:72`).

5. **Score Saturation at `1.0`:**
   - **CONFIRMED:** `unit_score` divides `(s - t)` by `m["width"] = oof[y == 0].std()` (`model.py:64,73`). Because `oof[y == 0].std()` is small compared to extreme anomalies (e.g., `s - t >> 10 * width`), `np.exp(-z)` underflows in IEEE-754 float64 (and `predict.py:77` rounds `anomaly_score` to 6 decimals), so `p25=0.9995`, `p50=p75=p90=1.0000`.
   - **Raw value availability:** **CONFIRMED.** `scored["raw_score"]` is available in memory from `predict.score_days`, before `mdl.unit_score`.
   - **Non-saturating monotonic alternative (description only):** Replacing the steep `width = oof[y == 0].std()` scale with a wider positive-side scale `w_pos = max(width, max(s_flagged) - t)` or a piecewise log-compressed sigmoid anchored at `0.5` for `s == t` (e.g., `0.5 + 0.5 * log1p((s - t) / k) / (1 + log1p((s - t) / k))` for `s >= t`) preserves exact monotonicity and the exact same `s >= t` (`score >= 0.5`) flagged set without saturating to `1.000000`.

6. **Can a New Read-Only Exporter Write `merchant_day_scores.csv`?**
   - **CONFIRMED:** Yes, for the **711 test rows** (and `lower_count`/`upper_count` if needed from `features.py`). `export_db.py:18-107` calls `data.load_raw()`, `pipeline.load_bundle()`, `pipeline.predict(...)`, and `features.build_features(...)`. A separate read-only script `backend/pipeline/export_scores.py` can call `clean.load_raw()`, `predict.load_bundle()`, and `predict.score_days(raw["train"], raw["test"], raw["template"], bundle)` (plus `features.build_features` for `lower_count`/`upper_count` if derived from `base_count`/`base_count_mad`).
   - **Runtime & Retraining:** **ASSUMED (~2–4 seconds).** `score_days` uses the saved `anomaly_bundle.joblib` and does **not** re-train anything. However, **train-period out-of-fold scores** are NOT produced by `score_days` (`predict.py:56-57` forbids training dates) and would require running 5-fold CV (`model.fit_with_threshold` / `evaluate.held_out`).

- **Verdict for Item 1 (`merchant_day_scores.csv`):** **PARTLY SMALL EXPORT (test period 711 rows already computed by `predict.score_days` and saved in `outputs/y_pred_anomalies.csv` without raw/band columns) / NEEDS AI (for train-period out-of-fold scores and official `lower_count`/`upper_count` normal bands).**

---

## B. Anomaly Types, `run`, and `episode_start` (`AI_REQUESTS` 7.3)

1. **Where type strings are produced (`backend/pipeline/signals.py`, `explain.py`, `export_db.py`):**
   - **CONFIRMED:** `export_db.py:75` sets `type = e["main_signal"] or "combined"`, where `explain.py:56-57` picks the signal with highest `level[j] = S[j] / m["limit"][j]` provided `times_normal_limit >= 1` (`None` -> `"combined"` if no single signal reaches `>= 1`).
   - **Signal Definition Table (all `CONFIRMED` from `backend/pipeline/signals.py:9-88`):**

     | Signal | Exact Formula & Condition | Direction | Combined Format |
     |---|---|---|---|
     | `surge` | `((d.n - expected) / sqrt(expected)).clip(lower=0)` where `expected = clip(usual_n * day_factor, 0.5)` (`signals.py:58,61`) | Upward count | `type` is **never** `"a+b"`; `export_db.py:75` emits either one winning `main_signal` or `"combined"` (`explain.py:57,67`). |
     | `drop` | `((window_expected - window_n) / sqrt(window_expected)).clip(lower=0)` over centered 5-day window (`DROP_WINDOW = 5`, `signals.py:11,67-68`) | Downward count | (same) |
     | `amount` | `(log(d.med / usual_amount) * sqrt(d.n) / amount_spread).clip(lower=0).fillna(0)` (`signals.py:70`) | Upward median ticket (`d.med > usual_amount`) | (same) |
     | `declined` | `-log10(clip(binom.sf(d.k - 1, d.n, declined_share), 1e-12, 1))` (`signals.py:72`) | Upward rejection share | (same) |
     | `run` | `z = (expected - n) / sqrt(expected)`; `run[i] = max(0, prev + z[i] - 1.0)` if `z[i] > 0` else `0.0` (`signals.py:75-81`) | Downward consecutive shortfall | (same) |

2. **`run` Mechanics & Storage:**
   - **CONFIRMED:** `run` accumulates consecutive daily shortfalls (`z[i] > 0`, i.e., `n < expected_n`) subtracting `RUN_ALLOWANCE = 1.0` std/day, resetting to `0.0` on any day where `z[i] <= 0` (`signals.py:75-87`). `signals.py:82-87` computes `run_days` (run length), `run_n`, and `run_expected`, **but** `export_db.py:72-81` does **not** export `run_days` or `episode_start` to `anomalies.csv` (only `explain.py:32` puts `"over N days in a row"` into the explanation text!).

3. **Read-Only Test on `satim.db` for the 20 `gradual_decline` (`run`) Anomalies:**
   - **CONFIRMED (reproducibility caveat):** `signals.expected_n` (`usual_n * day_factor`, `signals.py:58`) differs slightly from `merchant_day_expected.expected_count` (`features.base_count`, expanding median without `day_factor`, `features.py:136`). Walking backward in `satim.db` while `txn_count < expected_count`:
     - **Run length distribution (20 anomalies):** `{1: 1, 2: 4, 3: 3, 4: 2, 5: 3, 6: 3, 7: 1, 8: 1, 9: 1, 10: 1}`
     - **Run length == 1:** `1` anomaly (19 of 20 span 2–10 consecutive low days).
     - **Total estimated impact:** Current 1-day impact = **`1,308,478.03 DZD`** vs. derived cumulative multi-day impact = **`4,621,739.81 DZD`**.

4. **Does Evidence Support Mapping `run` -> `gradual_decline`?**
   - **CONFIRMED:** `docs/reports/signals_by_anomaly_type.csv:3-4` shows `DROP_VOLUME` (11 days: `run 9, drop 2`) and `INTERRUPTION` (6 days: `run 6`). Thus in training labels, `run` fires on both `DROP_VOLUME` and `INTERRUPTION` (multi-day low/zero activity). Mapping `run` to `gradual_decline` (or `interruption` when `zero_day=1` on the day) is consistent with multi-day low-activity episodes.

- **Verdict for Item 7.3 (`episode_start`):** **BACKEND CAN DERIVE** a close approximation from `merchant_day` / `merchant_day_expected` (or parse `over N days in a row` from `explanation`), though exact `run_days` requires AI exporting `run_days` or `episode_start` from `signals.py:84`.

---

## C. `expected_amount` Basis (`AI_REQUESTS` 7.1)

1. **Where `expected_amount` is computed:**
   - **CONFIRMED (`backend/pipeline/export_db.py:56` & `features.py:38,132-136`):**
     ```python
     # backend/pipeline/features.py:38, 132-136
     total_amount=("amount_clean", "sum"),
     ...
     for col, name in [("transaction_count", "count"), ("total_amount", "amount"), ...]:
         df[f"base_{name}"] = past(col)
     ```
     And `export_db.py:56` sets `md["expected_amount"] = f.base_amount.round(2)`. Here `amount_clean` is `amount.where(amount >= 0)` (`clean.py:31`) summed across **all transaction statuses** (Accepted, Declined, Cancelled, Refunded-with-nonnegative-amount), excluding negative amounts (`is_refund = 1`).
2. **Numeric Check on `satim.db` (36 merchants):**
   - **CONFIRMED:** Across all 36 merchants, `merchant_day_expected.expected_amount` matches `total_amount` (mean abs diff `7,430.94 DZD`, reflecting <7-day peer fallback) closer than `success_amount` (`8,364.99 DZD`), and on days with `history_days >= 7` matches the expanding median of `total_amount` directly:

     | Merchant | Avg `expected_amount` | Avg Prior Median `total_amount` | Avg Prior Median `success_amount` | Abs Diff (`total`) | Abs Diff (`success`) |
     |---|---|---|---|---|---|
     | `MER-1000` | 350,803.23 | 349,660.33 | 313,572.77 | 1,142.91 | 37,230.47 |
     | `MER-1247` | 307,939.69 | 307,628.50 | 300,057.73 | 311.19 | 7,881.96 |
     | `MER-1494` | 160,356.80 | 167,283.66 | 158,803.50 | 6,926.86 | 1,553.30 |
     | `MER-1741` | 112,885.86 | 114,181.36 | 104,404.21 | 1,295.50 | 8,481.65 |
     | `MER-1988` | 51,920.44 | 49,919.49 | 43,681.43 | 2,000.95 | 8,239.01 |
     | `MER-2235` | 387,117.38 | 403,192.23 | 384,889.84 | 16,074.85 | 2,227.54 |
     | `MER-2482` | 119,161.56 | 116,218.65 | 105,688.33 | 2,942.92 | 13,473.24 |
     | `MER-2729` | 104,402.98 | 108,233.39 | 98,482.59 | 3,830.41 | 5,920.39 |
     | `MER-2976` | 64,996.13 | 62,880.49 | 57,984.54 | 2,115.64 | 7,011.59 |
     | `MER-3223` | 56,059.15 | 54,630.56 | 51,312.75 | 1,428.59 | 4,746.40 |

- **Verdict for Item 7.1 (`expected_amount` basis):** **CONFIRMED basis = `total_amount` (all statuses, negative amounts excluded).**

---

## D. Evaluation Data: `docs/reports/*.csv` Mapping (`AI_REQUESTS` 3)

### Existing 15 Files in `docs/reports/` (`CONFIRMED`)
1. `docs/reports/clustering_dbscan.csv` (18 rows): `eps, min_samples, groups, noise_days, anomalies_in_noise, normal_in_noise, F1_noise_as_anomaly` — DBSCAN noise-as-anomaly grid.
2. `docs/reports/clustering_kmeans_scores.csv` (6 rows): `k, silhouette, agreement_with_types` — K-means silhouette and ARI vs `anomaly_type`.
3. `docs/reports/clustering_kmeans_vs_types.csv` (5 rows): `anomaly_type, 0, 1, 2, 3, 4` — Crosstab of `anomaly_type` vs K-means `k=5`.
4. `docs/reports/forecast_backtest.csv` (54 rows): `target, level, method, MAE, RMSE, MAPE_%, WAPE_%, bias, n` — Rolling-origin forecast backtest.
5. `docs/reports/forecast_holdout.csv` (22 rows): `target, level, method, MAE, RMSE, MAPE_%, WAPE_%, bias, n` — Holdout forecast accuracy.
6. `docs/reports/forecast_interval_coverage.csv` (6 rows): `target, level, method, coverage_%, points` — Empirical 80% interval coverage.
7. `docs/reports/look_ahead_accuracy.csv` (4 rows): `target, level, days_scored, MAPE_%, WAPE_%, interval_coverage_%` — Look-Ahead 7-day accuracy.
8. `docs/reports/look_ahead_alert_backtest.csv` (8 rows): `target, level, alert, days_scored, events, event_rate_%, alerts, correct, precision_%, recall_%, brier, brier_no_skill` — Look-Ahead alert precision/recall/Brier.
9. `docs/reports/model_comparison_full.csv` (360 rows): `model, features, sampling, combination, train_F1, unseen_F1, average_precision, found, false_alarms` — Full model/hybrid search.
10. `docs/reports/model_finalists_5seeds.csv` (5 rows): `model, train_F1, lomo_F1, lomo_min, lomo_max, AP, TP, FP, split5_F1, split5_min, split5_max` — 5-seed finalist comparison.
11. `docs/reports/model_repeated_splits.csv` (51 rows): `model, sampling, train_F1, unseen_F1, AP, TP, FP, split_F1, split_min, split_n, score, gap` — Repeated 5-fold merchant splits.
12. `docs/reports/model_search_all.csv` (1,279 rows): `name, family, train_AP, heldout_AP, train_F1, heldout_F1, TP, FP, FN, ATYPICAL_SURGE, DROP_VOLUME, INTERRUPTION, SPIKE_AMOUNT, SPIKE_DECLINED, ...` — Extended hybrid search.
13. `docs/reports/model_validation.csv` (2 rows): `model, train_F1, test1_F1, test2_F1, test2_worst, average_precision, found, anomalies, false_alarms, normal_days` — Final `ocsvm` vs `rules` comparison.
14. `docs/reports/signals_by_anomaly_type.csv` (5 rows): `anomaly_type, days, main_signal_days, found_ocsvm, found_rules` — Signal attribution and per-type recall.
15. `docs/reports/pr_curve.csv` (3,294 rows): `model, recall, precision` — Held-out merchant PR points generated for `ocsvm` and `rules` by `backend/pipeline/train.py`.

### Mapping to `/api/evaluation` Requirements
| Requirement | Source File & Columns | Status / Notes |
|---|---|---|
| Precision, Recall, F1, FP rate | `model_validation.csv` (`found`, `anomalies=31`, `false_alarms`, `test1_F1`, `test2_F1`) | **DERIVABLE** (`precision = found / (found + false_alarms)`, `recall = found / anomalies`, `fpr = false_alarms / (1890 - 31)`). |
| PR-AUC | `model_validation.csv` (`average_precision`) | **LOAD AS-IS** (`0.9374` ocsvm, `0.9697` rules). |
| Episode precision | — | **MISSING** (only day-level `found`/`false_alarms` exist). |
| PR curve points | `pr_curve.csv` (`model`, `recall`, `precision`) | **GENERATED BY BACKEND** from held-out merchant scores and loaded as the OCSVM/rules chart. |
| Rejected alternative side-by-side | `model_repeated_splits.csv` / `model_comparison_full.csv` / `model_validation.csv` | **LOAD AS-IS** (Spec says Isolation Forest; AI actually compared `one_class_svm`, `isolation_forest`, `lof`, `mahalanobis`, trees, linear models, and shipped `rules` alongside `ocsvm`). |
| Chosen model & rationale | `docs/AI_DECISIONS.md` + `model_validation.csv` | **NEEDS STRUCTURED JSON** (or backend loads `model_validation.csv` + `model_repeated_splits.csv`). |
| Blind spots (spec 4.11) | `signals_by_anomaly_type.csv` (`DROP_VOLUME`: 7/11 found; others 100%) | **PARTLY** (per-type recall exists; qualitative blind spots live in `AI_DECISIONS.md`). |
| Forecast backtest (MAPE, coverage) | `forecast_backtest.csv` (`MAPE_%`), `forecast_holdout.csv` (`MAPE_%`), `forecast_interval_coverage.csv` (`coverage_%`), `look_ahead_accuracy.csv` | **LOAD AS-IS**. |
| Clustering quality | `clustering_kmeans_scores.csv` (`silhouette`, `agreement_with_types`), `clustering_dbscan.csv` | **LOAD AS-IS**. |

- **Verdict for Item 3 (Evaluation):** **PARTLY LOAD AS-IS** (metrics, backtest, clustering, model comparisons, and generated PR curve points are loaded from `docs/reports/*.csv`; only **episode precision** remains missing and requires an AI export).

---

## E. `cleaning_log` (`AI_REQUESTS` 4)

1. **AI Cleaning Code (`backend/pipeline/clean.py:11-34`):**
   - **CONFIRMED:** Rules applied: (1) drop exact duplicate rows (`drop_duplicates()`), (2) parse `transaction_date`, (3) fill missing `payment_channel` with `'Unknown'`, (4) fill missing `merchant_category` with merchant mode else `'Unknown'`, (5) flag `negative_amount = (amount < 0)` and set `amount_clean = NaN` for negative amounts, (6) extract `date` and `hour`, sort.
   - **CONFIRMED:** `clean.py` logs/prints **zero** counters.

2. **Counts Derivable from `satim.db` (No Card Column):**
   - **CONFIRMED (`data/processed/satim.db`):**
     | Metric | Count |
     |---|---|
     | Total rows (`transactions_clean`) | `33,161` |
     | Rows with `amount IS NULL` (negative/refunded excluded from `amount_clean` or null) | `66` |
     | Negative amounts (`is_refund = 1`) | `43` |
     | Zero amounts (`amount = 0`) | `43` |
     | Channel `'unknown'` | `266` |
     | Zero-transaction merchant-days (`merchant_day.zero_day = 1`) | `18` |
     | Merchants with `< 14` active days | `1` |
   - **`status_raw -> status_group`:** `Accepted -> success` (`30,882`), `Declined -> rejected` (`1,012`), `Cancelled -> cancelled` (`640`), `Refunded -> other` (`627`).

3. **Raw Files (`data/raw/`) Headers & Row Counts:**
   - **CONFIRMED:**
     - `X_train_transactions.csv`: `24,582` rows, cols: `['merchant_id', 'masked_pan', 'transaction_date', 'amount', 'payment_channel', 'transaction_status', 'merchant_category']`
     - `X_test_transactions.csv`: `8,790` rows, cols: `['merchant_id', 'masked_pan', 'transaction_date', 'amount', 'payment_channel', 'transaction_status', 'merchant_category']`
     - `y_train_labels.csv`: `1,890` rows, cols: `['merchant_id', 'date', 'is_anomaly', 'anomaly_type']`
     - `y_pred_template.csv`: `711` rows, cols: `['merchant_id', 'date', 'is_anomaly', 'anomaly_score']`
   - **Exact duplicates:** `24,582 + 8,790 = 33,372` raw rows vs `33,161` in `transactions_clean` (`211` rows dropped as exact duplicates). Because `masked_pan` is part of exact row equality and the backend must never read card columns, the backend cannot independently identify *which* rows are exact duplicates without `clean.py` logging the count (`211` is only an aggregate difference `raw_count - clean_count`).

- **Verdict for Item 4 (`cleaning_log`):** **PARTLY BACKEND** (all post-clean counts are computable from `satim.db`; exact duplicate count and missing-category-before-imputation count **NEED AI** logging in `clean.py` / `cleaning_log.csv`).

---

## F. Signatures for Similar Cases (`AI_REQUESTS` 5)

- **Comparison vs. Spec 4.10:**
  - **Available / Derivable in DB:** `type` one-hot (`anomalies.type`), `ratio_count` (`txn_count / expected_count`), `ratio_amount` (`total_amount / expected_amount`), `rejection_delta` (`rejection_rate - expected_rej_rate`), `channel` one-hot (`anomalies.dominant_channel`), `category` one-hot (`merchants.category`), `duration` (`anomalies.duration_days`), `weekday` (`calendar.weekday`), and outcome `recovered_on` (`incidents.recovered_on`). **All 8 feature groups are available or derivable in SQLite.**
- **Data Restriction:**
  - **CONFIRMED (`satim.db`):** `anomalies` only contains **44** rows in the 20-day test period (`2026-10-25` to `2026-11-13`). Strictly earlier pairs: `41` anomalies have >=1 earlier anomaly (`878` `(current, earlier)` pairs total). Because the test period is only 20 days and `anomalies` has no training-period rows, "similar past cases" is limited to those 3 weeks unless training-period labels/scores are also loaded.
- **Proposed Pure-Backend Design (Not Implemented):**
  - New module `backend/pipeline/signatures.py` (called after `build_incidents`): builds standardized z-scored numeric + one-hot vector per anomaly from `anomalies`, `merchant_day`, `merchant_day_expected`, `merchants`, `calendar` and writes `signatures(anomaly_id, vector_json)`.
  - New service `backend/app/services/similar.py` (`get_similar_anomalies(session, anomaly_id, limit=5)`): computes cosine similarity against strictly earlier anomalies (`date < target.date`), joining `incidents.recovered_on` and `incidents.status` for resolution context.

- **Verdict for Item 5 (`signatures`):** **BACKEND CAN BUILD (from existing DB tables), LIMITED BY DATA (44 test-period anomalies only until train anomalies/scores are exported).**

---

## G. Clusters, Segments, Holiday Effect (`AI_REQUESTS` 6 & Holiday Gap)

- **Clustering (`backend/pipeline/clustering.py:14-54` & `docs/reports/clustering_*.csv`):**
  - **CONFIRMED:** Exploratory only (`clustering.py:1`: "exploration only, not used for predictions"). Runs `DBSCAN` and `KMeans(k=2..7)` on `log1p(S / limit)` for **training** rows (`y == 1`, 31 rows). Does **not** generate cluster names, per-cluster impact/duration/recurrence stats, `holiday_lift`, or `merchant_segments`, and does **not** run on test-period anomalies (44 rows).
  - With only 44 flagged anomalies across 20 days, unsupervised clustering is **not statistically meaningful** for production grouping (the backend's deterministic Union-Find `incidents.py` already handles operational grouping).
- **Holidays & 1 November:**
  - **CONFIRMED:** Zero AI modules import or reference any holiday calendar or `2026-11-01` (confirmed via `git grep -i holiday` across all AI pipeline files).

- **Verdict for Item 6 (`clusters`, `segments`, `holiday_effect`):** **AI OWNS / NOT MEANINGFUL FOR CLUSTERING ON 44 ROWS** (unless AI exports `merchant_segments` and `holiday_effect` from full 74-day `merchant_day` history + an Algerian holiday calendar).

---

## Summary Table

| Item | Can Backend Do It Alone? | Risk to AI Methodology | Evidence | What to Do |
|---|---|---|---|---|
| **A. `merchant_day_scores.csv`** | **PARTLY** (test 711 rows yes; train OOF no) | **NONE** (read-only call to `predict.score_days`) | `predict.py:41-69`, `model.py:55-73` | Add read-only `export_scores.py` for test scores, or ask AI for full train+test `merchant_day_scores.csv` + `lower_count`/`upper_count`. |
| **B. `episode_start` for `run`** | **YES** (approx) / **PARTLY** | **LOW** (`expected_count` vs `expected_n`) | `signals.py:74-87`, `satim.db` | Derive from `merchant_day < expected_count` (or parse `explanation`), and ask AI to export `run_days` / `episode_start`. |
| **C. `expected_amount` basis** | **YES (CONFIRMED)** | **NONE** | `features.py:38,132`, `export_db.py:56` | Confirmed `total_amount` basis (all statuses, refunds excluded). Keep current `enrich.py` formula. |
| **D. Evaluation data (`eval_results`)** | **PARTLY** | **NONE** | `docs/reports/*.csv` (14 files) | Load `model_validation.csv`, `forecast_*.csv`, `clustering_*.csv` into `eval_results`; ask AI for PR curve points & episode precision. |
| **E. `cleaning_log`** | **PARTLY** | **NONE** | `clean.py:11-34`, `satim.db` | Compute post-clean counts from `satim.db`; ask AI for exact-duplicate & missing-category counters. |
| **F. `signatures` (similar cases)** | **YES** (limited to 44 test rows) | **NONE** | `satim.db` (`44` anomalies, `878` pairs) | Build pure-backend `signatures.py` + `/anomalies/{id}/similar` service; note 20-day scope limit. |
| **G. Clusters, segments, holidays** | **NO** | **NONE** | `clustering.py:1-57`, `git grep` | Leave clustering as exploratory; ask AI/team for Algerian holiday calendar & `merchant_segments` if needed. |

---

## Safe Changes the Backend Can Make Now (New Files Only, No Edits to AI Modules)
1. **Evaluation CSV Loader (`backend/pipeline/load_eval.py`) + `GET /api/evaluation` (`backend/app/services/evaluation.py`, `backend/app/api/evaluation.py`):** Load `model_validation.csv`, `model_repeated_splits.csv`, `signals_by_anomaly_type.csv`, `forecast_backtest.csv`, `forecast_holdout.csv`, `forecast_interval_coverage.csv`, `look_ahead_accuracy.csv`, `look_ahead_alert_backtest.csv`, and `clustering_kmeans_scores.csv` into `eval_results`.
2. **Pure-Backend Signatures & Similar Cases (`backend/pipeline/signatures.py`, `backend/app/services/similar.py`, `backend/app/api/similar.py`):** Compute standardized anomaly feature vectors in `signatures` and expose `GET /api/anomalies/{id}/similar` using cosine similarity over strictly earlier anomalies.
3. **Partial `cleaning_log` Populator (`backend/pipeline/cleaning_audit.py`):** Populate `cleaning_log` from `transactions_clean`, `merchant_day`, and `merchants` (null amounts, refunds, unknown channels, zero days, new merchants).

---

## Questions Only the AI Teammate Can Answer
1. Can you export `merchant_day_scores.csv` with **train out-of-fold scores**, **test scores**, and normal range bands (`lower_count`, `upper_count`)?
2. Can you export `run_days` (or `episode_start`) in `anomalies.csv`, plus `PR curve` points and `episode precision` in `docs/reports/`?
3. Can you confirm whether you want to keep the current `unit_score` sigmoid width (`oof[y==0].std()`, which saturates 40/44 flagged scores near `1.0`) or widen it while keeping `score >= 0.5` identical?
4. Do you have an official Algerian holiday calendar and `merchant_segments` export?

---

## Message to the AI Teammate
> Hey! We audited the pipeline and DB read-only and confirmed a lot of great details:
> - **Confirmed:** Flag rule is `raw_score >= threshold` (`anomaly_score >= 0.5`), `expected_amount` uses `total_amount` (all statuses, refunds excluded), and `docs/reports/*.csv` already covers model validation, forecast backtest/coverage, and clustering metrics!
> - **Quick asks when you have a moment:**
>   1. Could `export_db.py` also export `merchant_day_scores.csv` (train OOF + all 711 test rows + `lower_count`/`upper_count`) and `run_days` (or `episode_start`) on `anomalies.csv`?
>   2. Could you dump PR-curve points (and episode precision if available) to `docs/reports/`?
>   3. Are you happy with `unit_score` saturating near `1.0` on flagged days (`p25=0.9995`, `p50=1.0`), or should we leave the scale as-is?
>   4. Do you have a cited Algerian holiday calendar for `calendar.is_holiday`? Thanks!
