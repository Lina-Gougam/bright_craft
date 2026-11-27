from pathlib import Path
from app.db import get_raw_connection
from pipeline.cleaning_stats import NOT_COUNTED_RULES, compute_cleaning_log
from pipeline.load_db import load_all


def test_cleaning_stats_from_fixture(tmp_db_path: Path, sample_csv_dir: dict):
    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(conn, export_dir=sample_csv_dir["export"], raw_dir=sample_csv_dir["raw"])
        res = compute_cleaning_log(conn)
        assert res["cleaning_log_rows"] >= 8

        rows = conn.execute("SELECT rule_id, description, action, rows_affected FROM cleaning_log ORDER BY rule_id").fetchall()
        by_rule = {r["rule_id"]: dict(r) for r in rows}

        assert by_rule["CLN-01"]["rows_affected"] == 18
        assert by_rule["CLN-02"]["action"] == "exclude_from_sums"
        assert by_rule["CLN-03"]["rows_affected"] == 1  # 1 refund in conftest.py
        assert by_rule["CLN-04"]["action"] == "exclude_from_average"
        assert by_rule["CLN-05"]["rows_affected"] == 1  # M_03 'Unknown' -> 'unknown'
        assert by_rule["CLN-07"]["rows_affected"] == 3  # M_02 (03-28) + M_03 (03-24, 03-26) zero_days
        assert by_rule["CLN-08"]["rows_affected"] == 3  # All 3 fixture merchants have <14 active days
        assert any(r["rule_id"].startswith("CLN-06-") for r in rows)
        assert len(NOT_COUNTED_RULES) == 2
    finally:
        conn.close()
