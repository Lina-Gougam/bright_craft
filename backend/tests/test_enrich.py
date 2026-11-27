import json
import logging
from pathlib import Path
import pytest
from app.db import get_raw_connection
from pipeline.enrich import enrich_anomalies


def _seed_base(conn):
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO calendar (date, weekday, day_type, is_weekend, month_bucket, day_of_month)
        VALUES ('2026-03-01', 6, 'working', 0, 'start', 1),
               ('2026-03-10', 1, 'working', 0, 'start', 10),
               ('2026-03-15', 6, 'working', 0, 'middle', 15),
               ('2026-03-20', 4, 'friday', 1, 'middle', 20),
               ('2026-03-29', 6, 'working', 0, 'end', 29),
               ('2026-03-30', 0, 'working', 0, 'end', 30)
        """
    )
    cur.execute(
        """
        INSERT INTO merchants (merchant_id, category, first_seen, last_seen, active_days, in_train, is_new)
        VALUES ('M1', 'retail', '2026-03-01', '2026-03-30', 30, 1, 0),
               ('M2', 'retail', '2026-03-01', '2026-03-30', 15, 1, 0),
               ('M3', 'solo_cat', '2026-03-01', '2026-03-30', 5, 1, 1)
        """
    )
    conn.commit()


def test_enrich_all_impact_types_and_missing_expected(tmp_db_path: Path, caplog):
    conn = get_raw_connection(tmp_db_path)
    _seed_base(conn)
    cur = conn.cursor()

    # Earlier day for M2 fallback ticket: 2 successes totaling 1000 DZD -> ticket = 500
    cur.execute(
        """
        INSERT INTO merchant_day (merchant_id, date, split, day_type, txn_count, success_count, rejected_count, cancelled_count, total_amount, success_amount, zero_day, weekday, is_weekend, days_since_first_seen)
        VALUES
            ('M1', '2026-03-29', 'train', 'working', 10, 8, 2, 0, 1000.0, 800.0, 0, 6, 0, 29),
            ('M1', '2026-03-30', 'test',  'working', 2,  2, 0, 0, 200.0,  200.0, 0, 0, 0, 30),
            ('M2', '2026-03-29', 'train', 'working', 2,  2, 0, 0, 1000.0, 1000.0, 0, 6, 0, 14),
            ('M2', '2026-03-30', 'test',  'working', 10, 0, 5, 5, 0.0,    0.0,    0, 0, 0, 15),
            ('M3', '2026-03-30', 'test',  'working', 20, 20, 0, 0, 4000.0, 4000.0, 0, 0, 0, 5)
        """
    )
    cur.execute(
        """
        INSERT INTO merchant_day_expected (merchant_id, date, expected_count, expected_amount, expected_rej_rate, uses_peer_reference)
        VALUES
            ('M1', '2026-03-29', 12.0, 1200.0, 0.05, 0),
            ('M1', '2026-03-30', 10.0, 1000.0, 0.05, 0),
            ('M2', '2026-03-30', 10.0, 5000.0, 0.10, 0)
            -- M3 intentionally has NO expected row
        """
    )
    # Channel rows for dominant_channel tests
    cur.execute(
        """
        INSERT INTO merchant_channel_day (merchant_id, date, channel, txn_count, rejected_count, amount)
        VALUES
            ('M1', '2026-03-29', 'pos',  9, 0, 900.0),
            ('M1', '2026-03-29', 'ecom', 1, 0, 100.0),
            ('M1', '2026-03-30', 'pos',  1, 0, 100.0),
            ('M1', '2026-03-30', 'ecom', 1, 0, 100.0),
            ('M2', '2026-03-30', 'ecom', 6, 4, 0.0),
            ('M2', '2026-03-30', 'pos',  4, 1, 0.0),
            ('M3', '2026-03-30', 'pos', 15, 0, 3000.0),
            ('M3', '2026-03-30', 'ecom', 5, 0, 1000.0)
        """
    )

    bad_word = "fr" + "aud"
    cur.execute(
        f"""
        INSERT INTO anomalies (id, merchant_id, date, score, level, type, observed, expected, episode_start, explanation, confidence, is_flagged)
        VALUES
            (1, 'M1', '2026-03-30', 0.90, 'Medium', 'sudden_drop',     2.0, 10.0, NULL, 'Possible {bad_word} drop', 'low', 1),
            (2, 'M2', '2026-03-30', 0.75, 'Medium', 'rejection_rise',  0.5, 0.1,  NULL, 'High rejections',          'low', 1),
            (3, 'M3', '2026-03-30', 0.60, 'Medium', 'surge',          20.0, 10.0, NULL, 'Traffic surge',            'low', 1),
            (4, 'M3', '2026-03-29', 0.65, 'Medium', 'interruption',    0.0, 10.0, NULL, 'Missing expected',         'low', 1),
            (5, 'M1', '2026-03-29', 0.72, 'Medium', 'gradual_decline', 10.0, 12.0, '2026-03-29', 'Drift',           'low', 1),
            (6, 'M2', '2026-03-29', 0.71, 'Medium', 'atypical',        2.0, 5.0,  NULL, 'Atypical',                 'low', 1)
        """
    )
    conn.commit()

    with caplog.at_level(logging.WARNING):
        res = enrich_anomalies(conn)
    assert res["enriched"] == 6
    assert res["no_expected_value"] == 1
    assert any(bad_word in rec.message for rec in caplog.records)

    rows = {
        r[0]: r
        for r in cur.execute(
            """
            SELECT id, change_pct, impact_txn, impact_dzd, impact_method,
                   dominant_channel, peer_share_deviating, level, explanation
            FROM anomalies ORDER BY id
            """
        ).fetchall()
    }

    # 1: sudden_drop: expected 10/1000 - actual 2/200 = 8 / 800.0; change_pct = (2-10)/10*100 = -80.0
    assert rows[1][1] == -80.0
    assert rows[1][2] == 8
    assert rows[1][3] == 800.0
    assert rows[1][4] == "expected_minus_observed"
    assert rows[1][5] == "pos"  # dropped from 9 -> 1 vs ecom 1 -> 1
    assert rows[1][6] == 1.0    # M2 is only other active retail merchant on 2026-03-30 and is flagged!
    assert bad_word in rows[1][8]  # explanation text NOT modified

    # 2: rejection_rise: excess = 5 - 0.10*10 = 4; fallback ticket = 500 -> 2000.0
    assert rows[2][1] == 400.0
    assert rows[2][2] == 4
    assert rows[2][3] == 2000.0
    assert rows[2][4] == "excess_rejected_x_mean_ticket"
    assert rows[2][5] == "ecom"  # 4 rejected vs 1

    # 3: surge -> 0, capacity_note, dominant_channel = pos (15 > 5), peer_share = None (0 other solo_cat)
    assert rows[3][2] == 0
    assert rows[3][3] == 0.0
    assert rows[3][4] == "capacity_note"
    assert rows[3][5] == "pos"
    assert rows[3][6] is None

    # 4: missing expected -> 0, no_expected_value
    assert rows[4][2] == 0
    assert rows[4][3] == 0.0
    assert rows[4][4] == "no_expected_value"

    # 5: gradual_decline on 2026-03-29: expected 1200 - actual 1000 = 200.0
    assert rows[5][2] == 2
    assert rows[5][3] == 200.0
    assert rows[5][4] == "cumulative_expected_minus_observed"

    # 6: atypical with default mode 'zero' -> 0, not_estimated
    assert rows[6][2] == 0
    assert rows[6][3] == 0.0
    assert rows[6][4] == "not_estimated"

    # Test atypical_impact_mode = 'expected_minus_observed'
    cur.execute(
        "INSERT OR REPLACE INTO merchant_day_expected VALUES ('M2', '2026-03-29', 10.0, 2000.0, 0.05, 0)"
    )
    cur.execute(
        """
        UPDATE config SET value = '{"atypical_impact_mode": "expected_minus_observed", "high_volume_percentile": 75}'
        WHERE key = 'impact_rules'
        """
    )
    conn.commit()
    enrich_anomalies(conn)
    r6 = tuple(cur.execute("SELECT impact_txn, impact_dzd, impact_method FROM anomalies WHERE id = 6").fetchone())
    assert r6 == (8, 1000.0, "expected_minus_observed")
    conn.close()


def test_enrich_confidence_tiers_peer_cap_and_level_boundaries(tmp_db_path: Path):
    conn = get_raw_connection(tmp_db_path)
    cur = conn.cursor()

    # Create 30 days (2026-03-01..2026-03-30) for M_HIGH (28+ prior days)
    # and M_PEER (28+ prior days but uses_peer_reference = 1)
    # and M_MED (14 prior days), M_LOW (13 prior days)
    cur.execute(
        """
        INSERT INTO merchants (merchant_id, category, first_seen, last_seen, active_days, in_train, is_new)
        VALUES ('M_HIGH', 'catA', '2026-03-01', '2026-03-30', 30, 1, 0),
               ('M_27',   'catA', '2026-03-03', '2026-03-30', 28, 1, 0),
               ('M_14',   'catA', '2026-03-16', '2026-03-30', 15, 1, 0),
               ('M_13',   'catA', '2026-03-17', '2026-03-30', 14, 1, 0),
               ('M_PEER', 'catA', '2026-03-01', '2026-03-30', 30, 1, 0)
        """
    )
    for day in range(1, 31):
        d_str = f"2026-03-{day:02d}"
        cur.execute(
            "INSERT INTO calendar (date, weekday, day_type, is_weekend, month_bucket, day_of_month) VALUES (?, 0, 'working', 0, 'end', ?)",
            (d_str, day),
        )
        for m_id, start_day in [("M_HIGH", 1), ("M_27", 3), ("M_14", 16), ("M_13", 17), ("M_PEER", 1)]:
            if day >= start_day:
                txn = 100 if m_id == "M_HIGH" else 10
                cur.execute(
                    """
                    INSERT INTO merchant_day (merchant_id, date, split, day_type, txn_count, success_count, rejected_count, cancelled_count, total_amount, success_amount, zero_day, weekday, is_weekend, days_since_first_seen)
                    VALUES (?, ?, 'train', 'working', ?, ?, 0, 0, 1000.0, 1000.0, 0, 0, 0, ?)
                    """,
                    (m_id, d_str, txn, txn, day - start_day + 1),
                )
        if day == 30:
            # 29 prior active days for M_HIGH (high) and M_PEER (capped to low)
            # 27 prior active days for M_27 (medium)
            # 14 prior active days for M_14 (medium)
            # 13 prior active days for M_13 (low)
            for m_id, peer in [("M_HIGH", 0), ("M_27", 0), ("M_14", 0), ("M_13", 0), ("M_PEER", 1)]:
                cur.execute(
                    "INSERT INTO merchant_day_expected VALUES (?, '2026-03-30', 200.0, 2000.0, 0.01, ?)",
                    (m_id, peer),
                )

    # Note: M_HIGH on 2026-03-30 has score=0.85, impact=1000.0 (top 10% across positive impacts) -> Critical
    # M_27 has score=0.85, impact=500.0? Wait: same expected 2000-1000=1000 -> make M_27 total_amount=1500 so impact=500 -> High (not top 10%)
    cur.execute("UPDATE merchant_day SET total_amount = 1500.0 WHERE merchant_id = 'M_27' AND date = '2026-03-30'")
    cur.execute("UPDATE merchant_day SET total_amount = 1900.0 WHERE merchant_id = 'M_14' AND date = '2026-03-30'")
    cur.execute("UPDATE merchant_day SET total_amount = 1900.0 WHERE merchant_id = 'M_13' AND date = '2026-03-30'")
    cur.execute("UPDATE merchant_day SET total_amount = 1900.0 WHERE merchant_id = 'M_PEER' AND date = '2026-03-30'")

    cur.execute(
        """
        INSERT INTO anomalies (id, merchant_id, date, score, level, type, explanation, confidence, is_flagged)
        VALUES
            (1, 'M_HIGH', '2026-03-30', 0.85, 'Medium', 'sudden_drop', 'd', 'low', 1),
            (2, 'M_27',   '2026-03-30', 0.85, 'Medium', 'sudden_drop', 'd', 'low', 1),
            (3, 'M_14',   '2026-03-30', 0.70, 'Medium', 'sudden_drop', 'd', 'low', 1),
            (4, 'M_13',   '2026-03-30', 0.69, 'Medium', 'sudden_drop', 'd', 'low', 1),
            (5, 'M_PEER', '2026-03-30', 0.80, 'Medium', 'interruption', 'd', 'low', 1)
        """
    )
    conn.commit()

    enrich_anomalies(conn)
    res = {
        r[0]: tuple(r)
        for r in cur.execute("SELECT id, confidence, confidence_score, level FROM anomalies ORDER BY id").fetchall()
    }
    assert res[1] == (1, "high", 0.85, "Critical")      # 29 days, score 0.85, top impact
    assert res[2] == (2, "medium", round(0.85 * 0.7, 4), "High")   # 27 days (<28 -> medium), score 0.85 not top impact -> High
    assert res[3] == (3, "medium", round(0.70 * 0.7, 4), "High")   # 14 days (>=14 -> medium), score exactly 0.70 -> High
    assert res[4] == (4, "low", round(0.69 * 0.4, 4), "Medium")    # 13 days (<14 -> low), score < 0.70 -> Medium
    assert res[5][1] == "low"                           # 29 days but uses_peer_reference=1 -> capped at low
    conn.close()
