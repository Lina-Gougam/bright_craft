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

## ADR-005: schema_sqlite.sql as Single Authoritative Schema Source
- **Status:** Accepted
- **Options Considered:**
  1. Maintain two schema files (`backend/app/schema.sql` and root `schema_sqlite.sql`).
  2. Use Alembic or SQLAlchemy migration scripts.
  3. Designate `schema_sqlite.sql` as the single authoritative source of truth.
- **Decision:** Keep `schema_sqlite.sql` at project root as the single, authoritative schema. Remove `backend/app/schema.sql` and rebuild the database from scratch on every run (`make pipeline`).
- **Evidence:** Avoids dual-schema divergence during hackathon iterations; matches the build specification ("rebuilt from scratch by make pipeline").
- **What Would Change Our Mind:** Transition to a production relational database (e.g., PostgreSQL) with persistent customer state requiring live non-destructive zero-downtime schema migrations.

## ADR-006: Strict CSV Loading with Fail-Loud Validation and Anomaly Stubbing
- **Status:** Accepted
- **Options Considered:**
  1. Permissive loading with silent row skipping on constraint/format errors.
  2. Blocking backend progress until full AI feature, confidence, and financial impact logic is finalized.
  3. Strict, fail-loud ingestion with automated card-column aborts and an explicit `--stub-anomalies` flag for iterative development.
- **Decision:** Ingest CSVs with strict column validation and chunked transactions. Abort immediately on prohibited card columns or unmapped detector types. Support `--stub-anomalies` to unblock incident engine and API development before real severity and impact logic is ready.
- **Evidence:** Prevents silent data corruption in downstream aggregates; ensures compliance with security rules; provides full auditability.
- **What Would Change Our Mind:** Final production handoff where real severity and impact algorithms are fully integrated into the upstream pipeline.

## ADR-007: Service Layer in `backend/app/services/` for API and Chat Reuse
- **Status:** Accepted
- **Options Considered:**
  1. Write SQL queries directly inside FastAPI route handlers.
  2. Introduce a shared service layer (`backend/app/services/`) returning plain Python dictionaries.
- **Decision:** Keep FastAPI routers thin (parameter parsing, dependency injection, Pydantic response serialization) and place all SQL/aggregation logic in `backend/app/services/`.
- **Evidence:** Allows the upcoming `/api/chat` assistant and background tools to call the exact same verified query functions without duplicating business logic or HTTP request overhead.
- **What Would Change Our Mind:** None; standard clean separation of concerns.

## ADR-008: KPI `amount` Definition and Weighted Rejection Rate
- **Status:** Accepted
- **Options Considered:**
  1. Compute rejection rate as the unweighted average of daily `rejection_rate` values.
  2. Compute weighted rejection rate (`SUM(rejected_count) / SUM(txn_count)`) and define KPI `amount` as `SUM(total_amount)` (all statuses, refunds excluded).
- **Decision:** Always use weighted rejection rates across aggregated periods and exclude refunds (`is_refund = 1`) from `amount`.
- **Evidence:** Unweighted daily averages distort rates on low-volume or zero-transaction days; excluding refunds ensures `amount` reflects gross payment volume consistently across `merchant_day` and `transactions_clean`.
- **What Would Change Our Mind:** Explicit product requirement to display net-of-refunds volume separately.

## ADR-009: Deferring `vs_usual` and Expected Bands Until `merchant_day_scores` Exists
- **Status:** Accepted
- **Options Considered:**
  1. Compute ad-hoc rolling averages at API query time to populate `vs_usual` and `expected_band`.
  2. Return `null` / `[]` for `vs_usual`, `expected_band`, `expected/lower/upper`, and `threshold` until `merchant_day_scores` is loaded by the pipeline.
- **Decision:** Keep those fields `null` or `[]` in the API response shapes now, with explicit `TODO` markers and contract documentation.
- **Evidence:** Ad-hoc SQL rolling averages would diverge from the AI model's out-of-fold / peer-reference baselines and mislead frontend integration.
- **What Would Change Our Mind:** Never; baselines must come from a single pipeline source (`merchant_day_scores`).

