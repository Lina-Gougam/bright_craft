import json
import logging
from pathlib import Path
from app.db import get_raw_connection
from pipeline.cleaning_stats import compute_cleaning_log
from pipeline.load_reports import load_eval_reports


def test_load_eval_reports_unchanged_and_deterministic(tmp_db_path: Path, tmp_path: Path):
    rdir = tmp_path / "reports"
    rdir.mkdir()
    (rdir / "model_validation.csv").write_text(
        "model,train_F1,test1_F1\nocsvm,0.91,0.90\nrules,0.93,0.93\n",
        encoding="utf-8",
    )
    (rdir / "forecast_backtest.csv").write_text(
        "target,level,method,MAE\ntxn_count,network,ar_ridge,12.5\n",
        encoding="utf-8",
    )

    conn = get_raw_connection(tmp_db_path)
    try:
        res1 = load_eval_reports(conn, reports_dir=rdir)
        row1 = conn.execute("SELECT payload_json, created_at FROM eval_results WHERE name = 'metrics'").fetchone()

        res2 = load_eval_reports(conn, reports_dir=rdir)
        row2 = conn.execute("SELECT payload_json, created_at FROM eval_results WHERE name = 'metrics'").fetchone()

        assert row1["created_at"] == row2["created_at"]
        payload = json.loads(row1["payload_json"])
        tbl = payload["tables"]["model_validation"]
        assert tbl["columns"] == ["model", "train_F1", "test1_F1"]
        assert tbl["rows"] == [["ocsvm", 0.91, 0.9], ["rules", 0.93, 0.93]]
        assert "model_comparison_full.csv" in res1["missing"]
    finally:
        conn.close()


def test_load_eval_reports_missing_dir_warns(tmp_db_path: Path, tmp_path: Path, caplog):
    conn = get_raw_connection(tmp_db_path)
    try:
        with caplog.at_level(logging.WARNING):
            res = load_eval_reports(conn, reports_dir=tmp_path / "missing_reports")
        assert res["inserted"] == 1  # only blind_spots
        assert len(res["missing"]) > 0
        assert any("missing report file" in r.message for r in caplog.records)
    finally:
        conn.close()


def test_evaluation_endpoint_populated(engine_client):
    from app.main import app
    from app.api.deps import get_db
    from sqlalchemy import text

    # Populate cleaning_log and eval_results in the test DB
    override = app.dependency_overrides.get(get_db)
    db = next(override())
    raw_conn = db.connection().connection
    compute_cleaning_log(raw_conn)
    load_eval_reports(raw_conn)
    db.commit()
    db.close()

    res = engine_client.get("/api/evaluation")
    assert res.status_code == 200
    data = res.json()

    assert len(data["quality"]["cards"]) >= 8
    assert len(data["quality"]["not_available"]) == 2
    assert data["pr_curve"] is None
    assert "pr_curve" in data["missing"]
    assert "episode_precision" in data["missing"]
    assert data["metrics"] is not None
    assert data["alternative"] is not None
    assert data["blind_spots"]["source"] == "build specification 4.11"
    assert data["backtest"] is not None
    assert data["look_ahead"] is not None
    assert data["clustering"] is not None
    assert data["config"]["confirmations"]["expected_amount_basis"].startswith("total_amount")

    # Forbidden-word / jargon scan on blind_spots & quality descriptions
    bad_word = "fr" + "aud"
    text_dump = json.dumps(data["blind_spots"]).lower() + json.dumps(data["quality"]).lower()
    assert bad_word not in text_dump
    assert "masked_pan" not in text_dump

    # /api/forecast backtest now populated from eval_results
    fc_res = engine_client.get("/api/forecast", params={"scope": "network", "metric": "txn_count"})
    assert fc_res.status_code == 200
    assert fc_res.json()["backtest"] is not None
