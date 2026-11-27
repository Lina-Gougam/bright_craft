import csv
import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REPORTS_DIR = PROJECT_ROOT / "docs" / "reports"

REPORT_GROUPS: List[Tuple[str, List[str], str]] = [
    (
        "metrics",
        ["model_validation.csv", "model_finalists_5seeds.csv", "model_repeated_splits.csv"],
        "Held-out merchant validation and repeated-split metrics from AI pipeline.",
    ),
    (
        "pr_curve",
        ["pr_curve.csv"],
        "Held-out merchant precision-recall points for the default detector and rules baseline.",
    ),
    (
        "alternative",
        ["model_comparison_full.csv", "model_search_all.csv"],
        "Rejected-model and hybrid comparison across real evaluated models (not renamed).",
    ),
    (
        "backtest",
        ["forecast_backtest.csv", "forecast_holdout.csv", "forecast_interval_coverage.csv"],
        "Rolling-origin forecast backtest, holdout accuracy, and 80% interval coverage.",
    ),
    (
        "look_ahead",
        ["look_ahead_accuracy.csv", "look_ahead_alert_backtest.csv"],
        "Look-Ahead 7-day forecast accuracy and alert precision/recall/Brier backtest.",
    ),
    (
        "clustering",
        ["clustering_dbscan.csv", "clustering_kmeans_scores.csv", "clustering_kmeans_vs_types.csv"],
        "Exploratory clustering evaluation on training anomalies (not used for predictions).",
    ),
    (
        "signals",
        ["signals_by_anomaly_type.csv"],
        "Main signal attribution and per-type detection recall.",
    ),
]

BLIND_SPOTS_PAYLOAD: Dict[str, Any] = {
    "source": "build specification 4.11",
    "items": [
        "Gradual drift staying under the daily threshold",
        "First occurrence of a public holiday without prior holiday history",
        "New merchants with fewer than 14 active days (cold-start peer fallback)",
        "Multi-merchant systemic events not explicitly labelled in training",
        "Label noise in historical training annotations",
        "Training and evaluation data are synthetic",
    ],
}


def _parse_cell(val: str) -> Any:
    if val == "":
        return None
    try:
        if "." not in val and "e" not in val.lower():
            return int(val)
        return float(val)
    except ValueError:
        return val


def _read_report_csv(path: Path) -> Tuple[Dict[str, Any], str]:
    mtime = path.stat().st_mtime
    created_at = datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with open(path, "r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        columns = next(reader)
        rows = [[_parse_cell(cell) for cell in r] for r in reader]
    return {"columns": columns, "rows": rows}, created_at


def load_eval_reports(
    conn: sqlite3.Connection,
    reports_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Load docs/reports/*.csv unchanged into eval_results plus static blind_spots."""
    rdir = Path(reports_dir) if reports_dir is not None else DEFAULT_REPORTS_DIR
    cur = conn.cursor()
    cur.execute("DELETE FROM eval_results")

    inserted = 0
    missing_files: List[str] = []
    payload_counts: Dict[str, int] = {}

    for name, filenames, note in REPORT_GROUPS:
        tables: Dict[str, Any] = {}
        loaded_files: List[str] = []
        mtimes: List[str] = []
        for fname in filenames:
            fpath = rdir / fname
            if not fpath.exists():
                logger.warning("eval_results '%s': missing report file %s", name, fpath)
                missing_files.append(fname)
                continue
            try:
                tbl, c_at = _read_report_csv(fpath)
                tkey = fname[:-4] if fname.endswith(".csv") else fname
                tables[tkey] = tbl
                loaded_files.append(fname)
                mtimes.append(c_at)
            except Exception as exc:
                logger.warning("eval_results '%s': unreadable file %s (%s)", name, fpath, exc)
                missing_files.append(fname)

        if not tables:
            continue

        created_at = max(mtimes)
        payload = {"source_files": loaded_files, "tables": tables, "note": note}
        cur.execute(
            "INSERT INTO eval_results (name, payload_json, created_at) VALUES (?, ?, ?)",
            (name, json.dumps(payload), created_at),
        )
        inserted += 1
        payload_counts[name] = sum(len(t["rows"]) for t in tables.values())

    # Static blind_spots from spec 4.11
    cur.execute(
        "INSERT INTO eval_results (name, payload_json, created_at) VALUES (?, ?, ?)",
        ("blind_spots", json.dumps(BLIND_SPOTS_PAYLOAD), "2026-01-01T00:00:00Z"),
    )
    inserted += 1
    payload_counts["blind_spots"] = len(BLIND_SPOTS_PAYLOAD["items"])

    conn.commit()
    logger.info(
        "Loaded %d eval_results payloads (%s). Missing report files: %s",
        inserted,
        payload_counts,
        missing_files,
    )
    return {"inserted": inserted, "payload_counts": payload_counts, "missing": missing_files}
