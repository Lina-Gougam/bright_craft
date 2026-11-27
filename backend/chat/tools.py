"""Read-only SQLite connection helpers, metadata lookups, and tool contracts."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Callable


@dataclass
class ChatSlots:
    """Validated entities extracted from the user's question."""

    merchant_id: str | None = None
    second_merchant_id: str | None = None
    date: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    channel: str | None = None
    category: str | None = None
    level: str | None = None
    metric: str | None = None
    anomaly_type: str | None = None
    incident_status: str | None = None
    weekday_hint: int | None = None
    explicit_date_requested: bool = False


@dataclass
class ToolResult:
    """Standardised output returned by every read-only chat tool."""

    data: dict[str, Any] | list[dict[str, Any]]
    evidence: list[dict[str, Any]] = field(default_factory=list)
    empty: bool = False
    note: str | None = None


def resolve_sqlite_path(database_url: str, base_dir: Path | None = None) -> Path:
    """Convert a SQLite SQLAlchemy URL into an absolute filesystem Path."""
    prefix = "sqlite:///"
    if not database_url.startswith(prefix):
        raise ValueError("Chat assistant requires a local SQLite database URL.")
    raw_path = database_url[len(prefix):]
    if not raw_path or raw_path == ":memory:":
        raise ValueError("Chat assistant requires a file-backed SQLite database.")
    path = Path(raw_path)
    if not path.is_absolute() and base_dir is not None:
        path = base_dir / path
    return path.resolve()


def open_readonly_db(db_path: str | Path) -> sqlite3.Connection:
    """
    Open an existing SQLite database strictly in read-only mode.

    Uses a `file:<path>?mode=ro` URI and enables `PRAGMA query_only = ON`.
    """
    resolved = Path(db_path).expanduser().resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"SQLite database does not exist: {resolved.name}")
    uri = f"{resolved.as_uri()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON;")
    return conn


def table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    """Check sqlite_master for a table without relying on a failing query."""
    cur = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ? LIMIT 1;",
        (table_name,),
    )
    return cur.fetchone() is not None


def _parse_iso_date(raw: str | None) -> date | None:
    if not raw or len(raw) < 10:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def get_data_bounds(conn: sqlite3.Connection) -> tuple[date | None, date | None]:
    """
    Return (first_date, data_as_of) from the database.

    data_as_of = latest pipeline_runs.data_as_of if that table has rows,
    otherwise MAX(date) from merchant_day. Never uses the system clock.
    """
    data_as_of: date | None = None
    first_date: date | None = None

    if table_exists(conn, "pipeline_runs"):
        row = conn.execute(
            "SELECT data_as_of FROM pipeline_runs "
            "WHERE data_as_of IS NOT NULL "
            "ORDER BY run_id DESC LIMIT 1;"
        ).fetchone()
        if row is not None:
            data_as_of = _parse_iso_date(row["data_as_of"])

    if table_exists(conn, "merchant_day"):
        bounds = conn.execute(
            "SELECT MIN(date) AS min_date, MAX(date) AS max_date FROM merchant_day;"
        ).fetchone()
        if bounds is not None:
            first_date = _parse_iso_date(bounds["min_date"])
            if data_as_of is None:
                data_as_of = _parse_iso_date(bounds["max_date"])

    if data_as_of is None and table_exists(conn, "network_day"):
        bounds = conn.execute(
            "SELECT MIN(date) AS min_date, MAX(date) AS max_date FROM network_day;"
        ).fetchone()
        if bounds is not None:
            if first_date is None:
                first_date = _parse_iso_date(bounds["min_date"])
            data_as_of = _parse_iso_date(bounds["max_date"])

    if first_date is None:
        first_date = data_as_of

    return first_date, data_as_of


