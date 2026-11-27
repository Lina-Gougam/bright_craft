import json
from datetime import date
from typing import Any, Dict, List, Optional
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CommonFilters
from app.services.analytics import get_kpis
from app.services.common import round_money
from app.services.health import network_health, network_health_change
from app.services.incidents import ACTIVE_STATUSES, incidents_as_of

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def format_dzd_short(amount: float) -> str:
    """Format DZD amount as compact 1.2M DZD / 340K DZD / 500 DZD."""
    val = float(amount)
    if val >= 1_000_000:
        formatted = f"{val / 1_000_000:.1f}".rstrip("0").rstrip(".")
        return f"{formatted}M DZD"
    if val >= 1_000:
        return f"{round(val / 1_000)}K DZD"
    return f"{round(val)} DZD"


def _incident_phrase(inc: Dict[str, Any]) -> str:
    scope = inc["scope"]
    itype = inc["type"]
    shared = inc.get("shared_factor")
    m_count = inc["merchant_count"]
    merchants = inc["merchants"]
    m_label = merchants[0] if merchants else "merchant"

    if scope == "channel_wide" and itype == "rejection_rise":
        phrase = f"rejections on {shared or 'channel'} payments across {m_count} merchants"
    elif scope == "single" and itype == "rejection_rise":
        phrase = f"rejections at {m_label}"
    elif itype == "rejection_rise":
        phrase = f"rejections across {m_count} merchants"
    elif itype == "interruption":
        phrase = f"interruption at {m_label}" if m_count == 1 else f"interruptions across {m_count} merchants"
    elif itype == "sudden_drop":
        phrase = f"activity below normal at {m_label}" if m_count == 1 else f"activity below normal across {m_count} merchants"
    elif itype == "surge":
        phrase = f"unusually high activity at {m_label}"
    elif itype == "gradual_decline":
        phrase = f"gradual decline at {m_label}"
    else:
        phrase = f"unusual activity at {m_label}"

    if scope == "category_wide" and shared:
        phrase = f"{phrase} in {shared}"
    return phrase


def build_summary_text(
    target_date: Optional[str],
    active_count: int,
    critical_count: int,
    top_inc: Optional[Dict[str, Any]],
    net_health: Optional[float],
    net_health_chg: Optional[float],
    forecast_warning: Optional[str] = None,
) -> str:
    """Build deterministic English summary text independent of OS locale."""
    if target_date is None:
        return "No data loaded yet."

    dt = date.fromisoformat(target_date)
    day_prefix = f"{WEEKDAYS[dt.weekday()]} {dt.day} {MONTHS[dt.month - 1]}"

    parts: List[str] = []
    if active_count == 0:
        parts.append(f"{day_prefix}: no active incidents.")
    else:
        inc_word = "incident" if active_count == 1 else "incidents"
        parts.append(f"{day_prefix}: {active_count} active {inc_word} ({critical_count} Critical).")
        if top_inc is not None:
            phrase = _incident_phrase(top_inc)
            amt_str = format_dzd_short(top_inc["impact_dzd"])
            parts.append(f"Top issue: {phrase}, about {amt_str} not processed.")

    if net_health is not None:
        h_str = f"{net_health:g}" if net_health == int(net_health) else f"{net_health:.1f}"
        if net_health_chg is not None:
            direction = "up" if net_health_chg >= 0 else "down"
            abs_chg = abs(net_health_chg)
            chg_str = f"{abs_chg:g}" if abs_chg == int(abs_chg) else f"{abs_chg:.1f}"
            parts.append(f"Network health {h_str}, {direction} {chg_str} points from last week.")
        else:
            parts.append(f"Network health {h_str}.")

    if forecast_warning:
        parts.append(forecast_warning)

    return " ".join(parts)


def get_summary(session: Session, date_as_of: Optional[str] = None) -> Dict[str, Any]:
    """Compute operational summary banner, active counts, money at risk, and network health."""
    resolved_as_of, all_incs = incidents_as_of(session, date_as_of)

    empty_levels = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    if resolved_as_of is None:
        return {
            "date": None,
            "text": "No data loaded yet.",
            "status": None,
            "network_health": None,
            "network_health_change": None,
            "active_incidents": {"total": 0, "by_level": empty_levels},
            "money_at_risk": 0.0,
            "txn_vs_usual": None,
            "top_incident": None,
            "forecast_warning": None,
            "holiday_banner": None,
        }

    cfg_row = session.execute(
        text("SELECT value FROM config WHERE key = 'summary_status_rules'")
    ).fetchone()
    if not cfg_row or cfg_row[0] is None:
        raise ValueError("Missing required config key 'summary_status_rules'.")
    status_rules = json.loads(cfg_row[0])
    disrupted_min_crit = int(status_rules["disrupted_min_active_critical"])
    watch_min_active = int(status_rules["watch_min_active_incidents"])

    active = [inc for inc in all_incs if inc["status"] in ACTIVE_STATUSES]
    by_level = dict(empty_levels)
    for inc in active:
        if inc["level"] in by_level:
            by_level[inc["level"]] += 1

    active_total = len(active)
    money_at_risk = round_money(sum(inc["impact_dzd"] for inc in active))

    if by_level["Critical"] >= disrupted_min_crit:
        summary_status = "Disrupted"
    elif active_total >= watch_min_active:
        summary_status = "Watch"
    else:
        summary_status = "Stable"

    top_raw = min(active, key=lambda x: x["rank"]) if active else None
    top_incident = (
        {
            "id": top_raw["id"],
            "rank": top_raw["rank"],
            "type": top_raw["type"],
            "scope": top_raw["scope"],
            "merchants": top_raw["merchants"],
            "impact_dzd": top_raw["impact_dzd"],
            "who_acts": top_raw["who_acts"],
        }
        if top_raw is not None
        else None
    )

    kpis_day = get_kpis(session, CommonFilters(date_from=resolved_as_of, date_to=resolved_as_of, merchant=None, category=None, channel=None))
    txn_vs_usual = kpis_day["vs_usual"]["count"]

    nh = network_health(session, resolved_as_of)
    nh_chg = network_health_change(session, resolved_as_of)

    text_val = build_summary_text(
        target_date=resolved_as_of,
        active_count=active_total,
        critical_count=by_level["Critical"],
        top_inc=top_raw,
        net_health=nh,
        net_health_chg=nh_chg,
        forecast_warning=None,
    )

    return {
        "date": resolved_as_of,
        "text": text_val,
        "status": summary_status,
        "network_health": nh,
        "network_health_change": nh_chg,
        "active_incidents": {
            "total": active_total,
            "by_level": by_level,
        },
        "money_at_risk": money_at_risk,
        "txn_vs_usual": txn_vs_usual,
        "top_incident": top_incident,
        "forecast_warning": None,
        "holiday_banner": None,
    }
