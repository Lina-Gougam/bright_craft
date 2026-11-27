# API Contract — SATIM Payment Anomaly Intelligence

## 1. Conventions

- **Base Path:** `/api` (e.g., `http://localhost:8000/api`, proxied via Vite dev server at `/api`).
- **Format:** JSON (`application/json`) for all endpoints except CSV exports.
- **Dates:** ISO-8601 date strings (`YYYY-MM-DD`).
- **Units & Rounding:**
  - Monetary amounts in **DZD**, rounded to **2 decimal places**.
  - Rates (`rejection_rate`, `share`, `share_of_count`) are proportions in `[0, 1]`, rounded to **4 decimal places** (`null` when denominator is `0` or `null`).
- **List Envelope:** List endpoints return `{"items": [...], "total": N}`.
- **Error Format:**
  - `404 Not Found`: `{"detail": "Merchant not found"}`
  - `422 Unprocessable Entity`: `{"detail": "<readable reason listing allowed values>"}`
- **Privacy & Compliance:** No cardholder PAN or card column is ever stored, queried, or returned.

---

## 2. Metric Definitions

- **`count`**: `SUM(txn_count)` across the filtered scope.
- **`amount`**: `SUM(total_amount)` (all transaction statuses, **refunds excluded**). When a `channel` filter is active, sourced from `SUM(merchant_channel_day.amount)`.
- **`success_amount`**: `SUM(success_amount)` where available (`null` when filtered by `channel`, since `merchant_channel_day` does not split by status amount).
- **`rejection_rate`**: Weighted rate `SUM(rejected_count) / SUM(txn_count)` (never an unweighted mean of daily rates). Returns `null` when transaction count is `0`.
- **Zero-transaction days**: `count = 0`, `amount = 0.0`, `rejection_rate = null`.

---

## 3. Currently Null or Empty on Purpose

The following fields are structurally present in responses but return `null` or `[]` until upstream AI/pipeline tables are populated:
- `lower` / `upper` (Merchant series) are populated for `metric=count` from `merchant_day_scores.lower_count` / `upper_count` when `merchant_day_scores.csv` is loaded, and stay `null` otherwise (or for `amount` / `rejection_rate`).
- `expected_band` (Trends) — waiting for network-level bands in `merchant_day_scores`. (`vs_usual` on `/api/kpis` and `expected` on `/api/merchants/{id}/series` are populated from `merchant_day_expected`, except `vs_usual` stays `null` when a `channel` filter is active.)
- `segment` (Merchant detail) — waiting for `merchant_segments`.
- `threshold` (Config) — `null` until calibration writes the `threshold` key to `config`.

---

## 4. Implemented Endpoints

### `GET /api/health`
Returns service liveness and the latest pipeline run's `data_as_of` date.

**Parameters:** None.

**Example Response (`200 OK`):**
```json
{
  "status": "ok",
  "data_as_of": "2026-03-29"
}
```
*Notes:* `data_as_of` is `null` if the database or `pipeline_runs` is empty.

---

### `GET /api/filters`
Returns all valid filter values for populating dashboard controls.

**Parameters:** None.

**Example Response (`200 OK`):**
```json
{
  "merchants": [
    {"id": "M_01", "category": "retail", "is_new": false},
    {"id": "M_02", "category": "grocery", "is_new": false}
  ],
  "categories": ["grocery", "retail"],
  "channels": ["ecom", "pos"],
  "date_min": "2026-03-24",
  "date_max": "2026-03-29",
  "data_as_of": "2026-03-29"
}
```
*Notes:* Returns empty lists and `null` dates when the database is empty.

---

### `GET /api/kpis`
Returns aggregated KPIs for the active filter selection.

**Query Parameters:**
- `from` (`string`, optional): Start date (`YYYY-MM-DD`).
- `to` (`string`, optional): End date (`YYYY-MM-DD`).
- `merchant` (`string`, optional): Merchant ID.
- `category` (`string`, optional): Merchant category.
- `channel` (`string`, optional): Payment channel.

