# Backend Readiness Audit

## Scope and method

This is a read-only audit of the backend against the supplied build checklist. The audit started on branch `backend` at `6740e55d1ba2875ec9a4f1928f05073b3867a40c`. The original SQLite database was opened read-only; endpoint and lifecycle probes that write data used a temporary database backup. No pipeline, AI, scoring, training, or prediction-generation command was run. No score, flag, or threshold was changed.

The full backend suite had already completed successfully: `python -m pytest -q` — **171 passed across 39 test files**. This audit additionally ran `make predictions-check` and `make check`; results are recorded below.

## 1. Endpoint coverage

OpenAPI reports **29 registered operations**:

| Area | Registered operations | Audit result |
|---|---|---|
| Health and configuration | `GET /api/health`, `/api/config`, `/api/filters` | Present; health/config requests returned 200. |
| Analytics | `GET /api/kpis`, `/api/trends`, `/api/breakdown` | Present; common date, merchant, category, and channel filters changed results. |
| Merchants | `GET /api/merchants`, `/api/merchants/{merchant_id}`, `/api/merchants/{merchant_id}/series` | Present; unknown merchant returned 404. The detail response puts its health value under `health.score`. |
| Transactions | `GET /api/transactions`, `/api/transactions/export` | Present; base list returned 33,161 rows, and merchant filtering reduced it to 751. |
| Anomalies | `GET /api/anomalies`, `/api/anomalies/{anomaly_id}`, `/api/anomalies/{anomaly_id}/evidence`, `/api/export/anomalies.csv` | Present; unknown anomaly returned 404. |
| Incidents | `GET /api/incidents`, `/api/incidents/{incident_id}`, `POST /api/incidents/{incident_id}/status` | Present; unknown incident returned 404. |
| Dashboard/calendar | `GET /api/summary`, `/api/calendar`, `/api/holiday-effect` | Present; representative requests returned 200. |
| Forecast/replay | `GET /api/forecast`, `/api/forecast/alerts`, `/api/replay`, `/api/replay/days` | Present; replay days returned `items`; an out-of-range replay date returned 422. |
| Evaluation/notification | `GET /api/evaluation`, `POST /api/notify-draft` | Present; all four English/French recipient combinations tested returned 200. |
| Chat | `POST /api/chat`, `GET /api/chat/suggestions` | Present; request validation, safety, output, logging, and bilingual behavior are covered by the passing chat tests. |
| Similar cases | Checklist requests `GET /api/anomalies/{id}/similar` | Missing; probe returned 404. |
| Clusters | Checklist requests cluster list and detail | Both missing; probes returned 404. `anomaly_clusters` contains 0 rows. |
| Inventory | Checklist requests segment and coverage operations | Both missing; probes returned 404. `merchant_segments` contains 0 rows. |
| Comparisons | Checklist requests three comparison operations | All three probes returned 404. The checked-in API contract names only `/api/compare` and `/api/compare/periods`; it does not identify the third path. `compare_cache` contains 0 rows. |

Registered operation groups total 29. All specified missing-operation probes returned 404; the checked-in API contract's planned-endpoint list is not a complete route-by-route description of the supplied checklist.

## 2. Data and feature checks

