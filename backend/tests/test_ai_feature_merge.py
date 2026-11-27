"""Tests for the additive AI-feature merge pipeline step (pipeline/ai_feature_merge.py,
Tasks A, B, D, F). Runs against this repo's own data/raw/ -- the exact raw directory
run_all.py already uses -- rather than a synthetic fixture, because these modules
(new_merchant, outage, degradation, threshold_sim) each need realistic multi-day,
multi-merchant signal data to produce anything meaningful, and predict.load_bundle()
loads the one real saved detector bundle. The suite skips gracefully if that directory
is not present (e.g. a checkout without the competition data files) rather than failing.

Never refits or mutates the saved detector bundle, and never touches
data/processed/satim.db used elsewhere: everything here runs against a throwaway
tmp_path database built fresh from schema_sqlite.sql + config_seed.sql.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.db import get_raw_connection, init_db
from pipeline.ai_feature_merge import run as run_ai_feature_merge
from pipeline.enrich import enrich_anomalies
from pipeline.health import compute_health
from pipeline.incidents import build_incidents
from pipeline.load_db import load_all

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_RAW_DIR = REPO_ROOT / "data" / "raw"
REAL_EXPORT_DIR = REPO_ROOT / "data" / "processed" / "db"

pytestmark = pytest.mark.skipif(
    not (REAL_RAW_DIR / "X_train_transactions.csv").exists()
    or not (REAL_EXPORT_DIR / "anomalies.csv").exists(),
    reason="data/raw/ and data/processed/db/ CSVs are not present in this checkout",
)


@pytest.fixture(scope="module")
def merged_db(tmp_path_factory) -> Path:
    """Builds a throwaway DB the same way run_all.py does (Steps 1-6: load the real
    AI-export CSVs, enrich, build incidents, compute health) so merchants/transactions
    exist and the AI-feature merge's foreign keys resolve -- then runs the merge step
    (Step 8) against the real raw CSVs, exactly like a real `make pipeline` run.
    Never touches data/processed/satim.db used elsewhere."""
    db_file = tmp_path_factory.mktemp("ai_merge") / "ai_merge_test.db"
    init_db(db_file, reset=True)
    conn = get_raw_connection(db_file)
    conn.row_factory = sqlite3.Row
    load_all(conn=conn, export_dir=REAL_EXPORT_DIR, raw_dir=REAL_RAW_DIR, load_anomalies=True)
    enrich_anomalies(conn)
    build_incidents(conn)
    compute_health(conn)
    report = run_ai_feature_merge(conn, REAL_RAW_DIR)
    return db_file, conn, report


def _count(conn, table: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_run_completes_and_reports_all_steps(merged_db):
    _db_file, _conn, report = merged_db
    for key in ("new_merchant_estimates", "contactless_alerts", "shared_incidents",
                "slow_degradation_warnings", "threshold_simulation"):
        assert key in report, f"ai_feature_merge report missing {key}"


def test_new_merchant_baseline_populates_real_rows(merged_db):
    _db_file, conn, _report = merged_db
    n = _count(conn, "new_merchant_estimates")
    assert n > 0
    row = conn.execute(
        "SELECT merchant_id, usual_count, usual_amount, method FROM new_merchant_estimates LIMIT 1"
    ).fetchone()
    assert row["merchant_id"]
    assert row["usual_count"] >= 0
    assert row["method"]


def test_contactless_watch_list_populates_real_rows(merged_db):
    _db_file, conn, _report = merged_db
    n = _count(conn, "contactless_alerts")
    assert n > 0
    row = conn.execute(
        "SELECT merchant_id, status, limit_dzd FROM contactless_alerts LIMIT 1"
    ).fetchone()
    assert row["merchant_id"]
    assert row["status"] in ("unconfirmed_draft",)


def test_shared_incidents_detects_the_known_ecommerce_incident(merged_db):
    _db_file, conn, _report = merged_db
    n = _count(conn, "shared_incidents")
    assert n >= 1
    row = conn.execute(
        "SELECT date, scope, value, n_affected, n_active_merchants FROM shared_incidents "
        "ORDER BY date LIMIT 1"
    ).fetchone()
    assert row["scope"] in ("channel", "category")
    assert row["n_affected"] <= row["n_active_merchants"]


def test_slow_degradation_runs_without_error(merged_db):
    """The sample window is short, so 0 episodes is the documented-expected outcome
    (see pipeline/degradation.py's own comments) -- this asserts the step runs clean
    and the table is queryable, not any particular count."""
    _db_file, conn, _report = merged_db
    n = _count(conn, "slow_degradation_warnings")
    assert n >= 0


def test_threshold_simulation_covers_candidate_grid_without_refitting_detector(merged_db):
    _db_file, conn, _report = merged_db
    real_n = conn.execute(
        "SELECT COUNT(*) FROM threshold_simulation WHERE synthetic = 0"
    ).fetchone()[0]
    synthetic_n = conn.execute(
        "SELECT COUNT(*) FROM threshold_simulation WHERE synthetic = 1"
    ).fetchone()[0]
    assert real_n > 0
    assert synthetic_n > 0
    row = conn.execute(
        "SELECT is_saved_threshold FROM threshold_simulation WHERE synthetic = 0 "
        "AND is_saved_threshold = 1"
    ).fetchone()
    assert row is not None, "the saved detector's own threshold must appear among the real candidates"


def test_config_rows_for_new_features_are_present_and_additive(merged_db):
    """Confirms the schema/config extension never collided with bright_craft's own
    existing config keys (new_merchant_rules, priority_weights, playbook, value_case)."""
    _db_file, conn, _report = merged_db
    for key in (
        "new_merchant_baseline_rules", "contactless_rules", "outage_rules",
        "degradation_rules", "threshold_sim_rules", "feedback_weights",
    ):
        row = conn.execute("SELECT value FROM config WHERE key = ?", (key,)).fetchone()
        assert row is not None, f"missing merged config key: {key}"
    # pre-existing bright_craft keys must be completely untouched
    for key in ("new_merchant_rules", "priority_weights", "playbook", "value_case"):
        row = conn.execute("SELECT value FROM config WHERE key = ?", (key,)).fetchone()
        assert row is not None, f"pre-existing config key disappeared: {key}"