**Example Response (`200 OK`):**
```json
{
  "count": 18,
  "amount": 26300.0,
  "success_amount": 21200.0,
  "rejection_rate": 0.2222,
  "vs_usual": {
    "count": null,
    "amount": null,
    "rejection_rate": null
  },
  "period": {
    "from": "2026-03-24",
    "to": "2026-03-29"
  }
}
```
*Notes:* If `channel` is set, aggregates from `merchant_channel_day` and sets `success_amount` to `null`. `period` reflects the actual min/max dates aggregated.

---

### `GET /api/trends`
Returns time-series points over real data dates (`network_day` spine, excluding future calendar forecast dates).

**Query Parameters:**
- `metric` (`string`, default `"count"`): Allowed: `count | amount | rejection_rate`.
- `granularity` (`string`, default `"day"`): Allowed: `day | hour`.
- Common filters (`from`, `to`, `merchant`, `category`, `channel`).

**Example Response (`200 OK`, `granularity=day`):**
```json
{
  "metric": "count",
  "granularity": "day",
  "points": [
    {"date": "2026-03-24", "value": 3},
    {"date": "2026-03-25", "value": 4}
  ],
  "expected_band": [],
  "anomaly_markers": [],
  "holiday_markers": [
    {"date": "2026-11-01", "name": "Revolution Anniversary (Fête de la Révolution)"}
  ]
}
```
*Notes:* `day` granularity zero-fills missing dates (`rejection_rate` -> `null` on zero days). `hour` granularity aggregates `transactions_clean` by `(date, hour)` returning `{"ts": "YYYY-MM-DD HH:00", "value": ...}`, or returns `422` if timestamps in the range have no time part (`hour IS NULL`).

---

### `GET /api/breakdown`
Returns metrics grouped by a chosen dimension, sorted by `count` descending.

**Query Parameters:**
- `by` (`string`, **required**): Allowed: `channel | category | merchant`.
- Common filters (`from`, `to`, `merchant`, `category`, `channel`).

**Example Response (`200 OK`):**
```json
{
  "items": [
    {
      "key": "pos",
      "label": "pos",
      "count": 11,
      "amount": 16500.0,
      "rejection_rate": 0.1818,
      "share_of_count": 0.6111,
      "anomalies": 0
    }
  ],
  "total": 1
}
```

### `GET /api/holiday-effect`
Returns weekday-matched holiday effect summary (`holiday_data` or `weekend_proxy`), rates, amplification, and limitation note for `network` or a specific `merchant`.
**Parameters:** `scope` (`network` | `merchant`, default `network`), `id` (merchant ID, required when `scope=merchant`, `422` if passed with `scope=network`, `404` if unknown merchant).

**Example Response (`200 OK`):**
```json
{
  "scope": "network",
  "merchant_id": null,
  "effect": 0.985,
  "normal_median": 1.0,
  "holiday_median": 0.985,
  "anomaly_rate_normal": 0.0165,
  "anomaly_rate_holiday": 0.0227,
  "amplification": 1.3758,
  "data_source": "holiday_data",
  "note": "Based on 176 holiday-window days and 1380 weekday-matched normal days..."
}
```

---

### `GET /api/merchants`
Lists all merchants with summary volume, health, and active anomaly counts.

**Query Parameters:**
- `search` (`string`, optional): Case-insensitive substring match on `merchant_id`.
- `category` (`string`, optional): Exact category filter.
- `sort` (`string`, default `"id"`): Allowed: `id | health | volume | anomalies`.
- `order` (`string`, default `"asc"`): Allowed: `asc | desc`.

**Example Response (`200 OK`):**
```json
{
  "items": [
    {
      "id": "M_01",
      "category": "retail",
      "first_seen": "2026-03-24",
      "active_days": 6,
      "is_new": false,
      "health": {"score": null, "band": null},
      "active_anomalies": 1,
      "txn_count_total": 8
    }
  ],
  "total": 1
}
```

