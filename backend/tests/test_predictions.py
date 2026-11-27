import csv
import hashlib
from pathlib import Path
import pandas as pd
import pytest

from app.db import get_raw_connection, init_db
from pipeline.load_db import load_all
from pipeline.predictions import check_predictions, generate_predictions


def test_predictions_not_written_when_scores_absent(tmp_db_path: Path, sample_csv_dir: dict, capsys):
    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(conn, export_dir=sample_csv_dir["export"], raw_dir=sample_csv_dir["raw"])
        out_path = tmp_db_path.parent / "y_pred_anomalies.csv"
        tpl_path = sample_csv_dir["raw"] / "y_pred_template.csv"

        res = generate_predictions(conn, tpl_path, out_path)
        assert res["written"] is False
        assert not out_path.exists()
        captured = capsys.readouterr()
        assert "y_pred_anomalies.csv NOT WRITTEN: waiting for merchant_day_scores.csv" in captured.out

        # --check fails loudly when file is missing
        with pytest.raises(FileNotFoundError):
            check_predictions(tpl_path, out_path)
    finally:
        conn.close()


def test_predictions_deterministic_and_check_passes(tmp_db_path: Path, scores_csv_dir: dict):
    tpl_path = scores_csv_dir["raw"] / "y_pred_template.csv"
    # Give template the full 4 columns to test header preservation and 6-decimal rounding
    df_tpl = pd.read_csv(tpl_path)
    df_tpl["is_anomaly"] = ""
    df_tpl["anomaly_score"] = ""
    df_tpl.to_csv(tpl_path, index=False)

    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(conn, export_dir=scores_csv_dir["export"], raw_dir=scores_csv_dir["raw"])
        out1 = tmp_db_path.parent / "y_pred_1.csv"
        out2 = tmp_db_path.parent / "y_pred_2.csv"

        res1 = generate_predictions(conn, tpl_path, out1)
        res2 = generate_predictions(conn, tpl_path, out2)
        assert res1["written"] is True
        assert res1["rows"] == 3

        h1 = hashlib.sha256(out1.read_bytes()).hexdigest()
        h2 = hashlib.sha256(out2.read_bytes()).hexdigest()
        assert h1 == h2

        with open(out1, "r", encoding="utf-8") as f:
            rows = list(csv.reader(f))
        assert rows[0] == ["merchant_id", "date", "is_anomaly", "anomaly_score"]
        assert rows[1] == ["M_01", "2026-03-29", "0", "0.123457"]
        assert rows[2] == ["M_02", "2026-03-29", "0", "0.3"]
        assert rows[3] == ["M_03", "2026-03-29", "1", "0.91"]

        # Check passes on valid file
        check_predictions(tpl_path, out1)

        # Corrupted file fails check
        out1.write_text("merchant_id,date,is_anomaly,anomaly_score\nM_01,2026-03-29,2,0.5\n", encoding="utf-8")
        with pytest.raises(ValueError):
            check_predictions(tpl_path, out1)
    finally:
        conn.close()


def test_predictions_rejects_extra_template_column(tmp_db_path: Path, scores_csv_dir: dict):
    tpl_path = scores_csv_dir["raw"] / "y_pred_template.csv"
    df_tpl = pd.read_csv(tpl_path)
    df_tpl["extra_col"] = "oops"
    df_tpl.to_csv(tpl_path, index=False)

    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(conn, export_dir=scores_csv_dir["export"], raw_dir=scores_csv_dir["raw"])
        with pytest.raises(ValueError, match="unsupported columns"):
            generate_predictions(conn, tpl_path, tmp_db_path.parent / "y_pred.csv")
    finally:
        conn.close()
