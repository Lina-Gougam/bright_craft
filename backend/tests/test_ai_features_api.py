"""Tests for the additive AI-feature API endpoints (app/api/ai_features.py, Tasks
A, B, D, F, G, I). Builds its own TestClient fixture around a throwaway DB merged
with the real AI-feature data (see tests/test_ai_feature_merge.py for why real data
is used here instead of a synthetic fixture), rather than reusing the shared
engine_client fixture from conftest.py, so this file can never affect any other
test's fixtures.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db, get_now
from app.db import get_raw_connection, init_db
from app.main import app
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
def ai_merge_db_path(tmp_path_factory) -> Path:
    db_file = tmp_path_factory.mktemp("ai_merge_api") / "ai_merge_api_test.db"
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
    return db_file


@pytest.fixture
def ai_client(ai_merge_db_path: Path):
    db_url = f"sqlite:///{ai_merge_db_path.as_posix()}"
    test_engine = create_engine(db_url, connect_args={"check_same_thread": False})

    @event.listens_for(test_engine, "connect")
    def _set_pragmas(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_now] = lambda: datetime(2026, 11, 27, 12, 0, 0, tzinfo=timezone.utc)
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_new_merchant_endpoint(ai_client):
    r = ai_client.get("/api/new-merchant/MER-6060")
    assert r.status_code == 200
    body = r.json()
    assert body["merchant_id"] == "MER-6060"
    assert "estimates" in body


def test_contactless_alerts_endpoint(ai_client):
    r = ai_client.get("/api/contactless-alerts?limit=5")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) > 0
    assert len(items) <= 5
    assert all("merchant_id" in it and "status" in it for it in items)


def test_shared_incidents_endpoint(ai_client):
    r = ai_client.get("/api/shared-incidents")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) >= 1
    assert "observed_rate" in items[0]


def test_slow_degradation_endpoint_runs_clean(ai_client):
    r = ai_client.get("/api/slow-degradation")
    assert r.status_code == 200
    assert "items" in r.json()


def test_threshold_simulation_endpoint(ai_client):
    r = ai_client.get("/api/threshold-simulation")
    assert r.status_code == 200
    body = r.json()
    assert len(body["real"]) > 0
    assert len(body["synthetic"]) > 0


def test_bank_report_endpoint_renders_markdown_with_disclaimer(ai_client):
    r = ai_client.get("/api/bank-report/MER-6060")
    assert r.status_code == 200
    md = r.json()["markdown"]
    assert "MER-6060" in md
    assert "operational" in md.lower() or "opérationnel" in md.lower()


def test_bank_report_unknown_merchant_is_a_clean_404_not_an_exception(ai_client):
    r = ai_client.get("/api/bank-report/MER-DOES-NOT-EXIST")
    assert r.status_code == 404


def test_feedback_roundtrip_uses_the_public_a_underscore_id_format(ai_client):
    # anomalies are exposed publicly as "a_0001" etc; the feedback endpoints must
    # speak the same format rather than a raw internal integer id.
    anomalies = ai_client.get("/api/anomalies?limit=1").json()["items"]
    assert anomalies, "fixture DB has no anomalies to attach feedback to"
    anomaly_id = anomalies[0]["id"]
    assert anomaly_id.startswith("a_")

    post = ai_client.post(
        "/api/anomaly-feedback",
        json={"anomaly_id": anomaly_id, "action": "confirm", "reason": "test", "actor": "qa"},
    )
    assert post.status_code == 200
    assert post.json()["anomaly_id"] == anomaly_id

    log = ai_client.get(f"/api/anomaly-feedback?anomaly_id={anomaly_id}")
    assert log.status_code == 200
    items = log.json()["items"]
    assert any(it["anomaly_id"] == anomaly_id and it["action"] == "confirm" for it in items)


def test_feedback_rejects_malformed_anomaly_id(ai_client):
    r = ai_client.post(
        "/api/anomaly-feedback",
        json={"anomaly_id": "not-a-valid-id", "action": "confirm"},
    )
    assert r.status_code == 422


def test_feedback_adjustment_endpoint_is_read_only_and_additive(ai_client):
    """This endpoint is a deliberate, non-invasive design choice: operator feedback
    informs a nudge shown alongside an incident's existing priority_score/rank,
    rather than being folded directly into bright_craft's own, already-tested
    incident_rules.rank_incidents computation."""
    incidents = ai_client.get("/api/incidents").json()["items"]
    assert incidents, "fixture DB has no incidents"
    incident_id = incidents[0]["id"]
    assert incident_id.startswith("i_")

    r = ai_client.get(f"/api/incidents/{incident_id}/feedback-adjustment")
    assert r.status_code == 200
    body = r.json()
    assert body["incident_id"] == incident_id
    assert isinstance(body["priority_score_adjustment"], (int, float))

    r_bad = ai_client.get("/api/incidents/i_999999/feedback-adjustment")
    assert r_bad.status_code == 404