### `GET /api/holiday-effect`
Returns weekday-matched holiday effect summary (`holiday_data` or `weekend_proxy`), rates, amplification, and limitation note for `network` or a specific `merchant`.
**Parameters:** `scope` (`network` | `merchant`, default `network`), `id` (merchant ID, required when `scope=merchant`, `422` if passed with `scope=network`, `404` if unknown merchant).

**Example Response (`200 OK`):**
```json
{
  "scope": "network",
  "merchant_id": null,
  "effect": 0.985,
  "normal_median": 1.0,
  "holiday_median": 0.985,
  "anomaly_rate_normal": 0.0165,
  "anomaly_rate_holiday": 0.0227,
  "amplification": 1.3758,
  "data_source": "holiday_data",
  "note": "Based on 176 holiday-window days and 1380 weekday-matched normal days..."
}
```
*Notes:* Merchants with `health.score = null` always sort last regardless of `order`.

---

### `GET /api/merchants/{id}`
Returns detailed profile, KPIs, 7-day weekday profile, and channel distribution for a single merchant.

**Path Parameters:**
- `id` (`string`): Merchant ID.

**Query Parameters:**
- `from` (`string`, optional): KPI start date (`YYYY-MM-DD`). Defaults to 7-day window ending at `data_as_of`.
- `to` (`string`, optional): KPI end date (`YYYY-MM-DD`).

**Example Response (`200 OK`):**
```json
{
  "profile": {
    "id": "M_01",
    "category": "retail",
    "first_seen": "2026-03-24",
    "last_seen": "2026-03-29",
    "active_days": 6,
    "is_new": false,
    "in_train": true
  },
  "health": {"score": null, "band": null},
  "kpis": {
    "count": 8,
    "amount": 13700.0,
    "rejection_rate": 0.25,
    "vs_usual": {"count": null, "amount": null, "rejection_rate": null},
    "period": {"from": "2026-03-24", "to": "2026-03-29"}
  },
  "weekday_profile": [
    {"weekday": 0, "avg_count": null, "avg_amount": null, "avg_rejection_rate": null, "n_days": 0}
  ],
  "channels": [
    {"channel": "pos", "count": 8, "amount": 13700.0, "rejection_rate": 0.25, "share": 1.0}
  ],
  "segment": null
}
```
*Notes:* `weekday_profile` always contains 7 entries (`0` = Monday through `6` = Sunday), computed across non-zero days. Returns `404` if merchant does not exist.

---

### `GET /api/merchants/{id}/series`
Returns the daily metric series for a merchant with index-aligned reference arrays.

**Path Parameters:**
- `id` (`string`): Merchant ID.

**Query Parameters:**
- `metric` (`string`, default `"count"`): Allowed: `count | amount | rejection_rate`.
- `from` (`string`, optional): Start date (`YYYY-MM-DD`).
- `to` (`string`, optional): End date (`YYYY-MM-DD`).

**Example Response (`200 OK`):**
```json
{
  "merchant_id": "M_01",
  "metric": "count",
  "points": [
    {"date": "2026-03-24", "value": 2},
    {"date": "2026-03-25", "value": 2}
  ],
  "expected": [null, null],
  "lower": [null, null],
  "upper": [null, null],
  "anomalies": [
    {"date": "2026-03-25", "anomaly_id": 1, "level": "Medium", "score": 0.95}
  ]
}
```

---

### `GET /api/transactions`
Returns paginated transactions ordered by `ts DESC, tx_id DESC` along with full-filter summary metrics.

**Query Parameters:**
- Common filters (`from`, `to`, `merchant`, `category`, `channel`).
- `status` (`string`, optional): Allowed: `success | rejected | cancelled | other`.
- `page` (`integer`, default `1`, min `1`).
- `page_size` (`integer`, default `50`, min `1`, max `200`).

