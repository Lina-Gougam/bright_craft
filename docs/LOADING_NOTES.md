# Backend Data Loading Notes (AI Export Handoff)

This guide documents the mappings, transformations, and derivation rules required for the backend pipeline loader (`backend/pipeline/load_db.py`) when ingesting CSV tables exported by the AI team (`data/processed/db/*.csv` generated via `python -m ai.export_db`) into the SQLite database (`schema_sqlite.sql`).

---

## 1. Table-by-Table Handoff Mapping

| Target Schema Table | AI Export CSV | Column Renames & Mappings | Columns to Drop | Values to Derive | Empty to NULL Conversions | Loader Notes & Constraints |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`merchants`** | Derived from `merchant_day.csv` (+ appearances in `transactions_clean`, `forecasts`, `anomalies`) | - Direct computation of `first_seen`, `last_seen`, `active_days`, `in_train`, `is_new`. | None | - `category`: First non-empty category seen for merchant.<br>- `is_new`: `1` if `active_days < new_merchant_rules.min_active_days` (14), else `0`.<br>- `health_score` / `health_band`: Set to `NULL`. | None | Ingested first. Provides master merchant dimension table with foreign key targets for all other tables. |
| **`calendar`** | Derived from date range of `merchant_day.csv` | Extended 7 days past the latest date in `merchant_day`. | None | - `weekday`: 0 (Monday) to 6 (Sunday).<br>- `day_of_month`: 1-31.<br>- `month_bucket`: `'start'` (1-10), `'middle'` (11-20), `'end'` (21+).<br>- `is_weekend`: `1` for Friday (4) and Saturday (5), else `0`.<br>- `day_type`: `'friday'`, `'saturday'`, or `'working'`.<br>- `is_holiday`: Default `0` (calendar pending). | `holiday_name`, `source`, `holiday_distance` -> `NULL`. | Sanity checks ensure export weekend flags match Friday/Saturday conventions; logs a warning on mismatch. |
| **`merchant_day`** | `merchant_day.csv` | - `longest_gap_hours` -> `silent_gap_hours`<br>- Direct mappings for counts, amounts, rates, and channel shares. | `category` (mapped to `merchants`). | - `day_type`: Derived from `weekday` (`friday`, `saturday`, `working`).<br>- `day_of_month` & `month_bucket`: Derived from date.<br>- `is_holiday`: Defaults to `0`.<br>- `refunded_count`: Defaults to `0` if empty. | `rejection_rate`, `mean_amount`, `silent_gap_hours` -> `NULL`. | Captures dense merchant-day grid. Preserves `share_ecom`, `share_pos`, `share_mobile`, `share_nfc`, `share_transfer`, `share_unknown`. |
| **`merchant_day_expected`** | `merchant_day.csv` | `expected_txn_count` -> `expected_count`, `expected_amount`, `expected_rejection_rate` -> `expected_rej_rate`, `uses_peer_reference`. | None | `uses_peer_reference`: Defaults to `0` if empty. | `expected_count`, `expected_amount`, `expected_rej_rate` -> `NULL`. | Interim table holding AI usual/expected baselines until `merchant_day_scores` is exported. |
| **`transactions_clean`** | `transactions_clean.csv` | All direct mappings (`merchant_id`, `ts`, `date`, `amount`, `channel`, `status_group`, `status_raw`, `category`, `is_refund`). | None | - `hour`: Derived from `ts` timestamp string (integer hour 0-23, or `NULL` if no time part).<br>- `split`: Looked up from `merchant_day.split` via `(merchant_id, date)`. Falls back to date split boundary.<br>- Empty `channel` -> `'unknown'`.<br>- Empty `status_raw` -> `'unknown'`.<br>- Empty `category` -> Merchant's category. | `amount`: Preserved as received (empty -> `NULL`). | Strict `status_group` CHECK: `success`, `rejected`, `cancelled`, `other`. Never store card numbers. |
| **`merchant_channel_day`** | `merchant_channel_day.csv` | Direct mappings (`merchant_id`, `date`, `channel`, `txn_count`, `rejected_count`, `amount`). | None | None | None | Primary key is `(merchant_id, date, channel)`. |
| **`network_day`** | `network_day.csv` | Direct mappings (`date`, `txn_count`, `amount`, `merchants_active`, `rejection_rate`). | None | `expected_count` and `expected_amount` remain `NULL`. | `rejection_rate` -> `NULL`. | System-level daily totals. |
| **`config`** | `config.csv` | Maps `key` and `value`. | None | Non-JSON `value` strings are wrapped via `json.dumps()` with a warning. | `description` -> `NULL`. | Seed values from `config_seed.sql` are strictly preserved on collision; collisions are logged as warnings. |
| **`forecasts`** | `forecasts.csv` | - `target` -> `metric` (`transaction_count` -> `'txn_count'`, `total_amount` -> `'amount'`, `rejection_rate` -> `'rejection_rate'`).<br>- Direct mappings: `scope`, `merchant_id`, `date`, `yhat`, `lower`, `upper`, `generated_at`, `method`, `low_history`. | None | `alert` -> `NULL`. | `merchant_id`: Converted from empty string `""` to `NULL` for `scope='network'`. | Rows with empty `yhat`, `lower`, or `upper` are skipped and reported. Rows with unknown merchant IDs are skipped and reported. |
| **`anomalies`** | `anomalies.csv` | - Loaded by default (use `--no-anomalies` to skip; `--stub-anomalies` is a deprecated alias).<br>- Raw CSV detector name stored in `detector_type`.<br>- Canonical `type` mapped from `config/anomaly_type_map.json`. | None | - Initial load inserts placeholder `Medium`/`low`/0 values.<br>- `pipeline/enrich.py` then computes real `impact_dzd`, `impact_txn`, `level`, `confidence`, `dominant_channel`, `change_pct`, and context. | `indicator`, `observed`, `expected`, `ratio` -> `NULL` (supports detector type `model_pattern`). | Canonical `type` must strictly satisfy the 6-value CHECK constraint (`sudden_drop`, `surge`, `rejection_rise`, `interruption`, `atypical`, `gradual_decline`). |

