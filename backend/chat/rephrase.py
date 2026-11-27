"""Optional rewording of a final templated answer by a LOCAL model (Ollama, Qwen2.5:3b by default).

Off by default. Enable with CHAT_REPHRASE=1. Never calls an external service
(localhost only). The reworded text is rejected, and the original answer is
returned, if any number, date, or merchant ID differs, a forbidden word appears,
or verify_output fails.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Any

from chat.guard import _contains_forbidden_language, verify_output

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ID = re.compile(r"\b(?:MER-\d+|M_\d{2})\b", re.IGNORECASE)


def rephrase_enabled() -> bool:
    return os.getenv("CHAT_REPHRASE", "0") == "1"


def _same_facts(old: str, new: str) -> bool:
    return (
        sorted(_NUM.findall(old)) == sorted(_NUM.findall(new))
        and sorted(i.upper() for i in _ID.findall(old)) == sorted(i.upper() for i in _ID.findall(new))
    )


def rephrase(
    answer: str,
    language: str = "en",
    evidence: list[dict[str, Any]] | None = None,
) -> str:
    if not rephrase_enabled() or not answer.strip():
        return answer
    lang = "French" if language == "fr" else "English"
    prompt = (
        f"Reword the text below in clear, simple {lang} for a banking operations analyst. "
        "Keep every number, percentage, readable date (such as Mon 19 Oct), and merchant/incident ID "
        "exactly as written. Do not add facts or causes. Return only the reworded text.\n\n" + answer
    )
    base_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    model = os.getenv("CHAT_REPHRASE_MODEL", os.getenv("CHAT_LLM_MODEL", "qwen2.5:3b"))
    body = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0},
        }
    ).encode("utf-8")
    try:
        req = urllib.request.Request(
            f"{base_url}/api/generate",
            data=body,
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310 (localhost only)
            new = str(json.loads(resp.read().decode("utf-8")).get("response", "")).strip()
    except Exception:
        return answer
    if not new or not _same_facts(answer, new) or _contains_forbidden_language(new):
        return answer
    if evidence is not None and not verify_output(new, evidence).ok:
        return answer
    return new