**Example Response (`200 OK`):**
```json
{
  "items": [
    {
      "ts": "2026-03-29 13:00:00",
      "date": "2026-03-29",
      "merchant_id": "M_03",
      "category": "retail",
      "channel": "ecom",
      "status_group": "rejected",
      "amount": 700.0,
      "is_refund": false
    }
  ],
  "total": 18,
  "page": 1,
  "page_size": 50,
  "summary": {
    "count": 18,
    "amount": 26300.0,
    "rejection_rate": 0.2222
  }
}
```

---

### `GET /api/transactions/export`
Streams filtered transactions as a downloadable CSV (`text/csv`, `Content-Disposition: attachment; filename=transactions.csv`).

**Query Parameters:** Same filters as `GET /api/transactions` (without `page` or `page_size`).

**Headers:**
- `X-Truncated: true` if matching rows exceed `100,000`.

**CSV Columns:** `ts,date,merchant_id,category,channel,status_group,amount,is_refund`

---

### `GET /api/config`
Returns parsed JSON configuration values and descriptions.

**Parameters:** None.

**Example Response (`200 OK`):**
```json
{
  "threshold": null,
  "bands": {
    "critical_score": 0.85,
    "critical_impact_top_pct": 10
  },
  "costs": {
    "review_cost_dzd": 1500
  },
  "all": {
    "cluster_min_size": {
      "value": 5,
      "description": "Minimum cluster size for HDBSCAN anomaly grouping"
    }
  }
}
```

### `GET /api/anomalies`
Returns a paginated list of anomalies with filtering, severity sorting, and parent incident status.

**Parameters:**
- `from`, `to`, `merchant`, `category`, `channel` (Standard filters)
- `type`: Optional anomaly type filter (`sudden_drop`, `surge`, `rejection_rise`, `interruption`, `atypical`, `gradual_decline`)
- `level`: Optional level filter (`Critical`, `High`, `Medium`, `Low`)
- `min_score`: Optional float threshold (`0.0` to `1.0`)
- `status`: Optional parent incident effective status filter (`Active`, `Acknowledged`, `Recovering`, `Resolved`, `Dismissed`)
- `cluster`: Optional integer cluster ID
- `day_type`: Optional day type filter (`working`, `friday`, `saturday`, `holiday`)
- `holiday_window`: Optional boolean filter for holiday proximity
- `include_watch`: Boolean (default `false`); when false, returns only flagged anomalies (`is_flagged = 1`)
- `sort`: `date` (default), `score`, `impact`, `level`
- `order`: `desc` (default), `asc`
- `limit`: int in `[1, 200]` (default `50`)
- `offset`: int `>= 0` (default `0`)

**Example Response (`200 OK`):**
```json
{
  "items": [
    {
      "id": "a_0001",
      "merchant_id": "M_01",
      "category": "retail",
      "date": "2026-03-25",
      "type": "sudden_drop",
      "level": "High",
      "score": 0.95,
      "indicator": "transaction_count",
      "observed": 2.0,
      "expected": 5.0,
      "change_pct": -0.6,
      "impact_dzd": 12500.0,
      "impact_txn": 3,
      "confidence": "high",
      "is_flagged": true,
      "incident_id": "i_001",
      "status": "Active",
      "cluster_id": null,
      "day_type": "working",
      "holiday_window": false
    }
  ],
  "total": 1
}
```

### `GET /api/holiday-effect`
Returns weekday-matched holiday effect summary (`holiday_data` or `weekend_proxy`), rates, amplification, and limitation note for `network` or a specific `merchant`.
**Parameters:** `scope` (`network` | `merchant`, default `network`), `id` (merchant ID, required when `scope=merchant`, `422` if passed with `scope=network`, `404` if unknown merchant).

**Example Response (`200 OK`):**
```json
{
  "scope": "network",
  "merchant_id": null,
  "effect": 0.985,
  "normal_median": 1.0,
  "holiday_median": 0.985,
  "anomaly_rate_normal": 0.0165,
  "anomaly_rate_holiday": 0.0227,
  "amplification": 1.3758,
  "data_source": "holiday_data",
  "note": "Based on 176 holiday-window days and 1380 weekday-matched normal days..."
}
```