def get_forecast_end_date(conn: sqlite3.Connection) -> date | None:
    """Return MAX(date) from forecasts if available."""
    if not table_exists(conn, "forecasts"):
        return None
    row = conn.execute("SELECT MAX(date) AS max_date FROM forecasts;").fetchone()
    return _parse_iso_date(row["max_date"]) if row is not None else None


def merchant_exists(conn: sqlite3.Connection, merchant_id: str) -> bool:
    """Check whether a merchant ID exists in the merchants table."""
    if not table_exists(conn, "merchants"):
        return False
    row = conn.execute(
        "SELECT 1 FROM merchants WHERE merchant_id = ? LIMIT 1;",
        (merchant_id,),
    ).fetchone()
    return row is not None


def get_known_categories(conn: sqlite3.Connection) -> list[str]:
    """Fetch distinct merchant categories from the merchants table."""
    if not table_exists(conn, "merchants"):
        return []
    rows = conn.execute("SELECT DISTINCT category FROM merchants ORDER BY category;").fetchall()
    return [str(r["category"]) for r in rows if r["category"]]


def _parse_json_list(raw: str | None) -> list[Any]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except (ValueError, TypeError):
        return []


def _parse_json_dict(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def get_top_incidents(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    """Return up to 5 highest-priority operational incidents matching slots."""
    if not table_exists(conn, "incidents"):
        return ToolResult(data=[], evidence=[], empty=True, note="missing_table")

    clauses: list[str] = []
    params: list[Any] = []

    if slots.incident_status:
        clauses.append("status = ?")
        params.append(slots.incident_status)
    else:
        clauses.append("status IN ('Active', 'Acknowledged', 'Recovering')")

    if slots.level:
        clauses.append("level = ?")
        params.append(slots.level)

    if slots.start_date and slots.end_date:
        clauses.append("start_date <= ? AND (end_date IS NULL OR end_date >= ?)")
        params.extend([slots.end_date, slots.start_date])
    elif slots.date:
        clauses.append("start_date <= ? AND (end_date IS NULL OR end_date >= ?)")
        params.extend([slots.date, slots.date])

    if slots.channel:
        clauses.append("COALESCE(shared_factor, '') = ?")
        params.append(slots.channel)

    if slots.category:
        clauses.append(
            "(COALESCE(shared_factor, '') = ? "
            "OR EXISTS (SELECT 1 FROM json_each(incidents.merchants_json) je "
            "JOIN merchants m ON m.merchant_id = je.value "
            "WHERE m.category = ?))"
        )
        params.extend([slots.category, slots.category])

    if slots.merchant_id:
        clauses.append(
            "EXISTS (SELECT 1 FROM json_each(incidents.merchants_json) je WHERE je.value = ?)"
        )
        params.append(slots.merchant_id)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = (
        "SELECT id, rank, level, priority_score, type, scope, shared_factor, "
        "merchants_json, merchant_count, impact_dzd, who_acts, status, "
        "first_actions_json, start_date, end_date "
        f"FROM incidents {where_sql} "
        "ORDER BY COALESCE(rank, 999999) ASC, COALESCE(priority_score, 0.0) DESC, impact_dzd DESC "
        "LIMIT 5;"
    )
    rows = conn.execute(sql, tuple(params)).fetchall()
    if not rows:
        return ToolResult(data=[], evidence=[], empty=True, note="no_data")

    data: list[dict[str, Any]] = []
    for row in rows:
        merchants = _parse_json_list(row["merchants_json"])
        first_actions = _parse_json_list(row["first_actions_json"])
        item = {
            "id": int(row["id"]),
            "rank": int(row["rank"]) if row["rank"] is not None else int(row["id"]),
            "level": row["level"],
            "status": row["status"],
            "type": row["type"],
            "scope": row["scope"],
            "shared_factor": row["shared_factor"],
            "merchants": merchants,
            "merchant_count": int(row["merchant_count"]),
            "impact_dzd": float(row["impact_dzd"]),
            "who_acts": row["who_acts"],
            "first_actions": first_actions,
            "start_date": row["start_date"],
            "end_date": row["end_date"],
        }
        data.append(item)

    evidence = [
        {
            "source": "/incidents",
            "fields": {"count": len(data), "incidents": data},
        }
    ]
    return ToolResult(data=data, evidence=evidence, empty=False)


def explain_anomaly(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    """Return anomaly explanation details for a merchant/date (up to 3 rows)."""
    if not table_exists(conn, "anomalies"):
        return ToolResult(data=[], evidence=[], empty=True, note="missing_table")

    has_merchants = table_exists(conn, "merchants")
    join_sql = "LEFT JOIN merchants m ON m.merchant_id = a.merchant_id" if has_merchants else ""
    cat_col = "m.category AS category" if has_merchants else "NULL AS category"

    clauses: list[str] = []
    params: list[Any] = []

    if slots.merchant_id:
        clauses.append("a.merchant_id = ?")
        params.append(slots.merchant_id)

    if slots.date:
        clauses.append("a.date = ?")
        params.append(slots.date)
    elif slots.start_date and slots.end_date:
        clauses.append("a.date BETWEEN ? AND ?")
        params.extend([slots.start_date, slots.end_date])

    if not slots.date and not (slots.start_date and slots.end_date):
        clauses.append("a.is_flagged = 1")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    limit = 1 if slots.merchant_id else 3
    sql = (
        f"SELECT a.id, a.merchant_id, {cat_col}, a.date, a.score, a.level, a.type, "
        "a.indicator, a.observed, a.expected, a.ratio, a.change_pct, a.impact_dzd, "
        "a.impact_txn, a.episode_start, a.factors_json, a.explanation, a.confidence, "
        "a.is_flagged, a.incident_id "
        f"FROM anomalies a {join_sql} {where_sql} "
        "ORDER BY a.date DESC, a.score DESC, a.impact_dzd DESC "
        f"LIMIT {limit};"
    )
    rows = conn.execute(sql, tuple(params)).fetchall()

    # Fallback if merchant has a non-flagged watch item when no date was given.
    if (
        not rows
        and slots.merchant_id
        and not slots.date
        and not (slots.start_date and slots.end_date)
    ):
        fallback_sql = (
            f"SELECT a.id, a.merchant_id, {cat_col}, a.date, a.score, a.level, a.type, "
            "a.indicator, a.observed, a.expected, a.ratio, a.change_pct, a.impact_dzd, "
            "a.impact_txn, a.episode_start, a.factors_json, a.explanation, a.confidence, "
            "a.is_flagged, a.incident_id "
            f"FROM anomalies a {join_sql} WHERE a.merchant_id = ? "
            "ORDER BY a.date DESC, a.score DESC LIMIT 1;"
        )
        rows = conn.execute(fallback_sql, (slots.merchant_id,)).fetchall()

    if not rows:
        if slots.merchant_id and slots.date:
            latest_row = conn.execute(
                "SELECT date FROM anomalies WHERE merchant_id = ? ORDER BY date DESC LIMIT 1;",
                (slots.merchant_id,),
            ).fetchone()
            if latest_row is not None and latest_row["date"]:
                latest_date = str(latest_row["date"])
                payload = {
                    "merchant_id": slots.merchant_id,
                    "requested_date": slots.date,
                    "latest_anomaly_date": latest_date,
                }
                return ToolResult(
                    data=payload,
                    evidence=[{"source": "/anomalies", "fields": payload}],
                    empty=True,
                    note="no_anomaly_on_date_with_latest",
                )
        return ToolResult(data=[], evidence=[], empty=True, note="no_data")

    data: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for row in rows:
        factors = _parse_json_dict(row["factors_json"])
        observed = float(row["observed"])
        expected = float(row["expected"])
        change_pct = float(row["change_pct"]) if row["change_pct"] is not None else None
        if change_pct is not None:
            pct_diff = abs(change_pct)
        elif expected != 0:
            pct_diff = abs(observed - expected) / abs(expected) * 100.0
        else:
            pct_diff = 0.0

        item = {
            "id": int(row["id"]),
            "merchant_id": row["merchant_id"],
            "category": row["category"] or "Unknown",
            "date": row["date"],
            "level": row["level"],
            "type": row["type"],
            "indicator": row["indicator"],
            "observed": observed,
            "expected": expected,
            "ratio": float(row["ratio"]) if row["ratio"] is not None else None,
            "change_pct": change_pct,
            "pct_diff": round(pct_diff, 1),
            "impact_dzd": float(row["impact_dzd"]),
            "impact_txn": int(row["impact_txn"]),
            "confidence": row["confidence"],
            "is_flagged": int(row["is_flagged"]),
            "incident_id": int(row["incident_id"]) if row["incident_id"] is not None else None,
            "factors": factors,
            "explanation": row["explanation"],
        }
        data.append(item)
        evidence.append({"source": f"/anomalies/{int(row['id'])}", "fields": item})

    return ToolResult(data=data, evidence=evidence, empty=False)


def get_merchant_status(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    """Return merchant profile, latest daily health score, and active anomalies."""
    if not slots.merchant_id or not table_exists(conn, "merchants"):
        return ToolResult(data={}, evidence=[], empty=True, note="missing_merchant")

    mer_row = conn.execute(
        "SELECT merchant_id, category, first_seen, last_seen, active_days, "
        "is_new, health_score, health_band "
        "FROM merchants WHERE merchant_id = ? LIMIT 1;",
        (slots.merchant_id,),
    ).fetchone()
    if mer_row is None:
        return ToolResult(data={}, evidence=[], empty=True, note="no_data")

    health_score = float(mer_row["health_score"]) if mer_row["health_score"] is not None else None
    health_date: str | None = mer_row["last_seen"]
    if table_exists(conn, "merchant_health_daily"):
        if slots.date:
            hd_row = conn.execute(
                "SELECT date, score, activity_penalty, rejection_penalty, severity_penalty "
                "FROM merchant_health_daily WHERE merchant_id = ? AND date <= ? "
                "ORDER BY date DESC LIMIT 1;",
                (slots.merchant_id, slots.date),
            ).fetchone()
        else:
            hd_row = conn.execute(
                "SELECT date, score, activity_penalty, rejection_penalty, severity_penalty "
                "FROM merchant_health_daily WHERE merchant_id = ? "
                "ORDER BY date DESC LIMIT 1;",
                (slots.merchant_id,),
            ).fetchone()
        if hd_row is not None:
            health_score = float(hd_row["score"])
            health_date = str(hd_row["date"])

    active_anomalies: list[dict[str, Any]] = []
    if table_exists(conn, "anomalies"):
        has_inc = table_exists(conn, "incidents")
        if has_inc:
            anom_sql = (
                "SELECT a.id, a.date, a.level, a.type, a.indicator, a.impact_dzd, "
                "i.status AS incident_status "
                "FROM anomalies a "
                "LEFT JOIN incidents i ON i.id = a.incident_id "
                "WHERE a.merchant_id = ? "
                "AND (a.is_flagged = 1 AND (i.status IS NULL OR i.status IN ('Active', 'Acknowledged', 'Recovering'))) "
                "ORDER BY a.date DESC LIMIT 5;"
            )
        else:
            anom_sql = (
                "SELECT id, date, level, type, indicator, impact_dzd, NULL AS incident_status "
                "FROM anomalies WHERE merchant_id = ? AND is_flagged = 1 "
                "ORDER BY date DESC LIMIT 5;"
            )
        for a_row in conn.execute(anom_sql, (slots.merchant_id,)).fetchall():
            active_anomalies.append(
                {
                    "id": int(a_row["id"]),
                    "date": a_row["date"],
                    "level": a_row["level"],
                    "type": a_row["type"],
                    "indicator": a_row["indicator"],
                    "impact_dzd": float(a_row["impact_dzd"]),
                    "incident_status": a_row["incident_status"],
                }
            )

    payload: dict[str, Any] = {
        "merchant_id": mer_row["merchant_id"],
        "category": mer_row["category"],
        "health_score": round(health_score, 1) if health_score is not None else None,
        "health_band": mer_row["health_band"],
        "health_date": health_date,
        "active_days": int(mer_row["active_days"]),
        "is_new": int(mer_row["is_new"]),
        "active_anomaly_count": len(active_anomalies),
        "active_anomalies": active_anomalies,
    }
    return ToolResult(
        data=payload,
        evidence=[{"source": f"/merchants/{slots.merchant_id}", "fields": payload}],
        empty=False,
    )


def total_impact(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    """Aggregate estimated DZD impact across Active, Acknowledged, and Recovering incidents."""
    if not table_exists(conn, "incidents"):
        return ToolResult(data={}, evidence=[], empty=True, note="missing_table")

    clauses: list[str] = ["status IN ('Active', 'Acknowledged', 'Recovering')"]
    params: list[Any] = []

    if slots.level:
        clauses.append("level = ?")
        params.append(slots.level)

    if slots.start_date and slots.end_date:
        clauses.append("start_date <= ? AND (end_date IS NULL OR end_date >= ?)")
        params.extend([slots.end_date, slots.start_date])
    elif slots.date:
        clauses.append("start_date <= ? AND (end_date IS NULL OR end_date >= ?)")
        params.extend([slots.date, slots.date])

    if slots.channel:
        clauses.append("COALESCE(shared_factor, '') = ?")
        params.append(slots.channel)

    if slots.category:
        clauses.append(
            "(COALESCE(shared_factor, '') = ? "
            "OR EXISTS (SELECT 1 FROM json_each(incidents.merchants_json) je "
            "JOIN merchants m ON m.merchant_id = je.value "
            "WHERE m.category = ?))"
        )
        params.extend([slots.category, slots.category])

    where_sql = f"WHERE {' AND '.join(clauses)}"
    agg_row = conn.execute(
        f"SELECT COUNT(*) AS incident_count, COALESCE(SUM(impact_dzd), 0.0) AS total_impact_dzd "
        f"FROM incidents {where_sql};",
        tuple(params),
    ).fetchone()

    incident_count = int(agg_row["incident_count"]) if agg_row is not None else 0
    if incident_count == 0:
        return ToolResult(data={}, evidence=[], empty=True, note="no_data")

    distinct_row = conn.execute(
        f"SELECT COUNT(DISTINCT je.value) AS merchant_count "
        f"FROM incidents, json_each(incidents.merchants_json) je {where_sql};",
        tuple(params),
    ).fetchone()
    merchant_count = int(distinct_row["merchant_count"]) if distinct_row is not None else 0

    level_rows = conn.execute(
        f"SELECT level, COUNT(*) AS cnt, COALESCE(SUM(impact_dzd), 0.0) AS impact_dzd "
        f"FROM incidents {where_sql} GROUP BY level ORDER BY impact_dzd DESC LIMIT 10;",
        tuple(params),
    ).fetchall()
    by_level = [
        {"level": r["level"], "count": int(r["cnt"]), "impact_dzd": float(r["impact_dzd"])}
        for r in level_rows
    ]

    payload: dict[str, Any] = {
        "incident_count": incident_count,
        "merchant_count": merchant_count,
        "total_impact_dzd": float(agg_row["total_impact_dzd"]),
        "statuses": ["Active", "Acknowledged", "Recovering"],
        "start_date": slots.start_date or slots.date,
        "end_date": slots.end_date or slots.date,
        "by_level": by_level,
    }
    return ToolResult(
        data=payload,
        evidence=[{"source": "/incidents", "fields": payload}],
        empty=False,
    )


MIN_CHANNEL_TXNS = 20


def get_network_status(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    """Summarise network health, daily activity, active incidents by level, top incident, and money at risk."""
    _, data_as_of = get_data_bounds(conn)
    target_date = slots.date or (data_as_of.isoformat() if data_as_of else None)

    net_row = None
    if table_exists(conn, "network_day"):
        if target_date:
            net_row = conn.execute(
                "SELECT date, txn_count, amount, rejection_rate, merchants_active, "
                "expected_count, expected_amount FROM network_day WHERE date = ? LIMIT 1;",
                (target_date,),
            ).fetchone()
        if net_row is None:
            net_row = conn.execute(
                "SELECT date, txn_count, amount, rejection_rate, merchants_active, "
                "expected_count, expected_amount FROM network_day ORDER BY date DESC LIMIT 1;"
            ).fetchone()
        if target_date is None and net_row is not None:
            target_date = str(net_row["date"])

    avg_health: float | None = None
    scored_merchants = 0
    if table_exists(conn, "merchant_health_daily"):
        if target_date:
            h_row = conn.execute(
                "SELECT ROUND(AVG(score), 1) AS avg_score, COUNT(*) AS cnt "
                "FROM merchant_health_daily WHERE date = ?;",
                (target_date,),
            ).fetchone()
            if h_row is None or int(h_row["cnt"]) == 0:
                h_row = conn.execute(
                    "SELECT ROUND(AVG(score), 1) AS avg_score, COUNT(*) AS cnt "
                    "FROM merchant_health_daily "
                    "WHERE date = (SELECT MAX(date) FROM merchant_health_daily WHERE date <= ?);",
                    (target_date,),
                ).fetchone()
        else:
            h_row = conn.execute(
                "SELECT ROUND(AVG(score), 1) AS avg_score, COUNT(*) AS cnt "
                "FROM merchant_health_daily "
                "WHERE date = (SELECT MAX(date) FROM merchant_health_daily);"
            ).fetchone()
        if h_row is not None and int(h_row["cnt"]) > 0 and h_row["avg_score"] is not None:
            avg_health = float(h_row["avg_score"])
            scored_merchants = int(h_row["cnt"])

    incidents_by_level: dict[str, int] = {}
    active_incident_count = 0
    money_at_risk = 0.0
    top_incident: dict[str, Any] | None = None

    if table_exists(conn, "incidents"):
        inc_clauses = ["status IN ('Active', 'Acknowledged', 'Recovering')"]
        inc_params: list[Any] = []
        if target_date:
            inc_clauses.append("start_date <= ? AND (end_date IS NULL OR end_date >= ?)")
            inc_params.extend([target_date, target_date])
        inc_where = f"WHERE {' AND '.join(inc_clauses)}"

        lvl_rows = conn.execute(
            f"SELECT level, COUNT(*) AS cnt, COALESCE(SUM(impact_dzd), 0.0) AS impact_dzd "
            f"FROM incidents {inc_where} GROUP BY level ORDER BY cnt DESC LIMIT 10;",
            tuple(inc_params),
        ).fetchall()
        for r in lvl_rows:
            cnt = int(r["cnt"])
            incidents_by_level[str(r["level"])] = cnt
            active_incident_count += cnt
            money_at_risk += float(r["impact_dzd"])

        top_row = conn.execute(
            f"SELECT id, rank, level, status, type, merchant_count, impact_dzd "
            f"FROM incidents {inc_where} "
            "ORDER BY COALESCE(rank, 999999) ASC, COALESCE(priority_score, 0.0) DESC, impact_dzd DESC "
            "LIMIT 1;",
            tuple(inc_params),
        ).fetchone()
        if top_row is not None:
            top_incident = {
                "id": int(top_row["id"]),
                "rank": int(top_row["rank"]) if top_row["rank"] is not None else int(top_row["id"]),
                "level": top_row["level"],
                "status": top_row["status"],
                "type": top_row["type"],
                "merchant_count": int(top_row["merchant_count"]),
                "impact_dzd": float(top_row["impact_dzd"]),
            }

    if net_row is None and scored_merchants == 0 and active_incident_count == 0:
        return ToolResult(data={}, evidence=[], empty=True, note="no_data")

    payload: dict[str, Any] = {
        "date": target_date,
        "txn_count": int(net_row["txn_count"]) if net_row is not None else None,
        "amount": float(net_row["amount"]) if net_row is not None else None,
        "rejection_rate": (
            float(net_row["rejection_rate"])
            if net_row is not None and net_row["rejection_rate"] is not None
            else None
        ),
        "merchants_active": int(net_row["merchants_active"]) if net_row is not None else None,
        "avg_health_score": avg_health,
        "scored_merchants": scored_merchants,
        "active_incident_count": active_incident_count,
        "incidents_by_level": incidents_by_level,
        "money_at_risk_dzd": money_at_risk,
        "top_incident": top_incident,
    }
    return ToolResult(
        data=payload,
        evidence=[{"source": "/summary", "fields": payload}],
        empty=False,
    )


def get_channel_stats(conn: sqlite3.Connection, slots: ChatSlots) -> ToolResult:
    """Rank channels by declined rate = sum(declined) / sum(transactions) over the period."""
    if not table_exists(conn, "merchant_channel_day"):
        return ToolResult(data={}, evidence=[], empty=True, note="missing_table")

    clauses: list[str] = []
    params: list[Any] = []

    if slots.start_date and slots.end_date:
        clauses.append("date BETWEEN ? AND ?")
        params.extend([slots.start_date, slots.end_date])
    elif slots.date:
        clauses.append("date = ?")
        params.append(slots.date)

    if slots.merchant_id:
        clauses.append("merchant_id = ?")
        params.append(slots.merchant_id)

    if slots.channel:
        clauses.append("channel = ?")
        params.append(slots.channel)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = (
        "SELECT channel, "
        "SUM(txn_count) AS total_txns, "
        "SUM(rejected_count) AS declined_txns, "
        "ROUND(SUM(amount), 2) AS total_amount, "
        "CAST(SUM(rejected_count) AS REAL) / SUM(txn_count) AS decline_rate "
        f"FROM merchant_channel_day {where_sql} "
        "GROUP BY channel "
        "HAVING SUM(txn_count) >= ? "
        "ORDER BY decline_rate DESC, declined_txns DESC "
        "LIMIT 10;"
    )
    rows = conn.execute(sql, tuple(params + [MIN_CHANNEL_TXNS])).fetchall()
    if not rows:
        return ToolResult(data={}, evidence=[], empty=True, note="no_data")

    channels = [
        {
            "rank": idx,
            "channel": r["channel"],
            "total_txns": int(r["total_txns"]),
            "declined_txns": int(r["declined_txns"]),
            "total_amount": float(r["total_amount"]),
            "decline_rate": round(float(r["decline_rate"]), 6),
        }
        for idx, r in enumerate(rows, 1)
    ]
    payload: dict[str, Any] = {
        "min_txns": MIN_CHANNEL_TXNS,
        "start_date": slots.start_date or slots.date,
        "end_date": slots.end_date or slots.date,
        "channels": channels,
    }
    return ToolResult(
        data=payload,
        evidence=[{"source": "/channels", "fields": payload}],
        empty=False,
    )


ToolFunc = Callable[[sqlite3.Connection, ChatSlots], ToolResult]

TOOL_REGISTRY: dict[str, ToolFunc] = {
    "get_top_incidents": get_top_incidents,
    "explain_anomaly": explain_anomaly,
    "get_merchant_status": get_merchant_status,
    "total_impact": total_impact,
    "get_network_status": get_network_status,
    "get_channel_stats": get_channel_stats,
}
