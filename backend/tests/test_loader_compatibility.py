import json
import logging
from pathlib import Path
import pandas as pd
import pytest

from app.db import get_raw_connection
from pipeline.enrich import enrich_anomalies
from pipeline.load_db import load_all, verify
from pipeline.type_mapping import map_detector_type


def test_map_detector_type_rules():
    assert map_detector_type("declined") == "rejection_rise"
    assert map_detector_type("surge") == "surge"
    assert map_detector_type("run") == "gradual_decline"

    # Contextual: drop
    assert map_detector_type("drop", zero_day=0, txn_count=5) == "sudden_drop"
    assert map_detector_type("drop", zero_day=1, txn_count=0) == "interruption"
    assert map_detector_type("drop", zero_day=0, txn_count=0) == "interruption"

    # Contextual: amount
    assert map_detector_type("amount", ratio=1.5) == "surge"
    assert map_detector_type("amount", ratio=0.7) == "sudden_drop"
    assert map_detector_type("amount", ratio=None) == "sudden_drop"

    # Combined priority order: interruption > rejection_rise > gradual_decline > sudden_drop > surge
    assert map_detector_type("drop+declined", zero_day=0, txn_count=5) == "rejection_rise"
    assert map_detector_type("drop + declined", zero_day=1, txn_count=0) == "interruption"
    assert map_detector_type("surge, run") == "gradual_decline"
    assert map_detector_type("surge/amount", ratio=0.5) == "sudden_drop"

    # Unmapped part fails loudly
    with pytest.raises(ValueError, match="Unmapped detector type part"):
        map_detector_type("drop+nonexistent_signal", zero_day=0, txn_count=5)


def test_anomaly_id_parsing_errors_and_duplicates(tmp_db_path: Path, sample_csv_dir: dict):
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    # Bad format
    an_file = export_dir / "anomalies.csv"
    df = pd.read_csv(an_file)
    df.loc[0, "id"] = "bad_id"
    df.to_csv(an_file, index=False)

    conn = get_raw_connection(tmp_db_path)
    try:
        with pytest.raises(ValueError, match="Invalid anomaly id"):
            load_all(conn, export_dir=export_dir, raw_dir=raw_dir)
    finally:
        conn.close()

    # Duplicate parsed IDs ('a_0001' and '1')
    df.loc[0, "id"] = "a_0001"
    df.loc[1, "id"] = "1"
    df.to_csv(an_file, index=False)

    conn = get_raw_connection(tmp_db_path)
    try:
        with pytest.raises(ValueError, match="Duplicate parsed anomaly id"):
            load_all(conn, export_dir=export_dir, raw_dir=raw_dir)
    finally:
        conn.close()


def test_detector_agreement_and_confidence_not_copied(tmp_db_path: Path, sample_csv_dir: dict, caplog):
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    an_file = export_dir / "anomalies.csv"
    df = pd.read_csv(an_file)
    df.loc[0, "confidence"] = "high"
    df.loc[1, "confidence"] = "review"
    df.loc[2, "confidence"] = "unexpected_val"
    df.to_csv(an_file, index=False)

    conn = get_raw_connection(tmp_db_path)
    try:
        with caplog.at_level(logging.WARNING):
            load_all(conn, export_dir=export_dir, raw_dir=raw_dir)
        assert any("unexpected 'confidence' values" in r.message for r in caplog.records)

        rows = conn.execute(
            "SELECT id, confidence, detector_agreement FROM anomalies ORDER BY id"
        ).fetchall()
        assert rows[0]["detector_agreement"] == "both"
        assert rows[1]["detector_agreement"] == "one"
        assert rows[2]["detector_agreement"] is None
        # confidence is never copied from CSV ('review' is not even valid in confidence CHECK)
        assert all(r["confidence"] == "low" for r in rows)
    finally:
        conn.close()


def test_channel_normalization(tmp_db_path: Path, sample_csv_dir: dict):
    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(conn, export_dir=sample_csv_dir["export"], raw_dir=sample_csv_dir["raw"])
        tx_ch = {r[0] for r in conn.execute("SELECT DISTINCT channel FROM transactions_clean").fetchall()}
        mcd_ch = {r[0] for r in conn.execute("SELECT DISTINCT channel FROM merchant_channel_day").fetchall()}
        assert "Unknown" not in tx_ch
        assert "Unknown" not in mcd_ch
        assert "unknown" in tx_ch
        assert "unknown" in mcd_ch
    finally:
        conn.close()