### `GET /api/anomalies/{id}`
Returns full anomaly detail, context, factor attribution, and playbook guidance. Public ID format: `a_0001`. Note: `factors` items from the AI export use the shape `{label, text, observed, expected, times_normal_limit}` and are passed through unchanged.
`cluster` is `null` when no assignment exists; otherwise it contains `id`, `name`, `size`, `share`, `holiday_lift`, `silhouette`, `ari`, `low_quality`, `small_cluster`, and `is_outlier`.

### `GET /api/anomalies/{id}/evidence`
Returns aggregate evidence drawer metrics (observed vs baseline windows, counts, amounts, rates, channel breakdown, and category peer comparison).

### `GET /api/clusters`
Returns the persisted anomaly-cluster summaries.

**Example Response (`200 OK`):**
```json
{
  "items": [
    {
      "id": 1,
      "name": "High amount impact, surge pattern",
      "size": 8,
      "share": 0.1818,
      "holiday_lift": 1.5,
      "silhouette": 0.42,
      "ari": 0.91,
      "low_quality": false,
      "small_cluster": false
    }
  ],
  "total": 1
}
```

`holiday_lift` is `null` when the overall holiday-related anomaly share is zero. `low_quality` is true when silhouette is below `0.25`, stability ARI is below `0.5`, or either metric is unavailable. `small_cluster` is true for fewer than 3 members.

### `GET /api/clusters/{id}`
Returns one cluster with its defining standardized feature means and member anomaly IDs. Public anomaly IDs use the `a_0001` format.

**Additional fields:**
```json
{
  "defining_features": [
    {
      "feature": "impact_dzd",
      "cluster_mean": 1.2,
      "global_mean": 0.0,
      "difference": 1.2
    }
  ],
  "member_anomaly_ids": ["a_0001", "a_0002"],
  "outlier_anomaly_ids": []
}
```

Returns `404 Not Found` for an unknown cluster ID.

### `GET /api/incidents`
Returns prioritized incidents as of a specified date with global rank preservation across filters. Public ID format: `i_001`.

**Parameters:**
- `date`: Optional as-of date for historical replay (`YYYY-MM-DD`). Re-ranks incidents and computes auto-status as of that date. Operator overlays are not back-applied to past dates.
- `level`, `type`, `status`, `merchant`, `from`, `to`, `min_score`, `cluster`, `day_type`, `holiday_window`, `include_low`, `active_only`, `limit`, `offset`.

### `GET /api/incidents/{id}`
Returns full incident dossier including stepper, recovery duration, member anomalies, diagnosis, priority components, and audit timeline.

### `POST /api/incidents/{id}/status`
Applies an operator status transition (`Active`, `Acknowledged`, `Dismissed`). Dismissal requires a non-empty `note`. `Recovering` and `Resolved` are set automatically by the engine.

### `GET /api/summary`
Returns executive summary banner with deterministic English narrative text, network status chip (`Stable` | `Watch` | `Disrupted`), active incident counts by severity, money at risk, network health score/change, and a nullable `holiday` object (`{in_window, name, distance}`) for `data_as_of`.

### `GET /api/calendar`
Returns calendar days with holiday context and daily flagged anomaly counts and impact.
**Parameters:** `from` (`YYYY-MM-DD`, optional), `to` (`YYYY-MM-DD`, optional).

**Example Response (`200 OK`, trimmed):**
```json
{
  "days": [
    {
      "date": "2026-11-01",
      "day_type": "holiday",
      "holiday_name": "Revolution Anniversary (Fête de la Révolution)",
      "holiday_window": true,
      "anomaly_count": 1,
      "impact_dzd": 12500.0
    }
  ],
  "total": 1
}
```

