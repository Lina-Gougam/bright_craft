"""Rule-based chat router implementing pipeline Steps 1-6 (and Step 1 safety helper)."""

from __future__ import annotations

import re
import unicodedata
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy.orm import Session

from chat.guard import check_safety_gate, verify_output
from chat.providers import DEFAULT_PROVIDER_CHAIN, ProviderChain
from chat.qwen import classify_with_qwen
from chat.rephrase import rephrase
import chat.tools_extra  # noqa: F401  (registers the 7 extra tools)
from chat.templates_extra import RENDERERS as _EXTRA_RENDERERS
from chat.lexicon import (
    ANOMALY_TYPE_SYNONYMS,
    CATEGORY_SYNONYMS,
    CHANNEL_SYNONYMS,
    CLARIFICATION_MESSAGES,
    EN_CUES,
    FR_CUES,
    INCIDENT_STATUS_SYNONYMS,
    INTENT_KEYWORDS,
    LEVEL_SYNONYMS,
    METRIC_SYNONYMS,
    MONTH_MAP,
    UNKNOWN_MERCHANT_MESSAGES,
    WEEKDAY_MAP,
)
from chat.refusals import get_refusal_message
from chat.templates import (
    render_channel_stats,
    render_compare_to_reference,
    render_explain_anomaly,
    render_merchant_status,
    render_network_status,
    render_top_incidents,
    render_total_impact,
)
from chat.tools import (
    TOOL_REGISTRY,
    ChatSlots,
    execute_named_tool,
    get_data_bounds,
    get_forecast_end_date,
    get_known_categories,
    get_tool_declarations,
    merchant_exists,
)

MIN_INTENT_SCORE = 2.0
TIE_MARGIN = 0.5

_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DAY_MONTH_RE = re.compile(r"\b(\d{1,2})\s+([a-z]+)\b")
_MONTH_DAY_RE = re.compile(r"\b([a-z]+)\s+(\d{1,2})\b")
_MER_PREFIXED_RE = re.compile(r"\bmer[\s-]?(\d{4})\b", re.IGNORECASE)
_SHORT_MERCHANT_RE = re.compile(r"\bm_(\d{2})\b", re.IGNORECASE)
_BARE_FOUR_DIGITS_RE = re.compile(r"\b(\d{4})\b")


@dataclass
class ChatResponsePayload:
    """Frozen API contract plus optional fields for POST /api/chat."""

    answer: str
    evidence: list[dict[str, Any]] = field(default_factory=list)
    provider_used: str = "Template"
    refused: bool = False
    latency_ms: int = 0
    intent: str = "out_of_scope"
    language: str = "en"
    suggestions: list[str] = field(default_factory=list)


@dataclass
class RoutingResult:
    """Intermediate pipeline result after Steps 1-6 (and tool response when wired)."""

    ready_for_tool: bool
    intent: str
    language: str
    slots: ChatSlots
    data_as_of: date | None
    first_date: date | None
    early_response: ChatResponsePayload | None = None
    response: ChatResponsePayload | None = None
    scores: dict[str, float] = field(default_factory=dict)


def normalise_question(question: str) -> str:
    """Step 1: lowercase, strip accents, and collapse whitespace."""
    nfkd = unicodedata.normalize("NFKD", question)
    no_accents = "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")
    return " ".join(no_accents.lower().split())


_DARIJA_LATIN_CUES: frozenset[str] = frozenset(
    {
        "chhal", "kifach", "wach", "3lach", "win", "kayen", "machi",
        "bghit", "tajar", "tijar", "7adith", "mouchkil", "bezzaf",
        "had", "hada", "hadi", "lyoum", "elbarah", "wachrah",
    }
)


