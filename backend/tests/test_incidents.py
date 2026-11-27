import json
from pathlib import Path
from app.db import get_raw_connection
from pipeline.incidents import build_incidents


def _seed_merchants(conn, items):
    cur = conn.cursor()
    for m_id, cat in items:
        cur.execute(
            """
            INSERT INTO merchants (merchant_id, category, first_seen, last_seen, active_days, in_train, is_new)
            VALUES (?, ?, '2026-03-20', '2026-03-29', 10, 1, 0)
            """,
            (m_id, cat),
        )
    cur.execute("INSERT INTO network_day (date, txn_count, amount, merchants_active) VALUES ('2026-03-29', 100, 10000.0, 5)")
    conn.commit()


def test_incidents_grouping_merging_and_splitting(tmp_db_path: Path):
    conn = get_raw_connection(tmp_db_path)
    _seed_merchants(conn, [("M1", "catA"), ("M2", "catA"), ("M3", "catB")])
    cur = conn.cursor()

    cur.execute(
        """
        INSERT INTO anomalies (id, merchant_id, date, score, level, type, impact_dzd, explanation, confidence, confidence_score, dominant_channel, is_flagged)
        VALUES
            -- Same merchant consecutive days (2026-03-20, 2026-03-21), same direction -> merge
            (1, 'M1', '2026-03-20', 0.80, 'High',     'sudden_drop', 100.0, 'd', 'high', 0.80, 'pos', 1),
            (2, 'M1', '2026-03-21', 0.90, 'Critical', 'sudden_drop', 250.0, 'd', 'high', 0.90, 'pos', 1),
            -- Same category, same day (2026-03-21), same direction ('down') -> merges with M1!
            (3, 'M2', '2026-03-21', 0.70, 'Medium',   'interruption', 50.0, 'd', 'medium', 0.49, 'ecom', 1),
            -- Opposite direction ('up' surge) on M3 sharing channel 'pos' on 2026-03-21 -> does NOT merge
            (4, 'M3', '2026-03-21', 0.75, 'High',     'surge',        0.0, 'd', 'high', 0.75, 'pos', 1),
            -- Gap of 2 days (2026-03-24 vs 2026-03-21) on M1 -> does NOT merge (lone anomaly)
            (5, 'M1', '2026-03-24', 0.70, 'Medium',   'sudden_drop', 300.0, 'd', 'high', 0.70, 'pos', 1)
        """
    )
    conn.commit()

    res = build_incidents(conn, as_of="2026-03-29")
    assert res["incidents"] == 3

    incs = cur.execute(
        """
        SELECT id, start_date, end_date, scope, merchant_count, merchants_json, level, impact_dzd
        FROM incidents ORDER BY start_date ASC, impact_dzd DESC
        """
    ).fetchall()

    # Incident 1: anomalies 1, 2, 3 (2 merchants M1, M2 -> 'single' scope, level Critical, impact 400.0)
    inc1 = incs[0]
    assert inc1[1] == "2026-03-20"
    assert inc1[2] == "2026-03-21"
    assert inc1[3] == "single"
    assert inc1[4] == 2
    assert json.loads(inc1[5]) == ["M1", "M2"]
    assert inc1[6] == "Critical"
    assert inc1[7] == 400.0

    # Check duration_days set on members (2 days: Mar 20..Mar 21)
    durs = [r[0] for r in cur.execute("SELECT duration_days FROM anomalies WHERE id IN (1, 2, 3)").fetchall()]
    assert durs == [2, 2, 2]
    conn.close()


def test_incidents_channel_wide_and_category_wide_confidence_bump(tmp_db_path: Path):
    conn = get_raw_connection(tmp_db_path)
    _seed_merchants(
        conn,
        [
            ("C1", "cat1"), ("C2", "cat2"), ("C3", "cat3"),
            ("K1", "food"), ("K2", "food"), ("K3", "food"),
        ],
    )
    cur = conn.cursor()

    cur.execute(
        """
        INSERT INTO anomalies (id, merchant_id, date, score, level, type, impact_dzd, explanation, confidence, confidence_score, dominant_channel, is_flagged)
        VALUES
            -- 3 merchants across different categories sharing channel 'ecom' -> channel_wide + confidence bump
            (1, 'C1', '2026-03-25', 0.80, 'High', 'rejection_rise', 100.0, 'd', 'low',    0.32, 'ecom', 1),
            (2, 'C2', '2026-03-25', 0.80, 'High', 'rejection_rise', 100.0, 'd', 'medium', 0.56, 'ecom', 1),
            (3, 'C3', '2026-03-25', 0.80, 'High', 'rejection_rise', 100.0, 'd', 'high',   0.80, 'ecom', 1),
            -- 3 merchants in same category 'food' with distinct/no shared channel -> category_wide + confidence bump
            (4, 'K1', '2026-03-26', 0.80, 'High', 'interruption', 200.0, 'd', 'low', 0.32, 'pos', 1),
            (5, 'K2', '2026-03-26', 0.80, 'High', 'interruption', 200.0, 'd', 'low', 0.32, 'mobile', 1),
            (6, 'K3', '2026-03-26', 0.80, 'High', 'interruption', 200.0, 'd', 'low', 0.32, NULL, 1)
        """
    )
    conn.commit()

    res = build_incidents(conn, as_of="2026-03-29")
    assert res["incidents"] == 2
    assert res["by_scope"] == {"channel_wide": 1, "category_wide": 1}

    incs = {
        r[0]: r
        for r in cur.execute("SELECT scope, shared_factor, who_acts FROM incidents").fetchall()
    }
    assert incs["channel_wide"][1] == "ecom"
    assert incs["channel_wide"][2] == "Network operations"
    assert incs["category_wide"][1] == "food"

    # Verify confidence bumped one step (low->medium, medium->high, high stays high)
    confs = {
        r[0]: (r[1], r[2])
        for r in cur.execute("SELECT id, confidence, confidence_score FROM anomalies ORDER BY id").fetchall()
    }
    assert confs[1] == ("medium", 0.56)
    assert confs[2] == ("high", 0.80)
    assert confs[3] == ("high", 0.80)
    assert confs[4][0] == "medium"
    conn.close()