### `GET /api/holiday-effect`
Returns weekday-matched holiday effect summary (`holiday_data` or `weekend_proxy`), rates, amplification, and limitation note for `network` or a specific `merchant`.
**Parameters:** `scope` (`network` | `merchant`, default `network`), `id` (merchant ID, required when `scope=merchant`, `422` if passed with `scope=network`, `404` if unknown merchant).

**Example Response (`200 OK`):**
```json
{
  "scope": "network",
  "merchant_id": null,
  "effect": 0.985,
  "normal_median": 1.0,
  "holiday_median": 0.985,
  "anomaly_rate_normal": 0.0165,
  "anomaly_rate_holiday": 0.0227,
  "amplification": 1.3758,
  "data_source": "holiday_data",
  "note": "Based on 176 holiday-window days and 1380 weekday-matched normal days..."
}
```

### `GET /api/export/anomalies.csv`
Streams filtered anomalies directly as a 17-column CSV file with public IDs (capped at 100,000 rows).

### `GET /api/forecast`
Returns trailing zero-filled history (`history_days` in `[7, 90]`, default `28`, ending at `data_as_of`), 7-day forecast (`date > data_as_of`, newest `generated_at`, labeled `"estimate"`), `look_ahead` alerts (`rejection_rate` returns `[]`), and `eval_results` backtest payload (or `null`).
**Parameters:** `scope` (`network` | `merchant`), `merchant` (required if `scope=merchant`, 404 if unknown, 422 if passed with `scope=network`), `metric` (`txn_count` | `amount` | `rejection_rate`), `history_days` (`7..90`).

### `GET /api/forecast/alerts` *(Extension for Page P8)*
Returns upcoming `look_ahead` watch-list alerts sorted by `date`, `alert_level` (`likely` first), and matching probability descending.
**Parameters:** `days` (`1..14`, default `7`), `alert` (`expected_drop` | `capacity_peak`), `alert_level` (`watch` | `likely`), `scope` (`network` | `merchant`), `include_low_history` (default `false`), `limit` (`1..500`), `offset`.

### `GET /api/replay`
Returns historical network health, active incidents (without operator overlays on past dates), worst-first `merchant_states`, `alerts_fired`, `detector_trained_through`, and `in_sample` (`date <= detector_trained_through`).
**Parameters:** `date` (required `YYYY-MM-DD`, must be within `[MIN(merchant_health_daily.date), data_as_of]`, otherwise `422`).

### `GET /api/replay/days`
Returns per-day slider markers (`date`, `active_incidents`, `alerts_fired`, `network_health`) computed in a single pass across `[from, to]`.

### `POST /api/notify-draft`
Generates a localized (`fr` | `en`) draft for `merchant` or `acquiring_bank` using computed values and estimate-only impact wording, and logs one `notify_draft` row in `status_events` without modifying `incidents.status`.
**Body:** `{"anomaly_id": "a_0001", "recipient": "merchant" | "acquiring_bank", "language": "fr" | "en"}`.

### `GET /api/evaluation`
Returns database-derived `cleaning_log` quality cards + `not_available` rules, unchanged AI report payloads (`metrics`, `alternative`, `blind_spots`, `backtest`, `look_ahead`, `clustering`, `signals`), held-out precision-recall points when `pr_curve.csv` has been generated and loaded, `config` confirmations, and `missing` items. The curve's `chosen` series is the default OCSVM model; `rejected` is the rules baseline. Episode precision remains unavailable until the pipeline exports it.

**Example Response (`200 OK`, trimmed):**
```json
{
  "quality": {
    "cards": [
      {"rule_id": "CLN-01", "action": "keep", "rows_affected": 33161},
      {"rule_id": "CLN-09", "action": "drop", "rows_affected": 211},
      {"rule_id": "CLN-10", "action": "normalise", "rows_affected": 667}
    ],
    "not_available": []
  },
  "metrics": {"source_files": ["model_validation.csv"], "tables": {}},
  "pr_curve": {
    "chosen": [{"recall": 0.0, "precision": 1.0}, {"recall": 1.0, "precision": 0.0164021164021164}],
    "rejected": [{"recall": 0.0, "precision": 1.0}, {"recall": 1.0, "precision": 0.0164021164021164}]
  },
  "missing": ["episode_precision"],
  "generated_from": "docs/reports"
}
```

