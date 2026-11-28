"""Orchestrates the additive AI-feature tables (Tasks A, B, D, F) added when the AI-reference
build was merged into this repo. Called as one extra step at the end of pipeline.run_all, after
the existing pipeline has already written everything it always writes. Nothing here reads or
writes any table that existed before this merge except as a read-only input -- see each task's
own module docstring for its "never changes X" guarantee.

Task G (operator feedback) and Task I (bank report) need no pipeline step: feedback is written
live through the API as operators act, and the bank report is rendered on demand from tables
that are already populated by the time this step runs.
"""
from __future__ import annotations

import json
import logging
import sqlite3

import pandas as pd

from . import bank_report as bank_report_engine  # noqa: F401  (imported so `make ai`/run_all import errors surface here, not at request time)
from . import clean as data
from . import contactless
from . import degradation
from . import new_merchant
from . import outage
from . import threshold_sim

logger = logging.getLogger("pipeline")


def _config(conn: sqlite3.Connection, key: str) -> dict:
    row = conn.execute("SELECT value FROM config WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else {}


def _df(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> pd.DataFrame:
    return pd.read_sql_query(sql, conn, params=params)


def _replace_table(conn: sqlite3.Connection, table: str, df: pd.DataFrame, columns: list[str]) -> int:
    conn.execute(f"DELETE FROM {table}")
    if len(df) == 0:
        return 0
    placeholders = ", ".join("?" for _ in columns)
    cols_sql = ", ".join(columns)
    rows = [tuple(r[c] for c in columns) for _, r in df.iterrows()]
    conn.executemany(f"INSERT INTO {table} ({cols_sql}) VALUES ({placeholders})", rows)
    return len(rows)


def run_new_merchant(conn: sqlite3.Connection, raw) -> dict:
    """Task A: cold-start baseline for merchants flagged is_new, over their test-period days."""
    rules = _config(conn, "new_merchant_baseline_rules")
    new_merchants = _df(conn, "SELECT merchant_id FROM merchants WHERE is_new = 1").merchant_id.tolist()
    if not new_merchants:
        return {"merchants": 0, "rows": 0}
    placeholders = ", ".join("?" for _ in new_merchants)
    rows_df = _df(conn, f"SELECT merchant_id, date FROM merchant_day WHERE split = 'test' "
                        f"AND merchant_id IN ({placeholders})", tuple(new_merchants))
    table = new_merchant.estimate_table(raw["train"], raw["test"], raw["labels"], rows_df, rules)
    n = _replace_table(conn, "new_merchant_estimates", table,
                       ["merchant_id", "date", "active_days", "own_weight", "method", "category",
                        "neighbours_json", "usual_count", "usual_amount", "low_confidence", "explanation"])
    return {"merchants": len(new_merchants), "rows": n}


def run_contactless(conn: sqlite3.Connection, raw) -> dict:
    """Task A business rule: contactless limit watch list."""
    rules = _config(conn, "contactless_rules")
    all_tx = pd.concat([raw["train"], raw["test"]], ignore_index=True)
    items, counts = contactless.check(all_tx, rules)
    n = _replace_table(conn, "contactless_alerts", items,
                       ["merchant_id", "rank", "queue_category", "payments", "first_date", "last_date",
                        "highest_amount", "total_amount", "recent_payments", "recent_amount",
                        "other_attempts", "status", "limit_dzd", "message_en", "message_fr"])
    return {"merchants": n, **{k: v for k, v in counts.items() if isinstance(v, (int, float, bool))}}


def run_outage(conn: sqlite3.Connection, raw) -> dict:
    """Task B: multi-merchant shared-incident detector."""
    rules = _config(conn, "outage_rules")
    all_tx = pd.concat([raw["train"], raw["test"]], ignore_index=True)
    last_train = pd.to_datetime(raw["train"]["transaction_date"]).max()
    shared, _reports = outage.build_shared_incidents(all_tx, raw["train"], rules, raw["labels"], last_train)
    if len(shared) == 0:
        _replace_table(conn, "shared_incidents", shared, [])
        _replace_table(conn, "shared_incident_notes", pd.DataFrame(), [])
        return {"rows": 0}
    shared = _rename_outage_columns(shared)
    kept, notes = outage.merge_same_date(shared)
    anomalies = _df(conn, "SELECT id, merchant_id, date, is_flagged FROM anomalies")
    anomalies["date"] = pd.to_datetime(anomalies["date"])
    linked = outage.linked_anomaly_flags(kept, anomalies)
    kept = kept.merge(linked[["date", "scope", "value", "linked_anomaly_ids", "n_linked_flags"]],
                      on=["date", "scope", "value"], how="left")
    incidents = _df(conn, "SELECT id, scope, shared_factor, start_date, end_date FROM incidents "
                          "WHERE scope IN ('channel_wide', 'category_wide')")
    if len(incidents):
        incidents["start_date"] = pd.to_datetime(incidents["start_date"])
        incidents["end_date"] = pd.to_datetime(incidents["end_date"])
    kept["incident_id"] = kept.apply(lambda r: outage.link_to_existing_incident(r, incidents), axis=1)
    kept["date"] = kept["date"].astype(str)
    kept["affected_merchants_json"] = kept["affected_merchants"].apply(json.dumps)
    kept["linked_anomaly_ids_json"] = kept["linked_anomaly_ids"].apply(lambda v: json.dumps(v if isinstance(v, list) else []))
    kept["n_linked_flags"] = kept["n_linked_flags"].fillna(0).astype(int)
    n = _replace_table(conn, "shared_incidents", kept,
                       ["date", "scope", "value", "observed_rate", "usual_rate", "n_affected",
                        "n_active_merchants", "affected_share", "affected_merchants_json", "explanation",
                        "linked_anomaly_ids_json", "n_linked_flags", "incident_id"])
    if len(notes):
        notes["date"] = notes["date"].astype(str)
        _replace_table(conn, "shared_incident_notes", notes, ["date", "scope", "value", "included_in_scope", "included_in_value"])
    else:
        _replace_table(conn, "shared_incident_notes", pd.DataFrame(), [])
    return {"rows": n}


# shared_incidents columns need n_active_merchants, mapped from the "merchants" column outage.py produces
def _rename_outage_columns(df: pd.DataFrame) -> pd.DataFrame:
    return df.rename(columns={"merchants": "n_active_merchants", "rate": "observed_rate"})


def run_degradation(conn: sqlite3.Connection) -> dict:
    """Task D: slow degradation warnings, built from merchant_day (rejection_rate, split) joined
    with merchant_day_scores (ratio_count, ratio_amount, expected_rej_rate) -- both already
    computed by the existing pipeline; nothing is recomputed from raw transactions here."""
    rules = _config(conn, "degradation_rules")
    md = _df(conn, """
        SELECT d.merchant_id, d.date, d.split, d.rejection_rate,
               s.ratio_count, s.ratio_amount, s.expected_rej_rate
        FROM merchant_day d
        LEFT JOIN merchant_day_scores s ON s.merchant_id = d.merchant_id AND s.date = d.date
        ORDER BY d.merchant_id, d.date
    """)
    if len(md) == 0:
        _replace_table(conn, "slow_degradation_warnings", md, [])
        return {"rows": 0}
    md["date"] = pd.to_datetime(md["date"])
    warnings = degradation.build_warnings(md, rules)
    n = _replace_table(conn, "slow_degradation_warnings", warnings,
                       ["merchant_id", "start_date", "end_date", "worst_signal", "ratio_now",
                        "slope_7", "projected_ratio_in_7_days", "explanation"])
    return {"rows": n}


def run_threshold_sim(conn: sqlite3.Connection) -> dict:
    """Task F: alert threshold simulator (real + synthetic rows)."""
    rules = _config(conn, "threshold_sim_rules")
    result = threshold_sim.build(rules)
    real, synth = result["real"].copy(), result["synthetic"].copy()
    real["synthetic"] = real["synthetic"].astype(int)
    synth["synthetic"] = synth["synthetic"].astype(int)
    combined = pd.concat([real, synth], ignore_index=True)
    combined["is_saved_threshold"] = combined["is_saved_threshold"].astype(int)
    n = _replace_table(conn, "threshold_simulation", combined,
                       ["synthetic", "unit_threshold", "raw_threshold", "is_saved_threshold", "alerts",
                        "true_found", "missed", "false_alarms", "precision", "recall",
                        "episode_precision", "episode_recall", "review_minutes"])
    return {"rows": n}


def _as_read_inserted_skipped(counts: dict) -> dict:
    """Normalises this module's own {"rows": n, ...} / {"error": ...} report shape into the
    {"read", "inserted", "skipped"} keys pipeline.run_all.print_summary_table expects for its
    final printed table, while keeping every other field (merchants, limit_dzd, etc.) intact."""
    out = dict(counts)
    if "error" in counts:
        out.setdefault("read", 0)
        out.setdefault("inserted", 0)
        out.setdefault("skipped", 0)
    else:
        n = counts.get("rows", counts.get("merchants", 0))
        out.setdefault("read", n)
        out.setdefault("inserted", n)
        out.setdefault("skipped", 0)
    return out


def run(conn: sqlite3.Connection, raw_dir) -> dict:
    raw = data.load_raw(raw_dir)
    report = {}
    try:
        report["new_merchant_estimates"] = run_new_merchant(conn, raw)
    except Exception as exc:  # pragma: no cover - defensive: never abort the whole pipeline run
        logger.error("AI feature merge: new_merchant step failed: %s", exc)
        report["new_merchant_estimates"] = {"error": str(exc)}
    try:
        report["contactless_alerts"] = run_contactless(conn, raw)
    except Exception as exc:
        logger.error("AI feature merge: contactless step failed: %s", exc)
        report["contactless_alerts"] = {"error": str(exc)}
    try:
        report["shared_incidents"] = run_outage(conn, raw)
    except Exception as exc:
        logger.error("AI feature merge: outage step failed: %s", exc)
        report["shared_incidents"] = {"error": str(exc)}
    try:
        report["slow_degradation_warnings"] = run_degradation(conn)
    except Exception as exc:
        logger.error("AI feature merge: degradation step failed: %s", exc)
        report["slow_degradation_warnings"] = {"error": str(exc)}
    try:
        report["threshold_simulation"] = run_threshold_sim(conn)
    except Exception as exc:
        logger.error("AI feature merge: threshold_sim step failed: %s", exc)
        report["threshold_simulation"] = {"error": str(exc)}
    conn.commit()
    return {k: _as_read_inserted_skipped(v) for k, v in report.items()}
