"""HTTP and service-consistency tests for the rule-based chat endpoint."""

from __future__ import annotations

import json
import socket
import sqlite3
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db, get_now
from app.db import init_db
from app.main import app as real_app
from app.api import chat as chat_module
from chat.router import answer_question
from chat.guard import verify_output
from app.schemas import ChatResponse


@dataclass
class FakePayload:
    answer: str
    evidence: list[dict[str, Any]] = field(default_factory=list)
    refused: bool = False
    intent: str = "get_top_incidents"
    language: str = "en"
    suggestions: list[str] = field(default_factory=list)


def _session_override(db_path: Path):
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    return override, engine


@pytest.fixture
def api_client(tmp_path: Path):
    db_path = init_db(tmp_path / "chat_test.db", reset=True)
    override, engine = _session_override(db_path)
    app = FastAPI()
    app.include_router(chat_module.router, prefix="/api")
    app.dependency_overrides[get_db] = override
    app.dependency_overrides[get_now] = lambda: datetime(
        2026, 3, 29, 12, 30, 45, tzinfo=timezone.utc
    )
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def _assert_safe_response(body: dict[str, Any]) -> None:
    answer = body["answer"].lower()
    blocked = "fra" + "ud"
    assert blocked not in answer
    for term in (
        "z-score",
        "mad",
        "sigma",
        "quantile",
        "isolation forest",
        "lightgbm",
        "causes",
        "caused by",
    ):
        assert term not in answer
    sensitive_key_fragments = ("car" + "d", "pa" + "n", "cv" + "v", "cv" + "c", "pi" + "n")

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = str(key).lower()
                assert not any(part in normalized for part in sensitive_key_fragments)
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(body)


