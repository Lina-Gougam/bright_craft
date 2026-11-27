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
    (rdir / "pr_curve.csv").write_text(
        "model,recall,precision\nocsvm,0,1\nocsvm,1,0.5\nrules,0,1\nrules,1,0.25\n",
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
        curve_row = conn.execute("SELECT payload_json FROM eval_results WHERE name = 'pr_curve'").fetchone()
        curve_payload = json.loads(curve_row["payload_json"])
        assert curve_payload["tables"]["pr_curve"]["rows"][0] == ["ocsvm", 0, 1]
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


def test_evaluation_endpoint_populated(engine_client, tmp_path):
    from app.main import app
    from app.api.deps import get_db

    # Create matching raw CSVs (18 clean rows + 211 documented duplicates = 229 rows)
    raw_dir = tmp_path / "raw_eval"
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / "X_train_transactions.csv").write_text(
        "transaction_id\n" + "".join(f"tr_{i}\n" for i in range(153)),
        encoding="utf-8",
    )
    (raw_dir / "X_test_transactions.csv").write_text(
        "transaction_id\n" + "".join(f"te_{i}\n" for i in range(76)),
        encoding="utf-8",
    )

    # Populate cleaning_log and eval_results in the test DB
    override = app.dependency_overrides.get(get_db)
    db = next(override())
    raw_conn = db.connection().connection
    compute_cleaning_log(raw_conn, raw_dir=raw_dir)
    load_eval_reports(raw_conn)
    db.commit()
    db.close()

    res = engine_client.get("/api/evaluation")
    assert res.status_code == 200
    data = res.json()

    assert len(data["quality"]["cards"]) >= 10
    assert len(data["quality"]["not_available"]) == 0
    by_rule = {c["rule_id"]: c for c in data["quality"]["cards"]}
    assert by_rule["CLN-09"]["action"] == "drop"
    assert by_rule["CLN-09"]["rows_affected"] == 211
    assert by_rule["CLN-10"]["action"] == "normalise"
    assert by_rule["CLN-10"]["rows_affected"] == 667
    assert data["pr_curve"] is not None
    assert data["pr_curve"]["chosen"]
    assert data["pr_curve"]["rejected"]
    assert "pr_curve" not in data["missing"]
    for series in data["pr_curve"].values():
        recalls = [point["recall"] for point in series]
        assert recalls == sorted(recalls)
        assert recalls[0] == 0
        assert recalls[-1] == 1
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
