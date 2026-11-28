import argparse
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict

from app.config import get_settings
from app.db import get_raw_connection, init_db
from pipeline.cleaning_stats import compute_cleaning_log
from pipeline.cluster import cluster_anomalies
from pipeline.enrich import enrich_anomalies
from pipeline.health import compute_health
from pipeline.holiday_calendar import populate_holiday_calendar
from pipeline.holiday_effect import compute_holiday_effect
from pipeline.incidents import (
    build_incidents,
    capture_status_events_from_path,
    restore_status_events,
)
from pipeline.load_db import load_all, verify
from pipeline.load_reports import load_eval_reports
from pipeline.predictions import generate_predictions

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("pipeline")


def print_summary_table(report: Dict[str, Any]) -> None:
    print("\n" + "=" * 65)
    print(f"{'Table Name':<25} | {'Read':<10} | {'Inserted':<10} | {'Skipped':<10}")
    print("-" * 65)
    for table, counts in report.items():
        read_val = counts.get("read", 0)
        ins_val = counts.get("inserted", 0)
        skip_val = counts.get("skipped", 0)
        print(f"{table:<25} | {read_val:<10} | {ins_val:<10} | {skip_val:<10}")
    print("=" * 65 + "\n")


def main() -> None:
    settings = get_settings()

    parser = argparse.ArgumentParser(
        description="SATIM Payment Anomaly Intelligence Database Ingestion & Engine Pipeline"
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=settings.db_path,
        help="Target SQLite database file path",
    )
    parser.add_argument(
        "--export-dir",
        type=Path,
        default=settings.ai_export_dir,
        help="Directory containing AI export CSV files",
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=settings.raw_dir,
        help="Directory containing raw datasets",
    )
    parser.add_argument(
        "--stub-anomalies",
        action="store_true",
        default=False,
        help="Deprecated no-op alias (anomalies are loaded by default; use --no-anomalies to skip)",
    )
    parser.add_argument(
        "--no-anomalies",
        action="store_true",
        default=False,
        help="Skip loading anomalies.csv",
    )
    parser.add_argument(
        "--skip-engine",
        action="store_true",
        default=False,
        help="Stop after the CSV loader without running enrich, incidents, or health steps",
    )
    parser.add_argument(
        "--skip-predictions",
        action="store_true",
        default=False,
        help="Skip generating outputs/y_pred_anomalies.csv",
    )
    parser.add_argument(
        "--skip-ai-merge",
        action="store_true",
        default=False,
        help="Skip the additive AI-feature tables (new_merchant_estimates, contactless_alerts, "
             "shared_incidents, slow_degradation_warnings, threshold_simulation)",
    )

    args = parser.parse_args()
    if args.stub_anomalies:
        logger.warning("--stub-anomalies is deprecated: anomalies are now loaded by default.")

    load_anomalies = not args.no_anomalies

    logger.info("Initializing database pipeline...")
    logger.info("Database path: %s", args.db)
    logger.info("Export dir:    %s", args.export_dir)
    logger.info("Raw dir:       %s", args.raw_dir)
    logger.info("Load anomalies: %s | Skip engine: %s", load_anomalies, args.skip_engine)

    conn = None
    try:
        t0 = time.perf_counter()

        # Pre-flight check: scores file must exist and be non-empty BEFORE wiping the DB.
        scores_file = args.export_dir / "merchant_day_scores.csv"
        if not scores_file.exists():
            raise FileNotFoundError(
                f"merchant_day_scores.csv not found at {scores_file}.\n"
                "Run the AI pipeline first:\n"
                "  python -m pipeline.ai_run_all\n"
                "  python -m pipeline.export_scores\n"
                "then re-run this script."
            )
        if os.path.getsize(scores_file) == 0:
            raise ValueError(
                f"merchant_day_scores.csv is empty at {scores_file}.\n"
                "Run the AI pipeline first:\n"
                "  python -m pipeline.ai_run_all\n"
                "  python -m pipeline.export_scores\n"
                "then re-run this script."
            )

        status_event_snapshot = capture_status_events_from_path(args.db)
        if status_event_snapshot and (args.skip_engine or not load_anomalies):
            raise ValueError(
                "A clean pipeline rebuild with status_events requires loading anomalies and running the engine."
            )
        logger.info("Step 1: init_db (reset=True)...")
        init_db(db_path=args.db, reset=True)
        logger.info("Step 1 completed in %.2fs.", time.perf_counter() - t0)

        conn = get_raw_connection(db_path=args.db)

        t1 = time.perf_counter()
        logger.info("Step 2: load_all...")
        report = load_all(
            conn=conn,
            export_dir=args.export_dir,
            raw_dir=args.raw_dir,
            load_anomalies=load_anomalies,
            anomaly_type_map_path=settings.anomaly_type_map_path,
        )
        logger.info("Step 2 completed in %.2fs.", time.perf_counter() - t1)

        # Post-load guard: fail loudly if merchant_day_scores is still empty after loading.
        cur_check = conn.cursor()
        cur_check.execute("SELECT COUNT(*) FROM merchant_day_scores")
        scores_row_count = cur_check.fetchone()[0]
        if scores_row_count == 0:
            raise ValueError(
                "merchant_day_scores table is empty after load_all.\n"
                "Ensure merchant_day_scores.csv is produced by running:\n"
                "  python -m pipeline.ai_run_all\n"
                "  python -m pipeline.export_scores\n"
                "then re-run this script."
            )

        t_cln = time.perf_counter()
        logger.info("Step 2b: cleaning_log...")
        cln_res = compute_cleaning_log(conn, raw_dir=args.raw_dir)
        report["cleaning_log"] = {
            "read": report["transactions_clean"]["inserted"],
            "inserted": cln_res["cleaning_log_rows"],
            "skipped": 0,
        }
        logger.info("Step 2b completed in %.2fs.", time.perf_counter() - t_cln)

        t_ev = time.perf_counter()
        logger.info("Step 2c: eval_results...")
        ev_res = load_eval_reports(conn)
        report["eval_results"] = {
            "read": ev_res["inserted"] - 1,
            "inserted": ev_res["inserted"],
            "skipped": len(ev_res["missing"]),
        }
        logger.info("Step 2c completed in %.2fs.", time.perf_counter() - t_ev)

        t_hol = time.perf_counter()
        logger.info("Step 2d: holiday_calendar...")
        hol_res = populate_holiday_calendar(conn)
        report["calendar_holidays"] = {
            "read": hol_res["holidays_loaded"],
            "inserted": hol_res["calendar_updated"],
            "skipped": 0,
        }
        logger.info("Step 2d completed in %.2fs.", time.perf_counter() - t_hol)

        if not args.skip_engine:
            t2 = time.perf_counter()
            logger.info("Step 3: enrich_anomalies...")
            enrich_res = enrich_anomalies(conn)
            logger.info("Step 3 completed in %.2fs (%s).", time.perf_counter() - t2, enrich_res)

            t_he = time.perf_counter()
            logger.info("Step 3b: holiday_effect...")
            he_res = compute_holiday_effect(conn)
            report["holiday_effect"] = {
                "read": report["merchant_day"]["inserted"],
                "inserted": 1 + he_res["merchant_rows"],
                "skipped": 0,
            }
            logger.info("Step 3b completed in %.2fs (%s).", time.perf_counter() - t_he, he_res)

            t_cluster = time.perf_counter()
            logger.info("Step 3c: cluster_anomalies...")
            cluster_res = cluster_anomalies(conn)
            report["anomaly_clusters"] = {
                "read": cluster_res["anomalies"],
                "inserted": len(cluster_res["clusters"]),
                "skipped": 0,
            }
            logger.info(
                "Step 3c completed in %.2fs (clusters=%d, silhouette=%s, ARI=%s, low_quality=%s).",
                time.perf_counter() - t_cluster,
                len(cluster_res["clusters"]),
                cluster_res["silhouette"],
                cluster_res["ari"],
                cluster_res["low_quality"],
            )

            t3 = time.perf_counter()
            logger.info("Step 4: build_incidents...")
            inc_res = build_incidents(conn)
            status_event_restore = restore_status_events(
                conn, status_event_snapshot
            )
            if status_event_snapshot:
                report["status_events"] = {
                    "read": len(status_event_snapshot),
                    "inserted": status_event_restore["restored"],
                    "skipped": status_event_restore["unmatched"],
                }
            report["incidents"] = {
                "read": enrich_res.get("enriched", 0),
                "inserted": inc_res.get("incidents", 0),
                "skipped": 0,
            }
            logger.info("Step 4 completed in %.2fs.", time.perf_counter() - t3)

            t4 = time.perf_counter()
            logger.info("Step 5: compute_health...")
            health_res = compute_health(conn)
            report["merchant_health_daily"] = {
                "read": report["merchant_day"]["inserted"],
                "inserted": health_res.get("health_rows", 0),
                "skipped": 0,
            }
            logger.info("Step 5 completed in %.2fs.", time.perf_counter() - t4)

        t5 = time.perf_counter()
        logger.info("Step 6: verify...")
        verify(conn=conn, raw_dir=args.raw_dir, report=report, check_engine=not args.skip_engine)
        logger.info("Step 6 completed in %.2fs.", time.perf_counter() - t5)

        if not args.skip_predictions:
            t6 = time.perf_counter()
            logger.info("Step 7: predictions...")
            project_root = Path(__file__).resolve().parents[2]
            generate_predictions(
                conn=conn,
                template_path=args.raw_dir / "y_pred_template.csv",
                output_path=project_root / "outputs" / "y_pred_anomalies.csv",
            )
            logger.info("Step 7 completed in %.2fs.", time.perf_counter() - t6)

        if not args.skip_ai_merge:
            t7 = time.perf_counter()
            logger.info("Step 8: ai_feature_merge (Tasks A/B/D/F)...")
            from pipeline.ai_feature_merge import run as run_ai_feature_merge
            ai_report = run_ai_feature_merge(conn, args.raw_dir)
            for k, v in ai_report.items():
                report[k] = v
            logger.info("Step 8 completed in %.2fs. %s", time.perf_counter() - t7, ai_report)

        print_summary_table(report)
        logger.info("Pipeline execution completed successfully in %.2fs.", time.perf_counter() - t0)

    except Exception as exc:
        logger.error("PIPELINE RUN FAILED: %s", exc)
        sys.exit(1)
    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()
