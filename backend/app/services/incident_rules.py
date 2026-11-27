from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple


def effective_status(auto_status: str, overlay_status: Optional[str]) -> str:
    """
    Combine automatic data-driven status with the latest operator overlay:
    - 'Dismissed' overlay always wins (until an operator reopen).
    - 'Acknowledged' overlay applies only while auto_status is 'Active';
      once auto_status becomes Recovering or Resolved, auto wins.
    - 'Active' overlay (reopen) or no overlay -> auto_status.
    """
    if overlay_status == "Dismissed":
        return "Dismissed"
    if overlay_status == "Acknowledged":
        return "Acknowledged" if auto_status == "Active" else auto_status
    return auto_status


def anomaly_direction(anomaly_type: str, change_pct: Optional[float] = None) -> str:
    """Map canonical anomaly type (and change_pct for atypical) to grouping direction."""
    if anomaly_type in ("sudden_drop", "interruption", "gradual_decline"):
        return "down"
    if anomaly_type == "surge":
        return "up"
    if anomaly_type == "rejection_rise":
        return "rejections"
    if anomaly_type == "atypical":
        if change_pct is not None:
            if change_pct < 0:
                return "down"
            if change_pct > 0:
                return "up"
        return "other"
    return "other"


def lookup_playbook(
    scope: str,
    incident_type: str,
    holiday_related: bool,
    playbook_cfg: Dict[str, Dict[str, Any]],
) -> Tuple[str, List[str], bool]:
    """
    Look up responsible team (who_acts) and first_actions from config playbook.
    Returns (who_acts, first_actions, used_fallback).
    """
    used_fallback = False
    if holiday_related:
        key = "holiday_related"
    else:
        exact_map = {
            ("channel_wide", "rejection_rise"): "channel-wide rejection rise",
            ("single", "rejection_rise"): "single rejection rise",
            ("single", "interruption"): "single interruption",
            ("category_wide", "interruption"): "category-wide interruption",
            ("single", "sudden_drop"): "single drop",
        }
        if (scope, incident_type) in exact_map:
            key = exact_map[(scope, incident_type)]
        elif incident_type == "surge":
            key = "surge"
        elif incident_type == "gradual_decline":
            key = "gradual decline"
        elif incident_type == "atypical":
            key = "atypical"
        else:
            used_fallback = True
            if scope in ("channel_wide", "category_wide") and incident_type in (
                "sudden_drop",
                "interruption",
                "gradual_decline",
            ):
                key = "category-wide interruption"
            elif incident_type == "rejection_rise":
                key = "single rejection rise"
            else:
                key = "atypical"

    entry = playbook_cfg.get(key)
    if not entry:
        raise ValueError(f"Playbook entry '{key}' missing from config.playbook.")

    return str(entry["who_acts"]), list(entry.get("first_actions", [])), used_fallback


def auto_status_as_of(
    incident: Dict[str, Any],
    daily_rows: Dict[str, Dict[str, Dict[str, Any]]],
    as_of: str,
    rules: Dict[str, Any],
) -> Tuple[str, Optional[str]]:
    """
    Pure status rule (spec 5.4).
    - incident: {'end_date': str, 'direction': str, 'merchants': Iterable[str]}
    - daily_rows: {date_str: {merchant_id: {'txn_count': int, 'expected_count': float|None,
                                           'rejection_rate': float|None, 'expected_rej_rate': float|None}}}
    Returns (status, recovered_on).
    """
    end_date = str(incident["end_date"])
    if end_date >= as_of:
        return "Active", None

    direction = incident.get("direction") or anomaly_direction(
        incident.get("type", "atypical"), incident.get("change_pct")
    )
    members = list(incident.get("merchants", []))
    if not members:
        return "Active", None

    rec_ratio = float(rules["recovering_ratio"])
    resolved_days = int(rules["resolved_normal_days"])
    rej_margin = float(rules["normal_rejection_margin"])

    start_check = date.fromisoformat(end_date) + timedelta(days=1)
    end_check = date.fromisoformat(as_of)

    normal_run = 0
    run_start_date: Optional[str] = None
    cur_dt = start_check

    while cur_dt <= end_check:
        d_str = cur_dt.isoformat()
        day_map = daily_rows.get(d_str, {})

        day_is_normal = True
        for m_id in members:
            row = day_map.get(m_id)
            if not row:
                day_is_normal = False
                break

            if direction in ("down", "other"):
                exp_c = row.get("expected_count")
                txn_c = row.get("txn_count")
                if exp_c is None or txn_c is None or float(txn_c) < rec_ratio * float(exp_c):
                    day_is_normal = False
                    break
            elif direction == "up":
                exp_c = row.get("expected_count")
                txn_c = row.get("txn_count")
                if exp_c is None or txn_c is None or rec_ratio <= 0 or float(txn_c) > float(exp_c) / rec_ratio:
                    day_is_normal = False
                    break
            elif direction == "rejections":
                exp_r = row.get("expected_rej_rate")
                rej_r = row.get("rejection_rate")
                if exp_r is None or rej_r is None or float(rej_r) > float(exp_r) + rej_margin:
                    day_is_normal = False
                    break
            else:
                day_is_normal = False
                break

        if day_is_normal:
            if normal_run == 0:
                run_start_date = d_str
            normal_run += 1
        else:
            normal_run = 0
            run_start_date = None

        cur_dt += timedelta(days=1)

    if normal_run >= resolved_days:
        return "Resolved", run_start_date
    if normal_run >= 1:
        return "Recovering", None
    return "Active", None


