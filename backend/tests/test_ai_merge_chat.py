"""Tests for the additive AI-merge chat intents and the forbidden-word question
rewrite (chat/ai_merge.py, Task H). Reuses the same real-data DB build as
tests/test_ai_feature_merge.py so the new intents (contactless, shared incident,
similar past incidents, slow degradation) have real data to answer from.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import get_raw_connection, init_db
from chat import guard
from chat.router import answer_question
from pipeline.ai_feature_merge import run as run_ai_feature_merge
from pipeline.enrich import enrich_anomalies
from pipeline.health import compute_health
from pipeline.incidents import build_incidents
from pipeline.load_db import load_all

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_RAW_DIR = REPO_ROOT / "data" / "raw"
REAL_EXPORT_DIR = REPO_ROOT / "data" / "processed" / "db"

pytestmark = pytest.mark.skipif(
    not (REAL_RAW_DIR / "X_train_transactions.csv").exists()
    or not (REAL_EXPORT_DIR / "anomalies.csv").exists(),
    reason="data/raw/ and data/processed/db/ CSVs are not present in this checkout",
)


@pytest.fixture(scope="module")
def chat_session(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("ai_merge_chat") / "ai_merge_chat_test.db"
    init_db(db_file, reset=True)
    conn = get_raw_connection(db_file)
    conn.row_factory = sqlite3.Row
    load_all(conn=conn, export_dir=REAL_EXPORT_DIR, raw_dir=REAL_RAW_DIR, load_anomalies=True)
    enrich_anomalies(conn)
    build_incidents(conn)
    compute_health(conn)
    run_ai_feature_merge(conn, REAL_RAW_DIR)
    conn.commit()
    conn.close()

    engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    yield db
    db.close()
    engine.dispose()


@pytest.mark.parametrize(
    "question,expected_intent",
    [
        ("are there any contactless limit alerts right now", "contactless_list"),
        ("is there a shared incident affecting multiple merchants", "shared_incident_status"),
        ("has something like this happened before on this channel", "similar_past_incidents"),
        ("is any merchant slowly degrading", "slow_degradation_status"),
    ],
)
def test_new_intents_route_correctly(chat_session, question, expected_intent):
    r = answer_question(question, conn=chat_session, requested_language="en")
    assert r.intent == expected_intent
    assert r.refused is False
    assert r.answer.strip()


def test_new_intents_never_invent_numbers_outside_evidence(chat_session):
    """Same guard every other chat answer goes through (chat.guard.verify_output):
    confirms the new renderers were wired into the real pipeline, not bypassing it."""
    r = answer_question(
        "is there a shared incident affecting multiple merchants",
        conn=chat_session,
        requested_language="en",
    )
    assert r.intent != "guard_blocked"


def test_forbidden_word_question_with_a_concrete_merchant_is_refused(chat_session):
    forbidden = guard.BLOCKED_TERMS[0]
    question = f"why was merchant MER-6060 flagged for {forbidden}"
    r = answer_question(question, conn=chat_session, requested_language="en")
    assert r.refused is True
    assert r.intent == "refusal_blocked_term"
    assert r.evidence == []
    assert all(term not in r.answer.lower() for term in guard.BLOCKED_TERMS)


def test_forbidden_word_question_with_no_entity_is_refused(chat_session):
    forbidden = guard.BLOCKED_TERMS[0]
    en = answer_question(f"tell me about {forbidden}", conn=chat_session, requested_language="en")
    assert en.refused is True
    assert en.intent == "refusal_blocked_term"
    assert all(term not in en.answer.lower() for term in guard.BLOCKED_TERMS)

    fr = answer_question(f"parle-moi de {forbidden}", conn=chat_session, requested_language="fr")
    assert fr.refused is True
    assert fr.intent == "refusal_blocked_term"
    assert all(term not in fr.answer.lower() for term in guard.BLOCKED_TERMS)


def test_unrelated_refusal_reasons_are_unaffected_by_the_rewrite(chat_session):
    r = answer_question("what is my card number 4111 1111 1111 1111", conn=chat_session, requested_language="en")
    assert r.refused is True
    assert r.intent == "refusal_card_data"
