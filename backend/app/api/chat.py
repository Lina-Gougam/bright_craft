"""HTTP endpoints for the service-backed chat assistant."""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_now
from app.schemas import ChatResponse
from chat.router import answer_question
from chat.suggestions import get_suggestions

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_QUESTION_CHARS = 500
SAFE_MESSAGES = {
    "en": "The data is not available yet. Please try again later.",
    "fr": "Les données ne sont pas encore disponibles. Veuillez réessayer plus tard.",
    "dz": "البيانات مازال ما توفرتش. عاود جرب من بعد.",
}


class ChatUIContext(BaseModel):
    merchant_id: str | None = None
    date_range: dict[str, str | None] | None = None


class ChatRequest(BaseModel):
    message: str | None = Field(default=None, max_length=MAX_QUESTION_CHARS)
    question: str | None = Field(default=None, max_length=MAX_QUESTION_CHARS)
    lang: Literal["fr", "en", "dz", "auto"] | None = None
    language: Literal["fr", "en", "dz", "auto"] | None = None
    provider: Literal["auto", "gemini", "ollama"] = "auto"
    ui_context: ChatUIContext | None = None

    @model_validator(mode="after")
    def _validate_text(self) -> "ChatRequest":
        raw = self.message if self.message is not None else self.question
        if raw is None or not raw.strip():
            raise ValueError("message must not be empty")
        cleaned = raw.strip()
        if len(cleaned) > MAX_QUESTION_CHARS:
            raise ValueError(f"message exceeds {MAX_QUESTION_CHARS} characters")
        self.message = cleaned
        self.question = cleaned
        return self

    @property
    def resolved_question(self) -> str:
        return self.message or self.question or ""

    @property
    def resolved_language(self) -> str | None:
        val = self.lang if self.lang is not None else self.language
        return None if val in (None, "auto") else val


def _record_exchange(
    db: Session,
    request: ChatRequest,
    response: ChatResponse,
    asked_at: datetime,
) -> None:
    refuse_reason = None
    if response.refused:
        refuse_reason = (
            response.intent.removeprefix("refusal_")
            if response.intent.startswith("refusal_")
            else response.intent
        )
    try:
        db.execute(
            text(
                """
                INSERT INTO chat_log
                    (asked_at, question, lang, intent, evidence_json, answer, refused, refuse_reason)
                VALUES
                    (:asked_at, :question, :lang, :intent, :evidence_json, :answer, :refused, :refuse_reason)
                """
            ),
            {
                "asked_at": asked_at.isoformat(),
                "question": request.resolved_question,
                "lang": response.language,
                "intent": response.intent,
                "evidence_json": json.dumps(response.evidence, ensure_ascii=False, default=str),
                "answer": response.answer,
                "refused": int(response.refused),
                "refuse_reason": refuse_reason,
            },
        )
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.warning("chat exchange logging failed", exc_info=True)


@router.post("/chat", response_model=ChatResponse)
def post_chat(
    request: ChatRequest,
    db: Session = Depends(get_db),
    asked_at: datetime = Depends(get_now),
) -> ChatResponse:
    started = time.perf_counter()
    requested_language = request.resolved_language
    ui_ctx = request.ui_context.model_dump() if request.ui_context is not None else None
    try:
        payload = answer_question(
            request.resolved_question,
            conn=db,
            requested_language=requested_language,
            ui_context=ui_ctx,
            preferred_provider=request.provider,
        )
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        response = ChatResponse(
            answer=payload.answer,
            evidence=payload.evidence,
            provider_used=payload.provider_used,
            refused=payload.refused,
            latency_ms=payload.latency_ms or elapsed_ms,
            intent=payload.intent,
            language=payload.language,
            suggestions=payload.suggestions or get_suggestions(payload.language),
        )
    except SQLAlchemyError:
        logger.warning("chat data unavailable", exc_info=True)
        language = requested_language or "en"
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        response = ChatResponse(
            answer=SAFE_MESSAGES.get(language, SAFE_MESSAGES["en"]),
            evidence=[],
            provider_used="Template",
            refused=False,
            latency_ms=elapsed_ms,
            intent="no_data",
            language=language,
            suggestions=get_suggestions(language if language in ("fr", "en") else "en"),
        )

    logger.info(
        "chat_completed provider=%s intent=%s refused=%s latency_ms=%d",
        response.provider_used,
        response.intent,
        response.refused,
        response.latency_ms,
    )
    _record_exchange(db, request, response, asked_at)
    return response


@router.get("/chat/suggestions")
def chat_suggestions(language: Literal["fr", "en"] = Query("en")) -> dict[str, Any]:
    return {"suggestions": get_suggestions(language)}
