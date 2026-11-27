from pathlib import Path
from app.db import get_raw_connection, init_db
from pipeline.cluster import cluster_anomalies
from pipeline.enrich import enrich_anomalies
from pipeline.health import compute_health
from pipeline.incidents import (
    build_incidents,
    capture_status_events_from_path,
    restore_status_events,
)
from pipeline.load_db import load_all, verify


def test_full_engine_pipeline_idempotent_and_verified(tmp_db_path: Path, sample_csv_dir: dict):
    conn = get_raw_connection(tmp_db_path)
    try:
        report = load_all(
            conn=conn,
            export_dir=sample_csv_dir["export"],
            raw_dir=sample_csv_dir["raw"],
            load_anomalies=True,
        )
        enrich_anomalies(conn)
        cluster_anomalies(conn)
        build_incidents(conn)
        compute_health(conn)
        verify(conn, sample_csv_dir["raw"], report, check_engine=True)

        cur = conn.cursor()
        first_inc = cur.execute("SELECT rank, type, scope, impact_dzd, status FROM incidents ORDER BY rank").fetchall()
        first_health = cur.execute("SELECT merchant_id, health_score, health_band FROM merchants ORDER BY merchant_id").fetchall()
        incident_id = cur.execute(
            "SELECT id FROM incidents ORDER BY rank LIMIT 1"
        ).fetchone()[0]
        cur.execute(
            """
            INSERT INTO status_events
                (incident_id, event_type, status, actor, note, payload_json, ts)
            VALUES (?, 'notify_draft', NULL, 'operator', NULL, '{}', '2026-03-29 12:00:00')
            """,
            (incident_id,),
        )
        conn.commit()

        # Run engine steps a second time -> identical results
        enrich_anomalies(conn)
        cluster_anomalies(conn)
        build_incidents(conn)
        compute_health(conn)
        verify(conn, sample_csv_dir["raw"], report, check_engine=True)

        second_inc = cur.execute("SELECT rank, type, scope, impact_dzd, status FROM incidents ORDER BY rank").fetchall()
        second_health = cur.execute("SELECT merchant_id, health_score, health_band FROM merchants ORDER BY merchant_id").fetchall()
        preserved_event = cur.execute(
            "SELECT incident_id, event_type FROM status_events"
        ).fetchone()

        assert [tuple(r) for r in first_inc] == [tuple(r) for r in second_inc]
        assert [tuple(r) for r in first_health] == [tuple(r) for r in second_health]
        assert preserved_event is not None
        assert preserved_event["event_type"] == "notify_draft"
        assert cur.execute(
            "SELECT 1 FROM incidents WHERE id = ?", (preserved_event["incident_id"],)
        ).fetchone() is not None
        assert len(first_inc) >= 1
        assert first_inc[0]["rank"] == 1
    finally:
        conn.close()


def test_status_events_survive_clean_pipeline_rebuild(
    tmp_db_path: Path, sample_csv_dir: dict
):
    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(
            conn=conn,
            export_dir=sample_csv_dir["export"],
            raw_dir=sample_csv_dir["raw"],
            load_anomalies=True,
        )
        enrich_anomalies(conn)
        cluster_anomalies(conn)
        build_incidents(conn)
        incident_id = conn.execute(
            "SELECT id FROM incidents ORDER BY rank LIMIT 1"
        ).fetchone()[0]
        conn.execute(
            """
            INSERT INTO status_events (incident_id, event_type, status, actor, note, ts)
            VALUES (?, 'status_change', 'Acknowledged', 'operator', 'triaged', '2026-03-29 12:00:00')
            """,
            (incident_id,),
        )
        conn.commit()
    finally:
        conn.close()

    snapshot = capture_status_events_from_path(tmp_db_path)
    assert len(snapshot) == 1

    init_db(tmp_db_path, reset=True)
    conn = get_raw_connection(tmp_db_path)
    try:
        load_all(
            conn=conn,
            export_dir=sample_csv_dir["export"],
            raw_dir=sample_csv_dir["raw"],
            load_anomalies=True,
        )
        enrich_anomalies(conn)
        cluster_anomalies(conn)
        build_incidents(conn)
        restored = restore_status_events(conn, snapshot)

        assert restored == {"restored": 1, "unmatched": 0}
        event = conn.execute(
            "SELECT incident_id, status FROM status_events"
        ).fetchone()
        assert event["status"] == "Acknowledged"
        incident = conn.execute(
            "SELECT status FROM incidents WHERE id = ?", (event["incident_id"],)
        ).fetchone()
        assert incident["status"] == "Acknowledged"
    finally:
        conn.close()
