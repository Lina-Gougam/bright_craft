from pathlib import Path
from app.db import get_raw_connection
from pipeline.enrich import enrich_anomalies
from pipeline.health import compute_health
from pipeline.incidents import build_incidents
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
        build_incidents(conn)
        compute_health(conn)
        verify(conn, sample_csv_dir["raw"], report, check_engine=True)

        cur = conn.cursor()
        first_inc = cur.execute("SELECT rank, type, scope, impact_dzd, status FROM incidents ORDER BY rank").fetchall()
        first_health = cur.execute("SELECT merchant_id, health_score, health_band FROM merchants ORDER BY merchant_id").fetchall()

        # Run engine steps a second time -> identical results
        enrich_anomalies(conn)
        build_incidents(conn)
        compute_health(conn)
        verify(conn, sample_csv_dir["raw"], report, check_engine=True)

        second_inc = cur.execute("SELECT rank, type, scope, impact_dzd, status FROM incidents ORDER BY rank").fetchall()
        second_health = cur.execute("SELECT merchant_id, health_score, health_band FROM merchants ORDER BY merchant_id").fetchall()

        assert [tuple(r) for r in first_inc] == [tuple(r) for r in second_inc]
        assert [tuple(r) for r in first_health] == [tuple(r) for r in second_health]
        assert len(first_inc) >= 1
        assert first_inc[0]["rank"] == 1
    finally:
        conn.close()
