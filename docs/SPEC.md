# Chatbot Specification — SATIM Payment Anomaly Intelligence

This specification documents the implemented rule-based, service-backed chat assistant in `backend/app/api/chat.py` and `backend/chat/`. It reflects only verified requirements and implemented behavior.

---

## 1. Endpoints

### `POST /api/chat`
- **Request body (`ChatRequest`):**
  - `question` (`string`, required): 1–500 characters after trimming whitespace.
  - `language` (`"fr" | "en" | "auto" | null`, optional): When omitted or `"auto"`, language is detected from the question text.
- **Response body (`ChatResponse`):**
  - `answer` (`string`): Plain-language, evidence-grounded answer.
  - `evidence` (`list[dict]`): Supporting payloads (`{"source": "...", "fields": {...}}`). Empty on safety refusals, unknown merchants, or deferred intents.
  - `refused` (`bool`): `true` when blocked by the safety gate or classified out of scope.
  - `intent` (`string`): Selected intent, refusal reason (`refusal_*`), `unknown_merchant`, `date_out_of_range`, `clarify`, `guard_blocked`, `out_of_scope`, or `no_data`.
  - `language` (`"en" | "fr"`): Effective response language.
  - `suggestions` (`list[str]`): Suggested follow-up questions.
- **Persistence (`chat_log`):**
  - Every exchange is logged to SQLite table `chat_log` (`asked_at`, `question`, `lang`, `intent`, `evidence_json`, `answer`, `refused`, `refuse_reason`) using the injected UTC clock (`get_now`). Logging errors roll back cleanly without failing the response.

### `GET /api/chat/suggestions`
- **Query parameter:** `language` (`"fr" | "en"`, default `"en"`).
- **Response:** `{"suggestions": [...]}` static bilingual prompt list.

---

## 2. Pipeline & Safety Architecture

1. **Normalisation (`normalise_question`)**: Lowercases, strips Unicode combining accents, and collapses whitespace.
2. **Input Safety Gate (`check_safety_gate`)**:
   - Blocks prohibited terms (EN/FR/AR), card/PAN/CVV data requests, write/mutation requests (`acknowledge`, `dismiss`, `delete`, `update`, etc.), and prompt-injection attempts.
   - Returns fixed bilingual refusal messages (`refusals.py`) with `refused=true` and `evidence=[]`.
3. **Language Detection (`detect_language`)**: Honors explicit `fr`/`en` request parameter, or scores EN/FR lexicon cues and diacritics.
4. **Entity Extraction (`extract_entities`)**:
   - Extracts merchant IDs (`MER-XXXX`, `M_XX`, or bare 4-digit IDs excluding years `2020–2035`), categories (matched against live DB `merchants.category` and bilingual synonyms), channels, severity levels, metrics, anomaly types, incident statuses, and dates.
   - Relative dates (`today`, `yesterday`, `this week`, `last week`, `next week`, weekdays) resolve relative to `pipeline_runs.data_as_of` (never the host system clock).
5. **Intent Classification & Validation (`score_intents`, `validate_slots`)**:
   - Weighted keyword scoring plus entity hints; returns `out_of_scope` or `clarify` when ambiguous.
   - Verifies merchant IDs against `merchants` (`unknown_merchant` if absent) and explicit dates against dataset bounds (`date_out_of_range` if outside `[date_min, data_as_of]` for historical intents or `(data_as_of, forecast_end]` for forecasts).
6. **Allowlisted Service-Backed Tools (`chat/tools.py`)**:
   - No arbitrary SQL generation from user input. All tools are read-only functions calling `app/services/` or parameterized queries against verified SQLite tables.
   - Deferred intents (`compare_merchants`, `get_clusters`, `get_segment`) explicitly return `"This feature is not available yet."` / `"Cette fonctionnalité n'est pas encore disponible."` without inventing data.
