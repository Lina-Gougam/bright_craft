import json
from typing import Any, Dict, List, Optional
from sqlalchemy import text
from sqlalchemy.orm import Session


def get_filters(session: Session) -> Dict[str, Any]:
    """Return available filter values and dataset date boundaries."""
    merchant_rows = session.execute(
        text("SELECT merchant_id, category, is_new FROM merchants ORDER BY merchant_id ASC")
    ).fetchall()
    merchants: List[Dict[str, Any]] = [
        {"id": str(r[0]), "category": str(r[1]), "is_new": bool(r[2])}
        for r in merchant_rows
    ]

    cat_rows = session.execute(
        text("SELECT DISTINCT category FROM merchants ORDER BY category ASC")
    ).fetchall()
    categories = [str(r[0]) for r in cat_rows if r[0] is not None]

    chan_rows = session.execute(
        text("SELECT DISTINCT channel FROM merchant_channel_day ORDER BY channel ASC")
    ).fetchall()
    channels = [str(r[0]) for r in chan_rows if r[0] is not None]

    bounds_row = session.execute(
        text("SELECT MIN(date), MAX(date) FROM merchant_day")
    ).fetchone()
    date_min = str(bounds_row[0]) if bounds_row and bounds_row[0] is not None else None
    date_max = str(bounds_row[1]) if bounds_row and bounds_row[1] is not None else None

    run_row = session.execute(
        text("SELECT data_as_of FROM pipeline_runs ORDER BY run_id DESC LIMIT 1")
    ).fetchone()
    data_as_of = str(run_row[0]) if run_row and run_row[0] is not None else None

    return {
        "merchants": merchants,
        "categories": categories,
        "channels": channels,
        "date_min": date_min,
        "date_max": date_max,
        "data_as_of": data_as_of,
    }


def get_config(session: Session) -> Dict[str, Any]:
    """Return parsed JSON configuration entries and key highlights."""
    rows = session.execute(
        text("SELECT key, value, description FROM config ORDER BY key ASC")
    ).fetchall()

    all_entries: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        k = str(row[0])
        raw_val = row[1]
        desc = str(row[2]) if row[2] is not None else None
        try:
            parsed = json.loads(raw_val) if raw_val is not None else None
        except (ValueError, TypeError):
            parsed = raw_val
        all_entries[k] = {"value": parsed, "description": desc}

    threshold: Optional[Any] = all_entries["threshold"]["value"] if "threshold" in all_entries else None
    bands: Optional[Any] = all_entries["level_bands"]["value"] if "level_bands" in all_entries else None
    costs: Optional[Any] = all_entries["value_case"]["value"] if "value_case" in all_entries else None

    return {
        "threshold": threshold,
        "bands": bands,
        "costs": costs,
        "all": all_entries,
    }