| Area | Observed evidence | Assessment |
|---|---|---|
| Database population | 26 tables. Main counts: 33,161 cleaned transactions; 2,601 merchant-day rows; 9,470 merchant-channel-day rows; 74 network-day rows; 36 merchants; 44 anomalies; 11 incidents; 777 forecasts; 518 look-ahead rows; 37 holiday-effect rows; 8 evaluation-result groups. Data range: 2026-09-01 through 2026-11-13. | The working database is populated, but it is ignored by Git and is not shipped with a clean checkout. |
| Cleaning | `cleaning_log` has 13 rows. It records 211 exact duplicates and 667 imputed categories; those two figures are documented-source values cross-checked/loaded by backend code, not native counters exported by the AI cleaner. It also records 18 zero-transaction merchant-days and one merchant under the 14-day rule. | Implemented, with the source limitation documented in `docs/AI_REQUESTS.md`. |
| Detection and score exports | 44 anomalies are flagged: 20 gradual declines, 10 rejection rises, 4 sudden drops, and 10 surges. Stored levels: 4 Critical, 36 High, 4 Medium, 0 Low. All 711 `merchant_day_scores` rows are test-split; all `lower_count` and `upper_count` values are null. Config has threshold 0.5 and level bands 0.85/0.70. | The expected-band and training-day score exports remain incomplete. The configured 0.1 new-merchant threshold increase is not referenced by the backend scoring path; only the 14-day rule is used there. |
| Impact and severity | Code in `pipeline/enrich.py` computes loss estimates from expected versus observed values and assigns levels using configured bands and impact rules. A read-only sample check for `a_0024` matched stored impact `35,266.05`; its observed/expected transaction counts were 14/16. | The sample agrees with the implemented formula. No stored values were updated. |
| Incidents and priorities | 11 incidents: 3 Active, 3 Recovering, 5 Resolved; 10 single-merchant and 1 channel-wide. The read-only priority-formula check for `i_001` matched its stored `0.963798`. `incident_rules.py` contains a TODO for cluster actionability; cluster data is empty. | Grouping, priority, and status logic are present. Cluster-based priority contribution is not active. |
| Status lifecycle | On the temporary copy: acknowledge, dismiss, and reopen each returned 200; an operator attempt to set a resolved state returned 422; a transition on an already resolved incident returned 409; dismissal without a note returned 422. | The lifecycle safeguards behaved as expected. The original database was not used for these writes. |
| Merchant/network health and summary | The read-only penalty-component check for `MER-1000` matched health score 98.5. The summary template rebuilt exactly from service output. `i_001` and impact `620,428.29` matched between the incident list and summary. Summary money at risk was `1,270,541.38`; network health was 92.8. | Representative dashboard values are internally consistent. |
| Forecasts | `forecasts.alert IS NOT NULL` count is 0. The usable `look_ahead` expected-drop set contains 91 rows, 23 merchants, and 5 dates; all are `watch`. | The forecast warning source is the populated look-ahead table, not the unfilled forecast alert column. |
| Holiday effect | The calendar has one holiday, 2026-11-01. `holiday_effect` contains 36 `holiday_data` rows and 1 `weekend_proxy` row. All 44 anomalies and all 11 incidents currently have `holiday_related = 0`. | The effect endpoint exists, but conclusions are limited by the single holiday and no current tagged anomalies/incidents. |
| Evaluation, segments, and similar cases | Evaluation returns 13 cleaning cards and 8 report groups. The held-out OCSVM/rules PR curve is generated from validation scores and returned by the endpoint; only `episode_precision` remains missing. `anomaly_clusters`, `merchant_segments`, `signatures`, and `compare_cache` are empty. | The curve and report-based model metrics are populated; episode precision and cluster/segment/similarity/comparison data remain outstanding. |
| Chat and notifications | Chat is service-backed and records `asked_at`, question, language, intent, evidence, answer, refusal, and refusal reason in `chat_log`. On the temporary probe copy, totals after tests were 35 chat rows and 7 status events (4 drafts, 3 status changes). | The chat API is mounted and covered by tests. Notification drafts use the established `app/services/notify.py` route and are logged, not sent. |

## 3. Verification, safety, and reproducibility

