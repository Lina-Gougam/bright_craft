"""Service-backed read-only chat tools and shared request contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.api.deps import CommonFilters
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
    result = list_incidents(
        session,
        level=slots.level,
        incident_type=slots.anomaly_type,
        status=slots.incident_status,
        merchant=slots.merchant_id,
        date_from=slots.start_date,
        date_to=slots.end_date,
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
    fields = {
        "items": items,
        "total": result["total"],
        "shown": len(items),
        "as_of": result["as_of"],
    }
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
        return ToolResult(data=[], empty=True, note="no_data")

    selected = matches["items"][:1] if slots.merchant_id else matches["items"][:3]
    details: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []
    for match in selected:
        detail = get_anomaly_detail(session, match["id"])
        details.append(detail)
        fields = {
            key: detail[key]
            for key in (
                "id", "merchant", "date", "type", "level", "indicator",
                "observed", "expected", "impact_dzd",
            )
        }
        evidence.append(
            {"source": f"/api/anomalies/{detail['id']}", "fields": fields}
        )
    return ToolResult(data=details, evidence=evidence)


def get_merchant_status(session: Session, slots: ChatSlots) -> ToolResult:
    if not slots.merchant_id:
        return ToolResult(data={}, empty=True, note="missing_merchant")
    result = get_merchant_detail(session, slots.merchant_id)
    profile = result["profile"]
    health = result["health"]
    anomalies = result["anomalies"]
    data = {
        "merchant_id": profile["id"],
        "category": profile["category"],
        "health_score": health["score"],
        "health_band": health["band"],
        "health_date": profile["last_seen"],
        "active_anomaly_count": len(anomalies),
        "active_anomalies": anomalies,
    }
    fields = {
        "merchant_id": profile["id"],
        "category": profile["category"],
        "health_score": health["score"],
        "health_band": health["band"],
        "health_date": profile["last_seen"],
        "active_anomaly_count": len(anomalies),
    }
    return ToolResult(
        data=data,
        evidence=[{"source": f"/api/merchants/{profile['id']}", "fields": fields}],
    )


def total_impact(session: Session, slots: ChatSlots) -> ToolResult:
    as_of = slots.date if slots.explicit_date_requested else None
    summary = get_summary(session, date_as_of=as_of)
    if summary["date"] is None:
        return ToolResult(data={}, empty=True, note="no_data")
    data = {
        "total_impact_dzd": summary["money_at_risk"],
        "incident_count": summary["active_incidents"]["total"],
        "start_date": summary["date"],
        "end_date": summary["date"],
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
                },
            }
        ],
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
}