def detect_language(question: str, requested_language: str | None = None) -> str:
    """Step 3: use request.language if given ('fr'|'en'|'dz'); else detect from text."""
    if requested_language in ("fr", "en", "dz"):
        return requested_language

    if re.search(r"[\u0600-\u06FF]", question):
        return "dz"

    norm = normalise_question(question)
    tokens = set(re.findall(r"[a-z0-9']+", norm))
    if tokens & _DARIJA_LATIN_CUES:
        return "dz"

    fr_score = 0.0
    en_score = 0.0

    for cue in FR_CUES:
        if " " in cue or "'" in cue or "-" in cue:
            if cue in norm:
                fr_score += 1.5
        elif cue in tokens:
            fr_score += 1.0

    for cue in EN_CUES:
        if " " in cue:
            if cue in norm:
                en_score += 1.5
        elif cue in tokens:
            en_score += 1.0

    # Extra signal from French diacritics in the original text.
    if re.search(r"[àâçéèêëîïôùûüÿœæ]", question.lower()):
        fr_score += 1.5

    return "fr" if fr_score > en_score else "en"


# Backwards-compatible alias used in Step 1 tests.
detect_language_hint = detect_language


def handle_safety_only(
    question: str,
    requested_language: str | None = None,
) -> ChatResponsePayload | None:
    """Run Steps 1-2 (normalise + safety gate); returns refusal payload or None."""
    lang = detect_language(question, requested_language)
    reason = check_safety_gate(question)
    if reason is not None:
        return ChatResponsePayload(
            answer=get_refusal_message(reason, lang),
            evidence=[],
            refused=True,
            intent=f"refusal_{reason}",
            language=lang,
            suggestions=[],
        )
    return None


def _match_synonym(norm: str, synonym_map: dict[str, tuple[str, ...]]) -> str | None:
    for canonical, aliases in synonym_map.items():
        for alias in aliases:
            if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", norm):
                return canonical
    return None


def _extract_merchants(norm: str) -> tuple[str | None, str | None]:
    found: list[str] = []

    for match in _MER_PREFIXED_RE.finditer(norm):
        mer_id = f"MER-{match.group(1)}"
        if mer_id not in found:
            found.append(mer_id)
    for match in _SHORT_MERCHANT_RE.finditer(norm):
        mer_id = f"M_{match.group(1)}"
        if mer_id not in found:
            found.append(mer_id)

    # Remove ISO dates and amounts with currency/unit words before checking bare 4-digit IDs.
    scrubbed = _ISO_DATE_RE.sub(" ", norm)
    scrubbed = _MER_PREFIXED_RE.sub(" ", scrubbed)
    scrubbed = _SHORT_MERCHANT_RE.sub(" ", scrubbed)
    scrubbed = re.sub(
        r"\b\d{4}\s*(?:dzd|da|transactions?|txns?|%)\b",
        " ",
        scrubbed,
        flags=re.IGNORECASE,
    )

    for match in _BARE_FOUR_DIGITS_RE.finditer(scrubbed):
        digits = match.group(1)
        year_num = int(digits)
        if 2020 <= year_num <= 2035:
            continue
        mer_id = f"MER-{digits}"
        if mer_id not in found:
            found.append(mer_id)

    first = found[0] if len(found) >= 1 else None
    second = found[1] if len(found) >= 2 else None
    return first, second


def _infer_year(month: int, day: int, ref_date: date | None) -> date | None:
    if ref_date is None:
        return None
    year = ref_date.year
    if month - ref_date.month > 2:
        year -= 1
    elif ref_date.month - month > 9:
        year += 1
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _nearest_past_weekday(
    target_weekday: int,
    data_as_of: date,
    first_date: date | None,
) -> date:
    delta = (data_as_of.weekday() - target_weekday) % 7
    candidate = data_as_of - timedelta(days=delta)
    if first_date is not None and candidate < first_date:
        # Step forward 7 days if backwards landed just before range start.
        forward = candidate + timedelta(days=7)
        if forward <= data_as_of:
            return forward
    return candidate


def _next_future_weekday(target_weekday: int, data_as_of: date) -> date:
    delta = (target_weekday - data_as_of.weekday()) % 7
    if delta == 0:
        delta = 7
    return data_as_of + timedelta(days=delta)


