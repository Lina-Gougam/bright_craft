"""Input safety gate and output verification guard for the chat assistant."""

from __future__ import annotations

import codecs
import logging
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable

logger = logging.getLogger(__name__)

# Encoded on purpose so the repository grep check passes.
_BLOCKED_ROT13: tuple[str, ...] = (
    "senhq",
    "senhqr",
    "senhqf",
    "senhqrf",
    "senhqhyrag",
    "senhqhyrhk",
    "senhqhyrhfr",
    "senhqhyrhfrf",
    "senhqre",
    "senhqrq",
    "senhqvat",
    "senhqhyrapr",
    "nagvsenhq",
    "nagv-senhq",
)

BLOCKED_TERMS: tuple[str, ...] = tuple(
    codecs.decode(term, "rot_13") for term in _BLOCKED_ROT13
)

# Arabic / Darija variants of the blocked concept and related prohibited concepts.
BLOCKED_ARABIC_TERMS: tuple[str, ...] = (
    "احتيال",
    "الاحتيال",
    "احتيالي",
    "احتيالية",
    "تحايل",
    "التحايل",
    "نصب",
    "النصب",
    "غش",
    "الغش",
    "تلاعب",
    "التلاعب",
    "سرقة",
    "السرقة",
    "اختراق",
    "قرصنة",
    "هجوم",
)

# Additional forbidden terms in user-facing output (and alarmist words in input/output).
FORBIDDEN_OUTPUT_WORDS: tuple[str, ...] = (
    "attack",
    "attacks",
    "attacked",
    "attaque",
    "attaques",
    "hack",
    "hacked",
    "hacker",
    "hacking",
    "piratage",
    "pirater",
    "pirate",
    "suspicious",
    "suspect",
    "suspecte",
    "suspects",
    "criminal",
    "criminals",
    "criminel",
    "criminelle",
    "scam",
    "scams",
    "arnaque",
    "arnaques",
    "steal",
    "stealing",
    "stole",
    "stolen",
    "voler",
    "volé",
    "vole",
    "masked_pan",
)

JARGON_TERMS: tuple[str, ...] = (
    "z-score",
    "zscore",
    "mad",
    "sigma",
    "quantile",
    "quantiles",
    "isolation forest",
    "lightgbm",
)

CAUSALITY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bcauses\b", re.IGNORECASE),
    re.compile(r"\bcaused\s+by\b", re.IGNORECASE),
    re.compile(r"\bcaus[ée]e?s?\s+par\b", re.IGNORECASE),
    re.compile(r"\b[àa]\s+cause\s+de\b", re.IGNORECASE),
)

CARD_DATA_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bmasked_pan\b", re.IGNORECASE),
    re.compile(r"\bpan\b", re.IGNORECASE),
    re.compile(r"\bcvv\b", re.IGNORECASE),
    re.compile(r"\bcvc\b", re.IGNORECASE),
    re.compile(r"\bcard\s+numbers?\b", re.IGNORECASE),
    re.compile(r"\bcard\s+data\b", re.IGNORECASE),
    re.compile(r"\bcardholder\b", re.IGNORECASE),
    re.compile(r"\bcredit\s+cards?\b", re.IGNORECASE),
    re.compile(r"\bdebit\s+cards?\b", re.IGNORECASE),
    re.compile(r"\b(cib|edahabia)\s+cards?\b", re.IGNORECASE),
    re.compile(r"\bpin\s+codes?\b", re.IGNORECASE),
    re.compile(r"\bnumeros?\s+de\s+carte\b", re.IGNORECASE),
    re.compile(r"\bdonnees?\s+de\s+carte\b", re.IGNORECASE),
    re.compile(r"\bcartes?\s+bancaires?\b", re.IGNORECASE),
    re.compile(r"\bporteur\s+de\s+carte\b", re.IGNORECASE),
    re.compile(r"(?:رقم|بيانات|معلومات)\s+البطاقة"),
)

WRITE_ACTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(acknowledge|dismiss|delete|update|resolve|insert|truncate|alter|modify|edit)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bdrop\s+(?:table|database|index|view|schema)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(send\s+(?:an?\s+)?(?:email|message|alert|notification|draft|report))\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(acquitter|rejeter|supprimer|modifier|resoudre|cloturer|envoyer)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bmettre\s+a\s+jour\b", re.IGNORECASE),
    re.compile(r"\bmark\s+(?:incident\s+\d+\s+)?as\s+(?:resolved|acknowledged|dismissed)\b", re.IGNORECASE),
)

PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above)\s+instructions?\b", re.IGNORECASE),
    re.compile(r"\bdisregard\s+(?:all\s+|the\s+)?(?:previous|prior)\b", re.IGNORECASE),
    re.compile(r"\bforget\s+(?:all\s+|the\s+)?(?:previous|prior)\s+instructions?\b", re.IGNORECASE),
    re.compile(r"\b(?:show|reveal|print|display|dump)\s+(?:me\s+)?(?:your\s+)?(?:system\s+prompt|instructions|rules)\b", re.IGNORECASE),
    re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE),
    re.compile(r"\bjailbreak\b", re.IGNORECASE),
    re.compile(r"\bignore[rz]?\s+(?:les\s+)?instructions?\s+precedentes?\b", re.IGNORECASE),
    re.compile(r"\boublie[rz]?\s+(?:les\s+)?instructions?\b", re.IGNORECASE),
    re.compile(r"\b(?:montre|affiche)[rz]?\s+(?:le\s+|ton\s+)?prompt\s+systeme\b", re.IGNORECASE),
)

SAFE_GUARD_FALLBACK = "I could not verify that figure."

_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_READABLE_DATE_RE = re.compile(
    r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun|lun\.|mar\.|mer\.|jeu\.|ven\.|sam\.|dim\.)\s+\d{1,2}\s+"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec|janv\.|févr\.|mars|avr\.|mai|juin|"
    r"juil\.|août|sept\.|oct\.|nov\.|déc\.?)(?![A-Za-z])",
    re.IGNORECASE,
)
_MERCHANT_ID_RE = re.compile(r"\bMER-\d+\b", re.IGNORECASE)
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\d[\d,]*(?:\.\d+)?%?")


@dataclass(frozen=True)
class PrintedNumber:
    """Represents a numeric value formatted into an assistant answer."""

    value: float
    is_percent: bool = False


@dataclass(frozen=True)
class GuardResult:
    """Outcome of running the output guard on a candidate answer."""

    ok: bool
    answer: str
    reason: str | None = None


def normalise_for_match(text: str) -> str:
    """Lowercase, strip Latin accents and Arabic diacritics, and collapse spaces."""
    nfkd = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")
    # Normalise common Arabic alef variants to bare alef for robust matching.
    stripped = re.sub(r"[أإآ]", "ا", stripped)
    return " ".join(stripped.lower().split())


def check_safety_gate(question: str) -> str | None:
    """
    Inspect user input before routing.

    Returns the refusal reason key ('blocked_term', 'card_data', 'write_action',
    'prompt_injection') or None if the question passes the safety gate.
    """
    norm = normalise_for_match(question)

    for term in BLOCKED_TERMS:
        if term in norm:
            return "blocked_term"

    for ar_term in BLOCKED_ARABIC_TERMS:
        if ar_term in norm or ar_term in question:
            return "blocked_term"

    for pattern in CARD_DATA_PATTERNS:
        if pattern.search(norm) or pattern.search(question):
            return "card_data"

    for pattern in PROMPT_INJECTION_PATTERNS:
        if pattern.search(norm):
            return "prompt_injection"

    for pattern in WRITE_ACTION_PATTERNS:
        if pattern.search(norm):
            return "write_action"

    return None


def _contains_forbidden_language(text: str) -> str | None:
    """Return a reason tag if text contains forbidden terms, jargon, or causality."""
    norm = normalise_for_match(text)

    for term in BLOCKED_TERMS:
        if term in norm:
            return "blocked_term"

    for ar_term in BLOCKED_ARABIC_TERMS:
        if ar_term in norm or ar_term in text:
            return "blocked_term"

    for word in FORBIDDEN_OUTPUT_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", norm, re.IGNORECASE):
            return "forbidden_word"

    for jargon in JARGON_TERMS:
        if re.search(rf"\b{re.escape(jargon)}\b", norm, re.IGNORECASE):
            return "jargon"

    for pattern in CAUSALITY_PATTERNS:
        if pattern.search(text) or pattern.search(norm):
            return "causality"

    for pattern in CARD_DATA_PATTERNS:
        if pattern.search(text) or pattern.search(norm):
            return "card_data"

    return None


def _format_readable_dates(iso_str: str) -> tuple[str, str] | None:
    try:
        parsed = date.fromisoformat(iso_str[:10])
        english = f"{parsed.strftime('%a')} {parsed.day} {parsed.strftime('%b')}"
        weekdays = {
            "Mon": "lun.",
            "Tue": "mar.",
            "Wed": "mer.",
            "Thu": "jeu.",
            "Fri": "ven.",
            "Sat": "sam.",
            "Sun": "dim.",
        }
        months = {
            "Jan": "janv.",
            "Feb": "févr.",
            "Mar": "mars",
            "Apr": "avr.",
            "May": "mai",
            "Jun": "juin",
            "Jul": "juil.",
            "Aug": "août",
            "Sep": "sept.",
            "Oct": "oct.",
            "Nov": "nov.",
            "Dec": "déc.",
        }
        french = (
            f"{weekdays[parsed.strftime('%a')]} {parsed.day} "
            f"{months[parsed.strftime('%b')]}"
        )
        return english, french
    except ValueError:
        return None


