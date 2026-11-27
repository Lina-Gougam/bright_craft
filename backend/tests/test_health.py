from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app
from app.config import get_settings
from app.db import init_db, get_raw_connection

client = TestClient(app)


def test_health_check_when_db_missing(tmp_path: Path, monkeypatch):
    """When DB file does not exist, /api/health returns status ok and data_as_of null."""
    missing_db = tmp_path / "nonexistent.db"
    monkeypatch.setenv("DB_PATH", str(missing_db))
    get_settings.cache_clear()

    try:
        response = client.get("/api/health")
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ok"
        assert payload["data_as_of"] is None
    finally:
        get_settings.cache_clear()


def test_health_check_when_pipeline_runs_empty(tmp_db_path: Path, monkeypatch):
    """When DB exists but pipeline_runs is empty, data_as_of is null."""
    monkeypatch.setenv("DB_PATH", str(tmp_db_path))
    get_settings.cache_clear()

    try:
        response = client.get("/api/health")
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ok"
        assert payload["data_as_of"] is None
    finally:
        get_settings.cache_clear()


def test_health_check_returns_latest_data_as_of(tmp_db_path: Path, monkeypatch):
    """When pipeline_runs has rows, /api/health returns the latest data_as_of."""
    conn = get_raw_connection(tmp_db_path)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO pipeline_runs (started_at, finished_at, git_commit, data_as_of)
        VALUES ('2026-03-28T10:00:00Z', '2026-03-28T10:01:00Z', 'abc1234', '2026-03-28'),
               ('2026-03-29T10:00:00Z', '2026-03-29T10:01:00Z', 'def5678', '2026-03-29')
        """
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("DB_PATH", str(tmp_db_path))
    get_settings.cache_clear()

    try:
        response = client.get("/api/health")
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ok"
        assert payload["data_as_of"] == "2026-03-29"
    finally:
        get_settings.cache_clear()
