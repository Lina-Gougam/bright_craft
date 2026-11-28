"""Privacy sanitizer for external LLM calls.

Strips masked_pan, card-related fields, PAN-like digit patterns, and any
row-level transaction data before data is sent to external APIs (e.g. Gemini).
"""

from __future__ import annotations

import re
from typing import Any

# Keys that must never leave the local backend.
SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "masked_pan",
        "pan",
        "card_number",
        "card_no",
        "card_data",
        "cardholder",
        "cvv",
        "cvc",
        "pin",
        "pin_code",
        "card_hash",
        "auth_code",
    }
)

# Keys representing raw row-level transaction lists.
ROW_LEVEL_CONTAINER_KEYS: frozenset[str] = frozenset(
    {
        "raw_transactions",
        "transaction_rows",
        "transactions_raw",
        "rows",
    }
)

# Fields that identify an individual transaction row (not an aggregate).
ROW_LEVEL_ITEM_KEYS: frozenset[str] = frozenset(
    {
        "txn_id",
        "transaction_id",
        "masked_pan",
        "card_hash",
        "auth_code",
    }
)

# Matches 13-19 digit PANs (with optional spaces/hyphens) or masked PANs like 411111******1111 / ****-****-****-1234.
_PAN_PATTERN = re.compile(
    r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)"
    r"|\b\d{4,6}[*xX]{4,10}\d{2,4}\b"
    r"|(?:[*xX]{4}[ -]?){2,3}\d{4}\b"
)

_MAX_LIST_ITEMS = 25


def contains_pan_pattern(text: str) -> bool:
    """Return True if text contains a PAN or masked-PAN pattern."""
    if not text:
        return False
    return bool(_PAN_PATTERN.search(text))


def redact_pan_text(text: str) -> str:
    """Replace any PAN or masked-PAN patterns in text with [REDACTED]."""
    if not text:
        return text
    return _PAN_PATTERN.sub("[REDACTED]", text)


def _is_raw_transaction_row(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    lowered = {str(k).lower() for k in item.keys()}
    return bool(lowered & ROW_LEVEL_ITEM_KEYS)


def sanitize_for_external(payload: Any, *, _depth: int = 0) -> Any:
    """Recursively strip masked_pan, PAN patterns, and row-level transaction data.

    Only small aggregated summaries/metrics are permitted to pass through to an
    external LLM API.
    """
    if _depth > 12:
        return None

    if payload is None or isinstance(payload, (bool, int, float)):
        return payload

    if isinstance(payload, str):
        return redact_pan_text(payload)

    if isinstance(payload, dict):
        cleaned: dict[str, Any] = {}
        for key, value in payload.items():
            key_lower = str(key).lower()
            if key_lower in SENSITIVE_KEYS or "masked_pan" in key_lower:
                continue
            if key_lower in ROW_LEVEL_CONTAINER_KEYS:
                continue
            if key_lower == "transactions" and isinstance(value, list):
                # Allow aggregate dict/count, never a list of raw transaction rows.
                if any(_is_raw_transaction_row(item) for item in value) or len(value) > _MAX_LIST_ITEMS:
                    continue
            sanitized_val = sanitize_for_external(value, _depth=_depth + 1)
            cleaned[key] = sanitized_val
        return cleaned

    if isinstance(payload, (list, tuple)):
        # Drop any list that contains raw transaction rows.
        filtered = [item for item in payload if not _is_raw_transaction_row(item)]
        if len(filtered) > _MAX_LIST_ITEMS:
            filtered = filtered[:_MAX_LIST_ITEMS]
        return [sanitize_for_external(item, _depth=_depth + 1) for item in filtered]

    return redact_pan_text(str(payload))
