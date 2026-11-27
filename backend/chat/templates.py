"""Plain-text English templates and tracked number formatting for chat answers."""

from __future__ import annotations

from datetime import date
from typing import Any

from chat import CURRENCY
from chat.guard import PrintedNumber
from chat.tools import ToolResult

_TYPE_LABELS_EN: dict[str, str] = {
    "sudden_drop": "sudden drop",
    "gradual_decline": "gradual decline",
    "rejection_rise": "rise in declined transactions",
    "interruption": "activity interruption",
    "surge": "unusual surge",
    "atypical": "unusual pattern",
}

_INDICATOR_LABELS_EN: dict[str, str] = {
    "txn_count": "transactions",
    "transaction_count": "transactions",
    "amount": "DZD in transaction amount",
    "total_amount": "DZD in transaction amount",
    "rejection_rate": "declined transaction rate",
    "rejected_count": "declined transactions",
}


def format_readable_date(iso_str: str) -> str:
    """Format YYYY-MM-DD as readable date e.g. 'Mon 19 Oct'."""
    parsed = date.fromisoformat(iso_str[:10])
    return f"{parsed.strftime('%a')} {parsed.day} {parsed.strftime('%b')}"


class NumberTracker:
    """Formats numbers for templates and records every printed numeric value."""

    def __init__(self) -> None:
        self.printed: list[PrintedNumber] = []

    def int_val(self, value: int | float) -> str:
        rounded = int(round(float(value)))
        self.printed.append(PrintedNumber(float(rounded), is_percent=False))
        return f"{rounded}"

    def float_val(self, value: float, decimals: int = 1) -> str:
        num = float(value)
        if num.is_integer():
            return self.int_val(num)
        self.printed.append(PrintedNumber(round(num, decimals), is_percent=False))
        return f"{num:.{decimals}f}"

    def money(self, value: float | int) -> str:
        rounded = int(round(float(value)))
        self.printed.append(PrintedNumber(float(rounded), is_percent=False))
        return f"{rounded:,} {CURRENCY}"

    def percent_value(self, value: float, decimals: int = 1) -> str:
        num = float(value)
        if num.is_integer():
            rounded = int(num)
            self.printed.append(PrintedNumber(float(rounded), is_percent=False))
            return f"{rounded}%"
        rounded_f = round(num, decimals)
        self.printed.append(PrintedNumber(rounded_f, is_percent=False))
        return f"{rounded_f:.{decimals}f}%"

    def percent_from_fraction(self, fraction: float, decimals: int = 1) -> str:
        self.printed.append(PrintedNumber(float(fraction), is_percent=True))
        return f"{float(fraction) * 100:.{decimals}f}%"


def render_top_incidents(
    tool_result: ToolResult,
    language: str = "en",
) -> tuple[str, list[PrintedNumber]]:
    """Render top incidents in plain English with readable dates."""
    tracker = NumberTracker()
    data = tool_result.data if isinstance(tool_result.data, list) else []
    if tool_result.empty or not data:
        return "No active incidents matched that selection.", tracker.printed

    count_str = tracker.int_val(len(data))
    parts: list[str] = []
    for inc in data:
        rank_val = inc.get("rank") if inc.get("rank") is not None else inc.get("id")
        rank_str = tracker.int_val(rank_val)
        level = inc.get("level", "Unknown")
        status = inc.get("status", "Active")
        inc_type = _TYPE_LABELS_EN.get(str(inc.get("type", "")), str(inc.get("type", "")))
        merchant_count_str = tracker.int_val(inc.get("merchant_count", 0))
        merchants = inc.get("merchants", [])
        shown_merchants = ", ".join(str(m) for m in merchants[:3])
        if len(merchants) > 3:
            shown_merchants = f"{shown_merchants}, ..."
        start_r = format_readable_date(str(inc["start_date"]))
        end_r = format_readable_date(str(inc["end_date"]))
        impact_str = tracker.money(inc.get("impact_dzd", 0))
        who_acts = inc.get("who_acts") or "Operations"
        actions = inc.get("first_actions") or []
        action_clause = (
            f"; first actions: {', '.join(str(a) for a in actions[:2])}"
            if actions
            else ""
        )
        parts.append(
            f"#{rank_str} ({level}, {status}, {inc_type}, {start_r} to {end_r}): "
            f"{merchant_count_str} merchant(s) ({shown_merchants}), "
            f"estimated impact {impact_str}, owner {who_acts}{action_clause}"
        )

    return f"Top active incidents ({count_str}): " + " | ".join(parts) + ".", tracker.printed


