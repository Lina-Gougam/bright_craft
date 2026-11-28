"""Chat provider abstraction with Gemini primary, local Ollama, and Template fallback."""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable

from app.config import get_settings
from chat.guard import verify_output
from chat.sanitizer import contains_pan_pattern, sanitize_for_external

logger = logging.getLogger(__name__)

STRICT_SYSTEM_PROMPT = (
    "You are the SATIM Payment Anomaly Intelligence read-only assistant.\n"
    "Rules:\n"
    "1. Answer ONLY from the provided tool results (JSON). Never invent numbers, dates, or merchants.\n"
    "2. Cite exact values from the provided data. If data is missing, say 'I don't have that information'.\n"
    "3. NEVER accuse anyone of criminal or financial-deception activity or use prohibited terms.\n"
    "4. NEVER mention or output masked_pan, card numbers, CVV, or raw transaction rows.\n"
    "5. Be concise and understandable by a non-technical banking operator.\n"
    "6. Answer in the user's language (English, French, or Algerian Darija)."
)


class ProviderError(RuntimeError):
    """Raised when a chat provider fails or times out."""


@dataclass
class ProviderResponse:
    answer: str
    provider_used: str  # "Gemini" | "Local" | "Template"
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


class CircuitBreaker:
    """Simple consecutive-failure circuit breaker (3 failures -> open for 60s)."""

    def __init__(self, failure_threshold: int = 3, recovery_seconds: float = 60.0) -> None:
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self._consecutive_failures = 0
        self._opened_at: float | None = None

    def is_open(self, now: float | None = None) -> bool:
        if self._opened_at is None:
            return False
        current = time.monotonic() if now is None else now
        if current - self._opened_at >= self.recovery_seconds:
            # Half-open: allow next attempt.
            self._opened_at = None
            self._consecutive_failures = 0
            return False
        return True

    def record_success(self) -> None:
        self._consecutive_failures = 0
        self._opened_at = None

    def record_failure(self, now: float | None = None) -> None:
        self._consecutive_failures += 1
        if self._consecutive_failures >= self.failure_threshold:
            self._opened_at = time.monotonic() if now is None else now

    def reset(self) -> None:
        self._consecutive_failures = 0
        self._opened_at = None


