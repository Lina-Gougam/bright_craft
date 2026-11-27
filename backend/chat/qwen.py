"""Optional local Ollama (Qwen2.5:3b) intent/slot assistant with strict allowlist validation.

Off by default (CHAT_LLM=0). Never generates SQL and never executes tools directly.
All extracted slots are validated by chat.router.validate_slots against the database,
and all final responses remain grounded through chat.guard.verify_output.
"""

from __future__ import annotations

import json
import logging
import os
import re
import urllib.request
from datetime import date, timedelta
from typing import Any

from chat.lexicon import CATEGORY_SYNONYMS, CHANNEL_SYNONYMS, LEVEL_SYNONYMS
from chat.tools import TOOL_REGISTRY, ChatSlots

logger = logging.getLogger(__name__)

_DEFAULT_URL = "http://127.0.0.1:11434"
_DEFAULT_MODEL = "qwen2.5:3b"
_DEFERRED_INTENTS = frozenset({"compare_merchants", "get_clusters", "get_segment"})
ALLOWED_QWEN_INTENTS: frozenset[str] = (
    frozenset(TOOL_REGISTRY.keys()) | _DEFERRED_INTENTS | frozenset({"out_of_scope", "clarify"})
)

_MERCHANT_RE = re.compile(r"^(?:MER-\d{4}|M_\d{2})$", re.IGNORECASE)
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def qwen_llm_enabled() -> bool:
    return os.getenv("CHAT_LLM", "0") == "1"


def get_qwen_model() -> str:
    return os.getenv("CHAT_LLM_MODEL", os.getenv("CHAT_REPHRASE_MODEL", _DEFAULT_MODEL))


def get_ollama_base_url() -> str:
    return os.getenv("OLLAMA_BASE_URL", _DEFAULT_URL).rstrip("/")


def _normalise_choice(value: Any, allowed: dict[str, tuple[str, ...]]) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    low = value.strip().lower()
    for canonical, aliases in allowed.items():
        if low == canonical.lower() or low in aliases:
            return canonical
    return None


def _normalise_category(value: Any, known_categories: list[str]) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    low = value.strip().lower()
    for cat in known_categories:
        if cat.lower() == low:
            return cat
    mapped = _normalise_choice(value, CATEGORY_SYNONYMS)
    if mapped:
        candidate_norms = {mapped.lower()} | {a.lower() for a in CATEGORY_SYNONYMS.get(mapped, ())}
        for cat in known_categories:
            if cat.lower() in candidate_norms:
                return cat
        return mapped
    return None


def _apply_date_hint(slots: ChatSlots, hint: Any, data_as_of: date | None) -> None:
    if not isinstance(hint, str) or not hint.strip():
        return
    if slots.date or slots.start_date or slots.end_date:
        return
    clean = hint.strip().lower()
    if _ISO_DATE_RE.match(clean):
        try:
            date.fromisoformat(clean)
        except ValueError:
            return
        slots.date = clean
        slots.start_date = clean
        slots.end_date = clean
        slots.explicit_date_requested = True
        return
    if data_as_of is None:
        return
    if clean == "today":
        d = data_as_of.isoformat()
        slots.date = d
        slots.start_date = d
        slots.end_date = d
    elif clean == "yesterday":
        d = (data_as_of - timedelta(days=1)).isoformat()
        slots.date = d
        slots.start_date = d
        slots.end_date = d
    elif clean == "this_week":
        slots.start_date = (data_as_of - timedelta(days=6)).isoformat()
        slots.end_date = data_as_of.isoformat()
    elif clean == "last_week":
        slots.start_date = (data_as_of - timedelta(days=13)).isoformat()
        slots.end_date = (data_as_of - timedelta(days=7)).isoformat()
    elif clean == "next_week":
        slots.start_date = (data_as_of + timedelta(days=1)).isoformat()
        slots.end_date = (data_as_of + timedelta(days=7)).isoformat()