def render_explain_anomaly(
    tool_result: ToolResult,
    language: str = "en",
) -> tuple[str, list[PrintedNumber]]:
    """Render anomaly explanation matching SPEC section 6 wording and readable dates."""
    tracker = NumberTracker()
    if tool_result.empty:
        if (
            tool_result.note == "no_anomaly_on_date_with_latest"
            and isinstance(tool_result.data, dict)
        ):
            mer_id = tool_result.data["merchant_id"]
            req_r = format_readable_date(tool_result.data["requested_date"])
            latest_r = format_readable_date(tool_result.data["latest_anomaly_date"])
            return (
                f"No anomaly was recorded for {mer_id} on {req_r}. "
                f"Its most recent anomaly was on {latest_r}."
            ), tracker.printed
        return "No anomaly record was found for that selection.", tracker.printed

    data = tool_result.data if isinstance(tool_result.data, list) else []
    sentences: list[str] = []
    for row in data:
        mer_id = row["merchant_id"]
        category = row.get("category") or "Unknown"
        dt_readable = format_readable_date(str(row["date"]))
        indicator = _INDICATOR_LABELS_EN.get(
            str(row.get("indicator", "")), str(row.get("indicator", ""))
        )
        observed = float(row["observed"])
        expected = float(row["expected"])
        observed_str = tracker.float_val(observed)
        expected_str = tracker.float_val(expected)
        pct_str = tracker.percent_value(float(row.get("pct_diff", 0.0)))
        direction = "above normal" if observed > expected else "below normal"
        impact_str = tracker.money(row.get("impact_dzd", 0))

        sentences.append(
            f"{mer_id} ({category}) had {observed_str} {indicator} on {dt_readable}, "
            f"against about {expected_str} on a usual day. "
            f"That is {pct_str} {direction}. "
            f"Estimated impact: {impact_str}."
        )

    return " ".join(sentences), tracker.printed


def render_merchant_status(
    tool_result: ToolResult,
    language: str = "en",
) -> tuple[str, list[PrintedNumber]]:
    """Render merchant health status and active anomalies in plain English."""
    tracker = NumberTracker()
    if tool_result.empty or not isinstance(tool_result.data, dict):
        if tool_result.note == "missing_merchant":
            return "Please specify a merchant ID (for example MER-1741).", tracker.printed
        return "No status data is available for that merchant yet.", tracker.printed

    d = tool_result.data
    mer_id = d["merchant_id"]
    category = d.get("category", "Unknown")
    band = d.get("health_band") or "unknown"
    score_part = (
        f"health score {tracker.float_val(d['health_score'])} ({band} band)"
        if d.get("health_score") is not None
        else f"{band} health band"
    )
    date_part = (
        f" as of {format_readable_date(d['health_date'])}"
        if d.get("health_date")
        else ""
    )
    active_count = int(d.get("active_anomaly_count", 0))
    count_str = tracker.int_val(active_count)

    if active_count == 0:
        return (
            f"{mer_id} ({category}) has {score_part}{date_part}, "
            f"with {count_str} active anomalies."
        ), tracker.printed

    top = d["active_anomalies"][0]
    top_date = format_readable_date(str(top["date"]))
    top_level = top.get("level", "Medium")
    top_impact = tracker.money(top.get("impact_dzd", 0))
    return (
        f"{mer_id} ({category}) has {score_part}{date_part}, "
        f"with {count_str} active anomaly item(s) "
        f"(most recent on {top_date}, {top_level}, estimated impact: {top_impact})."
    ), tracker.printed


def render_total_impact(
    tool_result: ToolResult,
    language: str = "en",
) -> tuple[str, list[PrintedNumber]]:
    """Render total estimated DZD impact across active/acknowledged/recovering incidents."""
    tracker = NumberTracker()
    if tool_result.empty or not isinstance(tool_result.data, dict):
        return "No active incidents with estimated impact were found for that period.", tracker.printed

    d = tool_result.data
    total_str = tracker.money(d.get("total_impact_dzd", 0))
    inc_str = tracker.int_val(d.get("incident_count", 0))
    mer_str = tracker.int_val(d.get("merchant_count", 0))

    period_part = ""
    if d.get("start_date") and d.get("end_date"):
        s_r = format_readable_date(str(d["start_date"]))
        e_r = format_readable_date(str(d["end_date"]))
        period_part = (
            f" on {s_r}" if s_r == e_r else f" from {s_r} to {e_r}"
        )

    return (
        f"Estimated total impact{period_part} is {total_str} "
        f"across {inc_str} active incident(s) affecting {mer_str} merchant(s)."
    ), tracker.printed


