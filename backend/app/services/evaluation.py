import json
from typing import Any, Dict, List
from sqlalchemy import text
from sqlalchemy.orm import Session

from pipeline.cleaning_stats import NOT_COUNTED_RULES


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

    missing: List[str] = ["pr_curve", "episode_precision"]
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
        "pr_curve": None,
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
