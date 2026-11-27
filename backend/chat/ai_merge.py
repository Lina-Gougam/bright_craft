"""Task H integration point: wires the 4 additive AI-merge chat intents
(shared_incident_status, similar_past_incidents, contactless_list,
slow_degradation_status) into the existing chat pipeline, and changes how a
forbidden-word CHAT QUESTION is handled.

Nothing here overwrites existing chat logic. Three additive steps, each
mirroring a pattern already used elsewhere in this package:

1. chat/tools_ai_merge.py already registers its 4 tools into the shared
   TOOL_REGISTRY dict on import (same pattern as chat/tools_extra.py).
2. This module merges chat/templates_ai_merge.py's renderers into
   chat.router._TEMPLATE_RENDERERS (same pattern as _EXTRA_RENDERERS).
3. This module extends chat.lexicon.INTENT_KEYWORDS in place with keyword
   weights for the 4 new intents, so chat.router.score_intents (which reads
   that same dict object) picks them up automatically -- no changes to
   score_intents/_pick_intent/_execute_and_render were needed, since all of
   them key off TOOL_REGISTRY / _TEMPLATE_RENDERERS / INTENT_KEYWORDS by
   dict membership rather than any hardcoded intent list.

Forbidden-word question handling
---------------------------------
Previously, chat.guard.check_safety_gate returning "blocked_term" for the
user's QUESTION caused a flat refusal in chat.router.route_question. Per
product decision, a forbidden-word *question* should instead be answered
using neutral "operational anomaly" framing rather than refused outright --
the OUTPUT-side guard (chat.guard.verify_output / _contains_forbidden_language,
which still runs on every generated answer) is completely unchanged and will
still refuse any answer that contains the word for an unrelated reason.

This is done by wrapping chat.router.route_question: if the input safety gate
flags "blocked_term" for the forbidden financial-deception concept (English
word or its Arabic/Darija variants, via chat.guard.BLOCKED_TERMS /
BLOCKED_ARABIC_TERMS -- the same already-decoded runtime constants the real
guard uses, so the word itself is never re-written in this source either),
the question is rewritten in place (every matching term replaced with the
neutral phrase "operational anomaly" / "anomalie operationnelle") and routed
normally through the *unmodified* original pipeline. Any other refusal reason
(card data, write actions, prompt injection) is left exactly as before.
"""
from __future__ import annotations

import re

from chat import guard as _guard
from chat import router as _router
from chat.lexicon import INTENT_KEYWORDS
from chat.refusals import get_refusal_message
from chat.templates_ai_merge import RENDERERS as _AI_MERGE_RENDERERS
import chat.tools_ai_merge  # noqa: F401  (registers the 4 extra tools into TOOL_REGISTRY)

# --- Step 2: merge renderers --------------------------------------------------
_router._TEMPLATE_RENDERERS.update(_AI_MERGE_RENDERERS)

# --- Step 3: extend intent keywords in place -----------------------------------
INTENT_KEYWORDS.update(
    {
        "contactless_list": (
            ("contactless", 4.5),
            ("contactless limit", 5.0),
            ("nfc", 3.5),
            ("tap to pay", 4.0),
            ("sans contact", 5.0),
            ("plafond sans contact", 5.0),
            ("paiement sans contact", 4.5),
        ),
        "shared_incident_status": (
            ("shared incident", 5.0),
            ("outage", 4.5),
            ("network wide", 4.0),
            ("affecting multiple merchants", 4.5),
            ("incident partage", 5.0),
            ("incident partagee", 5.0),
            ("panne", 4.0),
            ("plusieurs commercants", 4.0),
        ),
        "similar_past_incidents": (
            ("happened before", 4.5),
            ("similar incident", 4.5),
            ("similar incidents", 4.5),
            ("past incident", 4.0),
            ("history of this", 3.5),
            ("deja arrive", 4.5),
            ("deja produit", 4.0),
            ("incident similaire", 4.5),
            ("incidents similaires", 4.5),
            ("historique", 2.0),
        ),
        "slow_degradation_status": (
            ("slow degradation", 5.0),
            ("slow decline", 4.5),
            ("gradually declining", 4.0),
            ("degrading slowly", 4.5),
            ("slowly degrading", 4.5),
            ("declining slowly", 4.5),
            ("degrading", 3.5),
            ("degradation", 3.0),
            ("slow erosion", 4.0),
            ("eroding slowly", 4.0),
            ("degradation lente", 5.0),
            ("baisse progressive", 4.0),
            ("declin progressif", 4.0),
            ("se degrade", 4.0),
            ("se degrade lentement", 5.0),
            ("degradation", 3.0),
        ),
    }
)

_REPLACEMENT_EN = "operational anomaly"
_FORBIDDEN_TERM_RE = re.compile(
    "|".join(re.escape(term) for term in _guard.BLOCKED_TERMS) or r"(?!)",
    re.IGNORECASE,
)


def _neutralise(question: str) -> str:
    """Replace every forbidden-concept occurrence (EN rot13 terms + Arabic/Darija
    variants) with a neutral operational-anomaly phrase, leaving the rest of the
    question untouched so normal entity extraction and intent scoring still work."""
    out = _FORBIDDEN_TERM_RE.sub(_REPLACEMENT_EN, question)
    for ar_term in _guard.BLOCKED_ARABIC_TERMS:
        out = out.replace(ar_term, _REPLACEMENT_EN)
    return out


_orig_route_question = _router.route_question


def route_question(
    question,
    conn=None,
    requested_language=None,
    fallback_data_as_of=None,
    fallback_first_date=None,
):
    reason = _guard.check_safety_gate(question)
    if reason != "blocked_term":
        return _orig_route_question(
            question,
            conn=conn,
            requested_language=requested_language,
            fallback_data_as_of=fallback_data_as_of,
            fallback_first_date=fallback_first_date,
        )

    neutral_question = _neutralise(question)
    # Defensive: only take the rewrite path if it actually cleared the gate, so this
    # can never loop into answering an unrewritten blocked question.
    if _guard.check_safety_gate(neutral_question) is not None:
        return _orig_route_question(
            question,
            conn=conn,
            requested_language=requested_language,
            fallback_data_as_of=fallback_data_as_of,
            fallback_first_date=fallback_first_date,
        )

    routed = _orig_route_question(
        neutral_question,
        conn=conn,
        requested_language=requested_language,
        fallback_data_as_of=fallback_data_as_of,
        fallback_first_date=fallback_first_date,
    )

    # If the neutralised question resolved to a concrete, specific intent (a merchant,
    # an incident, a channel...), answer it for real -- already guaranteed to never
    # contain the forbidden word, since the question routed to the tool pipeline never
    # had it in the first place. Otherwise (clarify / out_of_scope: there was nothing
    # concrete to resolve) fall back to the platform's existing fixed, pre-approved
    # "operational anomalies only" sentence, but — the one behavioural change asked
    # for — reported as answered rather than refused.
    if routed.intent not in ("clarify", "out_of_scope"):
        return routed

    lang = routed.language
    payload = _router.ChatResponsePayload(
        answer=get_refusal_message("blocked_term", lang),
        evidence=[],
        refused=False,
        intent="blocked_term_answered",
        language=lang,
        suggestions=[],
    )
    return _router.RoutingResult(
        ready_for_tool=False,
        intent="blocked_term_answered",
        language=lang,
        slots=routed.slots,
        data_as_of=routed.data_as_of,
        first_date=routed.first_date,
        early_response=payload,
        response=payload,
    )


_router.route_question = route_question