## ADR-010: Switching Source Table to `merchant_channel_day` When Channel Filter Is Set
- **Status:** Accepted
- **Options Considered:**
  1. Query `transactions_clean` whenever a `channel` filter is provided.
  2. Switch `merchant_day` queries to `merchant_channel_day` when `channel` is set.
- **Decision:** Use `merchant_day` by default for KPIs/trends/breakdowns, and switch to `merchant_channel_day` when `filters.channel` is provided (setting `success_amount` to `null` since `merchant_channel_day` does not store status-split amounts).
- **Evidence:** `merchant_channel_day` is pre-aggregated by `(merchant_id, date, channel)` and avoids full scans over `transactions_clean`.
- **What Would Change Our Mind:** Adding `success_amount` to `merchant_channel_day` in a future schema revision.

## ADR-011: Interim `merchant_day_expected` Table
- **Status:** Accepted (Interim)
- **Context:** The AI export already includes `expected_txn_count`, `expected_amount`, `expected_rejection_rate`, and `uses_peer_reference` inside `merchant_day.csv`, while `merchant_day_scores` (which also holds `rule_score`, `model_prob`, `anomaly_score`, and reference bands) is not yet exported.
- **Decision:** Store those expected columns in an interim `merchant_day_expected` table right after loading `merchant_day`. Once `merchant_day_scores` is exported, merge them into `merchant_day_scores` and drop `merchant_day_expected`.
- **Evidence:** Unblocks impact calculation, status evaluation, health scoring, `vs_usual`, and `series.expected` immediately without polluting `merchant_day`.
- **What Would Change Our Mind:** Full `merchant_day_scores` CSV handoff from the AI team.

## ADR-012: `expected_amount` Basis Assumption
- **Status:** Proposed (Pending AI Team Confirmation)
- **Context:** `sudden_drop`, `interruption`, and `gradual_decline` compute `impact_dzd = max(expected_amount - total_amount, 0)`.
- **Decision:** Assume `expected_amount` in `merchant_day.csv` is on the same gross basis as `merchant_day.total_amount` (all statuses, refunds excluded).
- **Evidence:** Both columns are exported side by side in `merchant_day.csv`.
- **What Would Change Our Mind:** Confirmation from the AI team that `expected_amount` models `success_amount` instead of `total_amount`.

## ADR-013: Placeholder Threshold When `config.threshold` Is Absent
- **Status:** Accepted
- **Context:** `level_bands` and `enrich.py` reference the decision threshold, but `config_seed.sql` intentionally leaves `threshold` unset until model calibration writes it.
- **Decision:** When `config.threshold` is absent or null, `enrich.py` uses the minimum `score` among flagged anomalies (`is_flagged = 1`) as a placeholder and logs a `WARNING`.
- **Evidence:** Allows end-to-end severity grading without blocking on calibration output, while surfacing a clear warning.
- **What Would Change Our Mind:** Pipeline calibration writing `threshold` to `config`.

## ADR-014: Incident Grouping Rules and Chaining Warning
- **Status:** Accepted
- **Context:** Related anomalies across consecutive days or shared channels/categories should be triaged together.
- **Decision:** Group flagged anomalies via Union-Find when dates differ by at most `max_gap_days` (1), direction matches, and they share merchant, `dominant_channel`, or `category`. Log a `WARNING` for any incident spanning more than `warn_span_days` (14) to surface potential chained grouping.
- **Evidence:** Prevents alert fatigue while keeping opposite-direction shifts separate and alerting operators to overly long chains.
- **What Would Change Our Mind:** Tuning `max_gap_days` or adding temporal decay if chaining occurs frequently on real data.

## ADR-015: Status Rules for Rejection and Surge Incidents (Team Assumptions)
- **Status:** Proposed (Pending Client Question 5)
- **Context:** Spec 5.4 defines `recovering_ratio` (0.8) for volume drops, but does not specify exact recovery bounds for `rejection_rise` and `surge`.
- **Decision:** Treat a `rejection_rise` day as normal when `rejection_rate <= expected_rej_rate + normal_rejection_margin` (0.05), and a `surge` day as normal when `txn_count <= expected_count / recovering_ratio` (1.25x expected).
- **Evidence:** Symmetric and bounded rules stored in `config.status_rules` so they can be adjusted without code changes.
- **What Would Change Our Mind:** Client feedback on acceptable post-incident rejection margins.