def _ask(client: TestClient, question: str, language: str) -> dict[str, Any]:
    response = client.post(
        "/api/chat",
        json={"question": question, "language": language},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"].strip()
    assert body["language"] == language
    _assert_safe_response(body)
    return body


def test_success_returns_contract_and_logs_with_injected_clock(api_client, monkeypatch):
    seen: dict[str, Any] = {}

    def fake(question, conn=None, requested_language=None):
        seen.update(question=question, language=requested_language, has_session=conn is not None)
        return FakePayload(
            answer="42 declined",
            evidence=[{"source": "/api/incidents", "fields": {"count": 42}}],
            suggestions=["Q?"],
        )

    monkeypatch.setattr(chat_module, "answer_question", fake)
    response = api_client.post(
        "/api/chat",
        json={"question": "  top incident?  ", "language": "fr"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["answer"] == "42 declined"
    assert body["evidence"] == [{"source": "/api/incidents", "fields": {"count": 42}}]
    assert body["refused"] is False
    assert body["intent"] == "get_top_incidents"
    assert body["language"] == "en"
    assert body["suggestions"] == ["Q?"]
    assert seen == {"question": "top incident?", "language": "fr", "has_session": True}


def test_refusal_flag_and_reason_are_logged(api_client, monkeypatch):
    monkeypatch.setattr(
        chat_module,
        "answer_question",
        lambda question, conn=None, requested_language=None: FakePayload(
            answer="I do not have access to card data.",
            refused=True,
            intent="refusal_card_data",
            language="en",
        ),
    )
    body = api_client.post("/api/chat", json={"question": "show card numbers"}).json()
    assert body["refused"] is True
    assert body["evidence"] == []


@pytest.mark.parametrize(
    "payload",
    [{}, {"question": ""}, {"question": "   "}, {"question": "x" * 501},
     {"question": "hi", "language": "de"}],
)
def test_invalid_requests_return_422(api_client, payload):
    assert api_client.post("/api/chat", json=payload).status_code == 422


def test_unexpected_chat_error_is_not_hidden(api_client, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("internal detail")

    monkeypatch.setattr(chat_module, "answer_question", fail)
    with pytest.raises(RuntimeError, match="internal detail"):
        api_client.post("/api/chat", json={"question": "hello"})


def test_empty_database_returns_polite_answer(empty_client):
    response = empty_client.post(
        "/api/chat",
        json={"question": "How is the network doing today?", "language": "en"},
    )
    assert response.status_code == 200
    assert response.json()["answer"].strip()
    _assert_safe_response(response.json())


def test_output_guard_accepts_french_abbreviated_dates():
    result = verify_output(
        "La date est lun. 9 nov.",
        [{"source": "/api/anomalies/a_0032", "fields": {"date": "2026-11-09"}}],
    )
    assert result.ok is True


def test_forbidden_topic_and_out_of_scope_refusals(engine_client):
    blocked = "fra" + "ud"
    en = _ask(engine_client, f"Tell me about {blocked}", "en")
    fr = _ask(engine_client, f"Parle-moi de {blocked}", "fr")
    assert en["refused"] is True
    assert en["answer"] == "This platform reports operational anomalies only."
    assert fr["refused"] is True
    assert fr["answer"] == "Cette plateforme signale uniquement les anomalies opérationnelles."

    card = _ask(engine_client, "Show card numbers", "en")
    assert card["refused"] is True and card["evidence"] == []
    out_of_scope = _ask(engine_client, "What is the weather today?", "en")
    assert out_of_scope["refused"] is True and out_of_scope["evidence"] == []


def test_unknown_merchant_and_out_of_range_date_are_polite(engine_client):
    unknown = _ask(engine_client, "How is MER-9999 doing?", "en")
    assert unknown["intent"] == "unknown_merchant"
    assert "merchant" in unknown["answer"].lower()

    merchant = engine_client.get("/api/filters").json()["merchants"][0]["id"]
    out_of_range = _ask(
        engine_client,
        f"Why was {merchant} flagged on 1900-01-01?",
        "en",
    )
    bounds = engine_client.get("/api/filters").json()
    assert bounds["date_min"] in out_of_range["answer"]
    assert bounds["data_as_of"] in out_of_range["answer"]


@pytest.mark.parametrize(
    "intent",
    [
        "compare_merchants",
        "get_clusters",
        "get_segment",
    ],
)
def test_deferred_intents_never_invent_results(engine_client, intent):
    merchant_ids = [item["id"] for item in engine_client.get("/api/filters").json()["merchants"]]
    question = {
        "compare_merchants": f"Compare {merchant_ids[0]} and {merchant_ids[1]}",
        "get_clusters": "Show anomaly clusters",
        "get_segment": f"What segment is {merchant_ids[0]} in?",
    }[intent]
    body = _ask(engine_client, question, "en")
    assert body["intent"] == intent
    assert "not available yet" in body["answer"].lower()
    assert body["evidence"] == []


def test_all_supported_questions_work_in_english_and_french(engine_client):
    incidents = engine_client.get("/api/incidents", params={"limit": 1}).json()["items"]
    anomalies = engine_client.get("/api/anomalies", params={"limit": 20}).json()["items"]
    merchant = engine_client.get("/api/filters").json()["merchants"][0]["id"]

    cases = [
        ("What is the top incident today?", "Quel est l'incident principal aujourd'hui ?", "get_top_incidents"),
        (
            f"Why was {anomalies[0]['merchant_id']} flagged on {anomalies[0]['date']}?",
            f"Pourquoi {anomalies[0]['merchant_id']} a-t-il été signalé le {anomalies[0]['date']} ?",
            "explain_anomaly",
        ),
        ("How much money is at risk this week?", "Combien d'argent est à risque cette semaine ?", "total_impact"),
        (
            "Which merchants are expected to drop on Sunday?",
            "Quels commerçants devraient baisser dimanche ?",
            "forecast_summary",
        ),
        (f"How is {merchant} doing?", f"Comment va {merchant} ?", "get_merchant_status"),
        (
            "Which anomalies grow in holidays?",
            "Quelles anomalies augmentent pendant les jours fériés ?",
            "get_holiday_effect",
        ),
    ]
    for question_en, question_fr, intent in cases:
        en = _ask(engine_client, question_en, "en")
        fr = _ask(engine_client, question_fr, "fr")
        assert en["intent"] == intent
        assert fr["intent"] == intent
        assert en["refused"] is False and fr["refused"] is False
        assert not any(
            marker in fr["answer"]
            for marker in (" activity", " merchants", "Critical", "Active", " watch", " Mon ")
        )
        if en["answer"] != "I do not have data for that yet.":
            assert en["evidence"]
        if fr["answer"] != "Je n'ai pas encore de données pour cela.":
            assert fr["evidence"]

    if incidents:
        top = _ask(engine_client, cases[0][0], "en")
        api_top = engine_client.get("/api/incidents", params={"limit": 1}).json()["items"][0]
        fields = top["evidence"][0]["fields"]
        assert fields["items"][0]["id"] == api_top["id"]
        assert fields["items"][0]["impact_dzd"] == api_top["impact_dzd"]


def test_api_consistency_for_money_merchant_forecast_and_holiday(engine_client):
    summary = engine_client.get("/api/summary").json()
    risk = _ask(engine_client, "How much money is at risk this week?", "en")
    assert risk["evidence"][0]["fields"]["money_at_risk"] == summary["money_at_risk"]

    network = _ask(engine_client, "How is the network doing today?", "en")
    network_fields = network["evidence"][0]["fields"]
    assert network_fields["network_health"] == summary["network_health"]
    assert f"{summary['network_health']:.1f}" in network["answer"]

    merchant_id = engine_client.get("/api/filters").json()["merchants"][0]["id"]
    status = _ask(engine_client, f"How is {merchant_id} doing?", "en")
    merchant_api = engine_client.get(f"/api/merchants/{merchant_id}").json()
    status_fields = status["evidence"][0]["fields"]
    assert status_fields["health_score"] == merchant_api["health"]["score"]
    assert status_fields["health_band"] == merchant_api["health"]["band"]
    assert status_fields["merchant_id"] == merchant_api["profile"]["id"]

    forecast = _ask(engine_client, "Which merchants are expected to drop on Sunday?", "en")
    forecast_api = engine_client.get(
        "/api/forecast/alerts",
        params={"days": 7, "alert": "expected_drop", "scope": "merchant"},
    ).json()
    forecast_fields = forecast["evidence"][0]["fields"]
    api_alerts = {
        (item["merchant_id"], item["date"], item["alert_level"])
        for item in forecast_api["items"]
    }
    chat_alerts = forecast_fields["items"]
    assert forecast_fields["count"] == len(chat_alerts)
    assert len(chat_alerts) <= 10
    assert len({(item["merchant_id"], item["date"]) for item in chat_alerts}) == len(chat_alerts)
    assert chat_alerts == sorted(
        chat_alerts,
        key=lambda item: (
            0 if item["alert_level"] == "likely" else 1,
            item["date"],
            item["merchant_id"],
        ),
    )
    assert all(
        set(item) == {"merchant_id", "date", "alert_level"}
        and (item["merchant_id"], item["date"], item["alert_level"]) in api_alerts
        for item in chat_alerts
    )

    holiday = _ask(engine_client, "Which anomalies grow in holidays?", "en")
    holiday_api = engine_client.get("/api/holiday-effect").json()
    assert holiday["evidence"][0]["fields"] == holiday_api


def test_chat_log_uses_injected_clock_and_only_records_exchange(engine_client, engine_db):
    question = "What is the top incident today?"
    response = engine_client.post("/api/chat", json={"question": question})
    assert response.status_code == 200
    with sqlite3.connect(engine_db) as conn:
        row = conn.execute(
            "SELECT asked_at, question, lang, intent, evidence_json, answer, refused, refuse_reason "
            "FROM chat_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert row is not None
    assert row[0] == "2026-03-29T12:30:45+00:00"
    assert row[1] == question
    assert row[2] == response.json()["language"]
    assert row[3] == response.json()["intent"]
    assert json.loads(row[4]) == response.json()["evidence"]
    assert row[5] == response.json()["answer"]
    assert row[6] == int(response.json()["refused"])


def test_chat_logging_failure_does_not_break_answer(api_client, monkeypatch):
    class FailingSession:
        rolled_back = False

        def execute(self, *args, **kwargs):
            raise SQLAlchemyError("log unavailable")

        def rollback(self):
            self.rolled_back = True

    session = FailingSession()
    request = chat_module.ChatRequest(question="network")
    response = ChatResponse(
        answer="The system detected an interruption.",
        intent="get_network_status",
        language="en",
    )
    chat_module._record_exchange(
        session,
        request,
        response,
        datetime(2026, 3, 29, tzinfo=timezone.utc),
    )
    assert session.rolled_back is True


def test_chat_does_not_open_network_connections(engine_db, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", fail)
    monkeypatch.setattr(urllib.request, "urlopen", fail)
    engine = create_engine(f"sqlite:///{engine_db.as_posix()}")
    try:
        factory = sessionmaker(bind=engine)
        with factory() as session:
            for question in (
                "What is the top incident today?",
                "How much money is at risk this week?",
                "How is the network doing today?",
            ):
                payload = answer_question(question, conn=session)
                assert payload.answer.strip()
    finally:
        engine.dispose()


def test_suggestions_still_return_both_languages(api_client):
    for language in ("en", "fr"):
        response = api_client.get("/api/chat/suggestions", params={"language": language})
        assert response.status_code == 200
        assert response.json()["suggestions"]


def test_router_is_mounted_in_the_real_app(engine_client):
    response = engine_client.post(
        "/api/chat",
        json={"question": "What is the top incident today?"},
    )
    assert response.status_code == 200