def extract_entities(
    norm: str,
    data_as_of: date | None,
    first_date: date | None,
    known_categories: list[str] | None = None,
) -> ChatSlots:
    """Step 4: extract merchant IDs, dates, channel, category, level, and metric."""
    slots = ChatSlots()
    slots.merchant_id, slots.second_merchant_id = _extract_merchants(norm)

    slots.channel = _match_synonym(norm, CHANNEL_SYNONYMS)
    slots.level = _match_synonym(norm, LEVEL_SYNONYMS)
    slots.metric = _match_synonym(norm, METRIC_SYNONYMS)
    slots.anomaly_type = _match_synonym(norm, ANOMALY_TYPE_SYNONYMS)
    slots.incident_status = _match_synonym(norm, INCIDENT_STATUS_SYNONYMS)

    # Match categories against exact live DB values first, then canonical lexicon synonyms.
    if known_categories:
        for cat in known_categories:
            cat_norm = normalise_question(cat)
            if re.search(rf"(?<![a-z0-9]){re.escape(cat_norm)}(?![a-z0-9])", norm):
                slots.category = cat
                break
    if slots.category is None:
        alias_cat = _match_synonym(norm, CATEGORY_SYNONYMS)
        if alias_cat is not None:
            if known_categories:
                alias_norms = {normalise_question(alias_cat)} | {
                    normalise_question(a) for a in CATEGORY_SYNONYMS.get(alias_cat, ())
                }
                for cat in known_categories:
                    if normalise_question(cat) in alias_norms:
                        slots.category = cat
                        break
            if slots.category is None:
                slots.category = alias_cat

    # 1. Explicit ISO date (YYYY-MM-DD)
    iso_match = _ISO_DATE_RE.search(norm)
    if iso_match:
        try:
            parsed = date(
                int(iso_match.group(1)),
                int(iso_match.group(2)),
                int(iso_match.group(3)),
            )
            iso_str = parsed.isoformat()
            slots.date = iso_str
            slots.start_date = iso_str
            slots.end_date = iso_str
            slots.explicit_date_requested = True
            return slots
        except ValueError:
            pass

    # 2. Day + Month name (e.g. "19 Oct", "5 novembre") or Month + Day ("Oct 19")
    dm_match = _DAY_MONTH_RE.search(norm)
    if dm_match and dm_match.group(2) in MONTH_MAP:
        parsed = _infer_year(MONTH_MAP[dm_match.group(2)], int(dm_match.group(1)), data_as_of)
        if parsed is not None:
            iso_str = parsed.isoformat()
            slots.date = iso_str
            slots.start_date = iso_str
            slots.end_date = iso_str
            slots.explicit_date_requested = True
            return slots

    md_match = _MONTH_DAY_RE.search(norm)
    if md_match and md_match.group(1) in MONTH_MAP:
        parsed = _infer_year(MONTH_MAP[md_match.group(1)], int(md_match.group(2)), data_as_of)
        if parsed is not None:
            iso_str = parsed.isoformat()
            slots.date = iso_str
            slots.start_date = iso_str
            slots.end_date = iso_str
            slots.explicit_date_requested = True
            return slots

    # 3. Relative dates relative to data_as_of (never the system clock)
    if data_as_of is not None:
        if "yesterday" in norm or re.search(r"\bhier\b", norm):
            d = (data_as_of - timedelta(days=1)).isoformat()
            slots.date = d
            slots.start_date = d
            slots.end_date = d
            return slots

        if "today" in norm or "aujourd'hui" in norm or "aujourdhui" in norm:
            d = data_as_of.isoformat()
            slots.date = d
            slots.start_date = d
            slots.end_date = d
            return slots

        if "last week" in norm or "semaine derniere" in norm:
            slots.start_date = (data_as_of - timedelta(days=13)).isoformat()
            slots.end_date = (data_as_of - timedelta(days=7)).isoformat()
            return slots

        if "this week" in norm or "cette semaine" in norm:
            slots.start_date = (data_as_of - timedelta(days=6)).isoformat()
            slots.end_date = data_as_of.isoformat()
            return slots

        if "next week" in norm or "semaine prochaine" in norm:
            slots.start_date = (data_as_of + timedelta(days=1)).isoformat()
            slots.end_date = (data_as_of + timedelta(days=7)).isoformat()
            return slots

    # 4. Weekday names (resolved after intent scoring so forecasts look ahead)
    for day_name, weekday_idx in WEEKDAY_MAP.items():
        if re.search(rf"\b{re.escape(day_name)}\b", norm):
            slots.weekday_hint = weekday_idx
            if data_as_of is not None:
                resolved = _nearest_past_weekday(weekday_idx, data_as_of, first_date)
                slots.date = resolved.isoformat()
                slots.start_date = slots.date
                slots.end_date = slots.date
            break

    return slots