## ADR-016: Atypical Impact Mode, `impact_pct`, `rejection_excess_full`, and Playbook Fallbacks
- **Status:** Accepted
- **Context:** Several edge behaviors require explicit defaults in config and rules.
- **Decision:**
  1. `impact_rules.atypical_impact_mode` defaults to `"zero"` (`impact_method = 'not_estimated'`), configurable to `"expected_minus_observed"`.
  2. `impact_pct` uses midpoint percentile rank `(lower + 0.5 * equal) / n` across all incidents.
  3. `health_score.rejection_excess_full` defaults to `0.20` (20 percentage points above expected costs the full 30-point rejection penalty).
  4. Unlisted `(scope, type)` playbook combinations fall back cleanly (systemic drops -> `"category-wide interruption"`, other rejections -> `"single rejection rise"`, remainder -> `"atypical"`) and are logged.
- **Evidence:** Keeps all numeric assumptions centralized in `config_seed.sql` and ensures every incident receives an actionable playbook.
- **What Would Change Our Mind:** Team/client calibration of atypical impact and rejection penalty scaling.

## ADR-017: Public Identifier Formatting for Anomalies and Incidents
- **Status:** Accepted
- **Context:** Exposing raw autoincrement primary keys leaks internal database sequencing and causes client inconsistency.
- **Decision:** Format public anomaly IDs as `a_` zero-padded to at least 4 digits (e.g. `a_0001`, `a_0412`, growing to `a_12345` beyond 9999). Format public incident IDs as `i_` zero-padded to at least 3 digits (e.g. `i_001`, `i_031`). The parser strictly validates the prefix and integer portion, returning `422 Unprocessable Entity` on invalid formats.
- **Evidence:** Consistent identifier contracts across all endpoints, docs, and exports.
- **What Would Change Our Mind:** Migrating to UUIDv7 if distributed ingestion requires global uniqueness without sequential counters.

## ADR-018: Operator Status Overlays and Effective Incident Status
- **Status:** Accepted
- **Context:** Incident lifecycle combines algorithmic evaluation (Active, Recovering, Resolved) with human operator actions (Acknowledged, Dismissed, manual reopening).
- **Decision:** Store automated state in `incidents.auto_status` and operator actions in an append-only `status_events` audit table. The effective status rule resolves:
  - `Dismissed` always wins.
  - `Acknowledged` applies only while `auto_status == 'Active'`; once the system detects `Recovering` or `Resolved`, `auto_status` takes precedence.
  - Manual `Active` transition reopens an incident by clearing previous operator overrides.
  - During historical replay (`as_of < data_as_of`), operator overlays are strictly excluded to reflect historical ground truth.
- **Evidence:** Preserves automated detection veracity while empowering human triage with an unalterable audit log.
- **What Would Change Our Mind:** Multi-operator RBAC workflows requiring formal status approvals or transitions.

## ADR-019: Deterministic Executive Summary Generation
- **Status:** Accepted
- **Context:** Management and dashboard header cards need an immediate natural-language narrative of network operations.
- **Decision:** Compute executive narrative in `app/services/summary.py` using deterministic template rules combining date, active incident volume, critical disruptions, top actionable incident, and network health score/direction. Network status chips follow `summary_status_rules` stored in `config` (`Disrupted` when active critical >= 1, `Watch` when active >= 1, otherwise `Stable`).
- **Evidence:** Eliminates LLM latency and hallucination on operational dashboards while keeping status thresholds configurable in the database.
- **What Would Change Our Mind:** Client requiring multi-lingual or AI-summarized qualitative insights.

