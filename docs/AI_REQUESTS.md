# AI Team Requests (`docs/AI_REQUESTS.md`)

Living list of remaining data exports and confirmations needed from the AI team (items already resolved by backend read-only investigation are marked **RESOLVED**).

---

## 1. `merchant_day_scores.csv` — **PARTLY RESOLVED (Test Solved; Train & Bands Still Open)**
- **Resolved by Backend:** `make scores` (`backend/pipeline/export_scores.py`) exports all **711 test rows** read-only via `predict.score_days`.
- **Still Open for AI:**
  - **Training-day out-of-fold scores** (`split = 'train'`, 1,890 rows) with `anomaly_score`, `is_anomaly`, and `score_source = 'out_of_fold'`.
  - **Normal range bands** (`lower_count`, `upper_count`) for all merchant-days (`data/processed/db/merchant_day_scores.csv`).

## 2. Watch Items (Near-Threshold Scores) — **OPEN**
- **Target File:** `data/processed/db/anomalies.csv`
- **Details:** Include merchant-days scored in `[threshold - 0.1, threshold)` with `is_flagged = 0` and an `explanation` sentence.

## 3. Evaluation Data (`eval_results`) — **PARTLY RESOLVED (`PR curve` & `episode_precision` Still Open)**
- **Resolved by Backend:** `backend/pipeline/load_reports.py` loads the 14 existing `docs/reports/*.csv` files unchanged into `eval_results` for `GET /api/evaluation`.
- **Still Open for AI:**
  - `pr_curve` points (`precision`, `recall`, `threshold` array) in `docs/reports/`
  - `episode_precision` metric in `docs/reports/`

## 4. `cleaning_log` — **RESOLVED BY BACKEND (Native `clean.py` Counters Still Preferable)**
- **Resolved by Backend:** `backend/pipeline/cleaning_stats.py` computes `CLN-01`..`CLN-08` from `satim.db`, cross-checks `CLN-09` (`211` exact duplicates = `raw_rows - clean_rows` without reading card columns), and records `CLN-10` (`667` imputed categories) from `docs/PROJECT_DOCUMENTATION.md` section 3.
- **Note:** Native runtime counters emitted by `backend/pipeline/clean.py` remain preferable for future dataset refreshes.

## 5. Signatures for Similar Cases — **OPEN (Design Decision)**
- **Status:** Backend can derive standardized feature vectors for the 44 test-period anomalies (`signatures.py`), but full historical similarity needs training-period anomaly scores/labels (`#1`).

## 6. Clusters, Segments, and Holiday Effect — **PARTIALLY RESOLVED BY BACKEND**
- **Holiday Calendar — RESOLVED BY BACKEND:** `config/holidays_dz.json` (cited from *Loi n° 63-278 du 26 juillet 1963*, fixed 2026 national holidays) and `backend/pipeline/holiday_calendar.py` now populate `calendar` (`is_holiday`, `holiday_name`, `source`, `holiday_distance`, `holiday_window`, `is_bridge_day`, `day_type`) and propagate them to `merchant_day`, while exposing `GET /api/calendar`, `GET /api/trends` (`holiday_markers`), `GET /api/summary` (`holiday`), and `GET /api/anomalies/{id}` (`holiday`).
- **Holiday Effect — RESOLVED BY BACKEND:** `backend/pipeline/holiday_effect.py` populates weekday-matched `holiday_effect` rows, tags `anomalies.holiday_related`, applies one-step criticality reduction (`level_before_adjust`), appends holiday explanation sentences, updates `incidents` (`holiday_related` majority rule, `level_before_adjust`, `holiday_related` playbook), writes `eval_results` (`holiday_effect` + `blind_spots`), and exposes `GET /api/holiday-effect` plus `holiday_related` filters.
- **Still Open:** `merchant_segments.csv` and clustering (`anomaly_clusters`) — exploratory clustering on 44 test rows is not statistically meaningful.

## 7. Confirmations — **MOSTLY RESOLVED**
1. ~~`expected_amount` Basis~~ — **CONFIRMED** (`total_amount`, all statuses, negative amounts excluded; `features.py:38,132`).
2. ~~Flag Threshold Rule~~ — **CONFIRMED** (`raw_score >= threshold`, i.e., `anomaly_score >= 0.5`; `predict.py:63`).
3. **`gradual_decline` `run_days` / `episode_start` — STILL OPEN:** `merchant_day_expected.expected_count` (`features.base_count`) differs from `signals.expected_n` (`usual_n * day_factor`) on 16/20 flagged days, so backend cannot reproduce exact `run_days` without `signals.py` exporting `run_days` or `episode_start` in `anomalies.csv`.
4. **Score Saturation — STILL OPEN:** Confirm whether to keep the current `unit_score` sigmoid width (`oof[y==0].std()`, saturating flagged scores near `1.0`) or widen it while preserving `score >= 0.5`.

## 8. Chat Integration Files — **MISSING**
- The following files were not present during the backend chat integration preflight and are required from the AI team:
  - `backend/chat/suggestions.py`
  - `backend/app/api/chat.py`
  - `backend/tests/test_chat_api.py`
  - `backend/chat/guard.py`
  - `backend/chat/tools.py`
  - `backend/chat/templates.py`
  - `backend/chat/refusals.py`
