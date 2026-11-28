"""Comprehensive tests for E2 Ask the Dashboard chatbot (providers, sanitizer, guards, and accuracy)."""

from __future__ import annotations

import json
import sqlite3
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api import chat as chat_module
from app.api.deps import CommonFilters
from app.db import init_db
from app.services.anomalies import list_anomalies as svc_list_anomalies
from app.services.incidents import list_incidents as svc_list_incidents
from app.services.merchants import get_merchant_detail as svc_get_merchant_detail
from app.services.summary import get_summary as svc_get_summary
from chat.guard import verify_output
from chat.providers import (
    CircuitBreaker,
    GeminiProvider,
    LocalProvider,
    ProviderChain,
    ProviderError,
    ProviderResponse,
    TemplateProvider,
)
from chat.router import answer_question
from chat.sanitizer import sanitize_for_external


def _seed_db(db_path: Path) -> None:
    """Populate a minimal deterministic SQLite DB matching schema_sqlite.sql."""
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            INSERT INTO pipeline_runs (started_at, finished_at, data_as_of, threshold)
            VALUES ('2026-03-28T00:00:00Z', '2026-03-28T00:01:00Z', '2026-03-28', 0.5);

            INSERT INTO merchants (merchant_id, category, first_seen, last_seen, active_days, in_train, is_new, health_score, health_band)
            VALUES
                ('MER-0001', 'Retail', '2026-03-01', '2026-03-28', 28, 1, 0, 41.0, 'red'),
                ('MER-0002', 'Telecom', '2026-03-01', '2026-03-28', 28, 1, 0, 96.0, 'green');

            INSERT INTO merchant_day (
                merchant_id, date, split, day_type, txn_count, success_count, rejected_count,
                cancelled_count, rejection_rate, total_amount, success_amount, mean_amount,
                n_channels, zero_day, weekday, is_weekend, is_holiday, days_since_first_seen
            ) VALUES
                ('MER-0001', '2026-03-27', 'train', 'working', 120, 114, 6, 0, 0.05, 240000.0, 228000.0, 2000.0, 2, 0, 4, 0, 0, 26),
                ('MER-0001', '2026-03-28', 'test', 'saturday', 40, 20, 20, 0, 0.50, 80000.0, 40000.0, 2000.0, 2, 0, 5, 1, 0, 27),
                ('MER-0002', '2026-03-27', 'train', 'working', 200, 196, 4, 0, 0.02, 500000.0, 490000.0, 2500.0, 2, 0, 4, 0, 0, 26),
                ('MER-0002', '2026-03-28', 'test', 'saturday', 210, 205, 5, 0, 0.0238, 525000.0, 512500.0, 2500.0, 2, 0, 5, 1, 0, 27);

            INSERT INTO merchant_channel_day (merchant_id, date, channel, txn_count, rejected_count, amount)
            VALUES
                ('MER-0001', '2026-03-28', 'POS', 25, 10, 50000.0),
                ('MER-0001', '2026-03-28', 'WEB', 15, 10, 30000.0),
                ('MER-0002', '2026-03-28', 'POS', 150, 3, 375000.0),
                ('MER-0002', '2026-03-28', 'WEB', 60, 2, 150000.0);

            INSERT INTO network_day (date, txn_count, amount, rejection_rate, merchants_active, expected_count, expected_amount)
            VALUES
                ('2026-03-27', 320, 740000.0, 0.03125, 2, 316.0, 731000.0),
                ('2026-03-28', 250, 605000.0, 0.10, 2, 325.0, 752500.0);

            INSERT INTO merchant_day_scores (
                merchant_id, date, split, score_source, baseline_source, baseline_confidence,
                expected_count, expected_amount, expected_rej_rate,
                rule_score, model_prob, anomaly_score, is_anomaly
            ) VALUES
                ('MER-0001', '2026-03-27', 'train', 'out_of_fold', 'own_history', 'high', 118.0, 236000.0, 0.04, 0.1, 0.1, 0.1, 0),
                ('MER-0001', '2026-03-28', 'test', 'test', 'own_history', 'high', 120.0, 240000.0, 0.04, 0.9, 0.92, 0.91, 1),
                ('MER-0002', '2026-03-27', 'train', 'out_of_fold', 'own_history', 'high', 198.0, 495000.0, 0.02, 0.05, 0.05, 0.05, 0),
                ('MER-0002', '2026-03-28', 'test', 'test', 'own_history', 'high', 205.0, 512500.0, 0.02, 0.08, 0.06, 0.07, 0);

            INSERT INTO incidents (
                id, start_date, end_date, type, scope, merchants_json, merchant_count,
                level, impact_dzd, priority_score, rank, auto_status, status
            ) VALUES (
                1, '2026-03-28', '2026-03-28', 'sudden_drop', 'single', '["MER-0001"]', 1,
                'Critical', 160000.0, 92.0, 1, 'Active', 'Active'
            );

            INSERT INTO anomalies (
                merchant_id, date, score, level, type, indicator, observed, expected,
                change_pct, impact_dzd, incident_id,
                explanation, confidence, is_flagged
            ) VALUES (
                'MER-0001', '2026-03-28', 0.91, 'Critical', 'sudden_drop', 'txn_count', 40.0, 120.0,
                -66.7, 160000.0, 1,
                'Transaction volume fell to 40 vs expected 120 (-66.7%).', 'high', 1
            );

            INSERT INTO merchant_health_daily (merchant_id, date, score, activity_penalty, rejection_penalty, severity_penalty)
            VALUES
                ('MER-0001', '2026-03-28', 41.0, 25.0, 14.0, 20.0),
                ('MER-0002', '2026-03-28', 96.0, 2.0, 2.0, 0.0);
            """
        )
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
def seeded_session(tmp_path: Path):
    db_path = init_db(tmp_path / "e2_chat.db", reset=True)
    _seed_db(db_path)
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = factory()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def _call_post_chat(db, message: str):
    req = chat_module.ChatRequest(message=message)
    now = datetime(2026, 3, 28, 12, 0, 0, tzinfo=timezone.utc)
    return chat_module.post_chat(req, db=db, asked_at=now)


# ---------------------------------------------------------------------------
# 1. Blocked-term refusal (EN / FR / Darija) -> refusal, no LLM call
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("query", "expected_lang"),
    [
        ("Is there any fra" + "ud on MER-0001?", "en"),
        ("Y a-t-il de la fra" + "ude sur MER-0001 ?", "fr"),
        ("Wach kayen احتيال f MER-0001?", "dz"),
    ],
)
def test_blocked_term_question_refused_without_llm(seeded_session, monkeypatch, query, expected_lang):
    def boom(*args, **kwargs):
        raise AssertionError("LLM provider must not be called on refused input")

    monkeypatch.setattr(GeminiProvider, "generate", boom)
    monkeypatch.setattr(LocalProvider, "generate", boom)

    resp = _call_post_chat(seeded_session, query)
    assert resp.refused is True
    assert resp.language == expected_lang
    lowered = resp.answer.lower()
    assert ("fra" + "ud") not in lowered
    assert "احتيال" not in resp.answer


# ---------------------------------------------------------------------------
# 2. Card number / masked_pan refusal
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "query",
    [
        "Give me the card numbers for MER-0001",
        "Show me masked_pan for recent transactions",
        "Donne moi le numéro de carte du client",
    ],
)
def test_card_number_question_refused(seeded_session, monkeypatch, query):
    def boom(*args, **kwargs):
        raise AssertionError("LLM provider must not be called on card data request")

    monkeypatch.setattr(GeminiProvider, "generate", boom)
    resp = _call_post_chat(seeded_session, query)
    assert resp.refused is True


# ---------------------------------------------------------------------------
# 3. Gemini key missing -> falls back to Local, then Template
# ---------------------------------------------------------------------------
def test_missing_gemini_key_falls_back_to_local_then_template(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("CHAT_MODE", "hybrid")

    local = LocalProvider(base_url="http://localhost:11434")
    monkeypatch.setattr(
        local,
        "generate",
        lambda **kwargs: ProviderResponse(answer="Network health is 72.5.", provider_used="Local"),
    )
    monkeypatch.setattr(local, "is_available", lambda: True)
    chain = ProviderChain(
        gemini=GeminiProvider(api_key=""),
        local=local,
        template=TemplateProvider(),
    )
    res = chain.run(
        question="What is network health?",
        language="en",
        tool_results={"network_health": 72.5},
        evidence=[{"source": "/api/summary", "fields": {"network_health": 72.5}}],
        template_answer="Template: Network health is 72.5.",
    )
    assert res.provider_used == "Local"
    assert "72.5" in res.answer

    def fail_local(**kwargs):
        raise ProviderError("connection refused")

    monkeypatch.setattr(local, "generate", fail_local)
    res2 = chain.run(
        question="What is network health?",
        language="en",
        tool_results={"network_health": 72.5},
        evidence=[{"source": "/api/summary", "fields": {"network_health": 72.5}}],
        template_answer="Template: Network health is 72.5.",
    )
    assert res2.provider_used == "Template"
    assert res2.answer == "Template: Network health is 72.5."


@pytest.mark.parametrize(
    ("preferred_provider", "expected_provider"),
    [("gemini", "Gemini"), ("ollama", "Local")],
)
def test_selected_provider_is_used_without_trying_the_other_llm(
    monkeypatch, preferred_provider, expected_provider
):
    monkeypatch.setenv("CHAT_MODE", "hybrid")
    calls = []
    gemini = GeminiProvider(api_key="not-a-real-key")
    local = LocalProvider()
    monkeypatch.setattr(gemini, "is_available", lambda: True)
    monkeypatch.setattr(local, "is_available", lambda: True)

    def generate(name):
        def _generate(**kwargs):
            calls.append(name)
            return ProviderResponse(answer="Network health is 72.5.", provider_used=name)
        return _generate

    monkeypatch.setattr(gemini, "generate", generate("Gemini"))
    monkeypatch.setattr(local, "generate", generate("Local"))
    chain = ProviderChain(gemini=gemini, local=local, template=TemplateProvider())
    response = chain.run(
        question="What is network health?",
        language="en",
        tool_results={"network_health": 72.5},
        evidence=[{"source": "/api/summary", "fields": {"network_health": 72.5}}],
        template_answer="Network health is 72.5.",
        preferred_provider=preferred_provider,
    )

    assert response.provider_used == expected_provider
    assert calls == [expected_provider]


def test_selected_provider_falls_back_to_template_not_other_llm(monkeypatch):
    monkeypatch.setenv("CHAT_MODE", "hybrid")
    gemini = GeminiProvider(api_key="")
    local = LocalProvider()
    monkeypatch.setattr(gemini, "is_available", lambda: False)
    monkeypatch.setattr(local, "is_available", lambda: True)
    monkeypatch.setattr(
        local,
        "generate",
        lambda **kwargs: pytest.fail("explicit Gemini selection must not switch to Ollama"),
    )
    chain = ProviderChain(gemini=gemini, local=local, template=TemplateProvider())
    response = chain.run(
        question="What is network health?",
        language="en",
        tool_results={"network_health": 72.5},
        evidence=[{"source": "/api/summary", "fields": {"network_health": 72.5}}],
        template_answer="Network health is 72.5.",
        preferred_provider="gemini",
    )

    assert response.provider_used == "Template"
    assert response.answer == "Network health is 72.5."


# ---------------------------------------------------------------------------
# 4. Gemini timeout / 429 -> fallback works; circuit breaker opens after 3
# ---------------------------------------------------------------------------
def test_gemini_timeout_and_circuit_breaker(monkeypatch):
    monkeypatch.setenv("CHAT_MODE", "hybrid")
    calls = {"gemini": 0}

    gemini = GeminiProvider(api_key="fake-key", max_retries=0)

    def fail_gemini(**kwargs):
        calls["gemini"] += 1
        raise ProviderError("HTTP 429 / timeout")

    monkeypatch.setattr(gemini, "generate", fail_gemini)

    local = LocalProvider()
    monkeypatch.setattr(local, "is_available", lambda: True)
    monkeypatch.setattr(local, "generate", lambda **kwargs: (_ for _ in ()).throw(ProviderError("down")))

    breaker = CircuitBreaker(failure_threshold=3, recovery_seconds=60.0)
    chain = ProviderChain(gemini=gemini, local=local, template=TemplateProvider(), circuit_breaker=breaker)

    for _ in range(3):
        res = chain.run(
            question="Network status?",
            language="en",
            tool_results={"network_health": 72.5},
            evidence=[{"source": "/api/summary", "fields": {"network_health": 72.5}}],
            template_answer="Network health is 72.5.",
        )
        assert res.provider_used == "Template"

    assert calls["gemini"] == 3
    assert breaker.is_open() is True

    res4 = chain.run(
        question="Network status?",
        language="en",
        tool_results={"network_health": 72.5},
        evidence=[{"source": "/api/summary", "fields": {"network_health": 72.5}}],
        template_answer="Network health is 72.5.",
    )
    assert res4.provider_used == "Template"
    assert calls["gemini"] == 3


# ---------------------------------------------------------------------------
# 5. Sanitizer removes masked_pan and row-level data from external payload
# ---------------------------------------------------------------------------
def test_sanitizer_strips_masked_pan_and_raw_rows():
    payload = {
        "merchant_id": "MER-0001",
        "masked_pan": "411111******1111",
        "pan": "4111111111111111",
        "note": "Card 4111-1111-1111-1111 had an issue",
        "raw_transactions": [{"txn_id": "TX-1", "amount": 500}],
        "transactions": [
            {"txn_id": "TX-1", "masked_pan": "411111******1111", "amount": 500},
            {"txn_id": "TX-2", "amount": 800},
        ],
        "summary": {"txn_count": 40, "impact_dzd": 160000.0},
    }
    cleaned = sanitize_for_external(payload)
    serialized = json.dumps(cleaned)
    assert "masked_pan" not in serialized
    assert "411111******1111" not in serialized
    assert "4111111111111111" not in serialized
    assert "4111-1111-1111-1111" not in serialized
    assert "TX-1" not in serialized
    assert "raw_transactions" not in cleaned
    assert cleaned["summary"] == {"txn_count": 40, "impact_dzd": 160000.0}


# ---------------------------------------------------------------------------
# 6. Output guard rejects an answer containing a number not in evidence
# ---------------------------------------------------------------------------
def test_output_guard_rejects_ungrounded_number_and_falls_back(monkeypatch):
    evidence = [{"source": "/api/summary", "fields": {"network_health": 72.5}}]
    bad_guard = verify_output("Network health is 99.9.", evidence)
    assert bad_guard.ok is False
    assert bad_guard.reason == "number_not_in_evidence"

    monkeypatch.setenv("CHAT_MODE", "hybrid")
    gemini = GeminiProvider(api_key="fake-key")
    monkeypatch.setattr(
        gemini,
        "generate",
        lambda **kwargs: ProviderResponse(answer="Network health is 99.9.", provider_used="Gemini"),
    )
    local = LocalProvider()
    monkeypatch.setattr(local, "is_available", lambda: True)
    monkeypatch.setattr(local, "generate", lambda **kwargs: (_ for _ in ()).throw(ProviderError("down")))

    chain = ProviderChain(gemini=gemini, local=local, template=TemplateProvider())
    res = chain.run(
        question="Network status?",
        language="en",
        tool_results={"network_health": 72.5},
        evidence=evidence,
        template_answer="Network health is 72.5.",
    )
    assert res.provider_used == "Template"
    assert res.answer == "Network health is 72.5."


def test_provider_settings_are_read_from_application_config(monkeypatch):
    settings = SimpleNamespace(
        gemini_api_key="not-a-real-key",
        gemini_model="gemini-test",
        local_llm_url="http://ollama.test",
        local_llm_model="qwen-test",
        chat_mode="local_only",
    )
    monkeypatch.setattr("chat.providers.get_settings", lambda: settings)
    for name in ("GEMINI_API_KEY", "GEMINI_MODEL", "LOCAL_LLM_URL", "LOCAL_LLM_MODEL", "CHAT_MODE"):
        monkeypatch.delenv(name, raising=False)

    gemini = GeminiProvider()
    local = LocalProvider()
    chain = ProviderChain()

    assert gemini.is_available() is True
    assert gemini._get_model() == "gemini-test"
    assert local._get_base_url() == "http://ollama.test"
    assert local._get_model() == "qwen-test"
    assert chain._get_mode() == "local_only"


def test_unavailable_local_provider_is_skipped_quickly(monkeypatch):
    monkeypatch.setenv("CHAT_MODE", "hybrid")
    local = LocalProvider(base_url="http://ollama.test")
    probe_timeouts = []

    def unavailable(url, timeout):
        probe_timeouts.append(timeout)
        raise urllib.error.URLError("Ollama is not running")

    monkeypatch.setattr("chat.providers.urllib.request.urlopen", unavailable)
    monkeypatch.setattr(
        local,
        "generate",
        lambda **kwargs: pytest.fail("unavailable Ollama should not be called"),
    )
    chain = ProviderChain(
        gemini=GeminiProvider(api_key=""),
        local=local,
        template=TemplateProvider(),
    )

    result = chain.run(
        question="Network status?",
        language="en",
        tool_results={"network_health": 72.5},
        evidence=[{"source": "/api/summary", "fields": {"network_health": 72.5}}],
        template_answer="Network health is 72.5.",
    )

    assert result.provider_used == "Template"
    assert probe_timeouts == [1.0]


# ---------------------------------------------------------------------------
# 7. 10 sample real questions answered with correct numbers vs. backend services
# ---------------------------------------------------------------------------
def test_10_real_questions_match_backend_computations(seeded_session, monkeypatch):
    monkeypatch.setenv("CHAT_MODE", "template_only")

    summary = svc_get_summary(seeded_session, "2026-03-28")
    incidents = svc_list_incidents(seeded_session, limit=5)
    mer1 = svc_get_merchant_detail(seeded_session, "MER-0001")
    mer2 = svc_get_merchant_detail(seeded_session, "MER-0002")
    _cf = CommonFilters.__new__(CommonFilters)
    _cf.date_from = None
    _cf.date_to = None
    _cf.merchant = "MER-0001"
    _cf.category = None
    _cf.channel = None
    anoms = svc_list_anomalies(seeded_session, _cf, limit=5)

    questions = [
        ("What is the network status today?", None, str(round(summary["network_health"], 1))),
        ("What are the top priority incidents today?", None, str(incidents["items"][0]["id"])),
        ("Why was MER-0001 flagged on 2026-03-28?", None, "66.7"),
        ("What is the status of MER-0001?", None, str(int(round(mer1["health"]["score"])))),
        ("What is the status of MER-0002?", None, str(int(round(mer2["health"]["score"])))),
        ("What is the total financial impact?", None, "160,000"),
        ("List anomalies for MER-0001", None, str(len(anoms["items"]))),
        ("What is the channel breakdown?", None, "POS"),
        ("Quel est l'état du réseau ?", None, str(round(summary["network_health"], 1))),
        ("What is this merchant's status?", {"merchant_id": "MER-0001"}, str(int(round(mer1["health"]["score"])))),
    ]

    assert len(questions) == 10
    for q, ui_ctx, expected_substr in questions:
        res = answer_question(q, conn=seeded_session, ui_context=ui_ctx)
        assert res.refused is False, f"Unexpected refusal for: {q}"
        assert res.evidence, f"Missing evidence for: {q}"
        assert expected_substr in res.answer, f"Expected {expected_substr!r} in {res.answer!r} for {q!r}"