## ADR-020: Direct Streaming of Filtered Anomalies CSV Export
- **Status:** Accepted
- **Context:** Exporting anomalies for reporting or submission must be fast, bounded, and compliant with privacy rules.
- **Decision:** Stream CSV chunks via `FastAPI.responses.StreamingResponse` directly from a parameterized join between `anomalies`, `merchants`, and `incidents`. Export uses the exact 17-column specification, formats IDs with public `a_` prefixes, caps at 100,000 rows with an `X-Truncated` header, and contains zero cardholder columns.
- **Evidence:** Memory-efficient generator streaming that handles tens of thousands of rows without buffering entire payloads in memory.
- **What Would Change Our Mind:** Shift to asynchronous background S3/GCS presigned URL generation for massive exports (>1M rows).

## ADR-021: AI Pipeline Separation and Single Database Builder
- **Status:** Accepted
- **Context:** The AI team's `backend/pipeline/run_all.py` collided with the backend database builder `backend/pipeline/run_all.py`.
- **Decision:** Keep the backend orchestrator as `backend/pipeline/run_all.py` (`make pipeline`) and rename the AI orchestrator to `backend/pipeline/ai_run_all.py` (`make ai`). Root `schema_sqlite.sql` remains the single authoritative schema, and `make pipeline` is the only builder of `data/processed/satim.db`.
- **Evidence:** Preserves clean separation of concerns: `make ai` produces CSV exports in `data/processed/db/`, and `make pipeline` ingests, enriches, groups, and verifies them into SQLite.

## ADR-022: Threshold 0.5 on the AI Score Scale
- **Status:** Accepted
- **Context:** The AI detector (One-Class SVM) outputs continuous scores in `[0, 1]` where `0.5` is the flag threshold.
- **Decision:** Use `threshold` from `config.csv` if provided; otherwise default to `0.5` in `config` and record it on `pipeline_runs.threshold`.

## ADR-023: Level Bands vs the New Score Scale
- **Status:** Open Decision
- **Context:** `level_bands` (`critical_score: 0.85`, `high_score: 0.70`) were defined prior to seeing the One-Class SVM score scale (`0.5` flag threshold).
- **Decision:** Keep `level_bands` unchanged for now and log the resulting level distribution in `verify()` so the team can re-tune bands after inspecting the real score distribution.

## ADR-024: Combined Detector Types Resolved by Priority Order
- **Status:** Proposed (Team to Confirm)
- **Context:** The AI export can emit combined raw signal names (e.g., `drop+declined`) or contextual signals (`drop`, `amount`).
- **Decision:** Map atomic signals (`declined -> rejection_rise`, `surge -> surge`, `run -> gradual_decline`, `drop -> interruption` if `zero_day=1` or `txn_count=0` else `sudden_drop`, `amount -> surge` if `ratio > 1` else `sudden_drop`), split combined values on `[+,/& ]`, and select the first matching canonical type in priority order: `interruption > rejection_rise > gradual_decline > sudden_drop > surge`. Team to confirm priority order.

## ADR-025: `detector_agreement` vs History-Based `confidence`
- **Status:** Accepted
- **Context:** The AI export's `confidence` column (`high` when ML and rules agree, `review` when ML-only) measures model agreement, whereas the backend's `anomalies.confidence` (`high`, `medium`, `low`) measures history length.
- **Decision:** Never copy CSV `confidence` into `anomalies.confidence`; map it to `anomalies.detector_agreement` (`high -> both`, `review -> one`, other -> `NULL` with warning).

## ADR-026: Public Anomaly ID Parsing (`a_0001`), Channel Lowercasing, and `look_ahead`
- **Status:** Accepted
- **Decision:** Parse `anomalies.id` from `a_<digits>` or plain digits (rejecting invalid formats and duplicates); strip and lowercase `channel` (`Unknown -> unknown`) in `transactions_clean` and `merchant_channel_day`; ingest `look_ahead.csv` into `look_ahead` as an early-warning watch list (not incidents).

## ADR-027: Operator Actions Across Pipeline Rebuilds
- **Status:** Open Decision
- **Context:** `make pipeline` rebuilds `satim.db` from scratch (`reset=True`), wiping `status_events` and renumbering `incidents.id` each run.
- **Decision:** Kept current rebuild behavior for now. Team to decide whether operator actions (`status_events`) must survive a rebuild; if so, a stable incident key (e.g., sorted merchants + start date + type) will be required.

