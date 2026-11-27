"""HTTP endpoints for the service-backed chat assistant."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field, field_validator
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
}


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=MAX_QUESTION_CHARS)
    language: Literal["fr", "en", "auto"] | None = None

    @field_validator("question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question must not be empty")
        return value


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
                "question": request.question,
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
    requested_language = None if request.language in (None, "auto") else request.language
    try:
        payload = answer_question(
            request.question,
            conn=db,
            requested_language=requested_language,
        )
        response = ChatResponse(
            answer=payload.answer,
            evidence=payload.evidence,
            refused=payload.refused,
            intent=payload.intent,
            language=payload.language,
            suggestions=payload.suggestions or get_suggestions(payload.language),
        )
    except SQLAlchemyError:
        logger.warning("chat data unavailable", exc_info=True)
        language = requested_language or "en"
        response = ChatResponse(
            answer=SAFE_MESSAGES[language],
            evidence=[],
            refused=False,
            intent="no_data",
            language=language,
            suggestions=get_suggestions(language),
        )

    _record_exchange(db, request, response, asked_at)
    return response


@router.get("/chat/suggestions")
def chat_suggestions(language: Literal["fr", "en"] = Query("en")) -> dict[str, Any]:
    return {"suggestions": get_suggestions(language)}