---

## 2. Load Order & Execution Sequence

Database ingestion must follow foreign key dependency order:

1. **`merchants`** (synthesized from `merchant_day.csv`, `transactions_clean.csv`, `forecasts.csv`, `anomalies.csv`).
2. **`calendar`** (synthesized from `merchant_day` date range + 7-day forecast lead window).
3. **`merchant_day`** (dense daily merchant grid).
4. **`transactions_clean`** (cleaned transactional logs).
5. **`merchant_channel_day`** (channel-level daily breakdowns).
6. **`network_day`** (network-level daily summaries).
7. **`config`** (CSV additions with seed precedence).
8. **`forecasts`** (target forecasts across network and merchant scopes).
9. **`anomalies`** (optional stub mode via `--stub-anomalies`).
10. **`pipeline_runs`** (audit record with execution timestamp, git commit, and `data_as_of`).

---

## 3. Not Provided by the AI Yet (Backend Backlog)

1. **`merchant_day_scores` Table**:
   - The AI export provides flagged anomalies, but `merchant_day_scores` requires a row for **every merchant-day** (711 test rows) to power trend bands, heatmaps, and full prediction exports.
2. **Normal Reference Bands (`lower_count` / `upper_count`)**:
   - Time-series baseline bands must be provided to render normal range bands in the dashboard.
3. **Severity, Impact, and Confidence Calculations**:
   - `anomalies.level` (`Critical`, `High`, `Medium`, `Low`), `impact_dzd`, `impact_txn`, and `confidence` (`high`, `medium`, `low`) must be computed by backend business rules before replacing stubs.
4. **Public Holiday Calendar**:
   - Public holiday dates and bridge days must be ingested from an authoritative Algerian holiday calendar source to calculate `holiday_distance` and `holiday_window`.

## 4. Phase 3 AI Export Compatibility Notes

- **Anomaly IDs**: Parsed from `a_0001` (`a_<digits>`) or plain digits; invalid formats or duplicate parsed IDs fail loudly.
- **Detector Type Mapping (`backend/pipeline/type_mapping.py`)**:
  - Single: `declined -> rejection_rise`, `surge -> surge`, `run -> gradual_decline`.
  - Contextual: `drop -> interruption` (when `zero_day=1` or `txn_count=0`) else `sudden_drop`; `amount -> surge` (when `ratio > 1`) else `sudden_drop`.
  - Combined: Split on `[+,/& ]` and pick highest priority (`interruption > rejection_rise > gradual_decline > sudden_drop > surge`). Unmapped tokens fail loudly.
- **`detector_agreement`**: CSV `confidence` (`high` -> `both`, `review` -> `one`) is mapped to `anomalies.detector_agreement` and never copied into `anomalies.confidence`.
- **Channels**: Normalized by stripping whitespace and lowercasing (`Unknown` -> `unknown`) in `transactions_clean` and `merchant_channel_day`.
- **Threshold**: Uses `threshold` from `config.csv` if present, otherwise defaults to `0.5` in `config` and `pipeline_runs.threshold`.
- **`look_ahead`**: Optional `look_ahead.csv` is loaded into `look_ahead` (`transaction_count -> txn_count`, `total_amount -> amount`, network `merchant_id` `'' -> NULL`, empty `alert_level`/`p_* -> NULL`, NaN `low_history -> 0`). Unknown merchants are skipped and reported.
- **Cross-checks**: If `merchants.csv` or `calendar.csv` exist in `data/processed/db/`, `load_db.py` logs non-fatal cross-check counts (merchant ID diffs, `is_new` mismatches, `weekday`/`day_type` mismatches).
- **`merchant_day_scores`**: Exported for the 711 test rows via `make scores` (`backend/pipeline/export_scores.py`) calling `predict.score_days` read-only, or skipped with an INFO line if absent. `baseline_source` is derived from `merchant_day_expected.uses_peer_reference`, `baseline_confidence` uses the shared `compute_history_confidence` helper, and all `y_pred_template.csv` pairs must be present in `split='test'`. Warnings are logged on threshold disagreements and flagged-anomaly mismatches.
- **`cleaning_log` & `eval_results`**: Populated after `load_all` by `backend/pipeline/cleaning_stats.py` (from DB counts, no card columns) and `backend/pipeline/load_reports.py` (from `docs/reports/*.csv` unchanged with deterministic file-mtime `created_at`).
- **`holiday_calendar`**: Populated by `backend/pipeline/holiday_calendar.py` right after `load_all` (after `cleaning_log`/`eval_results`) and before `enrich_anomalies`, loading `config/holidays_dz.json`, updating `calendar` (`is_holiday`, `holiday_name`, `source`, `holiday_distance`, `holiday_window`, `is_bridge_day`, `day_type`), and propagating those fields to `merchant_day`.
- **`holiday_effect`**: Populated by `backend/pipeline/holiday_effect.py` right after `enrich_anomalies` and before `build_incidents`, computing weekday-matched `holiday_effect` rows, tagging `anomalies.holiday_related`, applying one-step criticality reduction (preserving `level_before_adjust`), appending holiday explanation sentences, and writing `eval_results` (`holiday_effect` and `blind_spots`).