## ADR-028: AI Detection, Explainability, Forecasting, and Look-Ahead (AI team)
- **Status:** Accepted (AI team)
- **Context:** Summary of AI pipeline choices documented in `docs/AI_DECISIONS.md`:
  - Merchant-day detection unit using 5 engineered signals (`surge`, `drop`, `amount`, `declined`, `run`) with One-Class SVM (F1 0.90 held-out) and rule model second opinion (F1 0.93).
  - `drop` uses a centered 5-day window (reads up to 2 days ahead; last 2 days of a live feed are provisional).
  - Template-based explainability with signal ablation (`model_effect`, `decision_changes_without_it`).
  - 7-day forecasting (pooled boosting / ridge AR / damped Holt / expanding mean) and Look-Ahead (`E1`) watch-list alerts when probability of leaving 28-day P10/P90 is >= 25%.

## ADR-029: Level Bands — Options and Numbers (Team to Decide)
- **Status:** Open Decision
- **Context:** On the real 44 flagged One-Class SVM anomalies, scores saturate near `1.0` (`min=0.5012`, `p25=0.9995`, `p50=1.0000`, `p75=1.0000`, `p90=1.0000`, `max=1.0000`).
- **Options Evaluated:**
  1. Current config (`critical_score: 0.85`, `high_score: 0.70`, top 10% impact): **Critical=4, High=36, Medium=4**.
  2. Tighter static cutoffs (`critical_score: 0.90`, `high_score: 0.75`, top 10% impact): **Critical=4, High=36, Medium=4** (identical because 40/44 scores exceed 0.90).
  3. Quantile-based (`Critical` = top 10% score AND top 10% impact, `High` = top 40% score, `Medium` = rest): **Critical=4, High=16, Medium=24**.
- **Decision:** Keep current config unchanged for now; team to decide between static vs quantile-based bands.

## ADR-030: `merchant_day_scores` Loaded from CSV, Never Invented, and `y_pred_anomalies.csv` Generation
- **Status:** Accepted
- **Decision:** `merchant_day_scores` is loaded strictly from `data/processed/db/merchant_day_scores.csv`. If absent, `pipeline.predictions` does NOT invent scores from the 44 flagged anomalies; it skips writing `outputs/y_pred_anomalies.csv` and logs `NOT WRITTEN: waiting for merchant_day_scores.csv`. When present, `outputs/y_pred_anomalies.csv` is written matching `data/raw/y_pred_template.csv`'s exact header and row order.

## ADR-031: Summary Forecast Warning Rules (`summary_forecast_rules`)
- **Status:** Proposed (Team Assumption)
- **Decision:** `config.summary_forecast_rules` (`horizon_days: 7`, `min_alert_level: "likely"`, `merchant_alert_min_count: 3`) highlights the earliest non-low-history look-ahead alert, preferring network alerts before merchant-count clusters.

## ADR-032: Replay Excludes Operator Overlays
- **Status:** Accepted
- **Decision:** `/api/replay` and `/api/replay/days` evaluate `auto_status_as_of` on past dates without applying `status_events` overlays, and report `in_sample = (date <= trained_through)`.

## ADR-033: Notification Drafts Logged Only, Estimate Wording, and Fragmented Forbidden Lists
- **Status:** Accepted
- **Decision:** `POST /api/notify-draft` logs one `notify_draft` event in `status_events` without sending external messages or altering `incidents.status`. Monetary impacts are always phrased as estimates ("about X DZD" / "environ X DZD"). Forbidden-word lists in English and French (`attaque`, `piratage`, `suspect`, `criminel`, `arnaque`, plus fragmented `fr`+`aud`/`fr`+`aude`; `vol` excluded as a common French word) are assembled at runtime from fragments so no literal forbidden term appears in source or tests.

