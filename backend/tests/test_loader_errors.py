from pathlib import Path
import pandas as pd
import pytest
from app.db import get_raw_connection
from pipeline.load_db import load_all


@pytest.mark.parametrize("bad_col", ["masked_pan", "pan", "card", "card_number"])
def test_prohibited_card_column_aborts(tmp_db_path: Path, sample_csv_dir: dict, bad_col: str):
    """Verifies that any prohibited card/PAN column immediately aborts loading."""
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    # Inject prohibited column into transactions_clean.csv
    txn_file = export_dir / "transactions_clean.csv"
    df = pd.read_csv(txn_file)
    df[bad_col] = "4111****1111"
    df.to_csv(txn_file, index=False)

    conn = get_raw_connection(tmp_db_path)
    try:
        with pytest.raises(ValueError, match="Security policy violation"):
            load_all(conn, export_dir=export_dir, raw_dir=raw_dir)
    finally:
        conn.close()


def test_missing_required_column_aborts(tmp_db_path: Path, sample_csv_dir: dict):
    """Verifies that missing a required column raises a clear ValueError."""
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    md_file = export_dir / "merchant_day.csv"
    df = pd.read_csv(md_file)
    df = df.drop(columns=["total_amount"])
    df.to_csv(md_file, index=False)

    conn = get_raw_connection(tmp_db_path)
    try:
        with pytest.raises(ValueError, match="missing required columns"):
            load_all(conn, export_dir=export_dir, raw_dir=raw_dir)
    finally:
        conn.close()


def test_unmapped_anomaly_type_aborts(tmp_db_path: Path, sample_csv_dir: dict):
    """Verifies that unmapped raw detector types abort stub anomaly loading."""
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    an_file = export_dir / "anomalies.csv"
    df = pd.read_csv(an_file)
    df.loc[0, "type"] = "COMPLETELY_UNKNOWN_TYPE"
    df.to_csv(an_file, index=False)

    conn = get_raw_connection(tmp_db_path)
    try:
        with pytest.raises(ValueError, match="Unmapped raw anomaly detector types"):
            load_all(conn, export_dir=export_dir, raw_dir=raw_dir, stub_anomalies=True)
    finally:
        conn.close()