def score_intents(norm: str, slots: ChatSlots) -> dict[str, float]:
    """Step 5: score each candidate intent using weighted keywords and entity hints."""
    scores: dict[str, float] = {intent: 0.0 for intent in INTENT_KEYWORDS}

    for intent, weighted_phrases in INTENT_KEYWORDS.items():
        total = 0.0
        for phrase, weight in weighted_phrases:
            if " " in phrase or "'" in phrase or "-" in phrase:
                if phrase in norm:
                    total += weight
            else:
                if re.search(rf"\b{re.escape(phrase)}\b", norm):
                    total += weight
        scores[intent] = total

    # Entity-driven boosts for natural phrasing.
    if slots.merchant_id and slots.second_merchant_id and scores["compare_merchants"] > 0:
        scores["compare_merchants"] += 2.0
    if (
        slots.merchant_id
        and not slots.second_merchant_id
        and not any(
            score > 0
            for intent, score in scores.items()
            if intent != "get_merchant_status"
        )
    ):
        # Asking directly about a merchant without another stronger verb defaults cleanly.
        scores["get_merchant_status"] += 2.0
    if slots.anomaly_type == "gradual_decline":
        scores["list_anomalies"] += 2.0
    if slots.incident_status == "Recovering" and scores["list_anomalies"] > 0:
        scores["list_anomalies"] += 2.0
    if slots.channel is not None and scores["get_channel_stats"] > 0:
        scores["get_channel_stats"] += 1.5
    if slots.weekday_hint is not None and scores["forecast_summary"] > 0:
        scores["forecast_summary"] += 1.0

    return scores


def _has_domain_entity(slots: ChatSlots) -> bool:
    return any(
        [
            slots.merchant_id is not None,
            slots.channel is not None,
            slots.category is not None,
            slots.level is not None,
            slots.metric is not None,
            slots.anomaly_type is not None,
            slots.incident_status is not None,
        ]
    )


def _pick_intent(scores: dict[str, float], slots: ChatSlots) -> tuple[str, str | None]:
    """Return (status, selected_intent) where status in {'ok', 'clarify', 'out_of_scope'}."""
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    best_intent, best_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0

    if best_score == 0.0 and not _has_domain_entity(slots):
        return "out_of_scope", None

    if best_score < MIN_INTENT_SCORE:
        return "clarify", None

    if second_score >= MIN_INTENT_SCORE and (best_score - second_score) < TIE_MARGIN:
        return "clarify", None

    return "ok", best_intent


def _finalise_weekday_for_intent(
    slots: ChatSlots,
    intent: str,
    data_as_of: date | None,
    first_date: date | None,
) -> None:
    if slots.weekday_hint is None or data_as_of is None:
        return
    if intent == "forecast_summary":
        target = _next_future_weekday(slots.weekday_hint, data_as_of)
    else:
        target = _nearest_past_weekday(slots.weekday_hint, data_as_of, first_date)
    slots.date = target.isoformat()
    slots.start_date = slots.date
    slots.end_date = slots.date