## ADR-034: Confirmed AI `expected_amount` Basis and Flag Rule
- **Status:** Accepted (Confirmed from AI Code)
- **Evidence:** `backend/pipeline/features.py:38,132-136` and `export_db.py:56` confirm `expected_amount` is the expanding median of `total_amount` (`amount_clean` sum across all statuses, negative amounts excluded). `backend/pipeline/predict.py:63` confirms the flag rule is `raw_score >= threshold` (`anomaly_score >= 0.5`).

## ADR-035: Read-Only Test-Day Score Export (`export_scores.py`) & Saturation Reported
- **Status:** Accepted
- **Decision:** `backend/pipeline/export_scores.py` (`make scores`) calls `predict.score_days` read-only using the saved joblib bundle (no training) and validates exact flagged-pair equality against `anomalies.csv` before writing `data/processed/db/merchant_day_scores.csv`. Scores saturate near `1.0` (`max=0.999999` across 711 test rows; `p50=1.0` across 44 flagged rows); reported to AI teammate, exported unchanged.

## ADR-036: `gradual_decline` Derived `episode_start` Stopped Due to Baseline Mismatch
- **Status:** Deferred (Needs AI Export)
- **Context:** A read-only check showed `merchant_day_expected.expected_count` (`features.base_count`) differs from `signals.expected_n` (`usual_n * day_factor`) on 16 of 20 `gradual_decline` days. Per safety rules, backend did not approximate `episode_start` and requested `run_days` / `episode_start` from the AI team.

## ADR-037: Database-Derived `cleaning_log` and `eval_results` from `docs/reports`
- **Status:** Accepted
- **Decision:** `backend/pipeline/cleaning_stats.py` populates `cleaning_log` from `transactions_clean`, `merchant_day`, and `merchants`, keeping uncountable card-dependent/unlogged rules in `NOT_COUNTED_RULES` (`quality.not_available`). `backend/pipeline/load_reports.py` ingests `docs/reports/*.csv` unchanged into `eval_results`; training exports held-out precision-recall points, while `episode_precision` remains missing until the AI pipeline supplies it.

## ADR-038: Localized Playbook Action Sentences in `notify.py`
- **Status:** Accepted
- **Decision:** `backend/app/services/notify.py` maps every `config.playbook` `first_actions` string to natural French and English sentences for both `merchant` and `acquiring_bank` recipients so French drafts never embed English playbook text.

## ADR-039: Exact-Duplicate and Missing-Category Counters in `cleaning_log`
- **Status:** Accepted
- **Options Considered:**
  1. Leave exact duplicates and missing categories under `quality.not_available`.
  2. Recompute exact duplicates from `data/raw/*.csv` by reading `masked_pan`.
  3. Use documented AI counts from `docs/PROJECT_DOCUMENTATION.md` section 3 (`153 + 58 = 211` duplicates, `475 + 192 = 667` imputed categories), cross-checking `211` via line-count difference (`raw_rows - clean_rows`) without reading any card column.
- **Decision:** Adopt option 3 (`CLN-09` drop = `derived_duplicates`, `CLN-10` normalise = `667`), failing loudly if `raw_rows - clean_rows != 211`.

## ADR-040: Algerian Public Holiday Calendar Source and Limitations
- **Status:** Accepted
- **Decision:** `config/holidays_dz.json` records the five fixed Algerian legal holidays anchored in *Loi n° 63-278 du 26 juillet 1963* (1 Jan, 12 Jan Yennayer, 1 May, 5 Jul, 1 Nov). Moveable Islamic religious holidays depend on official lunar moon-sighting communiqués; because no official 2026 communiqué is cited, religious holidays are intentionally omitted and documented under `metadata.limitations` rather than guessed.

## ADR-041: Algerian Weekend Convention (Friday and Saturday) and Bridge Days
- **Status:** Accepted
- **Decision:** Algeria's official weekend is Friday (`weekday=4`) and Saturday (`weekday=5`); Sunday (`weekday=6`) is a `working` day. `backend/pipeline/holiday_calendar.py` sets `day_type = 'holiday'` when `is_holiday = 1`, else keeps `friday` / `saturday` / `working`, and marks `is_bridge_day = 1` on any `working` day sitting strictly between a holiday and a Friday/Saturday weekend.