def render_network_status(
    tool_result: ToolResult,
    language: str = "en",
) -> tuple[str, list[PrintedNumber]]:
    """Render network health, daily activity, active incidents by level, top incident, and money at risk."""
    tracker = NumberTracker()
    if tool_result.empty or not isinstance(tool_result.data, dict):
        return "No network status data is available yet.", tracker.printed

    d = tool_result.data
    date_part = (
        f" on {format_readable_date(str(d['date']))}" if d.get("date") else ""
    )

    segments: list[str] = []
    if d.get("avg_health_score") is not None:
        score_str = tracker.float_val(d["avg_health_score"])
        scored_str = tracker.int_val(d.get("scored_merchants", 0))
        segments.append(
            f"average merchant health is {score_str} across {scored_str} merchants"
        )

    if d.get("txn_count") is not None:
        txn_str = tracker.int_val(d["txn_count"])
        active_mer_str = tracker.int_val(d.get("merchants_active", 0))
        rate_part = ""
        if d.get("rejection_rate") is not None:
            rate_str = tracker.percent_from_fraction(d["rejection_rate"], decimals=1)
            rate_part = f" ({rate_str} declined)"
        segments.append(
            f"{txn_str} transactions{rate_part} across {active_mer_str} active merchants"
        )

    inc_count = int(d.get("active_incident_count", 0))
    inc_count_str = tracker.int_val(inc_count)
    by_level = d.get("incidents_by_level") or {}
    if by_level:
        lvl_parts = [
            f"{tracker.int_val(cnt)} {lvl}" for lvl, cnt in by_level.items()
        ]
        lvl_text = f" ({', '.join(lvl_parts)})"
    else:
        lvl_text = ""

    risk_str = tracker.money(d.get("money_at_risk_dzd", 0.0))
    segments.append(
        f"active incidents: {inc_count_str}{lvl_text}, estimated money at risk: {risk_str}"
    )

    top = d.get("top_incident")
    if isinstance(top, dict):
        rank_str = tracker.int_val(top.get("rank", top.get("id", 1)))
        top_level = top.get("level", "Unknown")
        top_type = _TYPE_LABELS_EN.get(str(top.get("type", "")), str(top.get("type", "")))
        top_impact = tracker.money(top.get("impact_dzd", 0.0))
        segments.append(
            f"top incident: #{rank_str} ({top_level}, {top_type}, estimated impact: {top_impact})"
        )

    return f"Network status{date_part}: " + "; ".join(segments) + ".", tracker.printed


def render_channel_stats(
    tool_result: ToolResult,
    language: str = "en",
) -> tuple[str, list[PrintedNumber]]:
    """Render channels ranked by aggregate declined transaction rate (never 'rejected')."""
    tracker = NumberTracker()
    if tool_result.empty or not isinstance(tool_result.data, dict):
        return (
            "No channel statistics meet the minimum transaction threshold for that period.",
            tracker.printed,
        )

    d = tool_result.data
    channels = d.get("channels") or []
    min_txns_str = tracker.int_val(d.get("min_txns", 20))

    period_part = ""
    if d.get("start_date") and d.get("end_date"):
        s_r = format_readable_date(str(d["start_date"]))
        e_r = format_readable_date(str(d["end_date"]))
        period_part = f" on {s_r}" if s_r == e_r else f" from {s_r} to {e_r}"

    items: list[str] = []
    for idx, ch in enumerate(channels, 1):
        pos_str = tracker.int_val(idx)
        rate_str = tracker.percent_from_fraction(ch["decline_rate"], decimals=1)
        declined_str = tracker.int_val(ch["declined_txns"])
        total_str = tracker.int_val(ch["total_txns"])
        items.append(
            f"{pos_str}. {ch['channel']}: {rate_str} declined "
            f"({declined_str} of {total_str} transactions)"
        )

    return (
        f"Channels ranked by declined transaction rate{period_part} "
        f"(minimum {min_txns_str} transactions): " + "; ".join(items) + ".",
        tracker.printed,
    )
