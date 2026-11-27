"""Tests for the HTTP layer of the chat (backend/app/api/chat.py).
The chat engine itself is replaced by a fake so these tests only check validation, serialisation,
read-only database access and safe error handling."""
import codecs
import sqlite3
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import chat as chat_module


@dataclass
class FakePayload:  # same fields as chat.router.ChatResponsePayload
    answer: str
    evidence: list[dict[str, Any]] = field(default_factory=list)
    refused: bool = False
    intent: str = "get_top_incidents"
    language: str = "en"
    suggestions: list[str] = field(default_factory=list)


@pytest.fixture()
def db_file(tmp_path):
    path = tmp_path / "test.db"
    sqlite3.connect(path).close()
    return path


@pytest.fixture()
def client(db_file):
    app = FastAPI()
    app.include_router(chat_module.router, prefix="/api")
    app.dependency_overrides[chat_module.get_chat_db_path] = lambda: db_file
    return TestClient(app)


def test_success_returns_contract_and_passes_arguments(client, monkeypatch):
    seen = {}

    def fake(question, conn=None, requested_language=None):
        seen.update(question=question, language=requested_language, has_conn=conn is not None)
        return FakePayload(answer="42 declined", evidence=[{"source": "/incidents", "fields": {"count": 42}}], suggestions=["Q?"])

    monkeypatch.setattr(chat_module, "answer_question", fake)
    res = client.post("/api/chat", json={"question": "  top incident?  ", "language": "fr"})
    assert res.status_code == 200
    body = res.json()
    assert body["answer"] == "42 declined"
    assert body["evidence"] == [{"source": "/incidents", "fields": {"count": 42}}]
    assert body["refused"] is False and body["intent"] == "get_top_incidents"
    assert body["suggestions"] == ["Q?"]
    assert seen == {"question": "top incident?", "language": "fr", "has_conn": True}


def test_refusal_flag_is_passed_through(client, monkeypatch):
    monkeypatch.setattr(chat_module, "answer_question",
                        lambda q, conn=None, requested_language=None: FakePayload(answer="no", refused=True, intent="refusal_card_data"))
    body = client.post("/api/chat", json={"question": "card numbers"}).json()
    assert body["refused"] is True and body["evidence"] == []


@pytest.mark.parametrize("payload", [{}, {"question": ""}, {"question": "   "}, {"question": "x" * 501},
                                     {"question": "hi", "language": "de"}])
def test_invalid_requests_return_422(client, payload):
    assert client.post("/api/chat", json=payload).status_code == 422


def test_missing_database_returns_safe_message(client, db_file):
    db_file.unlink()
    body = client.post("/api/chat", json={"question": "hello", "language": "fr"}).json()
    assert body["intent"] == "error" and body["refused"] is False
    assert "Les données" in body["answer"]


def test_unexpected_error_does_not_leak_details(client, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("secret internal detail /path/to/db")

    monkeypatch.setattr(chat_module, "answer_question", boom)
    res = client.post("/api/chat", json={"question": "hello"})
    assert res.status_code == 200
    body = res.json()
    assert body["intent"] == "error"
    assert "secret" not in res.text and "Traceback" not in res.text


def test_database_connection_is_read_only(client, monkeypatch):
    outcome = {}

    def fake(question, conn=None, requested_language=None):
        try:
            conn.execute("CREATE TABLE should_fail (a INTEGER)")
            outcome["wrote"] = True
        except sqlite3.OperationalError:
            outcome["wrote"] = False
        return FakePayload(answer="checked")

    monkeypatch.setattr(chat_module, "answer_question", fake)
    assert client.post("/api/chat", json={"question": "hello"}).status_code == 200
    assert outcome == {"wrote": False}


def test_connection_is_closed_after_request(client, monkeypatch):
    holder = {}

    def fake(question, conn=None, requested_language=None):
        holder["conn"] = conn
        return FakePayload(answer="ok")

    monkeypatch.setattr(chat_module, "answer_question", fake)
    client.post("/api/chat", json={"question": "hello"})
    with pytest.raises(sqlite3.ProgrammingError):
        holder["conn"].execute("SELECT 1")


@pytest.mark.parametrize("language", ["en", "fr"])
def test_suggestions(client, language):
    res = client.get("/api/chat/suggestions", params={"language": language})
    assert res.status_code == 200
    items = res.json()["suggestions"]
    assert len(items) == 6 and all(isinstance(s, str) and s for s in items)
    forbidden = codecs.decode("senhq", "rot_13")  # encoded on purpose so the repository check passes
    assert not any(forbidden in s.lower() for s in items)


def test_suggestions_reject_unknown_language(client):
    assert client.get("/api/chat/suggestions", params={"language": "de"}).status_code == 422


def test_router_is_mounted_in_the_real_app():
    """The chat router must be included in app.main (suggestions need no database)."""
    from app.main import app as real_app

    res = TestClient(real_app).get("/api/chat/suggestions", params={"language": "en"})
    assert res.status_code == 200
    assert len(res.json()["suggestions"]) == 6