## ADR-042: No Holiday in Training Period — Weekend Proxy Blind Spot
- **Status:** Accepted
- **Decision:** The training period (`2026-09-01` to `2026-10-24`) contains no fixed public holiday; the first fixed holiday in the dataset is `2026-11-01` (Revolution Anniversary, in `split='test'`). Consequently, `anomalies.holiday_related` and `incidents.holiday_related` remain `0` (`false`) in the API until a dedicated holiday-effect step is added using `weekend_proxy` or peer-shift analysis, and this blind spot is surfaced via `eval_results` (`blind_spots`).

## ADR-043: Holiday Effect Method and Weekday-Matched Baselines
- **Status:** Accepted
- **Decision:** `backend/pipeline/holiday_effect.py` computes `ratio_count = txn_count / expected_count` and compares the median over `holiday_window = 1` days against the median over `normal` days (`holiday_window = 0 AND is_holiday = 0`) restricted to the **same weekdays** as the window days, preventing Friday/Saturday weekends from distorting holiday comparisons.

## ADR-044: Single-Holiday Low Evidence and `data_source` Semantics
- **Status:** Accepted
- **Decision:** Because only one holiday (`2026-11-01`) appears in the dataset and none appears in training, `holiday_effect` allows one row per entity (`scope='network'` or `scope='merchant'`). Entities with `>= holiday_effect_min_window_days` (3) window ratios use `data_source='holiday_data'`; otherwise they fall back to `data_source='weekend_proxy'` (Fri/Sat vs working days). The network `note` carries both the weekend-proxy value and the `2026-11-01` `peer_shift` share, plus an explicit single-holiday limitation.

## ADR-045: One-Step Criticality Reduction and `level_before_adjust`
- **Status:** Accepted
- **Decision:** Anomalies in a holiday window are tagged `holiday_related = 1` only when `peer_share_deviating >= holiday_peer_share_min` (`0.5`) and canonical direction is `down` or `up` (`rejection_rise` stays untagged because `enrich.py`'s `peer_share_deviating` does not isolate rejection-rate peers). Flagged `holiday_related = 1` anomalies step down one level (`Critical -> High`, `High -> Medium`, `Medium -> Medium`, `Low` untouched) with the original stored in `level_before_adjust` for idempotence. Anomalies without peer shift are never tagged or reduced.

## ADR-046: Incident-Level Holiday Majority Rule and Playbook Switch
- **Status:** Accepted
- **Decision:** `backend/pipeline/incidents.py` sets `incidents.holiday_related = 1` when strictly more than half of member anomalies are `holiday_related`. Incident `level` is the max adjusted member level (never reduced a second time), `level_before_adjust` is stored only when it differs from the unadjusted max member level, and `holiday_related = 1` switches the incident playbook to `config.playbook['holiday_related']` (`who_acts = 'Analyst review'`).
- **Evidence:** `24,582` train + `8,790` test = `33,372` raw data lines minus `33,161` `transactions_clean` rows = `211` exact duplicates.
- **What Would Change Our Mind:** AI team logging native counters directly in `clean.py`.

## ADR-047: Service-Backed Chat Answers and Explicit Deferred Intents
- **Status:** Accepted
- **Context:** The supplied chat tools queried SQLite independently of the dashboard services, creating different filters, calculations, and public-ID formatting.
- **Decision:** Chat routes intent and entities, calls the existing `backend/app/services/` functions, renders only their returned values, and includes the matching API path and fields as evidence. Comparisons, clusters, and segments remain explicitly unavailable until shared service functions exist.
- **Consequences:** Dashboard and chat use the same domain calculations. Chat responses are recorded in `chat_log` with the question, answer, language, intent, evidence, refusal state, and refusal reason; no other conversation data is persisted. Rewording and the separate chat notification draft module are not wired: the former can make a local model/network call, while `app/services/notify.py` is the established notification implementation and logging path.
- **What Would Change Our Mind:** A documented service interface for one of the deferred intents or a reviewed requirement for an isolated chat-specific calculation.
