import logging
from pathlib import Path
import pandas as pd
import pytest

from app.db import get_raw_connection, init_db
from pipeline.load_db import load_all, verify


def test_scores_skipped_cleanly_when_absent(tmp_db_path: Path, sample_csv_dir: dict, caplog):
    conn = get_raw_connection(tmp_db_path)
    try:
        with caplog.at_level(logging.INFO):
            report = load_all(conn, export_dir=sample_csv_dir["export"], raw_dir=sample_csv_dir["raw"])
        assert report["merchant_day_scores"]["read"] == 0
        assert report["merchant_day_scores"]["inserted"] == 0
        assert any("skipping merchant_day_scores load" in r.message for r in caplog.records)
    finally:
        conn.close()


def test_scores_load_derived_columns_and_warnings(tmp_db_path: Path, scores_csv_dir: dict, caplog):
    export_dir = scores_csv_dir["export"]
    raw_dir = scores_csv_dir["raw"]

    # Modify one row to disagree with threshold=0.5 (score=0.30, is_anomaly=1)
    # and make M_01 2026-03-25 score differ from anomalies.csv (0.95) to trigger mismatch warning
    sc_file = export_dir / "merchant_day_scores.csv"
    df_sc = pd.read_csv(sc_file)
    df_sc.loc[df_sc["merchant_id"] == "M_02", "is_anomaly"] = 1
    df_sc.loc[(df_sc["merchant_id"] == "M_01") & (df_sc["date"] == "2026-03-25"), "anomaly_score"] = 0.80
    df_sc.to_csv(sc_file, index=False)

    conn = get_raw_connection(tmp_db_path)
    try:
        with caplog.at_level(logging.WARNING):
            report = load_all(conn, export_dir=export_dir, raw_dir=raw_dir)
            verify(conn, raw_dir, report)

        assert report["merchant_day_scores"]["read"] == 5
        assert report["merchant_day_scores"]["inserted"] == 5

        msgs = "\n".join(r.message for r in caplog.records)
        assert "is_anomaly != (anomaly_score >=" in msgs
        assert "merchant_day_scores vs anomalies" in msgs

        rows = conn.execute(
            "SELECT merchant_id, date, split, score_source, baseline_source, baseline_confidence, expected_count "
            "FROM merchant_day_scores ORDER BY date, merchant_id"
        ).fetchall()
        # 2026-03-24 M_01 is train -> out_of_fold, own_history, low (0 prior active days)
        assert rows[0]["split"] == "train"
        assert rows[0]["score_source"] == "out_of_fold"
        assert rows[0]["baseline_source"] == "own_history"
        assert rows[0]["baseline_confidence"] == "low"
        assert rows[0]["expected_count"] is not None
        # 2026-03-29 M_01 is test -> test
        r_test = [r for r in rows if r["date"] == "2026-03-29" and r["merchant_id"] == "M_01"][0]
        assert r_test["split"] == "test"
        assert r_test["score_source"] == "test"
    finally:
        conn.close()


@pytest.mark.parametrize(
    "case,mutate_fn,err_match",
    [
        (
            "duplicate",
            lambda df: pd.concat([df, df.iloc[[0]]], ignore_index=True),
            "Duplicate",
        ),
        (
            "missing_pair",
            lambda df: df.assign(merchant_id=df["merchant_id"].replace({"M_01": "M_UNKNOWN"})),
            "missing from merchant_day",
        ),
        (
            "bad_score",
            lambda df: df.assign(anomaly_score=1.5),
            "outside \\[0, 1\\]",
        ),
        (
            "missing_template_pair",
            lambda df: df[df["merchant_id"] != "M_03"],
            "missing 1 template test pairs",
        ),
    ],
)
def test_scores_error_cases(tmp_db_path: Path, scores_csv_dir: dict, case, mutate_fn, err_match):
    sc_file = scores_csv_dir["export"] / "merchant_day_scores.csv"
    df_sc = pd.read_csv(sc_file)
    mutate_fn(df_sc).to_csv(sc_file, index=False)

    init_db(tmp_db_path, reset=True)
    conn = get_raw_connection(tmp_db_path)
    try:
        with pytest.raises(ValueError, match=err_match):
            load_all(conn, export_dir=scores_csv_dir["export"], raw_dir=scores_csv_dir["raw"])
    finally:
        conn.close()