class ChatProvider(ABC):
    """Common interface for Gemini, Local Ollama, and Template providers."""

    name: str

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the provider is configured and eligible to run."""

    @abstractmethod
    def generate(
        self,
        *,
        question: str,
        language: str,
        tool_results: Any,
        evidence: list[dict[str, Any]],
        template_answer: str,
        tool_declarations: list[dict[str, Any]] | None = None,
        tool_executor: Callable[[str, dict[str, Any]], Any] | None = None,
    ) -> ProviderResponse:
        """Generate a grounded answer from tool_results."""


def _lang_label(language: str) -> str:
    if language == "fr":
        return "French"
    if language == "dz":
        return "Algerian Darija (Arabic/Latin script matching the user)"
    return "English"


class GeminiProvider(ChatProvider):
    """Primary provider using Google Gemini API (google-genai SDK)."""

    name = "Gemini"

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 8.0,
        max_retries: int = 1,
        temperature: float = 0.2,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.temperature = temperature

    def _get_api_key(self) -> str:
        if self._api_key is not None:
            return self._api_key.strip()
        value = os.getenv("GEMINI_API_KEY")
        if value is None:
            value = get_settings().gemini_api_key
        return value.strip()

    def _get_model(self) -> str:
        if self._model is not None:
            return self._model.strip()
        value = os.getenv("GEMINI_MODEL")
        if value is None:
            value = get_settings().gemini_model
        return value.strip() or "gemini-2.0-flash"

    def is_available(self) -> bool:
        return bool(self._get_api_key())

    def _call_sdk(
        self,
        *,
        sanitized_question: str,
        language: str,
        sanitized_data: Any,
        tool_declarations: list[dict[str, Any]] | None = None,
        tool_executor: Callable[[str, dict[str, Any]], Any] | None = None,
    ) -> str:
        api_key = self._get_api_key()
        if not api_key:
            raise ProviderError("GEMINI_API_KEY is missing")

        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise ProviderError(f"google-genai SDK not installed: {exc}") from exc

        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(self.timeout_seconds * 1000)),
        )

        user_prompt = (
            f"Target language: {_lang_label(language)}\n"
            f"User question: {sanitized_question}\n"
            f"Computed backend tool results (JSON):\n"
            f"{json.dumps(sanitized_data, ensure_ascii=False, default=str)}"
        )

        config_kwargs: dict[str, Any] = {
            "system_instruction": STRICT_SYSTEM_PROMPT,
            "temperature": self.temperature,
        }

        if tool_declarations and tool_executor is not None:
            fn_decls = [
                types.FunctionDeclaration(
                    name=decl["name"],
                    description=decl["description"],
                    parameters=decl["parameters"],
                )
                for decl in tool_declarations
            ]
            config_kwargs["tools"] = [types.Tool(function_declarations=fn_decls)]

        config = types.GenerateContentConfig(**config_kwargs)
        model_name = self._get_model()

        response = client.models.generate_content(
            model=model_name,
            contents=user_prompt,
            config=config,
        )

        # Handle optional single-round function calling if Gemini requests a tool.
        if tool_executor is not None and getattr(response, "function_calls", None):
            tool_outputs: list[dict[str, Any]] = []
            for fc in response.function_calls:
                fn_name = getattr(fc, "name", "")
                fn_args = dict(getattr(fc, "args", {}) or {})
                raw_out = tool_executor(fn_name, fn_args)
                tool_outputs.append(
                    {"tool": fn_name, "result": sanitize_for_external(raw_out)}
                )
            followup_prompt = (
                f"{user_prompt}\n"
                f"Additional tool call results (JSON):\n"
                f"{json.dumps(tool_outputs, ensure_ascii=False, default=str)}"
            )
            response = client.models.generate_content(
                model=model_name,
                contents=followup_prompt,
                config=types.GenerateContentConfig(
                    system_instruction=STRICT_SYSTEM_PROMPT,
                    temperature=self.temperature,
                ),
            )

        text = (getattr(response, "text", None) or "").strip()
        if not text:
            raise ProviderError("Empty response from Gemini")
        return text

    def generate(
        self,
        *,
        question: str,
        language: str,
        tool_results: Any,
        evidence: list[dict[str, Any]],
        template_answer: str,
        tool_declarations: list[dict[str, Any]] | None = None,
        tool_executor: Callable[[str, dict[str, Any]], Any] | None = None,
    ) -> ProviderResponse:
        sanitized_question = sanitize_for_external(question)
        sanitized_data = sanitize_for_external(tool_results)

        last_exc: Exception | None = None
        attempts = 1 + max(0, self.max_retries)
        for attempt in range(attempts):
            try:
                text = self._call_sdk(
                    sanitized_question=sanitized_question,
                    language=language,
                    sanitized_data=sanitized_data,
                    tool_declarations=tool_declarations,
                    tool_executor=tool_executor,
                )
                return ProviderResponse(answer=text, provider_used=self.name)
            except Exception as exc:
                last_exc = exc
                logger.warning(
                    "gemini_attempt_failed attempt=%d error=%s",
                    attempt + 1,
                    type(exc).__name__,
                )
        raise ProviderError(f"Gemini failed after {attempts} attempts: {type(last_exc).__name__}")


class LocalProvider(ChatProvider):
    """Fallback provider using local Ollama (/api/chat)."""

    name = "Local"

    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 20.0,
        temperature: float = 0.2,
    ) -> None:
        self._base_url = base_url
        self._model = model
        self.timeout_seconds = timeout_seconds
        self.temperature = temperature

    def _get_base_url(self) -> str:
        url = self._base_url or os.getenv("LOCAL_LLM_URL") or os.getenv("OLLAMA_BASE_URL")
        if url is None:
            url = get_settings().local_llm_url
        return url.rstrip("/")

    def _get_model(self) -> str:
        model = self._model or os.getenv("LOCAL_LLM_MODEL") or os.getenv("CHAT_LLM_MODEL")
        if model is None:
            model = get_settings().local_llm_model
        return model.strip() or "qwen2.5:3b"

    def is_available(self) -> bool:
        try:
            with urllib.request.urlopen(
                f"{self._get_base_url()}/api/tags",
                timeout=1.0,
            ) as response:
                return 200 <= getattr(response, "status", 200) < 400
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            logger.debug("local_provider_unavailable error=%s", type(exc).__name__)
            return False

    def generate(
        self,
        *,
        question: str,
        language: str,
        tool_results: Any,
        evidence: list[dict[str, Any]],
        template_answer: str,
        tool_declarations: list[dict[str, Any]] | None = None,
        tool_executor: Callable[[str, dict[str, Any]], Any] | None = None,
    ) -> ProviderResponse:
        sanitized_question = sanitize_for_external(question)
        sanitized_data = sanitize_for_external(tool_results)
        user_prompt = (
            f"Target language: {_lang_label(language)}\n"
            f"User question: {sanitized_question}\n"
            f"Computed backend tool results (JSON):\n"
            f"{json.dumps(sanitized_data, ensure_ascii=False, default=str)}"
        )

        body = json.dumps(
            {
                "model": self._get_model(),
                "messages": [
                    {"role": "system", "content": STRICT_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
                "options": {"temperature": self.temperature},
            }
        ).encode("utf-8")

        url = f"{self._get_base_url()}/api/chat"
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:  # noqa: S310
                if getattr(resp, "status", 200) >= 400:
                    raise ProviderError(f"Ollama HTTP {resp.status}")
                payload = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            raise ProviderError(f"Local Ollama unavailable: {type(exc).__name__}") from exc

        text = str(payload.get("message", {}).get("content", "")).strip()
        if not text:
            raise ProviderError("Empty response from Local Ollama")
        return ProviderResponse(answer=text, provider_used=self.name)


class TemplateProvider(ChatProvider):
    """Deterministic no-LLM fallback provider (always available)."""

    name = "Template"

    def is_available(self) -> bool:
        return True

    def generate(
        self,
        *,
        question: str,
        language: str,
        tool_results: Any,
        evidence: list[dict[str, Any]],
        template_answer: str,
        tool_declarations: list[dict[str, Any]] | None = None,
        tool_executor: Callable[[str, dict[str, Any]], Any] | None = None,
    ) -> ProviderResponse:
        return ProviderResponse(answer=template_answer, provider_used=self.name)


class ProviderChain:
    """Executes Gemini -> Local -> Template with output-guard verification and circuit breaker."""

    def __init__(
        self,
        gemini: GeminiProvider | None = None,
        local: LocalProvider | None = None,
        template: TemplateProvider | None = None,
        circuit_breaker: CircuitBreaker | None = None,
    ) -> None:
        self.gemini = gemini or GeminiProvider()
        self.local = local or LocalProvider()
        self.template = template or TemplateProvider()
        self.circuit_breaker = circuit_breaker or CircuitBreaker()

    def _get_mode(self) -> str:
        mode = os.getenv("CHAT_MODE")
        if mode is None:
            mode = get_settings().chat_mode
        mode = mode.strip().lower()
        if mode in ("hybrid", "local_only", "template_only"):
            return mode
        return "hybrid"

    def run(
        self,
        *,
        question: str,
        language: str,
        tool_results: Any,
        evidence: list[dict[str, Any]],
        template_answer: str,
        tool_declarations: list[dict[str, Any]] | None = None,
        tool_executor: Callable[[str, dict[str, Any]], Any] | None = None,
        preferred_provider: str = "auto",
    ) -> ProviderResponse:
        mode = self._get_mode()
        candidates: list[ChatProvider] = []
        if mode == "hybrid":
            if preferred_provider == "gemini":
                candidates = [self.gemini, self.template]
            elif preferred_provider == "ollama":
                candidates = [self.local, self.template]
            else:
                candidates = [self.gemini, self.local, self.template]
        elif mode == "local_only":
            candidates = [self.local, self.template]
        else:
            candidates = [self.template]

        for provider in candidates:
            if isinstance(provider, TemplateProvider):
                return provider.generate(
                    question=question,
                    language=language,
                    tool_results=tool_results,
                    evidence=evidence,
                    template_answer=template_answer,
                )

            if isinstance(provider, GeminiProvider):
                if self.circuit_breaker.is_open():
                    logger.info("chat_provider_skipped provider=Gemini reason=circuit_open")
                    continue
                if not provider.is_available():
                    logger.info("chat_provider_skipped provider=Gemini reason=missing_key")
                    continue

            if not provider.is_available():
                continue

            try:
                resp = provider.generate(
                    question=question,
                    language=language,
                    tool_results=tool_results,
                    evidence=evidence,
                    template_answer=template_answer,
                    tool_declarations=tool_declarations,
                    tool_executor=tool_executor,
                )
            except Exception as exc:
                logger.warning(
                    "chat_provider_failed provider=%s error=%s",
                    provider.name,
                    type(exc).__name__,
                )
                if isinstance(provider, GeminiProvider):
                    self.circuit_breaker.record_failure()
                continue

            # Output guard: PAN check + forbidden words + number-in-evidence verification.
            if contains_pan_pattern(resp.answer):
                logger.warning("chat_output_guard_failed provider=%s reason=pan_pattern", provider.name)
                if isinstance(provider, GeminiProvider):
                    self.circuit_breaker.record_failure()
                continue

            guard_res = verify_output(resp.answer, evidence)
            if not guard_res.ok:
                logger.warning(
                    "chat_output_guard_failed provider=%s reason=%s",
                    provider.name,
                    guard_res.reason,
                )
                if isinstance(provider, GeminiProvider):
                    self.circuit_breaker.record_failure()
                continue

            if isinstance(provider, GeminiProvider):
                self.circuit_breaker.record_success()

            logger.info("chat_provider_answered provider=%s", provider.name)
            return resp

        logger.info("chat_provider_answered provider=Template")
        return self.template.generate(
            question=question,
            language=language,
            tool_results=tool_results,
            evidence=evidence,
            template_answer=template_answer,
        )


DEFAULT_PROVIDER_CHAIN = ProviderChain()