def compute_impact_percentiles(incidents: List[Dict[str, Any]]) -> Dict[int, float]:
    """Compute percentile rank of impact_dzd for each incident index: (lower + 0.5 * equal) / n."""
    n = len(incidents)
    if n == 0:
        return {}
    impacts = [float(inc.get("impact_dzd", 0.0)) for inc in incidents]
    result: Dict[int, float] = {}
    for idx, val in enumerate(impacts):
        lower = sum(1 for x in impacts if x < val)
        equal = sum(1 for x in impacts if x == val)
        result[idx] = round((lower + 0.5 * equal) / n, 6)
    return result


def priority_components(
    incident: Dict[str, Any],
    as_of: str,
    weights: Dict[str, Any],
) -> Dict[str, float]:
    """
    Pure priority calculation (spec 5.2) for a single incident as of `as_of`.
    Caller may supply `status` (or `status_as_of`) on incident; falls back to auto_status if present.
    """
    impact_pct = float(incident.get("impact_pct", 0.0))
    effective_status = incident.get("status_as_of") or incident.get("status") or incident.get("auto_status") or "Active"
    urgency = (
        float(weights["urgency_ended"])
        if effective_status == "Resolved"
        else float(weights["urgency_ongoing"])
    )
    confidence = float(incident.get("confidence_score", 0.0))

    actionability = 0.5 if incident.get("type") == "atypical" else 1.0
    cluster_rules = weights.get("cluster_actionability", {})
    if (
        incident.get("cluster_id") is not None
        and int(incident.get("cluster_recurrence_weeks", 0))
        >= int(cluster_rules.get("recurring_min_weeks", 3))
    ):
        actionability = min(
            float(cluster_rules.get("cap", 1.0)),
            actionability + float(cluster_rules.get("bonus", 0.2)),
        )

    priority_score = (
        float(weights["impact"]) * impact_pct
        + float(weights["urgency"]) * urgency
        + float(weights["confidence"]) * confidence
        + float(weights["actionability"]) * actionability
    )

    return {
        "impact_pct": round(impact_pct, 6),
        "urgency": round(urgency, 4),
        "confidence_score": round(confidence, 4),
        "actionability": round(actionability, 4),
        "priority_score": round(priority_score, 6),
    }


def rank_incidents(
    incidents: List[Dict[str, Any]],
    as_of: str,
    weights: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """
    Compute priority scores and strict 1..n ranking by:
    priority_score DESC, impact_dzd DESC, start_date DESC, id ASC.
    """
    enriched: List[Dict[str, Any]] = []
    for inc in incidents:
        comps = priority_components(inc, as_of, weights)
        item = {**inc, **comps}
        enriched.append(item)

    enriched.sort(
        key=lambda x: (
            -float(x["priority_score"]),
            -float(x.get("impact_dzd", 0.0)),
            -date.fromisoformat(str(x["start_date"])).toordinal(),
            int(x.get("id", 0)),
        )
    )

    for rank_idx, item in enumerate(enriched, start=1):
        item["rank"] = rank_idx

    return enriched