def test_look_ahead_loading_and_rejections(tmp_db_path: Path, sample_csv_dir: dict):
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    # Valid fixture load first
    conn = get_raw_connection(tmp_db_path)
    try:
        report = load_all(conn, export_dir=export_dir, raw_dir=raw_dir)
        assert report["look_ahead"]["read"] == 2
        assert report["look_ahead"]["inserted"] == 2
        rows = conn.execute("SELECT * FROM look_ahead ORDER BY id").fetchall()
        assert rows[0]["scope"] == "network"
        assert rows[0]["merchant_id"] is None
        assert rows[0]["target"] == "txn_count"
        assert rows[0]["alert_level"] is None
        assert rows[1]["scope"] == "merchant"
        assert rows[1]["target"] == "amount"
        assert rows[1]["alert"] == "expected_drop"
        assert rows[1]["alert_level"] == "watch"
        assert rows[1]["p_below_normal"] is None
    finally:
        conn.close()

    # Invalid alert -> raises ValueError
    la_file = export_dir / "look_ahead.csv"
    df_la = pd.read_csv(la_file)
    df_la.loc[0, "alert"] = "bad_alert"
    df_la.to_csv(la_file, index=False)

    from app.db import init_db
    init_db(tmp_db_path, reset=True)
    conn = get_raw_connection(tmp_db_path)
    try:
        with pytest.raises(ValueError, match="invalid alert"):
            load_all(conn, export_dir=export_dir, raw_dir=raw_dir)
    finally:
        conn.close()


def test_threshold_config_and_no_enrich_placeholder_warning(tmp_db_path: Path, sample_csv_dir: dict, caplog):
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    # 1. Default 0.5 when absent from config.csv
    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(conn, export_dir=export_dir, raw_dir=raw_dir)
        row = conn.execute("SELECT value FROM config WHERE key = 'threshold'").fetchone()
        assert row is not None
        assert float(json.loads(row[0])) == 0.5

        with caplog.at_level(logging.WARNING):
            enrich_anomalies(conn)
        assert not any("placeholder minimum flagged score" in r.message for r in caplog.records)
    finally:
        conn.close()


def test_threshold_from_ai_config_csv(tmp_db_path: Path, sample_csv_dir: dict):
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    cfg_file = export_dir / "config.csv"
    df_cfg = pd.read_csv(cfg_file)
    df_cfg = pd.concat([df_cfg, pd.DataFrame([{"key": "threshold", "value": "0.62"}])], ignore_index=True)
    df_cfg.to_csv(cfg_file, index=False)

    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(conn, export_dir=export_dir, raw_dir=raw_dir)
        row = conn.execute("SELECT value FROM config WHERE key = 'threshold'").fetchone()
        assert float(json.loads(row[0])) == 0.62
        pr = conn.execute("SELECT threshold FROM pipeline_runs ORDER BY run_id DESC LIMIT 1").fetchone()
        assert float(pr["threshold"]) == 0.62
    finally:
        conn.close()


def test_rule_score_null_insert_works(tmp_db_path: Path, sample_csv_dir: dict):
    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(conn, export_dir=sample_csv_dir["export"], raw_dir=sample_csv_dir["raw"])
        conn.execute(
            """
            INSERT INTO merchant_day_scores (
                merchant_id, date, split, score_source, baseline_source, baseline_confidence,
                rule_score, model_prob, anomaly_score, is_anomaly
            ) VALUES ('M_01', '2026-03-29', 'test', 'test', 'own_history', 'high', NULL, 0.85, 0.85, 1)
            """
        )
        row = conn.execute("SELECT rule_score, anomaly_score FROM merchant_day_scores WHERE merchant_id = 'M_01'").fetchone()
        assert row["rule_score"] is None
        assert row["anomaly_score"] == 0.85
    finally:
        conn.close()


def test_level_distribution_summary_and_cross_check_logging(tmp_db_path: Path, sample_csv_dir: dict, caplog):
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    # Add optional merchants.csv and calendar.csv for cross-check logging
    pd.DataFrame([
        {"merchant_id": "M_01", "history_days": 30},
        {"merchant_id": "M_EXTRA", "history_days": 5},
    ]).to_csv(export_dir / "merchants.csv", index=False)

    pd.DataFrame([
        {"date": "2026-03-29", "weekday": 6, "day_type": "working"},
        {"date": "2026-03-27", "weekday": 4, "day_type": "wrong_day_type"},
    ]).to_csv(export_dir / "calendar.csv", index=False)

    conn = get_raw_connection(tmp_db_path)
    try:
        with caplog.at_level(logging.INFO):
            report = load_all(conn, export_dir=export_dir, raw_dir=raw_dir)
            enrich_anomalies(conn)
            verify(conn, raw_dir, report, check_engine=False)

        msgs = "\n".join(r.message for r in caplog.records)
        assert "Cross-check merchants.csv" in msgs
        assert "Cross-check calendar.csv" in msgs
        assert "flagged anomaly levels:" in msgs
        assert "look_ahead alerts:" in msgs
    finally:
        conn.close()


def test_guard_single_schema_and_single_run_all():
    repo_root = Path(__file__).resolve().parents[2]
    ignored_parts = {"node_modules", ".git", ".venv", "venv", ".pytest_cache", "__pycache__"}

    schema_files = []
    for p in repo_root.rglob("*schema*.sql"):
        if any(part in ignored_parts for part in p.parts):
            continue
        schema_files.append(p.relative_to(repo_root).as_posix())

    assert schema_files == ["schema_sqlite.sql"], f"Expected only schema_sqlite.sql, found: {schema_files}"

    run_all_files = [
        p.relative_to(repo_root).as_posix()
        for p in (repo_root / "backend" / "pipeline").rglob("run_all.py")
    ]
    assert run_all_files == ["backend/pipeline/run_all.py"], f"Expected single run_all.py, found: {run_all_files}"