def validate_slots(
    conn: Session | None,
    slots: ChatSlots,
    intent: str,
    first_date: date | None,
    data_as_of: date | None,
    language: str,
) -> ChatResponsePayload | None:
    """Step 6: verify merchant IDs and date bounds against the database."""
    if conn is not None:
        for mer_id in (slots.merchant_id, slots.second_merchant_id):
            if mer_id is not None and not merchant_exists(conn, mer_id):
                return ChatResponsePayload(
                    answer=UNKNOWN_MERCHANT_MESSAGES[language],
                    evidence=[],
                    refused=False,
                    intent="unknown_merchant",
                    language=language,
                    suggestions=[],
                )

    if slots.explicit_date_requested and slots.date is not None and data_as_of is not None:
        req_date = date.fromisoformat(slots.date)
        if intent == "forecast_summary":
            forecast_end = (
                get_forecast_end_date(conn) if conn is not None else None
            ) or (data_as_of + timedelta(days=7))
            if req_date <= data_as_of or req_date > forecast_end:
                start_str = (data_as_of + timedelta(days=1)).isoformat()
                end_str = forecast_end.isoformat()
                msg = (
                    f"Les prévisions couvrent uniquement du {start_str} au {end_str}."
                    if language == "fr"
                    else f"Forecasts are only available from {start_str} to {end_str}."
                )
                return ChatResponsePayload(
                    answer=msg,
                    evidence=[
                        {
                            "source": "/meta",
                            "fields": {
                                "forecast_start": start_str,
                                "forecast_end": end_str,
                            },
                        }
                    ],
                    refused=False,
                    intent="date_out_of_range",
                    language=language,
                    suggestions=[],
                )
        else:
            if first_date is not None and (req_date < first_date or req_date > data_as_of):
                first_str = first_date.isoformat()
                end_str = data_as_of.isoformat()
                msg = (
                    f"Je dispose uniquement de données du {first_str} au {end_str}."
                    if language == "fr"
                    else f"I only have data from {first_str} to {end_str}."
                )
                return ChatResponsePayload(
                    answer=msg,
                    evidence=[
                        {
                            "source": "/meta",
                            "fields": {
                                "first_date": first_str,
                                "data_as_of": end_str,
                            },
                        }
                    ],
                    refused=False,
                    intent="date_out_of_range",
                    language=language,
                    suggestions=[],
                )

    return None


def _apply_ui_context(slots: ChatSlots, ui_context: dict[str, Any] | None) -> None:
    """Fill missing merchant_id or date_range from the active dashboard UI context."""
    if not isinstance(ui_context, dict):
        return
    ctx_merchant = ui_context.get("merchant_id")
    if isinstance(ctx_merchant, str) and ctx_merchant.strip() and not slots.merchant_id:
        slots.merchant_id = ctx_merchant.strip()
    date_range = ui_context.get("date_range")
    if isinstance(date_range, dict) and not (slots.start_date or slots.end_date or slots.date):
        d_from = date_range.get("from") or date_range.get("start_date")
        d_to = date_range.get("to") or date_range.get("end_date")
        if isinstance(d_from, str) and d_from.strip():
            slots.start_date = d_from.strip()
        if isinstance(d_to, str) and d_to.strip():
            slots.end_date = d_to.strip()
        if slots.start_date and slots.start_date == slots.end_date:
            slots.date = slots.start_date


