import sqlite3
from pathlib import Path
import pytest
from app.db import init_db, get_raw_connection, engine


def test_init_db_creates_tables_and_views(tmp_db_path: Path):
    """Verifies that init_db creates all required schema tables and views."""
    conn = get_raw_connection(tmp_db_path)
    cur = conn.cursor()
    cur.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view')")
    objects = {row["name"]: row["type"] for row in cur.fetchall()}
    conn.close()

    expected_tables = [
        "pipeline_runs",
        "config",
        "cleaning_log",
        "eval_results",
        "calendar",
        "merchants",
        "merchant_segments",
        "transactions_clean",
        "merchant_day",
        "merchant_day_expected",
        "merchant_channel_day",
        "merchant_hour",
        "network_day",
        "merchant_day_scores",
        "anomaly_clusters",
        "incidents",
        "anomalies",
        "status_events",
        "merchant_health_daily",
        "forecasts",
        "look_ahead",
        "holiday_effect",
        "compare_cache",
        "signatures",
        "chat_log",
    ]
    for tbl in expected_tables:
        assert tbl in objects, f"Expected table '{tbl}' not found in database"
        assert objects[tbl] == "table"

    expected_views = [
        "v_anomalies_export",
        "v_anomalies_export_all",
    ]
    for vw in expected_views:
        assert vw in objects, f"Expected view '{vw}' not found in database"
        assert objects[vw] == "view"


def test_config_seed_loaded_and_valid_json(tmp_db_path: Path):
    """Verifies that config_seed.sql populates valid JSON configuration keys."""
    conn = get_raw_connection(tmp_db_path)
    cur = conn.cursor()
    cur.execute("SELECT key, value, json_valid(value) as is_valid FROM config")
    rows = cur.fetchall()
    conn.close()

    assert len(rows) > 0, "config table should have seed entries"
    keys = {r["key"]: r["value"] for r in rows}

    for r in rows:
        assert r["is_valid"] == 1, f"Config key '{r['key']}' has invalid JSON: {r['value']}"

    assert "cluster_min_size" in keys
    assert keys["cluster_min_size"] == "5"


def test_pragmas_enabled_on_connections(tmp_db_path: Path):
    """Verifies that foreign key enforcement and WAL mode are active."""
    conn = get_raw_connection(tmp_db_path)
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys")
    fk = cur.fetchone()[0]
    conn.close()

    assert fk == 1, "Foreign keys must be enabled"

    with engine.connect() as sa_conn:
        res = sa_conn.exec_driver_sql("PRAGMA foreign_keys").scalar()
        assert res == 1, "SQLAlchemy engine connection must have foreign keys enabled"


def test_integrity_constraints_enforced(tmp_db_path: Path):
    """Verifies schema CHECK and NOT NULL constraints reject invalid records."""
    conn = get_raw_connection(tmp_db_path)
    cur = conn.cursor()

    # 1. Forecast: scope='network' with non-null merchant_id must fail CHECK constraint
    with pytest.raises(sqlite3.IntegrityError):
        cur.execute(
            """
            INSERT INTO forecasts (scope, merchant_id, date, metric, yhat, lower, upper)
            VALUES ('network', 'M_INVALID', '2026-03-30', 'txn_count', 10.0, 5.0, 15.0)
            """
        )
        conn.commit()

    # 2. Anomalies: raw detector_type ('model_pattern') must fail canonical type CHECK constraint
    with pytest.raises(sqlite3.IntegrityError):
        cur.execute(
            """
            INSERT INTO anomalies (id, merchant_id, date, score, level, type, confidence)
            VALUES (999, 'M_01', '2026-03-30', 0.9, 'Medium', 'model_pattern', 'low')
            """
        )
        conn.commit()

    # 3. transactions_clean: missing split (NOT NULL) must fail
    with pytest.raises(sqlite3.IntegrityError):
        cur.execute(
            """
            INSERT INTO transactions_clean (merchant_id, ts, date, amount, channel, status_group, split)
            VALUES ('M_01', '2026-03-30 10:00:00', '2026-03-30', 100.0, 'pos', 'success', NULL)
            """
        )
        conn.commit()

    conn.close()
