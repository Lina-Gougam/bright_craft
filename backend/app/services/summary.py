import json
from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CommonFilters
from app.services.analytics import get_kpis
from app.services.calendar import get_holiday_context_for_date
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


def _compute_forecast_warning(
    session: Session,
    resolved_as_of: str,
) -> Optional[Dict[str, Any]]:
    cfg_row = session.execute(
        text("SELECT value FROM config WHERE key = 'summary_forecast_rules'")
    ).fetchone()
    if not cfg_row or cfg_row[0] is None:
        raise ValueError("Missing required config key 'summary_forecast_rules'.")
    fc_rules = json.loads(cfg_row[0])
    horizon_days = int(fc_rules["horizon_days"])
    min_level = str(fc_rules["min_alert_level"])
    min_merchants = int(fc_rules["merchant_alert_min_count"])

    allowed_levels = ("likely",) if min_level == "likely" else ("watch", "likely")

    max_gen_row = session.execute(text("SELECT MAX(generated_from) FROM look_ahead")).fetchone()
    newest_gen = str(max_gen_row[0]) if max_gen_row and max_gen_row[0] is not None else None
    if newest_gen is None:
        return None

    end_str = (date.fromisoformat(resolved_as_of) + timedelta(days=horizon_days)).isoformat()
    placeholders = ", ".join(f":lvl{i}" for i in range(len(allowed_levels)))
    lvl_params = {f"lvl{i}": lvl for i, lvl in enumerate(allowed_levels)}

    rows = session.execute(
        text(
            f"""
            SELECT date, scope, merchant_id, alert, alert_level, message
            FROM look_ahead
            WHERE generated_from = :gen_from
              AND date > :as_of
              AND date <= :end_d
              AND low_history = 0
              AND alert != 'none'
              AND alert_level IN ({placeholders})
            ORDER BY date ASC
            """
        ),
        {"gen_from": newest_gen, "as_of": resolved_as_of, "end_d": end_str, **lvl_params},
    ).fetchall()

    if not rows:
        return None

    # Group by date in ascending order
    by_date: Dict[str, List[Any]] = {}
    for r in rows:
        by_date.setdefault(str(r[0]), []).append(r)

    for d_str in sorted(by_date.keys()):
        day_rows = by_date[d_str]
        wd_name = WEEKDAYS[date.fromisoformat(d_str).weekday()]

        # 1. Prefer network-level alert on the earliest date
        net_rows = [r for r in day_rows if str(r[1]) == "network"]
        if net_rows:
            chosen = net_rows[0]
            return {
                "date": d_str,
                "weekday": wd_name,
                "scope": "network",
                "alert": str(chosen[3]),
                "alert_level": str(chosen[4]),
                "message": str(chosen[5]) if chosen[5] is not None else None,
                "merchants_count": 0,
            }

        # 2. Otherwise check merchant-level alerts meeting merchant_alert_min_count
        by_alert: Dict[str, set] = {}
        sample_msg: Dict[str, tuple] = {}
        for r in day_rows:
            if str(r[1]) == "merchant" and r[2] is not None:
                al = str(r[3])
                by_alert.setdefault(al, set()).add(str(r[2]))
                if al not in sample_msg:
                    sample_msg[al] = (str(r[4]), str(r[5]) if r[5] is not None else None)

        qualifying = [(al, len(mset)) for al, mset in by_alert.items() if len(mset) >= min_merchants]
        if qualifying:
            qualifying.sort(key=lambda x: (-x[1], x[0]))
            best_al, best_cnt = qualifying[0]
            best_lvl, best_msg = sample_msg[best_al]
            return {
                "date": d_str,
                "weekday": wd_name,
                "scope": "merchant",
                "alert": best_al,
                "alert_level": best_lvl,
                "message": best_msg,
                "merchants_count": best_cnt,
            }

    return None


def _forecast_warning_sentence(fw: Optional[Dict[str, Any]]) -> Optional[str]:
    if fw is None:
        return None
    wd = fw["weekday"]
    if fw["scope"] == "network":
        if fw["alert"] == "expected_drop":
            return f"Expected drop on {wd}."
        return f"Expected capacity peak on {wd}."
    cnt = fw["merchants_count"]
    if fw["alert"] == "expected_drop":
        return f"{cnt} merchants expected below normal on {wd}."
    return f"{cnt} merchants expected above normal on {wd}."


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
            "holiday": None,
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
    fw = _compute_forecast_warning(session, resolved_as_of)
    fw_sentence = _forecast_warning_sentence(fw)

    text_val = build_summary_text(
        target_date=resolved_as_of,
        active_count=active_total,
        critical_count=by_level["Critical"],
        top_inc=top_raw,
        net_health=nh,
        net_health_chg=nh_chg,
        forecast_warning=fw_sentence,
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
        "forecast_warning": fw,
        "holiday": get_holiday_context_for_date(session, resolved_as_of),
        "holiday_banner": None,
    }