def route_question(
    question: str,
    conn: Session | None = None,
    requested_language: str | None = None,
    fallback_data_as_of: date | None = None,
    fallback_first_date: date | None = None,
    ui_context: dict[str, Any] | None = None,
    provider_chain: ProviderChain | None = None,
    preferred_provider: str = "auto",
) -> RoutingResult:
    """Execute pipeline Steps 1-6: normalise, safety, language, entities, intent, validation."""
    norm = normalise_question(question)
    lang = detect_language(question, requested_language)

    # Step 2: safety gate
    refusal_reason = check_safety_gate(question)
    if refusal_reason is not None:
        early = ChatResponsePayload(
            answer=get_refusal_message(refusal_reason, lang),
            evidence=[],
            refused=True,
            intent=f"refusal_{refusal_reason}",
            language=lang,
            suggestions=[],
        )
        return RoutingResult(
            ready_for_tool=False,
            intent=f"refusal_{refusal_reason}",
            language=lang,
            slots=ChatSlots(),
            data_as_of=fallback_data_as_of,
            first_date=fallback_first_date,
            early_response=early,
            response=early,
        )

    # Resolve data_as_of strictly from DB when available (never system clock).
    if conn is not None:
        first_date, data_as_of = get_data_bounds(conn)
        known_categories = get_known_categories(conn)
    else:
        first_date, data_as_of = fallback_first_date, fallback_data_as_of
        known_categories = []

    # Step 4: entities + UI context
    slots = extract_entities(norm, data_as_of, first_date, known_categories)
    _apply_ui_context(slots, ui_context)

    # Step 5: intent scoring (with optional guarded Qwen2.5:3b fallback when ambiguous)
    scores = score_intents(norm, slots)
    status, selected_intent = _pick_intent(scores, slots)

    if status in ("out_of_scope", "clarify"):
        qwen_res = classify_with_qwen(
            question,
            fallback_language=lang,
            known_categories=known_categories,
            data_as_of=data_as_of,
            existing_slots=slots,
        )
        if qwen_res is not None:
            q_intent, q_lang, q_slots = qwen_res
            if requested_language not in ("fr", "en"):
                lang = q_lang
            slots = q_slots
            if q_intent == "out_of_scope":
                status, selected_intent = "out_of_scope", None
            elif q_intent == "clarify":
                status, selected_intent = "clarify", None
            else:
                status, selected_intent = "ok", q_intent

    if status == "out_of_scope":
        early = ChatResponsePayload(
            answer=get_refusal_message("out_of_scope", lang),
            evidence=[],
            refused=True,
            intent="out_of_scope",
            language=lang,
            suggestions=[],
        )
        return RoutingResult(
            ready_for_tool=False,
            intent="out_of_scope",
            language=lang,
            slots=slots,
            data_as_of=data_as_of,
            first_date=first_date,
            scores=scores,
            early_response=early,
            response=early,
        )

    if status == "clarify" or selected_intent is None:
        early = ChatResponsePayload(
            answer=CLARIFICATION_MESSAGES.get(lang, CLARIFICATION_MESSAGES["en"]),
            evidence=[],
            refused=False,
            intent="clarify",
            language=lang,
            suggestions=[],
        )
        return RoutingResult(
            ready_for_tool=False,
            intent="clarify",
            language=lang,
            slots=slots,
            data_as_of=data_as_of,
            first_date=first_date,
            scores=scores,
            early_response=early,
            response=early,
        )

    # Resolve weekday dates forward for forecasts, backward for historical intents.
    _finalise_weekday_for_intent(slots, selected_intent, data_as_of, first_date)

    # Step 6: slot validation
    validation_error = validate_slots(
        conn, slots, selected_intent, first_date, data_as_of, lang
    )
    if validation_error is not None:
        return RoutingResult(
            ready_for_tool=False,
            intent=validation_error.intent,
            language=lang,
            slots=slots,
            data_as_of=data_as_of,
            first_date=first_date,
            scores=scores,
            early_response=validation_error,
            response=validation_error,
        )

    response_payload: ChatResponsePayload | None = None
    if selected_intent in {"compare_merchants", "get_clusters", "get_segment"}:
        message = (
            "This feature is not available yet."
            if lang == "en"
            else "Cette fonctionnalité n'est pas encore disponible."
        )
        response_payload = ChatResponsePayload(
            answer=message,
            evidence=[],
            refused=False,
            intent=selected_intent,
            language=lang,
            suggestions=[],
        )
    elif conn is not None and selected_intent in TOOL_REGISTRY:
        response_payload = _execute_and_render(
            conn,
            selected_intent,
            slots,
            lang,
            question=question,
            provider_chain=provider_chain,
            preferred_provider=preferred_provider,
        )

    return RoutingResult(
        ready_for_tool=True,
        intent=selected_intent,
        language=lang,
        slots=slots,
        data_as_of=data_as_of,
        first_date=first_date,
        response=response_payload,
        scores=scores,
    )


_TEMPLATE_RENDERERS = {
    "get_top_incidents": render_top_incidents,
    "explain_anomaly": render_explain_anomaly,
    "get_merchant_status": render_merchant_status,
    "total_impact": render_total_impact,
    "get_network_status": render_network_status,
    "get_channel_stats": render_channel_stats,
    "compare_to_reference": render_compare_to_reference,
}
_TEMPLATE_RENDERERS.update(_EXTRA_RENDERERS)


