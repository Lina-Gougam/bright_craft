from datetime import date, datetime, timezone
from pathlib import Path
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_db, get_now
from app.db import get_raw_connection, init_db
from app.main import app
from pipeline.enrich import enrich_anomalies
from pipeline.health import compute_health
from pipeline.incidents import build_incidents
from pipeline.load_db import load_all


@pytest.fixture(autouse=True)
def disable_external_chat_providers(monkeypatch):
    monkeypatch.setenv("CHAT_MODE", "template_only")
    monkeypatch.setenv("CHAT_LLM", "0")
    monkeypatch.setenv("CHAT_REPHRASE", "0")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


def _make_session_override(db_path: Path):
    db_url = f"sqlite:///{db_path.as_posix()}"
    test_engine = create_engine(db_url, connect_args={"check_same_thread": False})

    @event.listens_for(test_engine, "connect")
    def _set_pragmas(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.execute("PRAGMA journal_mode = WAL;")
        cursor.close()

    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    return _override_get_db, test_engine


@pytest.fixture
def tmp_db_path(tmp_path: Path) -> Path:
    """Provides an isolated SQLite database path initialized with schema and seed."""
    db_file = tmp_path / "test_satim.db"
    init_db(db_file, reset=True)
    return db_file


@pytest.fixture
def sample_csv_dir(tmp_path: Path) -> dict:
    """
    Creates a minimal, internally consistent set of CSV files for testing both
    the loader and API endpoints:
    - 3 merchants (M_01 retail, M_02 grocery, M_03 retail)
    - 6 days: 2026-03-24 (Tue) .. 2026-03-29 (Sun, test split)
    - M_02 has a zero-transaction day on 2026-03-28 (Saturday)
    - 2 channels (pos, ecom), 2 categories (retail, grocery)
    - Statuses: success, rejected, cancelled; 1 refund; 1 date-only ts (NULL hour on 2026-03-26)
    """
    export_dir = tmp_path / "export_db"
    raw_dir = tmp_path / "raw"
    export_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    # Transactions across 6 days
    txn_records = [
        # 2026-03-24 (Tue, train)
        {"merchant_id": "M_01", "ts": "2026-03-24 09:00:00", "date": "2026-03-24", "amount": 1000.0, "channel": "pos", "status_group": "success", "status_raw": "APPROVED", "category": "retail", "is_refund": 0},
        {"merchant_id": "M_01", "ts": "2026-03-24 10:00:00", "date": "2026-03-24", "amount": 500.0, "channel": "pos", "status_group": "rejected", "status_raw": "DECLINED", "category": "retail", "is_refund": 0},
        {"merchant_id": "M_02", "ts": "2026-03-24 11:00:00", "date": "2026-03-24", "amount": 2000.0, "channel": "ecom", "status_group": "success", "status_raw": "APPROVED", "category": "grocery", "is_refund": 0},

        # 2026-03-25 (Wed, train)
        {"merchant_id": "M_01", "ts": "2026-03-25 09:15:00", "date": "2026-03-25", "amount": 1500.0, "channel": "pos", "status_group": "success", "status_raw": "APPROVED", "category": "retail", "is_refund": 0},
        {"merchant_id": "M_01", "ts": "2026-03-25 14:30:22", "date": "2026-03-25", "amount": 2200.0, "channel": "pos", "status_group": "rejected", "status_raw": "INSUFFICIENT_FUNDS", "category": "retail", "is_refund": 0},
        {"merchant_id": "M_02", "ts": "2026-03-25 16:00:00", "date": "2026-03-25", "amount": 1200.0, "channel": "ecom", "status_group": "success", "status_raw": "APPROVED", "category": "grocery", "is_refund": 0},
        {"merchant_id": "M_03", "ts": "2026-03-25 17:00:00", "date": "2026-03-25", "amount": 800.0, "channel": "pos", "status_group": "cancelled", "status_raw": "CANCELLED", "category": "retail", "is_refund": 0},

        # 2026-03-26 (Thu, train) - date-only ts -> hour=NULL for all txns on this day
        {"merchant_id": "M_01", "ts": "2026-03-26", "date": "2026-03-26", "amount": 1400.0, "channel": "pos", "status_group": "success", "status_raw": "APPROVED", "category": "retail", "is_refund": 0},
        {"merchant_id": "M_02", "ts": "2026-03-26", "date": "2026-03-26", "amount": 900.0, "channel": "ecom", "status_group": "success", "status_raw": "APPROVED", "category": "grocery", "is_refund": 0},
        {"merchant_id": "M_02", "ts": "2026-03-26", "date": "2026-03-26", "amount": -300.0, "channel": "ecom", "status_group": "success", "status_raw": "REFUND", "category": "grocery", "is_refund": 1},

        # 2026-03-27 (Fri, train)
        {"merchant_id": "M_01", "ts": "2026-03-27 12:00:00", "date": "2026-03-27", "amount": 3000.0, "channel": "pos", "status_group": "success", "status_raw": "APPROVED", "category": "retail", "is_refund": 0},
        {"merchant_id": "M_02", "ts": "2026-03-27 18:05:00", "date": "2026-03-27", "amount": 3500.0, "channel": "ecom", "status_group": "success", "status_raw": "APPROVED", "category": "grocery", "is_refund": 0},
        {"merchant_id": "M_03", "ts": "2026-03-27 19:00:00", "date": "2026-03-27", "amount": 1100.0, "channel": "ecom", "status_group": "rejected", "status_raw": "DECLINED", "category": "retail", "is_refund": 0},

        # 2026-03-28 (Sat, train) - M_02 has zero transactions on this day
        {"merchant_id": "M_01", "ts": "2026-03-28 10:30:00", "date": "2026-03-28", "amount": 2500.0, "channel": "pos", "status_group": "success", "status_raw": "APPROVED", "category": "retail", "is_refund": 0},
        {"merchant_id": "M_03", "ts": "2026-03-28 15:45:00", "date": "2026-03-28", "amount": 1800.0, "channel": "pos", "status_group": "success", "status_raw": "APPROVED", "category": "retail", "is_refund": 0},

        # 2026-03-29 (Sun, test)
        {"merchant_id": "M_01", "ts": "2026-03-29 09:00:00", "date": "2026-03-29", "amount": 1600.0, "channel": "pos", "status_group": "success", "status_raw": "APPROVED", "category": "retail", "is_refund": 0},
        {"merchant_id": "M_02", "ts": "2026-03-29 11:00:00", "date": "2026-03-29", "amount": 1200.0, "channel": "ecom", "status_group": "success", "status_raw": "APPROVED", "category": "grocery", "is_refund": 0},
        {"merchant_id": "M_03", "ts": "2026-03-29 13:00:00", "date": "2026-03-29", "amount": 700.0, "channel": "Unknown", "status_group": "rejected", "status_raw": "DECLINED", "category": "retail", "is_refund": 0},
    ]
    pd.DataFrame(txn_records).to_csv(export_dir / "transactions_clean.csv", index=False)

    # Programmatically aggregate merchant_day, merchant_channel_day, network_day
    merchants_meta = {"M_01": "retail", "M_02": "grocery", "M_03": "retail"}
    dates = ["2026-03-24", "2026-03-25", "2026-03-26", "2026-03-27", "2026-03-28", "2026-03-29"]

    md_records = []
    mcd_records = []
    nd_records = []

    for day_idx, d_str in enumerate(dates):
        d_obj = date.fromisoformat(d_str)
        wd = d_obj.weekday()
        is_wknd = 1 if wd in (4, 5) else 0
        split = "test" if d_str == "2026-03-29" else "train"

        day_txns = [t for t in txn_records if t["date"] == d_str]
        nd_cnt = len(day_txns)
        nd_amt = sum(t["amount"] for t in day_txns if t["is_refund"] == 0)
        nd_rej = sum(1 for t in day_txns if t["status_group"] == "rejected")
        nd_active = len({t["merchant_id"] for t in day_txns})
        nd_records.append(
            {
                "date": d_str,
                "txn_count": nd_cnt,
                "amount": nd_amt,
                "merchants_active": nd_active,
                "rejection_rate": (nd_rej / nd_cnt) if nd_cnt > 0 else None,
            }
        )

        for m_id, cat in merchants_meta.items():
            m_txns = [t for t in day_txns if t["merchant_id"] == m_id]
            cnt = len(m_txns)
            succ = sum(1 for t in m_txns if t["status_group"] == "success")
            rej = sum(1 for t in m_txns if t["status_group"] == "rejected")
            canc = sum(1 for t in m_txns if t["status_group"] == "cancelled")
            ref = sum(1 for t in m_txns if t["is_refund"] == 1)
            tot_amt = sum(t["amount"] for t in m_txns if t["is_refund"] == 0)
            succ_amt = sum(t["amount"] for t in m_txns if t["is_refund"] == 0 and t["status_group"] == "success")
            zero = 1 if cnt == 0 else 0

            md_records.append(
                {
                    "merchant_id": m_id,
                    "date": d_str,
                    "category": cat,
                    "txn_count": cnt,
                    "success_count": succ,
                    "rejected_count": rej,
                    "cancelled_count": canc,
                    "refunded_count": ref,
                    "total_amount": tot_amt,
                    "success_amount": succ_amt,
                    "zero_day": zero,
                    "active_terminals": 1 if cnt > 0 else 0,
                    "weekday": wd,
                    "is_weekend": is_wknd,
                    "days_since_first_seen": day_idx + 1,
                    "split": split,
                    "rejection_rate": (rej / cnt) if cnt > 0 else None,
                    "mean_amount": (tot_amt / cnt) if cnt > 0 else None,
                    "share_ecom": None,
                    "share_pos": None,
                    "share_mobile": None,
                    "share_nfc": None,
                    "share_transfer": None,
                    "share_unknown": None,
                    "longest_gap_hours": 1.0,
                    "is_holiday": 0,
                    "expected_txn_count": cnt,
                    "expected_amount": tot_amt,
                    "expected_rejection_rate": 0.05,
                    "uses_peer_reference": 0,
                }
            )

            for ch in ("pos", "ecom", "Unknown"):
                ch_txns = [t for t in m_txns if t["channel"] == ch]
                if ch_txns:
                    mcd_records.append(
                        {
                            "merchant_id": m_id,
                            "date": d_str,
                            "channel": ch,
                            "txn_count": len(ch_txns),
                            "rejected_count": sum(1 for t in ch_txns if t["status_group"] == "rejected"),
                            "amount": sum(t["amount"] for t in ch_txns if t["is_refund"] == 0),
                        }
                    )

    pd.DataFrame(md_records).to_csv(export_dir / "merchant_day.csv", index=False)
    pd.DataFrame(mcd_records).to_csv(export_dir / "merchant_channel_day.csv", index=False)
    pd.DataFrame(nd_records).to_csv(export_dir / "network_day.csv", index=False)

    # forecasts.csv (includes target renames, empty merchant_id for network, and 1 skipped row)
    fc_records = [
        {"scope": "network", "merchant_id": "", "date": "2026-03-30", "target": "transaction_count", "yhat": 130.0, "lower": 110.0, "upper": 150.0, "generated_at": "2026-03-29T21:00:00", "method": "prophet", "low_history": 0},
        {"scope": "merchant", "merchant_id": "M_01", "date": "2026-03-30", "target": "total_amount", "yhat": 145000.0, "lower": 125000.0, "upper": 165000.0, "generated_at": "2026-03-29T21:00:00", "method": "arima", "low_history": 0},
        {"scope": "merchant", "merchant_id": "M_02", "date": "2026-03-30", "target": "rejection_rate", "yhat": 0.015, "lower": 0.005, "upper": 0.03, "generated_at": "2026-03-29T21:00:00", "method": "baseline", "low_history": 0},
        {"scope": "merchant", "merchant_id": "M_01", "date": "2026-03-30", "target": "transaction_count", "yhat": None, "lower": 80.0, "upper": 110.0, "generated_at": "2026-03-29T21:00:00", "method": "prophet", "low_history": 0},
    ]
    pd.DataFrame(fc_records).to_csv(export_dir / "forecasts.csv", index=False)

    # config.csv (includes collision with seed key, non-JSON string value, and trained_through)
    cfg_records = [
        {"key": "cluster_min_size", "value": "999"},
        {"key": "dashboard_banner", "value": "Welcome to SATIM Analytics"},
        {"key": "api_custom_meta", "value": '{"version": "1.0", "active": true}'},
        {"key": "trained_through", "value": "2026-03-28"},
    ]
    pd.DataFrame(cfg_records).to_csv(export_dir / "config.csv", index=False)

    # anomalies.csv (new AI export format: a_0001, raw detector types, confidence high/review)
    an_records = [
        {"id": "a_0001", "merchant_id": "M_01", "date": "2026-03-25", "score": 0.95, "type": "drop", "confidence": "high", "is_flagged": 1, "indicator": "transaction_count", "observed": 2.0, "expected": 5.0, "ratio": 0.4, "factors_json": '[{"label": "Volume drop", "text": "Transactions dropped", "observed": 2, "expected": 5, "times_normal_limit": 2.1}]', "explanation": "Significant volume decrease detected"},
        {"id": "a_0002", "merchant_id": "M_02", "date": "2026-03-24", "score": 0.72, "type": "amount", "confidence": "review", "is_flagged": 1, "indicator": "total_amount", "observed": 2000.0, "expected": 1000.0, "ratio": 2.0, "factors_json": '[]', "explanation": "Amount higher than expected"},
        {"id": "a_0003", "merchant_id": "M_03", "date": "2026-03-27", "score": 0.88, "type": "declined", "confidence": "high", "is_flagged": 1, "indicator": "rejection_rate", "observed": 1.0, "expected": 0.1, "ratio": 10.0, "factors_json": '[]', "explanation": "Declined share spike"},
        {"id": "a_0004", "merchant_id": "M_01", "date": "2026-03-27", "score": 0.65, "type": "surge", "confidence": "review", "is_flagged": 1, "indicator": "transaction_count", "observed": 10.0, "expected": 5.0, "ratio": 2.0, "factors_json": '[]', "explanation": "Activity surge"},
        {"id": "a_0005", "merchant_id": "M_02", "date": "2026-03-28", "score": 0.60, "type": "run", "confidence": "review", "is_flagged": 1, "indicator": "zero_day", "observed": 1.0, "expected": 0.0, "ratio": None, "factors_json": '[]', "explanation": "Consecutive low days"},
        {"id": "a_0006", "merchant_id": "M_03", "date": "2026-03-29", "score": 0.91, "type": "drop+declined", "confidence": "high", "is_flagged": 1, "indicator": None, "observed": None, "expected": None, "ratio": None, "factors_json": '[]', "explanation": "Combined drop and declined signal"},
    ]
    pd.DataFrame(an_records).to_csv(export_dir / "anomalies.csv", index=False)

    # look_ahead.csv
    la_records = [
        {"scope": "network", "merchant_id": "", "target": "transaction_count", "date": "2026-03-30", "expected": 120.0, "lower": 100.0, "upper": 140.0, "normal_low": 90.0, "normal_high": 150.0, "p_below_normal": 0.05, "p_above_normal": 0.05, "alert": "none", "alert_level": "", "low_history": 0, "message": "Normal expected", "generated_from": "2026-03-29"},
        {"scope": "merchant", "merchant_id": "M_01", "target": "total_amount", "date": "2026-03-30", "expected": 800.0, "lower": 600.0, "upper": 1000.0, "normal_low": 1200.0, "normal_high": 2000.0, "p_below_normal": None, "p_above_normal": None, "alert": "expected_drop", "alert_level": "watch", "low_history": 1, "message": "Possible drop ahead", "generated_from": "2026-03-29"},
        {"scope": "network", "merchant_id": "", "target": "transaction_count", "date": "2026-03-31", "expected": 80.0, "lower": 60.0, "upper": 100.0, "normal_low": 110.0, "normal_high": 150.0, "p_below_normal": 0.72, "p_above_normal": 0.02, "alert": "expected_drop", "alert_level": "likely", "low_history": 0, "message": "Network drop expected", "generated_from": "2026-03-29"},
        {"scope": "merchant", "merchant_id": "M_02", "target": "transaction_count", "date": "2026-04-01", "expected": 40.0, "lower": 30.0, "upper": 50.0, "normal_low": 10.0, "normal_high": 25.0, "p_below_normal": 0.01, "p_above_normal": 0.68, "alert": "capacity_peak", "alert_level": "likely", "low_history": 0, "message": "Peak expected", "generated_from": "2026-03-29"},
        {"scope": "merchant", "merchant_id": "M_01", "target": "transaction_count", "date": "2026-04-02", "expected": 2.0, "lower": 1.0, "upper": 3.0, "normal_low": 5.0, "normal_high": 10.0, "p_below_normal": 0.65, "p_above_normal": 0.01, "alert": "expected_drop", "alert_level": "likely", "low_history": 0, "message": "Drop M_01", "generated_from": "2026-03-29"},
        {"scope": "merchant", "merchant_id": "M_02", "target": "transaction_count", "date": "2026-04-02", "expected": 2.0, "lower": 1.0, "upper": 3.0, "normal_low": 5.0, "normal_high": 10.0, "p_below_normal": 0.61, "p_above_normal": 0.01, "alert": "expected_drop", "alert_level": "likely", "low_history": 0, "message": "Drop M_02", "generated_from": "2026-03-29"},
        {"scope": "merchant", "merchant_id": "M_03", "target": "transaction_count", "date": "2026-04-02", "expected": 2.0, "lower": 1.0, "upper": 3.0, "normal_low": 5.0, "normal_high": 10.0, "p_below_normal": 0.59, "p_above_normal": 0.01, "alert": "expected_drop", "alert_level": "likely", "low_history": 0, "message": "Drop M_03", "generated_from": "2026-03-29"},
    ]
    pd.DataFrame(la_records).to_csv(export_dir / "look_ahead.csv", index=False)

    # y_pred_template.csv in raw_dir (matches test split 2026-03-29)
    template_records = [
        {"merchant_id": "M_01", "date": "2026-03-29"},
        {"merchant_id": "M_02", "date": "2026-03-29"},
        {"merchant_id": "M_03", "date": "2026-03-29"},
    ]
    pd.DataFrame(template_records).to_csv(raw_dir / "y_pred_template.csv", index=False)

    return {"export": export_dir, "raw": raw_dir}


@pytest.fixture
def sample_db(tmp_path: Path, sample_csv_dir: dict) -> Path:
    """Builds and populates a sample SQLite DB using the real pipeline loader."""
    db_file = tmp_path / "sample_api.db"
    init_db(db_file, reset=True)
    conn = get_raw_connection(db_file)
    try:
        load_all(
            conn=conn,
            export_dir=sample_csv_dir["export"],
            raw_dir=sample_csv_dir["raw"],
            stub_anomalies=True,
        )
    finally:
        conn.close()
    return db_file


@pytest.fixture
def client(sample_db: Path):
    """FastAPI TestClient backed by the populated sample_db."""
    override_fn, test_engine = _make_session_override(sample_db)
    app.dependency_overrides[get_db] = override_fn
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


@pytest.fixture
def scores_csv_dir(sample_csv_dir: dict) -> dict:
    """Extends sample_csv_dir with a complete merchant_day_scores.csv (all template test rows + train rows)."""
    export_dir = sample_csv_dir["export"]
    sc_records = [
        {"merchant_id": "M_01", "date": "2026-03-24", "anomaly_score": 0.20, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 4.0},
        {"merchant_id": "M_01", "date": "2026-03-25", "anomaly_score": 0.95, "is_anomaly": 1, "lower_count": 3.0, "upper_count": 7.0},
        {"merchant_id": "M_01", "date": "2026-03-29", "anomaly_score": 0.1234567, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 3.0},
        {"merchant_id": "M_02", "date": "2026-03-29", "anomaly_score": 0.30, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 4.0},
        {"merchant_id": "M_03", "date": "2026-03-29", "anomaly_score": 0.91, "is_anomaly": 1, "lower_count": 0.0, "upper_count": 2.0},
    ]
    pd.DataFrame(sc_records).to_csv(export_dir / "merchant_day_scores.csv", index=False)
    return sample_csv_dir


@pytest.fixture
def scores_client(tmp_path: Path, scores_csv_dir: dict, fixed_now: datetime):
    """FastAPI TestClient backed by engine_db WITH merchant_day_scores.csv loaded."""
    db_file = tmp_path / "scores_api.db"
    init_db(db_file, reset=True)
    conn = get_raw_connection(db_file)
    try:
        load_all(
            conn=conn,
            export_dir=scores_csv_dir["export"],
            raw_dir=scores_csv_dir["raw"],
            load_anomalies=True,
        )
        enrich_anomalies(conn)
        build_incidents(conn)
        compute_health(conn)
    finally:
        conn.close()

    override_fn, test_engine = _make_session_override(db_file)
    app.dependency_overrides[get_db] = override_fn
    app.dependency_overrides[get_now] = lambda: fixed_now
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


@pytest.fixture
def engine_db(tmp_path: Path, sample_csv_dir: dict) -> Path:
    """Builds a sample DB and runs the full pipeline (load + enrich + incidents + health)."""
    db_file = tmp_path / "engine_api.db"
    init_db(db_file, reset=True)
    conn = get_raw_connection(db_file)
    try:
        load_all(
            conn=conn,
            export_dir=sample_csv_dir["export"],
            raw_dir=sample_csv_dir["raw"],
            load_anomalies=True,
        )
        enrich_anomalies(conn)
        build_incidents(conn)
        compute_health(conn)
    finally:
        conn.close()
    return db_file


@pytest.fixture
def fixed_now() -> datetime:
    return datetime(2026, 3, 29, 12, 30, 45, tzinfo=timezone.utc)


@pytest.fixture
def engine_client(engine_db: Path, fixed_now: datetime):
    """FastAPI TestClient backed by engine_db and a deterministic clock."""
    override_fn, test_engine = _make_session_override(engine_db)
    app.dependency_overrides[get_db] = override_fn
    app.dependency_overrides[get_now] = lambda: fixed_now
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


@pytest.fixture
def scores_csv_dir(sample_csv_dir: dict) -> dict:
    """Extends sample_csv_dir with a complete merchant_day_scores.csv (all template test rows + train rows)."""
    export_dir = sample_csv_dir["export"]
    sc_records = [
        {"merchant_id": "M_01", "date": "2026-03-24", "anomaly_score": 0.20, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 4.0},
        {"merchant_id": "M_01", "date": "2026-03-25", "anomaly_score": 0.95, "is_anomaly": 1, "lower_count": 3.0, "upper_count": 7.0},
        {"merchant_id": "M_01", "date": "2026-03-29", "anomaly_score": 0.1234567, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 3.0},
        {"merchant_id": "M_02", "date": "2026-03-29", "anomaly_score": 0.30, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 4.0},
        {"merchant_id": "M_03", "date": "2026-03-29", "anomaly_score": 0.91, "is_anomaly": 1, "lower_count": 0.0, "upper_count": 2.0},
    ]
    pd.DataFrame(sc_records).to_csv(export_dir / "merchant_day_scores.csv", index=False)
    return sample_csv_dir


@pytest.fixture
def scores_client(tmp_path: Path, scores_csv_dir: dict, fixed_now: datetime):
    """FastAPI TestClient backed by engine_db WITH merchant_day_scores.csv loaded."""
    db_file = tmp_path / "scores_api.db"
    init_db(db_file, reset=True)
    conn = get_raw_connection(db_file)
    try:
        load_all(
            conn=conn,
            export_dir=scores_csv_dir["export"],
            raw_dir=scores_csv_dir["raw"],
            load_anomalies=True,
        )
        enrich_anomalies(conn)
        build_incidents(conn)
        compute_health(conn)
    finally:
        conn.close()

    override_fn, test_engine = _make_session_override(db_file)
    app.dependency_overrides[get_db] = override_fn
    app.dependency_overrides[get_now] = lambda: fixed_now
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


@pytest.fixture
def empty_client(tmp_path: Path):
    """FastAPI TestClient backed by a schema-only empty database."""
    empty_db = tmp_path / "empty_api.db"
    init_db(empty_db, reset=True)
    override_fn, test_engine = _make_session_override(empty_db)
    app.dependency_overrides[get_db] = override_fn
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


@pytest.fixture
def scores_csv_dir(sample_csv_dir: dict) -> dict:
    """Extends sample_csv_dir with a complete merchant_day_scores.csv (all template test rows + train rows)."""
    export_dir = sample_csv_dir["export"]
    sc_records = [
        {"merchant_id": "M_01", "date": "2026-03-24", "anomaly_score": 0.20, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 4.0},
        {"merchant_id": "M_01", "date": "2026-03-25", "anomaly_score": 0.95, "is_anomaly": 1, "lower_count": 3.0, "upper_count": 7.0},
        {"merchant_id": "M_01", "date": "2026-03-29", "anomaly_score": 0.1234567, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 3.0},
        {"merchant_id": "M_02", "date": "2026-03-29", "anomaly_score": 0.30, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 4.0},
        {"merchant_id": "M_03", "date": "2026-03-29", "anomaly_score": 0.91, "is_anomaly": 1, "lower_count": 0.0, "upper_count": 2.0},
    ]
    pd.DataFrame(sc_records).to_csv(export_dir / "merchant_day_scores.csv", index=False)
    return sample_csv_dir


@pytest.fixture
def scores_client(tmp_path: Path, scores_csv_dir: dict, fixed_now: datetime):
    """FastAPI TestClient backed by engine_db WITH merchant_day_scores.csv loaded."""
    db_file = tmp_path / "scores_api.db"
    init_db(db_file, reset=True)
    conn = get_raw_connection(db_file)
    try:
        load_all(
            conn=conn,
            export_dir=scores_csv_dir["export"],
            raw_dir=scores_csv_dir["raw"],
            load_anomalies=True,
        )
        enrich_anomalies(conn)
        build_incidents(conn)
        compute_health(conn)
    finally:
        conn.close()

    override_fn, test_engine = _make_session_override(db_file)
    app.dependency_overrides[get_db] = override_fn
    app.dependency_overrides[get_now] = lambda: fixed_now
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


@pytest.fixture
def engine_db(tmp_path: Path, sample_csv_dir: dict) -> Path:
    """Builds a sample DB and runs the full pipeline (load + enrich + incidents + health)."""
    db_file = tmp_path / "engine_api.db"
    init_db(db_file, reset=True)
    conn = get_raw_connection(db_file)
    try:
        load_all(
            conn=conn,
            export_dir=sample_csv_dir["export"],
            raw_dir=sample_csv_dir["raw"],
            load_anomalies=True,
        )
        enrich_anomalies(conn)
        build_incidents(conn)
        compute_health(conn)
    finally:
        conn.close()
    return db_file


@pytest.fixture
def fixed_now() -> datetime:
    return datetime(2026, 3, 29, 12, 30, 45, tzinfo=timezone.utc)


@pytest.fixture
def engine_client(engine_db: Path, fixed_now: datetime):
    """FastAPI TestClient backed by engine_db and a deterministic clock."""
    override_fn, test_engine = _make_session_override(engine_db)
    app.dependency_overrides[get_db] = override_fn
    app.dependency_overrides[get_now] = lambda: fixed_now
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


@pytest.fixture
def scores_csv_dir(sample_csv_dir: dict) -> dict:
    """Extends sample_csv_dir with a complete merchant_day_scores.csv (all template test rows + train rows)."""
    export_dir = sample_csv_dir["export"]
    sc_records = [
        {"merchant_id": "M_01", "date": "2026-03-24", "anomaly_score": 0.20, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 4.0},
        {"merchant_id": "M_01", "date": "2026-03-25", "anomaly_score": 0.95, "is_anomaly": 1, "lower_count": 3.0, "upper_count": 7.0},
        {"merchant_id": "M_01", "date": "2026-03-29", "anomaly_score": 0.1234567, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 3.0},
        {"merchant_id": "M_02", "date": "2026-03-29", "anomaly_score": 0.30, "is_anomaly": 0, "lower_count": 1.0, "upper_count": 4.0},
        {"merchant_id": "M_03", "date": "2026-03-29", "anomaly_score": 0.91, "is_anomaly": 1, "lower_count": 0.0, "upper_count": 2.0},
    ]
    pd.DataFrame(sc_records).to_csv(export_dir / "merchant_day_scores.csv", index=False)
    return sample_csv_dir


@pytest.fixture
def scores_client(tmp_path: Path, scores_csv_dir: dict, fixed_now: datetime):
    """FastAPI TestClient backed by engine_db WITH merchant_day_scores.csv loaded."""
    db_file = tmp_path / "scores_api.db"
    init_db(db_file, reset=True)
    conn = get_raw_connection(db_file)
    try:
        load_all(
            conn=conn,
            export_dir=scores_csv_dir["export"],
            raw_dir=scores_csv_dir["raw"],
            load_anomalies=True,
        )
        enrich_anomalies(conn)
        build_incidents(conn)
        compute_health(conn)
    finally:
        conn.close()

    override_fn, test_engine = _make_session_override(db_file)
    app.dependency_overrides[get_db] = override_fn
    app.dependency_overrides[get_now] = lambda: fixed_now
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()