### `POST /api/chat`
Answers one operational question using the same backend service functions as the dashboard.

**Body:**
```json
{
  "question": "What is the top incident today?",
  "language": "en"
}
```
`question` is required and must contain 1–500 non-whitespace characters. `language` is optional: `fr`, `en`, or `auto`; when omitted or `auto`, the question is used to detect the language.

**Example Response (`200 OK`):**
```json
{
  "answer": "No incidents matched that selection.",
  "evidence": [
    {"source": "/api/incidents", "fields": {"items": [], "total": 0, "shown": 0, "as_of": null}}
  ],
  "refused": false,
  "intent": "get_top_incidents",
  "language": "en",
  "suggestions": []
}
```

Unsupported intents (`compare_merchants`, `get_clusters`, `get_segment`) receive a polite “not available yet” answer without evidence or invented results. Safety refusals return `refused: true` and no evidence.

**Refusal example:**
```json
{
  "answer": "This platform reports operational anomalies only.",
  "evidence": [],
  "refused": true,
  "intent": "refusal_blocked_term",
  "language": "en",
  "suggestions": []
}
```

Supported intents: `get_top_incidents`, `explain_anomaly`, `get_merchant_status`, `total_impact`, `get_network_status`, `get_channel_stats`, `list_anomalies`, `what_changed`, `forecast_summary`, and `get_holiday_effect`.

### `GET /api/chat/suggestions`
Returns static example questions for `language=en|fr`.

**Example Response (`200 OK`):**
```json
{"suggestions": ["Quel est l'incident principal aujourd'hui ?", "..."]}
```

---

## 5. Compare

The Compare page is backed by persisted daily aggregates and anomaly assignments. No transaction-level fields are returned.

### `GET /api/compare/options`

Returns merchant IDs, categories, persisted cluster IDs and names, and the available date bounds.

### `GET /api/compare/peers?merchant={merchant_id}`

Returns up to three other merchants with a health score of at least 80, preferring the selected merchant's category. Unknown merchants return `404`.

### `GET /api/compare`

Query parameters:

- `mode`: `merchant`, `category`, `cluster`, or `period`.
- `a`, `b`: the selected merchant/category/cluster IDs; for `period`, each is `YYYY-MM-DD_YYYY-MM-DD`.
- `m`: optional merchant ID for period comparisons, or `all` (default).

### `GET /api/compare/periods`

Equivalent period endpoint using explicit `from_a`, `to_a`, `from_b`, `to_b`, and optional `merchant` query parameters.

Responses provide daily or weekly series, KPI values, date arrays, holiday dates, dynamic channel mixes, weekday-by-six-hour profiles when `merchant_hour` data exists, anomaly records, shared anomaly dates, and structured insights. Period bounds outside the loaded date range and unknown selections return `422` and `404`, respectively. Empty databases return `not_enough_history`.

Statistical results are exploratory, not causal. Each side needs at least seven observations to render a comparison or calculate a test. Testable KPIs use a two-sided Mann–Whitney U test with alpha `0.05`; exact permutation probabilities are used when there are at most 100,000 assignments, otherwise a tie-corrected normal approximation with continuity correction is used. P-values are Bonferroni-adjusted across testable KPIs, and effect size is Cliff's delta. The channel-mix insight is descriptive and is shown only for differences of at least 10 percentage points; it has no p-value.

## 6. Planned Endpoints (Not Implemented)

Blocked on upstream modeling and interactive capabilities:

- `GET /api/anomalies/{id}/similar` — Nearest-neighbor anomalous days.
- `GET /api/inventory` — Merchant behavioral segments and data coverage inventory (`segments`, `coverage`).
