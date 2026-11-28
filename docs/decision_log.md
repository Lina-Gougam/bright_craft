# Decision Log — Ask the Dashboard Chatbot (E2)

## 1. Gemini Primary vs. Local LLM vs. Deterministic Template
- **Decision:** Implement a `ChatProvider` chain in order `GeminiProvider` (`gemini-2.0-flash`) → `LocalProvider` (Ollama `qwen2.5:3b`) → `TemplateProvider` (deterministic FR/EN templates).
- **Rationale:**
  - **Gemini** provides strong multilingual synthesis (French, English, Algerian Darija) and native function-calling over read-only dashboard tools.
  - **Local Ollama** (`http://localhost:11434`) provides an on-premise/offline LLM fallback when external APIs are unavailable, rate-limited (`429`), or timed out (`>8s`).
  - **TemplateProvider** guarantees 100% uptime with zero external dependencies, zero API keys, and zero local model requirements.

## 2. What Data Is Sent Externally
- **Sent to Gemini:** Only the sanitized user question, a strict read-only system prompt, and small aggregated JSON tool outputs (network KPIs, merchant-level daily/period metrics, anomaly summaries, incident summaries, forecast alerts).
- **Never sent externally:** Raw transaction rows, `masked_pan`, card numbers, CVV/PINs, or any row-level identifiers. Every payload passes through `chat.sanitizer.sanitize_for_external()` before leaving the backend, and every LLM response is checked by `chat.guard.verify_output()` (forbidden terms, PAN patterns, and number-in-evidence grounding) before reaching the user.

## 3. Kill Switch & Circuit Breaker
- **Kill Switch (`CHAT_MODE`):**
  - `hybrid`: Gemini → Local → Template (default).
  - `local_only`: Skips Gemini completely (no external network calls).
  - `template_only`: Disables all LLMs and uses deterministic templates only.
- **Circuit Breaker:** After 3 consecutive Gemini failures (timeout, network error, `429`/`5xx`, or output-guard rejection), Gemini is bypassed for 60 seconds automatically.

## 4. What Would Change Our Mind
- Strict regulatory or banking policy prohibiting any cloud LLM calls even on aggregated merchant metrics → switch default `CHAT_MODE` to `local_only` with a hosted internal vLLM/Ollama cluster.
- Availability of a fast, compact multilingual (FR/EN/Darija) on-premise model with reliable tool-calling → promote `LocalProvider` to primary.
