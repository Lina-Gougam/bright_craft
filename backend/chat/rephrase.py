"""Optional rewording of a final templated answer by a LOCAL model (Ollama, Qwen by default).

Off by default. Enable with CHAT_REPHRASE=1. Never calls an external service
(localhost only). The reworded text is rejected, and the original answer is
returned, if any number or merchant ID differs or a forbidden word appears.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request

from chat.guard import _contains_forbidden_language

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ID = re.compile(r"\bMER-\d+\b", re.IGNORECASE)
_URL = "http://127.0.0.1:11434/api/generate"


def rephrase_enabled() -> bool:
    return os.getenv("CHAT_REPHRASE", "0") == "1"


def _same_facts(old: str, new: str) -> bool:
    return (
        sorted(_NUM.findall(old)) == sorted(_NUM.findall(new))
        and sorted(i.upper() for i in _ID.findall(old)) == sorted(i.upper() for i in _ID.findall(new))
    )


def rephrase(answer: str, language: str = "en") -> str:
    if not rephrase_enabled() or not answer.strip():
        return answer
    lang = "French" if language == "fr" else "English"
    prompt = (
        f"Reword the text below in clear, simple {lang}. Keep every number, date and "
        "ID exactly as written. Do not add facts. Return only the reworded text.\n\n" + answer
    )
    body = json.dumps(
        {"model": os.getenv("CHAT_REPHRASE_MODEL", "qwen2.5"), "prompt": prompt, "stream": False}
    ).encode()
    try:
        req = urllib.request.Request(_URL, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as resp:  # noqa: S310 (localhost only)
            new = str(json.loads(resp.read().decode()).get("response", "")).strip()
    except Exception:
        return answer
    if not new or not _same_facts(answer, new) or _contains_forbidden_language(new):
        return answer
    return new