| Check | Result | Notes |
|---|---|---|
| Backend test suite | **PASS** — 171 passed in 45.56s | Full suite, no ignore flags; the result predates this documentation-only change. |
| `make predictions-check` | **PASS** — `OK: ...y_pred_anomalies.csv valid (711 rows match y_pred_template.csv).` | The template is under `data/raw/`, not `outputs/`. No predictions were generated. |
| `make check` | **PASS** — `OK: 0 occurrences of forbidden term found across scanned directories.` | No scan findings. |
| Output integrity | **PASS** — SHA-256 `cff0887e65d8ad70cc0621887112dc0ae080e950e8adeee7c7968468068b5ff8` | Matches the previously recorded required hash. No command in this audit regenerated the file. |
| Sensitive-data scan | **PASS** — zero sensitive-name/value hits in probed API payloads; zero sensitive headers in the transaction and anomaly CSV exports | Only response/header metadata and aggregate values were inspected; sensitive payment fields were not read or printed. |
| Filters | **PASS with no-op cases** — examples: trends 74 points to 1 for a single day; anomaly type filter 44 to 20; Critical filter to 4; active anomaly filter to 13; active incidents 11 to 6; merchant transaction filter 33,161 to 751 | `include_watch=true` remained 44 because no additional watch rows are present. |
| Validation and unknown IDs | **PASS** — unknown merchant/anomaly/incident and unknown holiday merchant returned 404; invalid replay date, missing breakdown dimension, invalid chat language, and invalid operator status returned 422 | These are deliberate validation responses, not server errors. |
| Chat restrictions | **PASS in existing tests and response scan** | Bilingual answers, refusal handling, unknown/out-of-range inputs, empty-database behavior, and output safety are covered. The API router does not import `chat.rephrase` or `chat.notify`. `rephrase.py` is off by default (`CHAT_REPHRASE=0`) but contains an opt-in localhost Ollama request; enabling it would add a local network/model call. |
| Setup/data availability | **PARTIAL** | README documents `make setup`, `make run-backend`, and frontend startup. Raw/processed data and outputs are ignored by Git; no clean-checkout dataset download or database seed procedure is documented. `Makefile` has `run-backend`, not a generic `run` target. |

## 4. Documentation and reality

| Document | Difference found | Follow-up |
|---|---|---|
| `docs/API_CONTRACT.md` | The config example says threshold is null; the real config endpoint returns 0.5. The holiday-effect section appears four times. The planned list is less specific than the checklist and does not enumerate all missing operations. | Update examples and consolidate repeated sections when the API contract is next maintained. |
| `docs/DECISIONS.md` | There are 47 ADRs and options/rejected alternatives are recorded, including ADR-005 and ADR-029. ADR-013 describes a missing-threshold fallback while the live config supplies 0.5. ADR-042 says holiday flags remain zero until a dedicated step is added, although that step now exists; the current dataset still has zero flags. | Reconcile historical rationale with current configuration and pipeline state. |
| `docs/ARCHITECTURE.md` | The component list describes detection/analytics services as future work even though the routers and services are implemented. The chat flow and service-backed design are documented. | Refresh the high-level diagram and module inventory. |
| `README.md` | The quick-start commands are present, but the repository tree and feature description still resemble the initial health-only scaffold. No data acquisition procedure is given. | Update the tree and add a reproducible data handoff/seed procedure. |
| UI/build checklist | No full P1–P13 page specification was found in the checked-in documentation; Page P8 appears in forecast documentation. The current React `App.tsx` is a backend-health view, not a multi-page dashboard. | Page-by-page checklist status cannot be certified without the complete UI specification. |
| `docs/AI_REQUESTS.md` | Open items include train-split scores and score bands, watch items, PR curve, episode precision, similarity history, cluster/segment exports, and exact gradual-decline episode dates. | Resolve the listed upstream handoff gaps before claiming full evaluation or advanced-analysis coverage. |

## Remaining work

1. Implement and register similar-case, cluster/detail, inventory, and comparison operations after their service contracts and requested route names are confirmed.
2. Obtain the missing AI exports and confirmations recorded in `docs/AI_REQUESTS.md`; in particular, train-split scores, normal-range bands, PR/episode metrics, and exact gradual-decline episode metadata.
3. Decide whether the configured new-merchant threshold increase should be applied in a shared scoring path; it is currently configured but not consumed by backend scoring code.
4. Provide a versioned or reproducible clean-checkout source for the raw/processed datasets and SQLite database.
5. Reconcile documentation discrepancies and obtain the complete UI checklist before marking page-level requirements complete.

## Audit outcome

The core backend is populated and its registered APIs, status lifecycle, chat, notification drafts, and representative dashboard calculations passed the checks above. The backend is **not fully complete against the supplied build checklist**: advanced comparison/cluster/inventory/similarity operations, evaluation exports, clean-machine data provisioning, and page-level verification remain open. No application code or data outputs were changed for this audit.
