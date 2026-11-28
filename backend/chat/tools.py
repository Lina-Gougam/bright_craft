"""Service-backed read-only chat tools and shared request contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CommonFilters
from app.services.common import round_money
from chat import CURRENCY
from app.services.analytics import get_breakdown, get_kpis
from app.services.anomalies import get_anomaly_detail, list_anomalies as service_list_anomalies
from app.services.calendar import get_holiday_effect as service_holiday_effect
from app.services.forecast import get_forecast, list_forecast_alerts
from app.services.incidents import list_incidents
from app.services.merchants import get_merchant_detail
from app.services.meta import get_filters
from app.services.summary import get_summary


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
    """Standardised output returned by every chat tool."""

    data: dict[str, Any] | list[dict[str, Any]]
    evidence: list[dict[str, Any]] = field(default_factory=list)
    empty: bool = False
    note: str | None = None


def get_data_bounds(session: Session) -> tuple[date | None, date | None]:
    filters = get_filters(session)
    first = date.fromisoformat(filters["date_min"]) if filters["date_min"] else None
    as_of_value = filters["data_as_of"] or filters["date_max"]
    as_of = date.fromisoformat(as_of_value) if as_of_value else None
    return first, as_of


def get_forecast_end_date(session: Session) -> date | None:
    forecast = get_forecast(session, scope="network", metric="txn_count")
    dates = [date.fromisoformat(item["date"]) for item in forecast["forecast"]]
    return max(dates) if dates else None


def merchant_exists(session: Session, merchant_id: str) -> bool:
    return any(item["id"] == merchant_id for item in get_filters(session)["merchants"])


def get_known_categories(session: Session) -> list[str]:
    return list(get_filters(session)["categories"])


def _filters(slots: ChatSlots) -> CommonFilters:
    return CommonFilters(
        date_from=slots.start_date or slots.date,
        date_to=slots.end_date or slots.date,
        merchant=slots.merchant_id,
        category=slots.category,
        channel=slots.channel,
    )


def get_top_incidents(session: Session, slots: ChatSlots) -> ToolResult:
    _, as_of = get_data_bounds(session)
    as_of_str = as_of.isoformat() if as_of else None
    is_today_snapshot = (
        not slots.explicit_date_requested
        and slots.date is not None
        and slots.start_date == slots.date
        and slots.end_date == slots.date
        and slots.date == as_of_str
    )
    result = list_incidents(
        session,
        level=slots.level,
        incident_type=slots.anomaly_type,
        status=slots.incident_status,
        merchant=slots.merchant_id,
        category=slots.category,
        date_from=None if is_today_snapshot else slots.start_date,
        date_to=None if is_today_snapshot else slots.end_date,
        date_as_of=slots.date,
        active_only=False,
        limit=5,
    )
    items = [
        {
            key: item[key]
            for key in (
                "id", "level", "status", "merchants",
                "merchant_count", "start_date", "end_date", "impact_dzd",
            )
        }
        for item in result["items"]
    ]
    fields: dict[str, Any] = {
        "items": items,
        "total": result["total"],
        "shown": len(items),
        "as_of": result["as_of"],
    }
    if slots.category is not None:
        fields["category"] = slots.category
    return ToolResult(
        data=items,
        evidence=[{"source": "/api/incidents", "fields": fields}],
        empty=not result["items"],
        note="no_data" if not result["items"] else None,
    )


def explain_anomaly(session: Session, slots: ChatSlots) -> ToolResult:
    matches = service_list_anomalies(
        session,
        _filters(slots),
        anomaly_type=slots.anomaly_type,
        level=slots.level,
        include_watch=False,
        sort="date",
        order="desc",
        limit=10,
    )
    if not matches["items"]:
        if slots.merchant_id:
            latest = service_list_anomalies(
                session,
                CommonFilters(
                    date_from=None,
                    date_to=None,
                    merchant=slots.merchant_id,
                    category=None,
                    channel=None,
                ),
                include_watch=False,
                sort="date",
                order="desc",
                limit=1,
            )
            latest_item = latest["items"][0] if latest["items"] else None
            missing_info = {
                "merchant_id": slots.merchant_id,
                "requested_date": slots.date or slots.start_date,
                "latest_anomaly_date": latest_item["date"] if latest_item else None,
                "latest_anomaly_id": latest_item["id"] if latest_item else None,
            }
            return ToolResult(
                data=missing_info,
                evidence=[{"source": "/api/anomalies", "fields": missing_info}],
                empty=True,
                note="missing_anomaly_on_date",
            )
        return ToolResult(data=[], empty=True, note="no_data")

    selected = matches["items"][:1] if slots.merchant_id else matches["items"][:3]
    details: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for match in selected:
        detail = get_anomaly_detail(session, match["id"])
        change_pct = detail.get("change_pct")
        deviation_pct = (
            round(abs(float(change_pct)), 1)
            if change_pct is not None
            else None
        )
        detail["deviation_pct"] = deviation_pct
        details.append(detail)
        fields = {
            key: detail[key]
            for key in (
                "id", "merchant", "date", "type", "level", "indicator",
                "observed", "expected", "change_pct", "deviation_pct", "impact_dzd",
            )
        }
        evidence.append(
            {"source": f"/api/anomalies/{detail['id']}", "fields": fields}
        )
    return ToolResult(data=details, evidence=evidence)


def get_merchant_status(session: Session, slots: ChatSlots) -> ToolResult:
    if not slots.merchant_id:
        return ToolResult(data={}, empty=True, note="missing_merchant")
    if not merchant_exists(session, slots.merchant_id):
        return ToolResult(
            data={"merchant_id": slots.merchant_id},
            empty=True,
            note="unknown_merchant",
        )
    result = get_merchant_detail(session, slots.merchant_id)
    profile = result["profile"]
    health = result["health"]
    anomalies = result["anomalies"]
    active_statuses = {"Active", "Acknowledged", "Recovering"}
    active_anomalies = [
        a
        for a in anomalies
        if a.get("status") in active_statuses or a.get("incident_id") is None
    ]
    latest_anomaly = anomalies[0] if anomalies else None

    inc_res = list_incidents(
        session,
        merchant=slots.merchant_id,
        date_as_of=slots.date,
        include_low=True,
        limit=10,
    )
    inc_items = inc_res["items"]
    active_incidents = [
        inc for inc in inc_items if inc["status"] in active_statuses
    ]
    top_incident = active_incidents[0] if active_incidents else (inc_items[0] if inc_items else None)

    incident_summary_items = [
        {
            "id": inc["id"],
            "level": inc["level"],
            "status": inc["status"],
            "type": inc["type"],
            "start_date": inc["start_date"],
            "end_date": inc["end_date"],
            "impact_dzd": inc["impact_dzd"],
        }
        for inc in inc_items[:3]
    ]

    data = {
        "merchant_id": profile["id"],
        "category": profile["category"],
        "health_score": health["score"],
        "health_band": health["band"],
        "health_date": profile["last_seen"],
        "active_anomaly_count": len(active_anomalies),
        "recent_anomaly_count": len(anomalies),
        "latest_anomaly": latest_anomaly,
        "active_anomalies": active_anomalies,
        "active_incident_count": len(active_incidents),
        "total_incidents": inc_res["total"],
        "top_incident": top_incident,
        "incidents": incident_summary_items,
    }
    merchant_fields: dict[str, Any] = {
        "merchant_id": profile["id"],
        "category": profile["category"],
        "health_score": health["score"],
        "health_band": health["band"],
        "health_date": profile["last_seen"],
        "active_anomaly_count": len(active_anomalies),
        "recent_anomaly_count": len(anomalies),
        "latest_anomaly": latest_anomaly,
    }
    incident_fields: dict[str, Any] = {
        "merchant_id": profile["id"],
        "active_incident_count": len(active_incidents),
        "total_incidents": inc_res["total"],
        "items": incident_summary_items,
    }
    return ToolResult(
        data=data,
        evidence=[
            {"source": f"/api/merchants/{profile['id']}", "fields": merchant_fields},
            {"source": "/api/incidents", "fields": incident_fields},
        ],
    )


def total_impact(session: Session, slots: ChatSlots) -> ToolResult:
    if slots.merchant_id and not merchant_exists(session, slots.merchant_id):
        return ToolResult(
            data={"merchant_id": slots.merchant_id},
            empty=True,
            note="unknown_merchant",
        )

    first_date, as_of = get_data_bounds(session)
    if as_of is None:
        return ToolResult(data={}, empty=True, note="no_data")

    as_of_str = as_of.isoformat()
    is_today_snapshot = (
        not slots.explicit_date_requested
        and slots.date is not None
        and slots.start_date == slots.date
        and slots.end_date == slots.date
        and slots.date == as_of_str
    )
    has_filters = any(
        val is not None
        for val in (
            slots.merchant_id,
            slots.category,
            slots.level,
            slots.anomaly_type,
            slots.incident_status,
        )
    )
    has_date_window = (slots.start_date is not None or slots.end_date is not None) and not is_today_snapshot

    if not has_filters and not has_date_window:
        req_as_of = slots.date if slots.explicit_date_requested else None
        summary = get_summary(session, date_as_of=req_as_of)
        if summary["date"] is None:
            return ToolResult(data={}, empty=True, note="no_data")
        data = {
            "total_impact_dzd": summary["money_at_risk"],
            "currency": CURRENCY,
            "incident_count": summary["active_incidents"]["total"],
            "anomaly_count": None,
            "period_mode": "as_of",
            "start_date": summary["date"],
            "end_date": summary["date"],
            "category": None,
            "merchant_id": None,
        }
        return ToolResult(
            data=data,
            evidence=[
                {
                    "source": "/api/summary",
                    "fields": {
                        "date": summary["date"],
                        "money_at_risk": summary["money_at_risk"],
                        "active_incidents": {
                            "total": summary["active_incidents"]["total"],
                        },
                        "currency": CURRENCY,
                    },
                }
            ],
            empty=False,
        )

    start_str = slots.start_date or slots.date or (first_date.isoformat() if first_date else as_of_str)
    end_str = slots.end_date or slots.date or as_of_str
    if is_today_snapshot:
        start_str = first_date.isoformat() if first_date else as_of_str
        end_str = as_of_str

    clauses = [
        "a.is_flagged = 1",
        "a.date >= :start_date",
        "a.date <= :end_date",
    ]
    params: dict[str, Any] = {"start_date": start_str, "end_date": end_str}

    if slots.incident_status is not None:
        clauses.append("COALESCE(i.status, 'Active') = :incident_status")
        params["incident_status"] = slots.incident_status
    else:
        clauses.append("(i.status IS NULL OR i.status != 'Dismissed')")

    if slots.merchant_id is not None:
        clauses.append("a.merchant_id = :merchant_id")
        params["merchant_id"] = slots.merchant_id
    if slots.category is not None:
        clauses.append("LOWER(m.category) = LOWER(:category)")
        params["category"] = slots.category
    if slots.level is not None:
        clauses.append("a.level = :level")
        params["level"] = slots.level
    if slots.anomaly_type is not None:
        clauses.append("a.type = :anomaly_type")
        params["anomaly_type"] = slots.anomaly_type

    where_sql = " AND ".join(clauses)
    row = session.execute(
        text(
            f"""
            SELECT
                COALESCE(SUM(a.impact_dzd), 0.0) AS total_impact_dzd,
                COUNT(a.id) AS anomaly_count,
                COUNT(DISTINCT CASE WHEN a.incident_id IS NOT NULL THEN 'i:' || a.incident_id ELSE 'a:' || a.id END) AS incident_count
            FROM anomalies a
            JOIN merchants m ON a.merchant_id = m.merchant_id
            LEFT JOIN incidents i ON a.incident_id = i.id
            WHERE {where_sql}
            """
        ),
        params,
    ).fetchone()

    total_dzd = round_money(row[0] if row else 0.0)
    anomaly_count = int(row[1] or 0) if row else 0
    incident_count = int(row[2] or 0) if row else 0
    period_mode = "single_day" if start_str == end_str else "range"

    data = {
        "total_impact_dzd": total_dzd,
        "currency": CURRENCY,
        "incident_count": incident_count,
        "anomaly_count": anomaly_count,
        "period_mode": period_mode,
        "start_date": start_str,
        "end_date": end_str,
        "category": slots.category,
        "merchant_id": slots.merchant_id,
    }
    evidence_fields: dict[str, Any] = {
        "start_date": start_str,
        "end_date": end_str,
        "money_at_risk": total_dzd,
        "total_impact_dzd": total_dzd,
        "incident_count": incident_count,
        "anomaly_count": anomaly_count,
        "currency": CURRENCY,
    }
    if slots.category is not None:
        evidence_fields["category"] = slots.category
    if slots.merchant_id is not None:
        evidence_fields["merchant_id"] = slots.merchant_id

    return ToolResult(
        data=data,
        evidence=[{"source": "/api/anomalies", "fields": evidence_fields}],
        empty=False,
    )


def get_network_status(session: Session, slots: ChatSlots) -> ToolResult:
    as_of = slots.date if slots.explicit_date_requested else None
    summary = get_summary(session, date_as_of=as_of)
    if summary["date"] is None:
        return ToolResult(data={}, empty=True, note="no_data")
    filters = CommonFilters(
        date_from=summary["date"],
        date_to=summary["date"],
        merchant=None,
        category=None,
        channel=None,
    )
    kpis = get_kpis(session, filters)
    data = {
        "date": summary["date"],
        "txn_count": kpis["count"],
        "rejection_rate": kpis["rejection_rate"],
        "avg_health_score": summary["network_health"],
        "scored_merchants": None,
        "active_incident_count": summary["active_incidents"]["total"],
        "incidents_by_level": summary["active_incidents"]["by_level"],
        "money_at_risk_dzd": summary["money_at_risk"],
        "top_incident": summary["top_incident"],
    }
    evidence = [
        {
            "source": "/api/summary",
            "fields": {
                "date": summary["date"],
                "network_health": summary["network_health"],
                "active_incidents": {
                    "total": summary["active_incidents"]["total"],
                },
                "money_at_risk": summary["money_at_risk"],
            },
        },
        {
            "source": "/api/kpis",
            "fields": {
                "count": kpis["count"],
            },
        },
    ]
    return ToolResult(data=data, evidence=evidence)


def get_channel_stats(session: Session, slots: ChatSlots) -> ToolResult:
    result = get_breakdown(session, _filters(slots), by="channel")
    channels = [
        {
            "channel": item["label"],
            "total_txns": item["count"],
            "decline_rate": item["rejection_rate"],
            "amount": item["amount"],
        }
        for item in result["items"]
    ]
    data = {
        "start_date": slots.start_date or slots.date,
        "end_date": slots.end_date or slots.date,
        "channels": channels,
    }
    return ToolResult(
        data=data,
        evidence=[{"source": "/api/breakdown", "fields": result}],
        empty=not channels,
        note="no_data" if not channels else None,
    )


def list_anomalies(session: Session, slots: ChatSlots) -> ToolResult:
    result = service_list_anomalies(
        session,
        _filters(slots),
        anomaly_type=slots.anomaly_type,
        level=slots.level,
        status=slots.incident_status,
        include_watch=False,
        sort="date",
        order="desc",
        limit=10,
    )
    data = {"count": result["total"], "items": result["items"]}
    return ToolResult(
        data=data,
        evidence=[{"source": "/api/anomalies", "fields": result}],
        empty=not result["items"],
        note="no_data" if not result["items"] else None,
    )


def _direction(current: float, previous: float) -> str:
    if current == previous:
        return "flat"
    return "up" if current > previous else "down"


def what_changed(session: Session, slots: ChatSlots) -> ToolResult:
    _, as_of = get_data_bounds(session)
    if as_of is None:
        return ToolResult(data={}, empty=True, note="no_data")
    current_end = as_of
    current_start = current_end - timedelta(days=6)
    previous_end = current_start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=6)
    current = get_kpis(
        session,
        CommonFilters(date_from=current_start.isoformat(), date_to=current_end.isoformat()),
    )
    previous = get_kpis(
        session,
        CommonFilters(date_from=previous_start.isoformat(), date_to=previous_end.isoformat()),
    )

    def change(now: float, before: float) -> float:
        return round(abs(now - before) / abs(before) * 100.0, 1) if before else 0.0

    current_rejection = float(current["rejection_rate"] or 0.0) * 100.0
    previous_rejection = float(previous["rejection_rate"] or 0.0) * 100.0
    changes = {
        "txn_change_pct": change(current["count"], previous["count"]),
        "txn_direction": _direction(current["count"], previous["count"]),
        "amount_change_pct": change(current["amount"], previous["amount"]),
        "amount_direction": _direction(current["amount"], previous["amount"]),
        "rej_this_pct": round(current_rejection, 1),
        "rej_prev_pct": round(previous_rejection, 1),
        "rej_direction": _direction(current_rejection, previous_rejection),
    }
    data = {
        "window_days": 7,
        "this_start": current_start.isoformat(),
        "this_end": current_end.isoformat(),
        "prev_start": previous_start.isoformat(),
        "prev_end": previous_end.isoformat(),
        "txn_this": current["count"],
        "txn_prev": previous["count"],
        "amount_this": current["amount"],
        "amount_prev": previous["amount"],
        **changes,
    }
    evidence_fields = {
        "current": current,
        "previous": previous,
        "changes": changes,
        "window_days": 7,
        "this_start": current_start.isoformat(),
        "this_end": current_end.isoformat(),
        "prev_start": previous_start.isoformat(),
        "prev_end": previous_end.isoformat(),
    }
    return ToolResult(
        data=data,
        evidence=[{"source": "/api/kpis", "fields": evidence_fields}],
    )


def forecast_summary(session: Session, slots: ChatSlots) -> ToolResult:
    result = list_forecast_alerts(
        session,
        days=7,
        alert="expected_drop",
        scope="merchant",
        include_low_history=False,
        limit=100,
    )
    distinct_items: dict[tuple[str, str], dict[str, Any]] = {}
    for item in result["items"]:
        if (
            item["merchant_id"] is None
            or (slots.date is not None and item["date"] != slots.date)
            or (
                slots.start_date is not None
                and slots.end_date is not None
                and not slots.start_date <= item["date"] <= slots.end_date
            )
        ):
            continue
        key = (item["merchant_id"], item["date"])
        distinct_items.setdefault(
            key,
            {
                "merchant_id": item["merchant_id"],
                "date": item["date"],
                "alert_level": item["alert_level"],
            },
        )
    items = sorted(
        distinct_items.values(),
        key=lambda item: (
            0 if item["alert_level"] == "likely" else 1,
            item["date"],
            item["merchant_id"],
        ),
    )[:10]
    start = slots.date or (result["generated_from"] or "")
    end = slots.date or (result["generated_from"] or "")
    data = {"start_date": start, "end_date": end, "count": len(items), "items": items}
    fields = {
        "items": items,
        "count": len(items),
        "start_date": start,
        "end_date": end,
    }
    return ToolResult(
        data=data,
        evidence=[{"source": "/api/forecast/alerts", "fields": fields}],
        empty=False,
    )


def get_holiday_effect(session: Session, slots: ChatSlots) -> ToolResult:
    result = service_holiday_effect(session, scope="network")
    if result["effect"] is None:
        return ToolResult(data={}, evidence=[{"source": "/api/holiday-effect", "fields": result}], empty=True, note="no_data")
    data = {
        "network": {
            "holiday_median": result["holiday_median"],
            "normal_median": result["normal_median"],
            "effect": result["effect"],
            "data_source": result["data_source"],
            "note": result["note"],
        },
        "clusters": [],
    }
    return ToolResult(
        data=data,
        evidence=[{"source": "/api/holiday-effect", "fields": result}],
    )


def compare_to_reference(session: Session, slots: ChatSlots) -> ToolResult:
    """Compare a merchant's metrics on a given date against its expected reference."""
    _, as_of = get_data_bounds(session)
    target_date = slots.date or slots.start_date or (as_of.isoformat() if as_of else None)
    if not slots.merchant_id:
        return ToolResult(data={}, evidence=[], empty=True, note="missing_merchant")

    detail = get_merchant_detail(
        session,
        slots.merchant_id,
        date_from=target_date,
        date_to=target_date,
    )
    if not detail:
        return ToolResult(
            data={"merchant_id": slots.merchant_id, "date": target_date},
            evidence=[],
            empty=True,
            note="no_data",
        )

    series = detail.get("series") or []
    point = series[-1] if series else None
    summary = {
        "merchant_id": slots.merchant_id,
        "date": point.get("date") if point else target_date,
        "txn_count": point.get("txn_count") if point else None,
        "expected_txn_count": point.get("expected_txn_count") if point else None,
        "amount": point.get("amount") if point else None,
        "expected_amount": point.get("expected_amount") if point else None,
        "rejection_rate": point.get("rejection_rate") if point else None,
        "expected_rejection_rate": point.get("expected_rejection_rate") if point else None,
        "health_score": (detail.get("health") or {}).get("score"),
        "health_band": (detail.get("health") or {}).get("band"),
    }
    if all(
        summary[k] is None
        for k in ("txn_count", "expected_txn_count", "amount", "expected_amount", "health_score")
    ):
        return ToolResult(
            data=summary,
            evidence=[{"source": f"/api/merchants/{slots.merchant_id}", "fields": summary}],
            empty=True,
            note="no_data",
        )
    return ToolResult(
        data=summary,
        evidence=[{"source": f"/api/merchants/{slots.merchant_id}", "fields": summary}],
    )


