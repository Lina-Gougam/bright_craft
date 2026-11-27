import json
from pathlib import Path
from pipeline.load_db import load_all, verify
from app.db import get_raw_connection


def test_loader_end_to_end(tmp_db_path: Path, sample_csv_dir: dict):
    """Tests complete ingestion, transformations, derivations, and verification."""
    conn = get_raw_connection(tmp_db_path)
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    report = load_all(
        conn=conn,
        export_dir=export_dir,
        raw_dir=raw_dir,
        stub_anomalies=True,
    )

    verify(conn, raw_dir, report)

    cur = conn.cursor()

    # 1. Merchants table (3 merchants)
    cur.execute("SELECT merchant_id, category, first_seen, last_seen, active_days, in_train FROM merchants ORDER BY merchant_id")
    merchants = cur.fetchall()
    assert len(merchants) == 3
    assert merchants[0]["merchant_id"] == "M_01"
    assert merchants[0]["category"] == "retail"
    assert merchants[0]["active_days"] == 6
    assert merchants[0]["in_train"] == 1
    assert merchants[1]["merchant_id"] == "M_02"
    assert merchants[1]["category"] == "grocery"
    # M_02 had 1 zero-day (2026-03-28), so active_days == 5
    assert merchants[1]["active_days"] == 5

    # 2. Calendar table: 6 merchant_day dates + 7 forecast window days = 13 dates
    cur.execute("SELECT COUNT(*) FROM calendar")
    assert cur.fetchone()[0] == 13

    cur.execute("SELECT date, day_type, is_weekend FROM calendar WHERE date IN ('2026-03-26', '2026-03-27', '2026-03-28', '2026-03-29') ORDER BY date")
    cal_days = {r["date"]: (r["day_type"], r["is_weekend"]) for r in cur.fetchall()}
    assert cal_days["2026-03-26"] == ("working", 0)
    assert cal_days["2026-03-27"] == ("friday", 1)
    assert cal_days["2026-03-28"] == ("saturday", 1)
    assert cal_days["2026-03-29"] == ("working", 0)

    # 3. merchant_day & merchant_day_expected tables (3 merchants x 6 days = 18 rows)
    cur.execute("SELECT COUNT(*) FROM merchant_day")
    assert cur.fetchone()[0] == 18
    cur.execute("SELECT COUNT(*) FROM merchant_day_expected")
    assert cur.fetchone()[0] == 18

    # 4. transactions_clean: hour derivation and split matching
    cur.execute("SELECT merchant_id, ts, date, hour, split FROM transactions_clean ORDER BY date, ts")
    txns = cur.fetchall()
    assert len(txns) == 18
    assert txns[0]["hour"] == 9
    assert txns[0]["split"] == "train"
    # 2026-03-26 has date-only ts -> hour is None
    mar26_txns = [t for t in txns if t["date"] == "2026-03-26"]
    assert all(t["hour"] is None for t in mar26_txns)
    # 2026-03-29 -> split='test'
    mar29_txns = [t for t in txns if t["date"] == "2026-03-29"]
    assert all(t["split"] == "test" for t in mar29_txns)

    # 5. forecasts: target mappings, empty merchant_id converted to NULL, and skipped report
    cur.execute("SELECT scope, merchant_id, metric, yhat FROM forecasts ORDER BY id")
    fcs = cur.fetchall()
    assert len(fcs) == 3
    assert fcs[0]["scope"] == "network"
    assert fcs[0]["merchant_id"] is None
    assert fcs[0]["metric"] == "txn_count"
    assert fcs[1]["merchant_id"] == "M_01"
    assert fcs[1]["metric"] == "amount"
    assert fcs[2]["merchant_id"] == "M_02"
    assert fcs[2]["metric"] == "rejection_rate"

    assert report["forecasts"]["read"] == 4
    assert report["forecasts"]["inserted"] == 3
    assert report["forecasts"]["skipped"] == 1

    # 6. config: seed key preserved on collision, non-JSON string wrapped
    cur.execute("SELECT key, value FROM config WHERE key IN ('cluster_min_size', 'dashboard_banner')")
    cfg = {r["key"]: r["value"] for r in cur.fetchall()}
    assert cfg["cluster_min_size"] == "5"
    assert json.loads(cfg["dashboard_banner"]) == "Welcome to SATIM Analytics"

    # 7. anomalies stub
    cur.execute("SELECT id, merchant_id, detector_type, type, level, confidence, detector_agreement FROM anomalies WHERE id = 1")
    an_row = cur.fetchone()
    assert an_row is not None
    assert an_row["merchant_id"] == "M_01"
    assert an_row["detector_type"] == "drop"
    assert an_row["type"] == "sudden_drop"
    assert an_row["level"] == "Medium"
    assert an_row["confidence"] == "low"
    assert an_row["detector_agreement"] == "both"

    # 8. pipeline_runs recorded with latest data_as_of and threshold
    cur.execute("SELECT data_as_of, threshold FROM pipeline_runs ORDER BY run_id DESC LIMIT 1")
    pr = cur.fetchone()
    assert pr is not None
    assert pr["data_as_of"] == "2026-03-29"
    assert pr["threshold"] == 0.5

    # 9. Foreign keys verification
    cur.execute("PRAGMA foreign_key_check")
    assert len(cur.fetchall()) == 0

    conn.close()