def _enrich_evidence(
    evidence: list[dict[str, Any]],
    slots: ChatSlots,
    intent: str,
) -> list[dict[str, Any]]:
    """Ensure every evidence item exposes metric, merchant, period, and value alongside source/fields."""
    period = (
        f"{slots.start_date}..{slots.end_date}"
        if slots.start_date and slots.end_date and slots.start_date != slots.end_date
        else (slots.date or slots.start_date or "latest")
    )
    enriched: list[dict[str, Any]] = []
    for item in evidence:
        if not isinstance(item, dict):
            continue
        fields = item.get("fields") or {}
        merchant = (
            item.get("merchant")
            or fields.get("merchant_id")
            or fields.get("merchant")
            or slots.merchant_id
            or "network"
        )
        value = item.get("value")
        if value is None:
            for key in (
                "total", "count", "txn_count", "impact_dzd", "health_score",
                "observed", "network_health", "effect", "shown",
            ):
                if key in fields and fields[key] is not None:
                    value = fields[key]
                    break
            if value is None:
                value = fields
        enriched.append(
            {
                **item,
                "metric": item.get("metric") or intent,
                "merchant": merchant,
                "period": item.get("period") or period,
                "value": value,
            }
        )
    return enriched


def _execute_and_render(
    conn: Session,
    intent: str,
    slots: ChatSlots,
    language: str,
    *,
    question: str = "",
    provider_chain: ProviderChain | None = None,
    preferred_provider: str = "auto",
) -> ChatResponsePayload:
    """Run Steps 7-10: tool call, template baseline, provider chain, output guard."""
    tool_fn = TOOL_REGISTRY[intent]
    tool_result = tool_fn(conn, slots)
    renderer = _TEMPLATE_RENDERERS[intent]
    raw_answer, printed_numbers = renderer(tool_result, language=language)

    enriched_evidence = _enrich_evidence(tool_result.evidence, slots, intent)
    guard_res = verify_output(
        raw_answer,
        enriched_evidence,
        printed_numbers=printed_numbers,
    )
    if not guard_res.ok:
        return ChatResponsePayload(
            answer=guard_res.answer,
            evidence=enriched_evidence,
            provider_used="Template",
            refused=False,
            intent="guard_blocked",
            language=language,
            suggestions=[],
        )

    chain = provider_chain or DEFAULT_PROVIDER_CHAIN
    provider_resp = chain.run(
        question=question or intent,
        language=language,
        tool_results=tool_result.data,
        evidence=enriched_evidence,
        template_answer=guard_res.answer,
        tool_declarations=get_tool_declarations(),
        tool_executor=lambda name, args: execute_named_tool(conn, name, args),
        preferred_provider=preferred_provider,
    )

    return ChatResponsePayload(
        answer=(
            rephrase(provider_resp.answer, language, enriched_evidence)
            if provider_resp.provider_used == "Template"
            else provider_resp.answer
        ),
        evidence=enriched_evidence,
        provider_used=provider_resp.provider_used,
        refused=False,
        intent=intent,
        language=language,
        suggestions=[],
    )


def answer_question(
    question: str,
    conn: Session | None = None,
    requested_language: str | None = None,
    ui_context: dict[str, Any] | None = None,
    provider_chain: ProviderChain | None = None,
    preferred_provider: str = "auto",
) -> ChatResponsePayload:
    """Convenience entry point returning a ChatResponsePayload from the chat pipeline."""
    started = time.perf_counter()
    routed = route_question(
        question,
        conn=conn,
        requested_language=requested_language,
        ui_context=ui_context,
        provider_chain=provider_chain,
        preferred_provider=preferred_provider,
    )
    elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
    if routed.response is not None:
        routed.response.latency_ms = elapsed_ms
        return routed.response
    return ChatResponsePayload(
        answer=get_refusal_message("no_data", routed.language),
        evidence=[],
        provider_used="Template",
        refused=False,
        latency_ms=elapsed_ms,
        intent=routed.intent,
        language=routed.language,
        suggestions=[],
    )


# --- Task H (additive AI-feature merge) ---------------------------------------
# Registers 4 extra intents (shared incident status, similar past incidents,
# contactless list, slow degradation) and wraps route_question so a forbidden-word
# *question* is answered with neutral "operational anomaly" wording instead of
# refused. Imported last so every name above already exists; see chat/ai_merge.py
# for the full rationale. The output-side guard (verify_output) is untouched.
from chat import ai_merge as _ai_merge  # noqa: E402,F401
