"""Chat endpoint: POST /api/chat and GET /api/chat/suggestions.

The assistant itself lives in backend/chat (rule-based, read-only, every number checked against evidence).
This file only does the HTTP part: validate the request, open the database READ-ONLY for the duration of the
request, call chat.router.answer_question, and return the frozen contract
    { answer, evidence: [{source, fields}], refused }
plus the optional extras { intent, language, suggestions }.
Unexpected problems never leak details: the user gets a short safe message with intent = "error"."""
from __future__ import annotations

import logging
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator

from app.config import get_settings
from chat.router import answer_question
from chat.suggestions import get_suggestions
from chat.tools import open_readonly_db

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_QUESTION_CHARS = 500

SAFE_MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "no_database": "The data is not available yet. Please try again later.",
        "error": "Sorry, I could not answer that right now. Please try again.",
    },
    "fr": {
        "no_database": "Les données ne sont pas encore disponibles. Veuillez réessayer plus tard.",
        "error": "Désolé, je n'ai pas pu répondre pour le moment. Veuillez réessayer.",
    },
}


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=MAX_QUESTION_CHARS)
    language: Optional[Literal["fr", "en"]] = None

    @field_validator("question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question must not be empty")
        return value


class ChatResponse(BaseModel):
    answer: str
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    refused: bool = False
    intent: str = ""
    language: str = "en"
    suggestions: list[str] = Field(default_factory=list)


class SuggestionsResponse(BaseModel):
    suggestions: list[str]


def get_chat_db_path() -> Path:
    """Database path from the backend settings (overridable in tests with app.dependency_overrides)."""
    return Path(get_settings().db_path)


def _safe_response(language: str, key: str) -> ChatResponse:
    lang = language if language in SAFE_MESSAGES else "en"
    return ChatResponse(answer=SAFE_MESSAGES[lang][key], refused=False, intent="error", language=lang)


def _payload_to_dict(payload: Any) -> dict[str, Any]:
    if is_dataclass(payload) and not isinstance(payload, type):
        return asdict(payload)
    if hasattr(payload, "model_dump"):
        return payload.model_dump()
    return dict(vars(payload))


@router.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, db_path: Path = Depends(get_chat_db_path)) -> ChatResponse:
    """Answer one question. Read-only: the database is opened with mode=ro and closed after the request."""
    fallback_language = request.language or "en"
    if not db_path.exists():
        return _safe_response(fallback_language, "no_database")
    conn = None
    try:
        conn = open_readonly_db(db_path)
        payload = _payload_to_dict(
            answer_question(request.question, conn=conn, requested_language=request.language)
        )
        return ChatResponse(
            answer=str(payload.get("answer", "")),
            evidence=list(payload.get("evidence") or []),
            refused=bool(payload.get("refused", False)),
            intent=str(payload.get("intent") or ""),
            language=str(payload.get("language") or fallback_language),
            suggestions=[str(s) for s in (payload.get("suggestions") or [])],
        )
    except Exception:  # noqa: BLE001 - never leak internals to the user; the traceback goes to the server log
        logger.exception("chat request failed")
        return _safe_response(fallback_language, "error")
    finally:
        if conn is not None:
            conn.close()


@router.get("/chat/suggestions", response_model=SuggestionsResponse)
def chat_suggestions(language: Literal["fr", "en"] = Query("en")) -> SuggestionsResponse:
    """Example questions for the chat drawer (static, no database access)."""
    return SuggestionsResponse(suggestions=get_suggestions(language))