ToolFunc = Callable[[Session, ChatSlots], ToolResult]

TOOL_REGISTRY: dict[str, ToolFunc] = {
    "get_top_incidents": get_top_incidents,
    "explain_anomaly": explain_anomaly,
    "get_merchant_status": get_merchant_status,
    "total_impact": total_impact,
    "get_network_status": get_network_status,
    "get_channel_stats": get_channel_stats,
    "list_anomalies": list_anomalies,
    "what_changed": what_changed,
    "forecast_summary": forecast_summary,
    "get_holiday_effect": get_holiday_effect,
    "compare_to_reference": compare_to_reference,
}


def get_tool_declarations() -> list[dict[str, Any]]:
    """Return function-calling declarations for LLM providers (read-only)."""
    return [
        {
            "name": "get_network_status",
            "description": "Get overall SATIM network health, transaction count, and active incidents for a period.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "start_date": {"type": "STRING", "description": "Optional YYYY-MM-DD start date"},
                    "end_date": {"type": "STRING", "description": "Optional YYYY-MM-DD end date"},
                },
            },
        },
        {
            "name": "get_merchant_status",
            "description": "Get health score, active incidents, and recent anomalies for a specific merchant.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "merchant_id": {"type": "STRING", "description": "Merchant ID like MER-0001"},
                },
                "required": ["merchant_id"],
            },
        },
        {
            "name": "list_anomalies",
            "description": "List flagged operational anomalies with optional merchant, level, or date filters.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "merchant_id": {"type": "STRING"},
                    "level": {"type": "STRING"},
                    "start_date": {"type": "STRING"},
                    "end_date": {"type": "STRING"},
                },
            },
        },
        {
            "name": "explain_anomaly",
            "description": "Explain why a merchant or date was flagged with observed vs expected values.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "merchant_id": {"type": "STRING"},
                    "date": {"type": "STRING"},
                },
            },
        },
        {
            "name": "compare_to_reference",
            "description": "Compare a merchant's observed metrics on a date to its expected reference baseline.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "merchant_id": {"type": "STRING"},
                    "date": {"type": "STRING"},
                },
                "required": ["merchant_id"],
            },
        },
        {
            "name": "get_top_incidents",
            "description": "Get top priority incidents ranked by severity and financial impact.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "level": {"type": "STRING"},
                    "category": {"type": "STRING"},
                },
            },
        },
        {
            "name": "forecast_summary",
            "description": "Get upcoming 7-day forecast alerts for expected drops.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "date": {"type": "STRING"},
                },
            },
        },
    ]


def execute_named_tool(session: Session, name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Execute a read-only tool by name for LLM function calling."""
    fn = TOOL_REGISTRY.get(name)
    if fn is None:
        return {"error": f"Unknown tool: {name}"}
    slots = ChatSlots(
        merchant_id=args.get("merchant_id"),
        date=args.get("date"),
        start_date=args.get("start_date") or args.get("date"),
        end_date=args.get("end_date") or args.get("date"),
        level=args.get("level"),
        category=args.get("category"),
        channel=args.get("channel"),
    )
    res = fn(session, slots)
    return {"data": res.data, "evidence": res.evidence, "empty": res.empty, "note": res.note}
