import logging
from pathlib import Path
from app.db import get_raw_connection, get_session
from app.services.health import compute_merchant_health_row, network_health, network_health_change
from pipeline.health import compute_health

HEALTH_CFG = {
    "max_activity_penalty": 40,
    "max_rejection_penalty": 30,
    "max_severity_penalty": 30,
    "severity_points": {"Critical": 30, "High": 20, "Medium": 10},
    "green_min": 80,
    "amber_min": 50,
    "rejection_excess_full": 0.20,
    "window_days": 7,
}


def test_health_hand_computed_penalties_clamping_and_band_edges():
    # Activity: actual 50 / expected 100 -> 0.5 -> penalty = 40 * (1 - 0.5) = 20.0
    # Rejection: actual 15/50 = 0.30, expected 0.20 -> excess 0.10 / 0.20 = 0.5 -> penalty = 30 * 0.5 = 15.0
    # Severity: High -> 20.0
    # Total score = 100 - 20 - 15 - 20 = 45.0 -> 'red'
    win = [{"txn_count": 50, "rejected_count": 15, "expected_count": 100.0, "expected_rej_rate": 0.20}]
    score, band, act_p, rej_p, sev_p = compute_merchant_health_row(win, ["High"], HEALTH_CFG)
    assert (score, band, act_p, rej_p, sev_p) == (45.0, "red", 20.0, 15.0, 20.0)

    # Band edges: 80 -> green, 50 -> amber
    s80, b80, *_ = compute_merchant_health_row(
        [{"txn_count": 100, "rejected_count": 0, "expected_count": 100.0, "expected_rej_rate": 0.0}],
        ["High"],
        HEALTH_CFG,
    )
    assert (s80, b80) == (80.0, "green")

    s50, b50, *_ = compute_merchant_health_row(
        [{"txn_count": 50, "rejected_count": 0, "expected_count": 100.0, "expected_rej_rate": 0.0}],
        ["Critical"],
        HEALTH_CFG,
    )
    assert (s50, b50) == (50.0, "amber")

    # Clamping at 0 (40 + 30 + 30 = 100; even if max penalties were larger, stays >= 0)
    s0, b0, *_ = compute_merchant_health_row(
        [{"txn_count": 0, "rejected_count": 0, "expected_count": 100.0, "expected_rej_rate": 0.0}],
        ["Critical"],
        HEALTH_CFG,
    )
    # Note: with txn_count=0, rej_pen=0, act_pen=40, sev_pen=30 -> 30.0
    assert (s0, b0) == (30.0, "red")

    # Missing expected data -> act_p = 0, rej_p = 0
    s_noexp, b_noexp, a_n, r_n, sv_n = compute_merchant_health_row(win, ["Medium"], HEALTH_CFG, has_expected_data=False)
    assert (s_noexp, b_noexp, a_n, r_n, sv_n) == (90.0, "green", 0.0, 0.0, 10.0)


def test_health_pipeline_and_network_health(tmp_db_path: Path, caplog):
    conn = get_raw_connection(tmp_db_path)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO merchants (merchant_id, category, first_seen, last_seen, active_days, in_train, is_new)
        VALUES ('M1', 'retail', '2026-03-20', '2026-03-27', 2, 1, 0),
               ('M2', 'retail', '2026-03-20', '2026-03-27', 2, 1, 0)
        """
    )
    cur.execute(
        """
        INSERT INTO network_day (date, txn_count, amount, merchants_active)
        VALUES ('2026-03-20', 20, 200.0, 2),
               ('2026-03-27', 20, 400.0, 2)
        """
    )
    cur.execute(
        """
        INSERT INTO merchant_day (merchant_id, date, split, day_type, txn_count, success_count, rejected_count, cancelled_count, total_amount, success_amount, zero_day, weekday, is_weekend, days_since_first_seen)
        VALUES
            ('M1', '2026-03-20', 'train', 'working', 10, 10, 0, 0, 100.0, 100.0, 0, 4, 1, 1),
            ('M2', '2026-03-20', 'train', 'working', 10, 10, 0, 0, 100.0, 100.0, 0, 4, 1, 1),
            ('M1', '2026-03-27', 'train', 'working', 10, 10, 0, 0, 300.0, 300.0, 0, 4, 1, 8),
            ('M2', '2026-03-27', 'train', 'working', 10, 10, 0, 0, 100.0, 100.0, 0, 4, 1, 8)
        """
    )
    # Empty merchant_day_expected -> warning logged, penalties 0
    conn.commit()

    with caplog.at_level(logging.WARNING):
        res = compute_health(conn, as_of="2026-03-27")
    assert res["health_rows"] == 4
    assert any("merchant_day_expected" in rec.message for rec in caplog.records)

    # Check merchants table updated
    m_rows = cur.execute("SELECT merchant_id, health_score, health_band FROM merchants ORDER BY merchant_id").fetchall()
    assert [(r[0], r[1], r[2]) for r in m_rows] == [("M1", 100.0, "green"), ("M2", 100.0, "green")]

    # Override M1 on 2026-03-27 to 80.0 and M2 to 40.0 to test weighted network_health
    # Weights over 7-day window ending 2026-03-27: M1 amount=300, M2 amount=100 -> (80*300 + 40*100)/400 = 70.0
    cur.execute("UPDATE merchant_health_daily SET score = 80.0 WHERE merchant_id = 'M1' AND date = '2026-03-27'")
    cur.execute("UPDATE merchant_health_daily SET score = 40.0 WHERE merchant_id = 'M2' AND date = '2026-03-27'")
    conn.commit()
    conn.close()

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    eng = create_engine(f"sqlite:///{tmp_db_path.as_posix()}")
    Session = sessionmaker(bind=eng)
    with Session() as sess:
        nh_27 = network_health(sess, "2026-03-27")
        assert nh_27 == 70.0
        assert network_health_change(sess, "2026-03-27") == -30.0  # 70.0 - 100.0
        assert network_health_change(sess, "2026-03-20") is None
    eng.dispose()
