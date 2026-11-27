import json
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import PROJECT_ROOT
from app.db import get_raw_connection, init_db
from pipeline.holiday_effect import compute_holiday_effect
from pipeline.incidents import build_incidents


def _seed_calendar_and_merchant(conn, dates_info):
    """
    dates_info: list of (date_str, holiday_window, is_holiday, holiday_name, txn_count, expected_count)
    """
    conn.execute(
        "INSERT OR IGNORE INTO merchants (merchant_id, category, first_seen, last_seen, active_days, in_train, is_new) "
        "VALUES ('M_TEST', 'retail', '2026-10-01', '2026-11-10', 30, 1, 0)"
    )
    for d_str, hw, ih, h_name, txn_cnt, exp_cnt in dates_info:
        d = date.fromisoformat(d_str)
        wd = d.weekday()
        is_wknd = 1 if wd in (4, 5) else 0
        day_type = "holiday" if ih else ("friday" if wd == 4 else ("saturday" if wd == 5 else "working"))
        mb = "start" if d.day <= 10 else ("middle" if d.day <= 20 else "end")
        conn.execute(
            """
            INSERT OR REPLACE INTO calendar (
                date, weekday, day_type, is_weekend, is_holiday, holiday_name, source,
                holiday_distance, holiday_window, month_bucket, day_of_month, is_bridge_day
            ) VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, 0)
            """,
            (d_str, wd, day_type, is_wknd, ih, h_name, hw, mb, d.day),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO merchant_day (
                merchant_id, date, split, day_type, txn_count, success_count, rejected_count,
                cancelled_count, rejection_rate, total_amount, success_amount, mean_amount,
                n_channels, zero_day, silent_gap_hours, weekday, is_weekend, is_holiday,
                days_since_first_seen, holiday_name, holiday_distance, holiday_window,
                month_bucket, day_of_month, is_bridge_day, refunded_count
            ) VALUES ('M_TEST', ?, 'test', ?, ?, ?, 0, 0, 0.0, 1000.0, 1000.0, 100.0,
                      1, 0, NULL, ?, ?, ?, 30, ?, NULL, ?, ?, ?, 0, 0)
            """,
            (d_str, day_type, txn_cnt, txn_cnt, wd, is_wknd, ih, h_name, hw, mb, d.day),
        )
        conn.execute(
            "INSERT OR REPLACE INTO merchant_day_expected (merchant_id, date, expected_count, expected_amount, expected_rej_rate, uses_peer_reference) "
            "VALUES ('M_TEST', ?, ?, 1000.0, 0.01, 0)",
            (d_str, exp_cnt),
        )
    conn.commit()


def test_weekday_matched_medians_and_hand_computed_rates(tmp_db_path: Path):
    init_db(tmp_db_path, reset=True)
    conn = get_raw_connection(tmp_db_path)
    try:
        # Window days: 2026-10-30 (Fri, ratio=0.5), 2026-10-31 (Sat, ratio=0.5), 2026-11-01 (Sun, ratio=0.5)
        # Normal Fri/Sat/Sun: 2026-10-23 (Fri, ratio=1.0), 2026-10-24 (Sat, ratio=1.0), 2026-10-25 (Sun, ratio=1.0)
        # Normal working days (Mon/Tue): ratio=2.0 (MUST be ignored in weekday-matched normal_median!)
        _seed_calendar_and_merchant(
            conn,
            [
                ("2026-10-19", 0, 0, None, 200, 100),  # Mon ratio 2.0
                ("2026-10-20", 0, 0, None, 200, 100),  # Tue ratio 2.0
                ("2026-10-23", 0, 0, None, 100, 100),  # Fri ratio 1.0
                ("2026-10-24", 0, 0, None, 100, 100),  # Sat ratio 1.0
                ("2026-10-25", 0, 0, None, 100, 100),  # Sun ratio 1.0
                ("2026-10-30", 1, 0, None, 50, 100),   # Fri win ratio 0.5
                ("2026-10-31", 1, 0, None, 50, 100),   # Sat win ratio 0.5
                ("2026-11-01", 1, 1, "Nov 1", 50, 100),  # Sun win ratio 0.5
            ],
        )
        # 1 flagged anomaly in normal (out of 5 normal days -> rate=0.2),
        # 2 flagged anomalies in window (out of 3 window days -> rate=0.666667)
        # amplification = (2/3) / (1/5) = 3.3333
        conn.execute(
            "INSERT INTO anomalies (merchant_id, date, score, level, type, change_pct, impact_dzd, impact_txn, explanation, confidence, is_flagged, holiday_window, peer_share_deviating) "
            "VALUES ('M_TEST', '2026-10-19', 0.9, 'High', 'sudden_drop', -20.0, 100.0, 5, 'Base.', 'high', 1, 0, 0.0)"
        )
        conn.execute(
            "INSERT INTO anomalies (merchant_id, date, score, level, type, change_pct, impact_dzd, impact_txn, explanation, confidence, is_flagged, holiday_window, peer_share_deviating) "
            "VALUES ('M_TEST', '2026-10-30', 0.9, 'Critical', 'sudden_drop', -50.0, 500.0, 50, 'Base.', 'high', 1, 1, 0.6)"
        )
        conn.execute(
            "INSERT INTO anomalies (merchant_id, date, score, level, type, change_pct, impact_dzd, impact_txn, explanation, confidence, is_flagged, holiday_window, peer_share_deviating) "
            "VALUES ('M_TEST', '2026-11-01', 0.8, 'High', 'sudden_drop', -50.0, 500.0, 50, 'Base.', 'high', 1, 1, 0.0)"
        )
        conn.commit()

        compute_holiday_effect(conn)

        net = dict(conn.execute("SELECT * FROM holiday_effect WHERE scope = 'network'").fetchone())
        assert net["data_source"] == "holiday_data"
        assert net["normal_median"] == 1.0  # Working days (2.0) excluded!
        assert net["holiday_median"] == 0.5
        assert net["effect"] == 0.5
        assert round(net["anomaly_rate_normal"], 4) == 0.2
        assert round(net["anomaly_rate_holiday"], 4) == 0.6667
        assert round(net["amplification"], 2) == 3.33
    finally:
        conn.close()


def test_amplification_null_when_normal_rate_zero_and_weekend_proxy_fallback(tmp_db_path: Path):
    init_db(tmp_db_path, reset=True)
    conn = get_raw_connection(tmp_db_path)
    try:
        # Only 2 window days (< min_window_days=3) -> weekend_proxy
        _seed_calendar_and_merchant(
            conn,
            [
                ("2026-10-22", 0, 0, None, 100, 100),  # Thu working ratio 1.0
                ("2026-10-23", 0, 0, None, 80, 100),   # Fri weekend ratio 0.8
                ("2026-10-31", 1, 0, None, 80, 100),   # Sat win ratio 0.8
                ("2026-11-01", 1, 1, "Nov 1", 60, 100),  # Sun win ratio 0.6
            ],
        )
        conn.execute(
            "INSERT INTO anomalies (merchant_id, date, score, level, type, change_pct, impact_dzd, impact_txn, explanation, confidence, is_flagged, holiday_window, peer_share_deviating) "
            "VALUES ('M_TEST', '2026-11-01', 0.9, 'High', 'sudden_drop', -40.0, 400.0, 40, 'Base.', 'high', 1, 1, 0.0)"
        )
        conn.commit()

        compute_holiday_effect(conn)
        net = dict(conn.execute("SELECT * FROM holiday_effect WHERE scope = 'network'").fetchone())
        assert net["data_source"] == "weekend_proxy"
        assert net["amplification"] is None
        assert "Normal anomaly rate is 0" in net["note"]
        # When amplification is NULL, the holiday-week amplification sentence is omitted
        expl = conn.execute("SELECT explanation FROM anomalies WHERE date = '2026-11-01'").fetchone()[0]
        assert "times more common" not in expl
        assert "Other merchants did not shift, so the holiday does not explain this." in expl
    finally:
        conn.close()


def test_one_step_reduction_idempotence_and_incident_majority(tmp_db_path: Path):
    init_db(tmp_db_path, reset=True)
    conn = get_raw_connection(tmp_db_path)
    try:
        _seed_calendar_and_merchant(
            conn,
            [
                ("2026-10-19", 0, 0, None, 100, 100),
                ("2026-10-30", 1, 0, None, 50, 100),
                ("2026-10-31", 1, 0, None, 50, 100),
                ("2026-11-01", 1, 1, "Nov 1", 50, 100),
                ("2026-11-02", 1, 0, None, 50, 100),
            ],
        )
        # Seed normal anomaly so amplification is non-null
        conn.execute(
            "INSERT INTO anomalies (merchant_id, date, score, level, type, change_pct, impact_dzd, impact_txn, explanation, confidence, is_flagged, holiday_window, peer_share_deviating) "
            "VALUES ('M_TEST', '2026-10-19', 0.85, 'High', 'sudden_drop', -10.0, 50.0, 5, 'Normal.', 'high', 1, 0, 0.0)"
        )
        # 4 anomalies in window:
        # 1) Critical + peer_share=0.75 -> High (level_before_adjust='Critical'), holiday_related=1
        # 2) High + peer_share=0.60 -> Medium (level_before_adjust='High'), holiday_related=1
        # 3) Medium + peer_share=0.60 -> Medium (level_before_adjust=NULL), holiday_related=1
        # 4) Critical + peer_share=0.20 (peers did NOT shift) -> Critical (untouched!), holiday_related=0
        rows_to_insert = [
            ("2026-10-30", "Critical", 1, 0.75),
            ("2026-10-31", "High", 1, 0.60),
            ("2026-11-01", "Medium", 1, 0.60),
            ("2026-11-02", "Critical", 1, 0.20),
        ]
        for d_str, lvl, flg, pshare in rows_to_insert:
            conn.execute(
                "INSERT INTO anomalies (merchant_id, date, score, level, type, change_pct, impact_dzd, impact_txn, explanation, confidence, confidence_score, is_flagged, holiday_window, peer_share_deviating) "
                "VALUES ('M_TEST', ?, 0.9, ?, 'sudden_drop', -50.0, 500.0, 50, 'Orig.', 'high', 0.9, ?, 1, ?)",
                (d_str, lvl, flg, pshare),
            )
        conn.commit()

        # Run twice to verify idempotence
        compute_holiday_effect(conn)
        compute_holiday_effect(conn)

        by_date = {
            r["date"]: dict(r)
            for r in conn.execute("SELECT date, level, level_before_adjust, holiday_related, explanation FROM anomalies").fetchall()
        }
        assert by_date["2026-10-30"]["level"] == "High"
        assert by_date["2026-10-30"]["level_before_adjust"] == "Critical"
        assert by_date["2026-10-30"]["holiday_related"] == 1
        assert by_date["2026-10-30"]["explanation"].count("Most other merchants shifted the same way") == 1
        assert by_date["2026-10-30"]["explanation"].count("This happened during a public holiday week") == 1

        assert by_date["2026-10-31"]["level"] == "Medium"
        assert by_date["2026-10-31"]["level_before_adjust"] == "High"
        assert by_date["2026-10-31"]["holiday_related"] == 1

        assert by_date["2026-11-01"]["level"] == "Medium"
        assert by_date["2026-11-01"]["level_before_adjust"] is None
        assert by_date["2026-11-01"]["holiday_related"] == 1

        assert by_date["2026-11-02"]["level"] == "Critical"
        assert by_date["2026-11-02"]["level_before_adjust"] is None
        assert by_date["2026-11-02"]["holiday_related"] == 0
        assert by_date["2026-11-02"]["explanation"].count("Other merchants did not shift") == 1

        # Build incidents: 3 of 4 consecutive anomalies in Oct 30..Nov 2 are holiday_related -> majority (> 50%)!
        # Without adjustment, max level was Critical; with adjustment (and 2026-11-02 excluded if we test 3-day cluster):
        # Let's delete 2026-11-02 so the incident has 3 members (Oct 30, Oct 31, Nov 1), all holiday_related, max adjusted level = High (before adjust = Critical)
        conn.execute("DELETE FROM anomalies WHERE date = '2026-11-02'")
        conn.commit()
        build_incidents(conn)

        inc = dict(conn.execute("SELECT level, level_before_adjust, holiday_related, who_acts FROM incidents WHERE start_date = '2026-10-30'").fetchone())
        assert inc["holiday_related"] == 1
        assert inc["level"] == "High"
        assert inc["level_before_adjust"] == "Critical"
        assert inc["who_acts"] == "Analyst review"
    finally:
        conn.close()


def test_holiday_effect_empty_db(empty_client: TestClient):
    res_empty = empty_client.get("/api/holiday-effect?scope=network")
    assert res_empty.status_code == 200
    assert res_empty.json()["scope"] == "network"
    assert res_empty.json()["effect"] is None


def test_holiday_effect_api_and_filters(engine_client: TestClient):
    # Populated DB checks
    from app.api.deps import get_db
    from app.main import app

    override = app.dependency_overrides.get(get_db)
    db = next(override())
    raw_conn = db.connection().connection
    compute_holiday_effect(raw_conn)
    db.close()

    net_res = engine_client.get("/api/holiday-effect?scope=network")
    assert net_res.status_code == 200
    assert net_res.json()["scope"] == "network"

    m_res = engine_client.get("/api/holiday-effect?scope=merchant&id=M_01")
    assert m_res.status_code == 200
    assert m_res.json()["merchant_id"] == "M_01"

    assert engine_client.get("/api/holiday-effect?scope=merchant").status_code == 422
    assert engine_client.get("/api/holiday-effect?scope=network&id=M_01").status_code == 422
    assert engine_client.get("/api/holiday-effect?scope=merchant&id=UNKNOWN").status_code == 404

    # holiday_related filter on anomalies and incidents
    assert engine_client.get("/api/anomalies?holiday_related=false").status_code == 200
    assert engine_client.get("/api/incidents?holiday_related=false").status_code == 200

    # evaluation includes holiday_effect and blind_spots item
    ev = engine_client.get("/api/evaluation")
    assert ev.status_code == 200
    ev_json = ev.json()
    assert ev_json["holiday_effect"] is not None
    assert ev_json["holiday_effect"]["source"] == "holiday calendar config/holidays_dz.json"


def test_no_forbidden_word_or_card_keys_in_holiday_effect():
    bad_word = "fr" + "aud"
    card_key = "masked_" + "pan"
    for p in (
        PROJECT_ROOT / "backend" / "pipeline" / "holiday_effect.py",
        PROJECT_ROOT / "backend" / "app" / "services" / "calendar.py",
    ):
        txt = p.read_text(encoding="utf-8").lower()
        assert bad_word not in txt
        assert card_key not in txt
    for p in (
        PROJECT_ROOT / "docs" / "API_CONTRACT.md",
        PROJECT_ROOT / "docs" / "DECISIONS.md",
    ):
        txt = p.read_text(encoding="utf-8").lower()
        assert bad_word not in txt
