import json
import sqlite3

import pytest

from pipeline.cluster import _holiday_lift, cluster_anomalies


def _cluster_test_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE anomaly_clusters (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            size INTEGER NOT NULL,
            share REAL,
            stats_json TEXT,
            centroid_json TEXT,
            holiday_lift REAL,
            algorithm TEXT
        );
        CREATE TABLE merchants (merchant_id TEXT PRIMARY KEY, category TEXT);
        CREATE TABLE merchant_day (
            merchant_id TEXT,
            date TEXT,
            rejection_rate REAL,
            weekday INTEGER
        );
        CREATE TABLE anomalies (
            id INTEGER PRIMARY KEY,
            merchant_id TEXT,
            date TEXT,
            score REAL,
            level TEXT,
            type TEXT,
            detector_type TEXT,
            indicator TEXT,
            observed REAL,
            expected REAL,
            ratio REAL,
            change_pct REAL,
            impact_dzd REAL,
            impact_txn INTEGER,
            confidence_score REAL,
            holiday_window INTEGER,
            holiday_related INTEGER,
            duration_days INTEGER,
            peer_share_deviating REAL,
            day_type TEXT,
            dominant_channel TEXT,
            cluster_id INTEGER
        );
        """
    )
    for index in range(12):
        surge_group = index < 6
        merchant_id = f"M{index:02d}"
        anomaly_date = f"2026-03-{index + 1:02d}"
        conn.execute(
            "INSERT INTO merchants VALUES (?, ?)",
            (merchant_id, "retail" if surge_group else "grocery"),
        )
        conn.execute(
            "INSERT INTO merchant_day VALUES (?, ?, ?, ?)",
            (merchant_id, anomaly_date, 0.65 if surge_group else 0.05, index % 7),
        )
        conn.execute(
            """
            INSERT INTO anomalies VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL
            )
            """,
            (
                index + 1,
                merchant_id,
                anomaly_date,
                0.9 if surge_group else 0.6,
                "High" if surge_group else "Medium",
                "surge" if surge_group else "sudden_drop",
                "model_pattern",
                "amount",
                1200.0 if surge_group else 15.0,
                300.0 if surge_group else 80.0,
                4.0 if surge_group else 0.2,
                3.0 if surge_group else -0.8,
                900.0 if surge_group else 65.0,
                8 if surge_group else 4,
                0.85 if surge_group else 0.55,
                0,
                int(index < 3),
                1,
                0.4 if surge_group else 0.1,
                "working",
                "ecom" if surge_group else "pos",
            ),
        )
    conn.commit()
    return conn


def test_cluster_assignments_and_metrics_are_deterministic():
    conn = _cluster_test_db()
    try:
        first = cluster_anomalies(conn)
        first_assignments = conn.execute(
            "SELECT id, cluster_id FROM anomalies ORDER BY id"
        ).fetchall()
        first_metadata = conn.execute(
            "SELECT id, name, size, stats_json FROM anomaly_clusters ORDER BY id"
        ).fetchall()

        assert all(row["cluster_id"] is not None for row in first_assignments)
        assert first["anomalies"] == 12
        assert first["silhouette"] is not None
        assert first["ari"] is not None
        for row in first_metadata:
            stats = json.loads(row["stats_json"])
            assert stats["silhouette"] is not None
            assert stats["ari"] is not None

        second = cluster_anomalies(conn)
        second_assignments = conn.execute(
            "SELECT id, cluster_id FROM anomalies ORDER BY id"
        ).fetchall()
        second_metadata = conn.execute(
            "SELECT id, name, size, stats_json FROM anomaly_clusters ORDER BY id"
        ).fetchall()

        assert first["clusters"] == second["clusters"]
        assert [tuple(row) for row in first_assignments] == [
            tuple(row) for row in second_assignments
        ]
        assert [tuple(row) for row in first_metadata] == [
            tuple(row) for row in second_metadata
        ]
    finally:
        conn.close()


def test_holiday_lift_uses_cluster_share_over_overall_share():
    cluster_rows = [
        {"holiday_related": 1},
        {"holiday_related": 1},
        {"holiday_related": 0},
    ]

    assert _holiday_lift(cluster_rows, overall_holiday_share=0.25) == pytest.approx(
        8 / 3
    )
    assert _holiday_lift(cluster_rows, overall_holiday_share=0) is None
    assert _holiday_lift([], overall_holiday_share=0.25) is None