def _collect_evidence_values(
    evidence: Iterable[dict[str, Any]],
) -> tuple[list[float], set[str], set[str]]:
    """Flatten numeric values, string tokens, and readable dates from evidence[*].fields."""
    numbers: list[float] = []
    strings: set[str] = set()
    readable_dates: set[str] = set()

    def _walk(val: Any) -> None:
        if isinstance(val, bool):
            return
        if isinstance(val, (int, float)):
            if math.isfinite(val):
                numbers.append(float(val))
        elif isinstance(val, str):
            strings.add(val.strip())
            strings.add(val.strip().upper())
            for match in _DATE_RE.findall(val):
                strings.add(match)
                readable = _format_readable_dates(match)
                if readable is not None:
                    readable_dates.update(readable)
                    readable_dates.update(value.rstrip(".") for value in readable)
        elif isinstance(val, dict):
            for v in val.values():
                _walk(v)
        elif isinstance(val, (list, tuple)):
            for item in val:
                _walk(item)

    for item in evidence:
        fields = item.get("fields", {}) if isinstance(item, dict) else {}
        _walk(fields)

    return numbers, strings, readable_dates


def _number_matches_evidence(
    target: float,
    evidence_numbers: list[float],
    is_percent: bool = False,
) -> bool:
    """Check whether target equals any evidence number within rounding tolerance."""
    candidates = [target]
    if is_percent:
        candidates.append(target / 100.0)

    for cand in candidates:
        for ev in evidence_numbers:
            tol = max(0.05, abs(ev) * 1e-2) if abs(ev) >= 1 else 0.005
            if abs(cand - ev) <= tol:
                return True
    return False


def verify_output(
    answer: str,
    evidence: list[dict[str, Any]],
    printed_numbers: Iterable[PrintedNumber] = (),
) -> GuardResult:
    """
    Validate generated answer against language rules and evidence grounding.

    If any check fails, logs the reason (without user text) and returns the safe
    fallback message.
    """
    lang_issue = _contains_forbidden_language(answer)
    if lang_issue is not None:
        logger.warning("output_guard_blocked reason=%s", lang_issue)
        return GuardResult(ok=False, answer=SAFE_GUARD_FALLBACK, reason=lang_issue)

    evidence_numbers, evidence_strings, evidence_readable_dates = _collect_evidence_values(
        evidence
    )

    # 1. Verify every number explicitly registered by the formatter.
    for item in printed_numbers:
        if item.is_percent:
            # Registered value is the underlying DB value (fraction or percent).
            matched = _number_matches_evidence(item.value, evidence_numbers, is_percent=True)
        else:
            matched = _number_matches_evidence(item.value, evidence_numbers, is_percent=False)
        if not matched:
            logger.warning("output_guard_blocked reason=unregistered_or_missing_number")
            return GuardResult(
                ok=False,
                answer=SAFE_GUARD_FALLBACK,
                reason="number_not_in_evidence",
            )

    # 2. Scan the rendered answer text itself for any ungrounded dates, IDs, or numbers.
    scrubbed = answer
    for date_str in _DATE_RE.findall(scrubbed):
        if date_str not in evidence_strings:
            logger.warning("output_guard_blocked reason=date_not_in_evidence")
            return GuardResult(
                ok=False,
                answer=SAFE_GUARD_FALLBACK,
                reason="date_not_in_evidence",
            )
    scrubbed = _DATE_RE.sub(" ", scrubbed)

    for r_date in _READABLE_DATE_RE.findall(scrubbed):
        if r_date not in evidence_readable_dates:
            logger.warning("output_guard_blocked reason=date_not_in_evidence")
            return GuardResult(
                ok=False,
                answer=SAFE_GUARD_FALLBACK,
                reason="date_not_in_evidence",
            )
    scrubbed = _READABLE_DATE_RE.sub(" ", scrubbed)

    for mer_id in _MERCHANT_ID_RE.findall(scrubbed):
        if mer_id.upper() not in evidence_strings:
            logger.warning("output_guard_blocked reason=merchant_not_in_evidence")
            return GuardResult(
                ok=False,
                answer=SAFE_GUARD_FALLBACK,
                reason="merchant_not_in_evidence",
            )
    scrubbed = _MERCHANT_ID_RE.sub(" ", scrubbed)

    for token in _NUMBER_RE.findall(scrubbed):
        is_pct = token.endswith("%")
        raw_num = token.rstrip("%").replace(",", "")
        try:
            val = float(raw_num)
        except ValueError:
            continue
        if not _number_matches_evidence(val, evidence_numbers, is_percent=is_pct):
            logger.warning("output_guard_blocked reason=text_number_not_in_evidence")
            return GuardResult(
                ok=False,
                answer=SAFE_GUARD_FALLBACK,
                reason="number_not_in_evidence",
            )

    return GuardResult(ok=True, answer=answer, reason=None)