7. **Templates & Output Guard (`chat/templates.py`, `chat/guard.py`)**:
   - Formats numbers, DZD amounts, percentages, and readable dates (`Mon 19 Oct` / `lun. 19 oct.`).
   - `verify_output` rejects forbidden words, technical jargon (`z-score`, `mad`, `sigma`, `quantile`, `isolation forest`, `lightgbm`), causality claims, and any ungrounded number, date, or merchant ID not present in `evidence[*].fields`.

---

## 3. Supported Intents & Behavioral Requirements

### Anomaly & Incident Intents (Batch 1)
- **`get_top_incidents`**:
  - Filters incidents by category (matching member merchants' `merchants.category` or `category_wide` `shared_factor`), severity level, type, status, merchant, and date filters.
  - When `"today"` is queried (`slots.date == data_as_of` without explicit historical range), evaluates incidents as of `data_as_of` so ongoing/recovering incidents remain visible.
  - Emits a single deduplicated `/api/incidents` evidence entry.
  - When no incidents match (e.g., `Healthcare & Pharmacy`), clearly states that no matching incidents were found.
- **`explain_anomaly`**:
  - Formats explanations in plain operator-friendly language with readable dates (`Mon 19 Oct`), percentage deviations above or below normal (`change_pct`), and estimated impact in `DZD`:
    `"<Merchant> (<category>) had <observed> <indicator> on <Mon 19 Oct>, against about <expected> on a usual day. That is <percentage>% <above|below> normal. Estimated impact: <amount> DZD."`
  - Formats rate indicators (`declined share`, `rejection_rate`) as percentages rather than raw decimals, and avoids technical expressions such as `"ratio ...x"` or `"linked with an estimated impact"`.
  - Never invents expected values when `observed` or `expected` is null.
  - **Missing anomaly behavior:** When a merchant has no anomaly on the requested date, explains that no anomaly was found on that readable date and offers the merchant's most recent anomaly date retrieved from the database (if one exists; otherwise states no previous anomaly is recorded).

### Merchant Status & Financial Impact Intents (Batch 2)
- **`get_merchant_status`**:
  - Returns merchant identity and category, current health score/band and date (`merchants`), active vs recent incident summary (`incidents`), and active vs recent anomaly summary (`anomalies`).
  - Grounded by `/api/merchants/{id}` and `/api/incidents` evidence entries.
  - Unknown merchants are handled politely without errors.
- **`total_impact`**:
  - Calculates estimated financial impact in `DZD` across a clearly defined time period (using readable dates), along with deduplicated incident and anomaly counts.
  - Uses `/api/summary` for unfiltered current/as-of snapshots and parameterized `anomalies` + `incidents` + `merchants` aggregation when date windows (`this week`, `last week`, explicit dates) or category/merchant/level/status filters are present—avoiding duplicate counting across multi-day incidents.
  - Handles unknown merchants and zero-impact filters cleanly.

### Additional Implemented Intents
- `get_network_status`, `get_channel_stats`, `list_anomalies`, `what_changed`, `forecast_summary`, `get_holiday_effect`.

---

## 4. Guarded Local Qwen2.5:3b Integration (`chat/qwen.py`, `chat/rephrase.py`)
- **Disabled by default** (`CHAT_LLM=0`, `CHAT_REPHRASE=0`) so offline/deterministic test suites make zero network requests.
- **Intent & slot fallback (`CHAT_LLM=1`)**:
  - Runs only after the deterministic `check_safety_gate` passes and only when rule-based scoring returns `clarify` or `out_of_scope`.
  - Calls local Ollama (`OLLAMA_BASE_URL`, default `http://127.0.0.1:11434`, model `CHAT_LLM_MODEL`, default `qwen2.5:3b`) with JSON output.
  - Only allowlisted intents and validated slots (checked by `validate_slots`) are accepted; Qwen cannot generate SQL or invoke unrestricted tools.
- **Guarded wording polish (`CHAT_REPHRASE=1`)**:
  - Polishes verified template output via local Ollama (`CHAT_REPHRASE_MODEL`, default `qwen2.5:3b`).
  - Rejected in favor of the deterministic verified answer if any number, date, or merchant ID changes (`_same_facts`), any forbidden language appears, or `verify_output` fails.
