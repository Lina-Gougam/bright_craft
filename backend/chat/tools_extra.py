"""Compatibility registry for service-backed tools and deferred intents."""

from __future__ import annotations

from sqlalchemy.orm import Session

from chat.tools import (
    TOOL_REGISTRY,
    ChatSlots,
    ToolResult,
    forecast_summary,
    get_holiday_effect,
    list_anomalies,
    what_changed,
)


def compare_merchants(session: Session, slots: ChatSlots) -> ToolResult:
    return ToolResult(data={}, empty=True, note="not_available")


def get_clusters(session: Session, slots: ChatSlots) -> ToolResult:
    return ToolResult(data={}, empty=True, note="not_available")


def get_segment(session: Session, slots: ChatSlots) -> ToolResult:
    return ToolResult(data={}, empty=True, note="not_available")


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