def _build_classifier_prompt(
    question: str,
    known_categories: list[str],
    data_as_of: date | None,
) -> list[dict[str, str]]:
    cats = ", ".join(known_categories) if known_categories else ", ".join(CATEGORY_SYNONYMS.keys())
    chans = ", ".join(CHANNEL_SYNONYMS.keys())
    as_of_txt = data_as_of.isoformat() if data_as_of else "unknown"
    system = (
        "You are a strict intent and entity classifier for SATIM operational payment monitoring.\n"
        "Return ONLY valid JSON with keys:\n"
        '{"intent": str, "language": "en"|"fr", "merchant_id": str|null, '
        '"category": str|null, "channel": str|null, "level": "Critical"|"High"|"Medium"|"Low"|null, '
        '"date_hint": "YYYY-MM-DD"|"today"|"yesterday"|"this_week"|"last_week"|"next_week"|null}\n\n'
        "Allowed intents:\n"
        "- get_top_incidents: top/ranked incidents, incidents by category/level/date\n"
        "- explain_anomaly: why a merchant or day was flagged, anomaly details\n"
        "- get_merchant_status: health score, current status, incidents/anomalies of one merchant\n"
        "- total_impact: total DZD financial impact or money at risk for a period/category/merchant\n"
        "- get_network_status: overall network health, transactions, and incidents\n"
        "- get_channel_stats: breakdown or decline rate by payment channel\n"
        "- list_anomalies: list flagged anomalies, gradual declines, recovering items\n"
        "- what_changed: week-over-week changes in transactions, amount, or rejections\n"
        "- forecast_summary: upcoming 7-day forecast or expected drops\n"
        "- get_holiday_effect: holiday impact on transactions or anomalies\n"
        "- compare_merchants: compare two merchants or vs peers (deferred)\n"
        "- get_clusters: anomaly clusters/groups (deferred)\n"
        "- get_segment: merchant behavioral segment (deferred)\n"
        "- clarify: payment-monitoring question that is still ambiguous\n"
        "- out_of_scope: unrelated to payment monitoring (weather, sports, general chat)\n\n"
        f"Known categories: {cats}\n"
        f"Known channels: {chans}\n"
        f"Dataset data_as_of: {as_of_txt}\n"
        "Do not invent merchant IDs or dates not implied by the user question."
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": question},
    ]


def classify_with_qwen(
    question: str,
    fallback_language: str,
    known_categories: list[str],
    data_as_of: date | None,
    existing_slots: ChatSlots,
) -> tuple[str, str, ChatSlots] | None:
    """Classify intent and extract validated slots via local Ollama Qwen2.5:3b.

    Returns (intent, language, updated_slots) or None if disabled/unavailable/invalid.
    """
    if not qwen_llm_enabled():
        return None

    url = f"{get_ollama_base_url()}/api/chat"
    body = json.dumps(
        {
            "model": get_qwen_model(),
            "messages": _build_classifier_prompt(question, known_categories, data_as_of),
            "format": "json",
            "stream": False,
            "options": {"temperature": 0},
        }
    ).encode("utf-8")

    try:
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=12) as resp:  # noqa: S310 (localhost Ollama)
            payload = json.loads(resp.read().decode("utf-8"))
        content = payload.get("message", {}).get("content", "")
        parsed = json.loads(content)
    except Exception:
        logger.debug("qwen_classify_fallback", exc_info=True)
        return None

    if not isinstance(parsed, dict):
        return None

    intent = parsed.get("intent")
    if not isinstance(intent, str) or intent not in ALLOWED_QWEN_INTENTS:
        return None

    lang = parsed.get("language")
    if lang not in ("en", "fr"):
        lang = fallback_language

    updated = ChatSlots(**vars(existing_slots))

    mer = parsed.get("merchant_id")
    if updated.merchant_id is None and isinstance(mer, str) and _MERCHANT_RE.match(mer.strip()):
        raw_mer = mer.strip().upper()
        updated.merchant_id = raw_mer if raw_mer.startswith("MER-") else f"M_{raw_mer[2:]}"

    if updated.category is None:
        updated.category = _normalise_category(parsed.get("category"), known_categories)

    if updated.channel is None:
        updated.channel = _normalise_choice(parsed.get("channel"), CHANNEL_SYNONYMS)

    if updated.level is None:
        updated.level = _normalise_choice(parsed.get("level"), LEVEL_SYNONYMS)

    _apply_date_hint(updated, parsed.get("date_hint"), data_as_of)

    return intent, lang, updated
