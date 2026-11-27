import json
import math
from typing import Any, Dict, List
from sqlalchemy import text
from sqlalchemy.orm import Session

from pipeline.cleaning_stats import NOT_COUNTED_RULES


def _pr_curve(payload: Any) -> Any:
    if not isinstance(payload, dict):
        return None
    tables = payload.get("tables")
    if not isinstance(tables, dict):
        return None
    table = tables.get("pr_curve")
    if not isinstance(table, dict):
        return None
    columns = table.get("columns")
    rows = table.get("rows")
    if not isinstance(columns, list) or not isinstance(rows, list):
        return None
    try:
        model_index = columns.index("model")
        recall_index = columns.index("recall")
        precision_index = columns.index("precision")
    except ValueError:
        return None

    points = {"ocsvm": [], "rules": []}
    for row in rows:
        if not isinstance(row, list) or max(model_index, recall_index, precision_index) >= len(row):
            continue
        model, recall, precision = row[model_index], row[recall_index], row[precision_index]
        if model not in points or not isinstance(recall, (int, float)) or not isinstance(precision, (int, float)):
            continue
        if not math.isfinite(recall) or not math.isfinite(precision):
            continue
        if not 0 <= recall <= 1 or not 0 <= precision <= 1:
            continue
        points[model].append({"recall": recall, "precision": precision})

    if not points["ocsvm"] or not points["rules"]:
        return None
    for model_points in points.values():
        model_points.sort(key=lambda point: point["recall"])
    return {"chosen": points["ocsvm"], "rejected": points["rules"]}


def get_evaluation(session: Session) -> Dict[str, Any]:
    """Return data quality logs, AI evaluation report payloads, config confirmations, and missing items."""
    cln_rows = session.execute(
        text("SELECT rule_id, description, action, rows_affected FROM cleaning_log ORDER BY rule_id ASC")
    ).fetchall()
    cards = [
        {
            "rule_id": str(r[0]),
            "description": str(r[1]),
            "action": str(r[2]),
            "rows_affected": int(r[3]),
        }
        for r in cln_rows
    ]

    ev_rows = session.execute(
        text("SELECT name, payload_json FROM eval_results")
    ).fetchall()
    ev_map: Dict[str, Any] = {}
    for r in ev_rows:
        try:
            ev_map[str(r[0])] = json.loads(r[1])
        except Exception:
            ev_map[str(r[0])] = None

    cfg_rows = session.execute(
        text("SELECT key, value FROM config WHERE key IN ('threshold', 'level_bands', 'value_case')")
    ).fetchall()
    cfg_map: Dict[str, Any] = {}
    for r in cfg_rows:
        try:
            cfg_map[str(r[0])] = json.loads(r[1])
        except Exception:
            cfg_map[str(r[0])] = r[1]

    pr_curve = _pr_curve(ev_map.get("pr_curve"))
    missing: List[str] = ["episode_precision"]
    if pr_curve is None:
        missing.append("pr_curve")
    for key in ("metrics", "alternative", "blind_spots", "backtest", "look_ahead", "clustering", "signals"):
        if key not in ev_map or ev_map[key] is None:
            missing.append(key)

    return {
        "quality": {
            "cards": cards,
            "not_available": NOT_COUNTED_RULES,
        },
        "metrics": ev_map.get("metrics"),
        "alternative": ev_map.get("alternative"),
        "blind_spots": ev_map.get("blind_spots"),
        "backtest": ev_map.get("backtest"),
        "look_ahead": ev_map.get("look_ahead"),
        "clustering": ev_map.get("clustering"),
        "signals": ev_map.get("signals"),
        "holiday_effect": ev_map.get("holiday_effect"),
        "pr_curve": pr_curve,
        "config": {
            "threshold": cfg_map.get("threshold"),
            "bands": cfg_map.get("level_bands"),
            "costs": cfg_map.get("value_case"),
            "confirmations": {
                "expected_amount_basis": "total_amount (confirmed from AI code)",
                "flag_rule": "raw_score >= threshold (anomaly_score >= 0.5)",
            },
        },
        "missing": missing,
        "generated_from": "docs/reports",
    }
