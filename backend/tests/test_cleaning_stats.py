import pytest
from pathlib import Path
from app.db import get_raw_connection
from pipeline.cleaning_stats import NOT_COUNTED_RULES, _count_csv_data_rows, compute_cleaning_log
from pipeline.load_db import load_all


def _write_dummy_raw_csvs(raw_dir: Path, train_rows: int, test_rows: int) -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    # Intentionally omit masked_pan; _count_csv_data_rows only counts lines and never parses columns
    header = "transaction_id,merchant_id\n"
    (raw_dir / "X_train_transactions.csv").write_text(
        header + "".join(f"tr_{i},M_01\n" for i in range(train_rows)),
        encoding="utf-8",
    )
    (raw_dir / "X_test_transactions.csv").write_text(
        header + "".join(f"te_{i},M_01\n" for i in range(test_rows)),
        encoding="utf-8",
    )


def test_cleaning_stats_from_fixture(tmp_db_path: Path, sample_csv_dir: dict, tmp_path: Path):
    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(conn, export_dir=sample_csv_dir["export"], raw_dir=sample_csv_dir["raw"])
        # 18 clean rows + 211 documented duplicates = 229 raw rows (153 train + 76 test)
        raw_dir = tmp_path / "raw_matching"
        _write_dummy_raw_csvs(raw_dir, train_rows=153, test_rows=76)

        res = compute_cleaning_log(conn, raw_dir=raw_dir)
        assert res["cleaning_log_rows"] >= 10

        rows = conn.execute("SELECT rule_id, description, action, rows_affected FROM cleaning_log ORDER BY rule_id").fetchall()
        by_rule = {r["rule_id"]: dict(r) for r in rows}

        assert by_rule["CLN-01"]["rows_affected"] == 18
        assert by_rule["CLN-02"]["action"] == "exclude_from_sums"
        assert by_rule["CLN-03"]["rows_affected"] == 1  # 1 refund in conftest.py
        assert by_rule["CLN-04"]["action"] == "exclude_from_average"
        assert by_rule["CLN-05"]["rows_affected"] == 1  # M_03 'Unknown' -> 'unknown'
        assert by_rule["CLN-07"]["rows_affected"] == 3  # M_02 (03-28) + M_03 (03-24, 03-26) zero_days
        assert by_rule["CLN-08"]["rows_affected"] == 3  # All 3 fixture merchants have <14 active days
        assert by_rule["CLN-09"]["action"] == "drop"
        assert by_rule["CLN-09"]["rows_affected"] == 211
        assert "153" in by_rule["CLN-09"]["description"] and "58" in by_rule["CLN-09"]["description"]
        assert by_rule["CLN-10"]["action"] == "normalise"
        assert by_rule["CLN-10"]["rows_affected"] == 667
        assert "475" in by_rule["CLN-10"]["description"] and "192" in by_rule["CLN-10"]["description"]
        assert any(r["rule_id"].startswith("CLN-06-") for r in rows)
        assert NOT_COUNTED_RULES == []
    finally:
        conn.close()


def test_cleaning_stats_duplicate_mismatch_aborts(tmp_db_path: Path, sample_csv_dir: dict, tmp_path: Path):
    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(conn, export_dir=sample_csv_dir["export"], raw_dir=sample_csv_dir["raw"])
        raw_dir = tmp_path / "raw_mismatch"
        _write_dummy_raw_csvs(raw_dir, train_rows=100, test_rows=100)  # 200 - 18 = 182 != 211

        with pytest.raises(ValueError, match="Duplicate cross-check mismatch"):
            compute_cleaning_log(conn, raw_dir=raw_dir)

        count = conn.execute("SELECT COUNT(*) FROM cleaning_log").fetchone()[0]
        assert count == 0
    finally:
        conn.close()


def test_count_csv_data_rows_does_not_parse_card_columns(tmp_path: Path):
    p = tmp_path / "dummy.csv"
    p.write_text("col_a,masked_pan\n1,IGNORE_ME\n2,IGNORE_ME\n", encoding="utf-8")
    assert _count_csv_data_rows(p) == 2
