"""Task H: additive chat tools for the AI-feature merge (Tasks A, B, D, G).

Follows the exact same pattern as chat/tools_extra.py: define read-only tool
functions with the (session, slots) -> ToolResult signature, then update the
shared TOOL_REGISTRY in place. Nothing here touches an existing tool.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.services import ai_features as svc
from chat.tools import ChatSlots, ToolResult, TOOL_REGISTRY


def contactless_list(session: Session, slots: ChatSlots) -> ToolResult:
    items = svc.contactless_alerts(session, limit=10)
    data = {"count": len(items), "items": items}
    return ToolResult(
        data=data,
        evidence=[{"source": "/api/contactless-alerts", "fields": {"items": items}}],
        empty=not items,
        note="no_data" if not items else None,
    )


def shared_incident_status(session: Session, slots: ChatSlots) -> ToolResult:
    items = svc.shared_incidents(session, date_from=slots.start_date or slots.date, date_to=slots.end_date or slots.date)
    data = {"count": len(items), "items": items}
    return ToolResult(
        data=data,
        evidence=[{"source": "/api/shared-incidents", "fields": {"items": items}}],
        empty=not items,
        note="no_data" if not items else None,
    )


def slow_degradation_status(session: Session, slots: ChatSlots) -> ToolResult:
    items = svc.slow_degradation_warnings(session, merchant_id=slots.merchant_id)
    data = {"count": len(items), "items": items, "merchant_id": slots.merchant_id}
    return ToolResult(
        data=data,
        evidence=[{"source": "/api/slow-degradation", "fields": {"items": items}}],
        empty=not items,
        note="no_data" if not items else None,
    )


def similar_past_incidents(session: Session, slots: ChatSlots) -> ToolResult:
    """Shared-incident history filtered to the same scope/value as the most recent
    matching incident, so an operator can ask "has this happened before"."""
    all_items = svc.shared_incidents(session, date_from=None, date_to=None)
    if slots.channel:
        matches = [i for i in all_items if i.get("scope") == "channel" and i.get("value") == slots.channel]
    elif slots.category:
        matches = [i for i in all_items if i.get("scope") == "category" and i.get("value") == slots.category]
    else:
        matches = all_items
    matches = sorted(matches, key=lambda i: i.get("date", ""), reverse=True)[:5]
    data = {"count": len(matches), "items": matches}
    return ToolResult(
        data=data,
        evidence=[{"source": "/api/shared-incidents", "fields": {"items": matches}}],
        empty=not matches,
        note="no_data" if not matches else None,
    )


TOOL_REGISTRY.update(
    {
        "contactless_list": contactless_list,
        "shared_incident_status": shared_incident_status,
        "slow_degradation_status": slow_degradation_status,
        "similar_past_incidents": similar_past_incidents,
    }
)
