"""Extra read-only chat tools: list_anomalies, what_changed, forecast_summary,
compare_merchants, get_clusters, get_holiday_effect, get_segment.

Importing this module registers the tools in chat.tools.TOOL_REGISTRY.
Every number returned is placed in the evidence so the output guard can check it.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Any

from chat.tools import (
    TOOL_REGISTRY,
    ChatSlots,
    ToolResult,
    get_data_bounds,
    table_exists,
)

_TABLES = {
    "anomalies",
    "incidents",
    "network_day",
    "forecasts",
    "merchant_channel_day",
    "merchants",
    "anomaly_clusters",
    "holiday_effect",
    "merchant_segments",
}


def _cols(conn: sqlite3.Connection, table: str) -> set[str]:
    if table not in _TABLES:  # table names are fixed literals, never user input
        return set()
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table});").fetchall()}


def _missing(note: str = "missing_table") -> ToolResult:
    return ToolResult(data={}, evidence=[], empty=True, note=note)


def _pct_change(new: float, old: float) -> float:
    if not old:
        return 0.0
    return abs(round((new - old) / old * 100.0, 1))


def _direction(new: float, old: float) -> str:
    if round(new, 1) == round(old, 1):
        return "flat"
    return "up" if new > old else "down"


# ---------------------------------------------------------------- list_anomalies
def list_anomalies(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    if not table_exists(conn, "anomalies"):
        return _missing()
    has_inc = table_exists(conn, "incidents")
    clauses: list[str] = []
    params: list[Any] = []

    if slots.anomaly_type:
        clauses.append("a.type = ?")
        params.append(slots.anomaly_type)
    else:
        clauses.append("a.is_flagged = 1")
    if slots.level:
        clauses.append("a.level = ?")
        params.append(slots.level)
    if slots.merchant_id:
        clauses.append("a.merchant_id = ?")
        params.append(slots.merchant_id)
    if slots.start_date and slots.end_date:
        clauses.append("a.date BETWEEN ? AND ?")
        params.extend([slots.start_date, slots.end_date])
    elif slots.date:
        clauses.append("a.date = ?")
        params.append(slots.date)
    if slots.incident_status and has_inc:
        clauses.append("i.status = ?")
        params.append(slots.incident_status)

    join = "LEFT JOIN incidents i ON i.id = a.incident_id" if has_inc else ""
    status_col = "i.status AS status" if has_inc else "NULL AS status"
    sql = (
        "SELECT a.merchant_id, a.date, a.level, a.type, a.impact_dzd, "
        f"{status_col} FROM anomalies a {join} "
        f"WHERE {' AND '.join(clauses)} "
        "ORDER BY a.date DESC, a.impact_dzd DESC LIMIT 10;"
    )
    rows = conn.execute(sql, tuple(params)).fetchall()
    if not rows:
        return _missing("no_data")

    items = [
        {
            "merchant_id": r["merchant_id"],
            "date": r["date"],
            "level": r["level"],
            "type": r["type"],
            "impact_dzd": int(round(float(r["impact_dzd"] or 0))),
            "status": r["status"],
        }
        for r in rows
    ]
    data = {"count": len(items), "items": items}
    return ToolResult(data=data, evidence=[{"source": "/anomalies", "fields": data}])


# ---------------------------------------------------------------- what_changed
def _net_window(conn: sqlite3.Connection, start: str, end: str) -> dict[str, float] | None:
    row = conn.execute(
        "SELECT COALESCE(SUM(txn_count),0) AS t, COALESCE(SUM(amount),0) AS a, "
        "COALESCE(SUM(rejection_rate * txn_count),0) AS r, COUNT(*) AS d "
        "FROM network_day WHERE date BETWEEN ? AND ?;",
        (start, end),
    ).fetchone()
    if row is None or int(row["d"]) == 0 or not row["t"]:
        return None
    t = float(row["t"])
    return {"txn": t, "amount": float(row["a"]), "rej_pct": float(row["r"]) / t * 100.0}


def what_changed(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    if not table_exists(conn, "network_day"):
        return _missing()
    _, as_of = get_data_bounds(conn)
    if as_of is None:
        return _missing("no_data")
    this_s, this_e = as_of - timedelta(days=6), as_of
    prev_s, prev_e = as_of - timedelta(days=13), as_of - timedelta(days=7)
    cur = _net_window(conn, this_s.isoformat(), this_e.isoformat())
    prev = _net_window(conn, prev_s.isoformat(), prev_e.isoformat())
    if cur is None or prev is None:
        return _missing("no_data")

    data = {
        "window_days": 7,
        "this_start": this_s.isoformat(),
        "this_end": this_e.isoformat(),
        "prev_start": prev_s.isoformat(),
        "prev_end": prev_e.isoformat(),
        "txn_this": int(round(cur["txn"])),
        "txn_prev": int(round(prev["txn"])),
        "txn_change_pct": _pct_change(cur["txn"], prev["txn"]),
        "txn_direction": _direction(cur["txn"], prev["txn"]),
        "amount_this": int(round(cur["amount"])),
        "amount_prev": int(round(prev["amount"])),
        "amount_change_pct": _pct_change(cur["amount"], prev["amount"]),
        "amount_direction": _direction(cur["amount"], prev["amount"]),
        "rej_this_pct": round(cur["rej_pct"], 1),
        "rej_prev_pct": round(prev["rej_pct"], 1),
        "rej_direction": _direction(cur["rej_pct"], prev["rej_pct"]),
    }
    return ToolResult(data=data, evidence=[{"source": "/summary", "fields": data}])


# ---------------------------------------------------------------- forecast_summary
def forecast_summary(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    if not table_exists(conn, "forecasts"):
        return _missing()
    cols = _cols(conn, "forecasts")
    if not {"merchant_id", "date", "alert"} <= cols:
        return _missing("missing_columns")
    _, as_of = get_data_bounds(conn)
    if slots.date:
        start, end = slots.date, slots.date
    elif slots.start_date and slots.end_date:
        start, end = slots.start_date, slots.end_date
    elif as_of is not None:
        start, end = (as_of + timedelta(days=1)).isoformat(), (as_of + timedelta(days=7)).isoformat()
    else:
        return _missing("no_data")

    base = (
        "FROM forecasts WHERE alert = 'expected_drop' AND merchant_id IS NOT NULL "
        "AND date BETWEEN ? AND ?"
    )
    total = conn.execute(
        f"SELECT COUNT(*) AS n FROM (SELECT DISTINCT merchant_id, date {base});",
        (start, end),
    ).fetchone()["n"]
    rows = conn.execute(
        f"SELECT DISTINCT merchant_id, date {base} ORDER BY date, merchant_id LIMIT 10;",
        (start, end),
    ).fetchall()
    data = {
        "start_date": start,
        "end_date": end,
        "count": int(total),
        "items": [{"merchant_id": r["merchant_id"], "date": r["date"]} for r in rows],
    }
    return ToolResult(data=data, evidence=[{"source": "/forecast", "fields": data}])


# ---------------------------------------------------------------- compare_merchants
def _stats(conn: sqlite3.Connection, ids: list[str], start: str, end: str) -> dict[str, Any] | None:
    if not ids:
        return None
    marks = ",".join("?" for _ in ids)
    params = tuple(ids) + (start, end)
    row = conn.execute(
        "SELECT COALESCE(SUM(txn_count),0) AS t, COALESCE(SUM(rejected_count),0) AS r, "
        "COALESCE(SUM(amount),0) AS a, "
        f"(SELECT COUNT(*) FROM (SELECT DISTINCT merchant_id, date FROM merchant_channel_day "
        f" WHERE merchant_id IN ({marks}) AND date BETWEEN ? AND ?)) AS days "
        f"FROM merchant_channel_day WHERE merchant_id IN ({marks}) AND date BETWEEN ? AND ?;",
        params + params,
    ).fetchone()
    if row is None or not row["t"] or not row["days"]:
        return None
    t, days = float(row["t"]), float(row["days"])
    out: dict[str, Any] = {
        "txn_per_day": round(t / days, 1),
        "rej_pct": round(float(row["r"]) / t * 100.0, 1),
        "avg_amount": int(round(float(row["a"]) / t)),
    }
    if table_exists(conn, "merchants") and "health_score" in _cols(conn, "merchants"):
        h = conn.execute(
            f"SELECT AVG(health_score) AS h FROM merchants WHERE merchant_id IN ({marks});",
            tuple(ids),
        ).fetchone()
        if h is not None and h["h"] is not None:
            out["health"] = round(float(h["h"]), 1)
    return out


def compare_merchants(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    if not table_exists(conn, "merchant_channel_day") or not slots.merchant_id:
        return _missing("missing_merchant")
    _, as_of = get_data_bounds(conn)
    if slots.start_date and slots.end_date:
        start, end = slots.start_date, slots.end_date
    elif as_of is not None:
        start, end = (as_of - timedelta(days=27)).isoformat(), as_of.isoformat()
    else:
        return _missing("no_data")

    a_id = slots.merchant_id
    a = _stats(conn, [a_id], start, end)
    if a is None:
        return _missing("no_data")

    category: str | None = None
    if slots.second_merchant_id:
        b_id = slots.second_merchant_id
        b = _stats(conn, [b_id], start, end)
        vs_peers = False
        peer_count = 0
    else:
        if not table_exists(conn, "merchants"):
            return _missing("no_peers")
        cat = conn.execute(
            "SELECT category FROM merchants WHERE merchant_id = ?;", (a_id,)
        ).fetchone()
        category = cat["category"] if cat is not None else None
        peers = (
            [
                r["merchant_id"]
                for r in conn.execute(
                    "SELECT merchant_id FROM merchants WHERE category = ? AND merchant_id <> ?;",
                    (category, a_id),
                ).fetchall()
            ]
            if category
            else []
        )
        b_id, vs_peers, peer_count = "peers", True, len(peers)
        b = _stats(conn, peers, start, end)
    if b is None:
        return _missing("no_data")

    data = {
        "a_id": a_id,
        "b_id": b_id,
        "vs_peers": vs_peers,
        "category": category,
        "peer_count": peer_count,
        "window_start": start,
        "window_end": end,
        "a": a,
        "b": b,
    }
    return ToolResult(data=data, evidence=[{"source": "/compare", "fields": data}])


# ---------------------------------------------------------------- clusters / holidays / segment
def get_clusters(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    if not table_exists(conn, "anomaly_clusters"):
        return _missing()
    cols = _cols(conn, "anomaly_clusters")
    if "name" not in cols:
        return _missing("missing_columns")
    pick = [c for c in ("name", "size", "holiday_lift") if c in cols]
    order = "size DESC" if "size" in cols else "name"
    rows = conn.execute(
        f"SELECT {', '.join(pick)} FROM anomaly_clusters ORDER BY {order} LIMIT 5;"
    ).fetchall()
    if not rows:
        return _missing("no_data")
    items = []
    for r in rows:
        item: dict[str, Any] = {"name": r["name"]}
        if "size" in pick:
            item["size"] = int(r["size"])
        if "holiday_lift" in pick and r["holiday_lift"] is not None:
            item["holiday_lift"] = round(float(r["holiday_lift"]), 2)
        items.append(item)
    data = {"count": len(items), "items": items}
    return ToolResult(data=data, evidence=[{"source": "/clusters", "fields": data}])


def get_holiday_effect(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    network: dict[str, Any] | None = None
    if table_exists(conn, "holiday_effect"):
        cols = _cols(conn, "holiday_effect")
        if {"scope", "normal_median", "holiday_median", "effect"} <= cols:
            r = conn.execute(
                "SELECT normal_median, holiday_median, effect FROM holiday_effect "
                "WHERE scope = 'network' LIMIT 1;"
            ).fetchone()
            if r is not None and r["effect"] is not None:
                network = {
                    "normal_median": round(float(r["normal_median"]), 2),
                    "holiday_median": round(float(r["holiday_median"]), 2),
                    "effect": round(float(r["effect"]), 2),
                }
    lifted: list[dict[str, Any]] = []
    if table_exists(conn, "anomaly_clusters") and "holiday_lift" in _cols(conn, "anomaly_clusters"):
        for r in conn.execute(
            "SELECT name, holiday_lift FROM anomaly_clusters "
            "WHERE holiday_lift > 1 ORDER BY holiday_lift DESC LIMIT 5;"
        ).fetchall():
            lifted.append({"name": r["name"], "holiday_lift": round(float(r["holiday_lift"]), 2)})
    if network is None and not lifted:
        return _missing()
    data = {"network": network, "clusters": lifted}
    return ToolResult(data=data, evidence=[{"source": "/holiday-effect", "fields": data}])


def get_segment(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    if not slots.merchant_id:
        return _missing("missing_merchant")
    if not table_exists(conn, "merchant_segments"):
        return _missing()
    r = conn.execute(
        "SELECT segment_name FROM merchant_segments WHERE merchant_id = ? LIMIT 1;",
        (slots.merchant_id,),
    ).fetchone()
    if r is None:
        return _missing("no_data")
    data = {"merchant_id": slots.merchant_id, "segment_name": r["segment_name"]}
    return ToolResult(data=data, evidence=[{"source": f"/merchants/{slots.merchant_id}", "fields": data}])


TOOL_REGISTRY.update(
    {
        "list_anomalies": list_anomalies,
        "what_changed": what_changed,
        "forecast_summary": forecast_summary,
        "compare_merchants": compare_merchants,
        "get_clusters": get_clusters,
        "get_holiday_effect": get_holiday_effect,
        "get_segment": get_segment,
    }
)
