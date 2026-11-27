import json
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.common import round_money
from app.services.ids import format_anomaly_id, format_incident_id, parse_incident_id
from app.services.incident_rules import (
    anomaly_direction,
    auto_status_as_of,
    compute_impact_percentiles,
    effective_status,
    rank_incidents,
)

ALLOWED_LEVELS = ("Critical", "High", "Medium", "Low")
ALLOWED_TYPES = ("sudden_drop", "surge", "rejection_rise", "interruption", "atypical", "gradual_decline")
ALLOWED_STATUSES = ("Active", "Acknowledged", "Recovering", "Resolved", "Dismissed")
ALLOWED_OPERATOR_STATUSES = ("Acknowledged", "Dismissed", "Active")
ACTIVE_STATUSES = ("Active", "Acknowledged", "Recovering")
LEVEL_ORDER = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}


def _load_config_json(session: Session, key: str) -> Any:
    row = session.execute(text("SELECT value FROM config WHERE key = :k"), {"k": key}).fetchone()
    if not row or row[0] is None:
        raise ValueError(f"Missing required config key '{key}'.")
    return json.loads(row[0])


def _get_data_as_of(session: Session) -> Optional[str]:
    row = session.execute(
        text("SELECT data_as_of FROM pipeline_runs ORDER BY run_id DESC LIMIT 1")
    ).fetchone()
    if row and row[0] is not None:
        return str(row[0])
    nd_row = session.execute(text("SELECT MAX(date) FROM network_day")).fetchone()
    return str(nd_row[0]) if nd_row and nd_row[0] is not None else None


def incidents_as_of(
    session: Session,
    date_as_of: Optional[str] = None,
) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    """
    Return (resolved_as_of, list_of_incidents) as of `date_as_of`.
    - When `date_as_of` == `data_as_of`: uses stored columns for speed and consistency.
    - When `date_as_of` < `data_as_of`: recomputes members, impact, status (no overlay),
      priority, and strict rank using only data up to `date_as_of`.
    - When `date_as_of` > `data_as_of`: raises 422.
    """
    data_as_of = _get_data_as_of(session)
    if data_as_of is None:
        if date_as_of is not None:
            try:
                date.fromisoformat(date_as_of)
            except ValueError:
                raise HTTPException(status_code=422, detail=f"Invalid date '{date_as_of}'. Expected YYYY-MM-DD.")
        return None, []

    if date_as_of is not None:
        try:
            req_dt = date.fromisoformat(date_as_of)
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Invalid date '{date_as_of}'. Expected YYYY-MM-DD.")
        if req_dt > date.fromisoformat(data_as_of):
            raise HTTPException(
                status_code=422,
                detail=f"Invalid date '{date_as_of}': cannot be after latest data date ({data_as_of}).",
            )
        target_as_of = date_as_of
    else:
        target_as_of = data_as_of

    if target_as_of == data_as_of:
        inc_rows = session.execute(
            text(
                """
                SELECT
                    i.id, i.rank, i.level, i.type, i.scope, i.shared_factor,
                    i.merchants_json, i.merchant_count, i.start_date, i.end_date,
                    i.impact_dzd, i.impact_pct, i.confidence_score, i.actionability,
                    i.priority_score, i.status, i.auto_status, i.recovered_on,
                    i.who_acts, i.first_actions_json, i.cluster_id, i.holiday_related,
                    i.level_before_adjust
                FROM incidents i
                ORDER BY i.rank ASC, i.id ASC
                """
            )
        ).fetchall()

        if not inc_rows:
            return target_as_of, []

        # Aggregate member metadata per incident_id
        mem_rows = session.execute(
            text(
                """
                SELECT incident_id, score, day_type, holiday_window
                FROM anomalies
                WHERE incident_id IS NOT NULL AND is_flagged = 1
                """
            )
        ).fetchall()
        mem_meta: Dict[int, Dict[str, Any]] = {}
        for mr in mem_rows:
            iid = int(mr[0])
            entry = mem_meta.setdefault(
                iid, {"max_score": 0.0, "member_count": 0, "day_types": set(), "holiday_windows": set()}
            )
            entry["max_score"] = max(entry["max_score"], float(mr[1]))
            entry["member_count"] += 1
            if mr[2] is not None:
                entry["day_types"].add(str(mr[2]))
            entry["holiday_windows"].add(bool(mr[3]))

        results: List[Dict[str, Any]] = []
        for r in inc_rows:
            iid = int(r[0])
            s_date = str(r[8])
            e_date = str(r[9])
            dur = (date.fromisoformat(e_date) - date.fromisoformat(s_date)).days + 1
            meta = mem_meta.get(iid, {"max_score": 0.0, "member_count": 0, "day_types": set(), "holiday_windows": set()})
            results.append(
                {
                    "num_id": iid,
                    "id": format_incident_id(iid),
                    "rank": int(r[1]),
                    "level": str(r[2]),
                    "type": str(r[3]),
                    "scope": str(r[4]),
                    "shared_factor": str(r[5]) if r[5] is not None else None,
                    "merchants": json.loads(r[6]),
                    "merchant_count": int(r[7]),
                    "start_date": s_date,
                    "end_date": e_date,
                    "duration_days": dur,
                    "impact_dzd": round_money(r[10]),
                    "impact_pct": float(r[11] or 0.0),
                    "confidence_score": float(r[12]) if r[12] is not None else 0.0,
                    "actionability": float(r[13]) if r[13] is not None else 1.0,
                    "priority_score": round(float(r[14] or 0.0), 6),
                    "status": str(r[15]),
                    "auto_status": str(r[16]),
                    "recovered_on": str(r[17]) if r[17] is not None else None,
                    "who_acts": str(r[18]) if r[18] is not None else None,
                    "first_actions": json.loads(r[19]) if r[19] else [],
                    "cluster_id": int(r[20]) if r[20] is not None else None,
                    "holiday_related": bool(r[21]),
                    "level_before_adjust": str(r[22]) if r[22] is not None else None,
                    "member_count": meta["member_count"],
                    "max_score": meta["max_score"],
                    "day_types": meta["day_types"],
                    "holiday_windows": meta["holiday_windows"],
                }
            )
        return target_as_of, results

    # Replay mode: target_as_of < data_as_of
    inc_rows = session.execute(
        text(
            """
            SELECT
                i.id, i.type, i.scope, i.shared_factor, i.start_date,
                i.who_acts, i.first_actions_json, i.cluster_id, i.holiday_related
            FROM incidents i
            WHERE i.start_date <= :as_of
            """
        ),
        {"as_of": target_as_of},
    ).fetchall()

    if not inc_rows:
        return target_as_of, []

    mem_rows = session.execute(
        text(
            """
            SELECT a.incident_id, a.merchant_id, a.date, a.score, a.level, a.type,
                   a.change_pct, a.impact_dzd, a.confidence_score, a.day_type, a.holiday_window
            FROM anomalies a
            WHERE a.incident_id IS NOT NULL AND a.is_flagged = 1 AND a.date <= :as_of
            ORDER BY a.date ASC, a.id ASC
            """
        ),
        {"as_of": target_as_of},
    ).fetchall()

    members_by_inc: Dict[int, List[Dict[str, Any]]] = {}
    for mr in mem_rows:
        members_by_inc.setdefault(int(mr[0]), []).append(
            {
                "merchant_id": str(mr[1]),
                "date": str(mr[2]),
                "score": float(mr[3]),
                "level": str(mr[4]),
                "type": str(mr[5]),
                "change_pct": float(mr[6]) if mr[6] is not None else None,
                "impact_dzd": float(mr[7] or 0.0),
                "confidence_score": float(mr[8]) if mr[8] is not None else 0.0,
                "day_type": str(mr[9]) if mr[9] is not None else None,
                "holiday_window": bool(mr[10]),
            }
        )

    # Preload daily rows up to target_as_of
    daily_sql_rows = session.execute(
        text(
            """
            SELECT md.merchant_id, md.date, md.txn_count, md.rejection_rate,
                   mde.expected_count, mde.expected_rej_rate
            FROM merchant_day md
            LEFT JOIN merchant_day_expected mde
              ON md.merchant_id = mde.merchant_id AND md.date = mde.date
            WHERE md.date <= :as_of
            """
        ),
        {"as_of": target_as_of},
    ).fetchall()
    daily_rows: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for dr in daily_sql_rows:
        daily_rows.setdefault(str(dr[1]), {})[str(dr[0])] = {
            "txn_count": int(dr[2] or 0),
            "rejection_rate": float(dr[3]) if dr[3] is not None else None,
            "expected_count": float(dr[4]) if dr[4] is not None else None,
            "expected_rej_rate": float(dr[5]) if dr[5] is not None else None,
        }

    status_cfg = _load_config_json(session, "status_rules")
    weights_cfg = _load_config_json(session, "priority_weights")
    weights_cfg["cluster_actionability"] = _load_config_json(
        session, "cluster_actionability"
    )
    cluster_recurrence_weeks = {
        int(row[0]): int(json.loads(row[1]).get("recurrence_weeks", 0))
        for row in session.execute(
            text("SELECT id, stats_json FROM anomaly_clusters")
        ).fetchall()
    }

    drafts: List[Dict[str, Any]] = []
    for r in inc_rows:
        iid = int(r[0])
        mems = members_by_inc.get(iid)
        if not mems:
            continue
        s_date = str(r[4])
        e_date = max(m["date"] for m in mems)
        dur = (date.fromisoformat(e_date) - date.fromisoformat(s_date)).days + 1
        merchants = sorted({m["merchant_id"] for m in mems})
        impact_dzd = round_money(sum(m["impact_dzd"] for m in mems))
        conf_score = round(sum(m["confidence_score"] for m in mems) / len(mems), 4)
        dom_level = max(mems, key=lambda m: LEVEL_ORDER.get(m["level"], 0))["level"]
        direction = anomaly_direction(mems[0]["type"], mems[0]["change_pct"])

        # Operator overlay is NOT applied on past replay dates
        auto_st, rec_on = auto_status_as_of(
            {"end_date": e_date, "direction": direction, "merchants": merchants},
            daily_rows,
            target_as_of,
            status_cfg,
        )

        drafts.append(
            {
                "id": iid,  # numeric for rank_incidents tie-breaking
                "num_id": iid,
                "public_id": format_incident_id(iid),
                "level": dom_level,
                "type": str(r[1]),
                "scope": str(r[2]),
                "shared_factor": str(r[3]) if r[3] is not None else None,
                "merchants": merchants,
                "merchant_count": len(merchants),
                "start_date": s_date,
                "end_date": e_date,
                "duration_days": dur,
                "impact_dzd": impact_dzd,
                "confidence_score": conf_score,
                "status": auto_st,
                "auto_status": auto_st,
                "recovered_on": rec_on,
                "who_acts": str(r[5]) if r[5] is not None else None,
                "first_actions": json.loads(r[6]) if r[6] else [],
                "cluster_id": int(r[7]) if r[7] is not None else None,
                "cluster_recurrence_weeks": cluster_recurrence_weeks.get(
                    int(r[7]), 0
                )
                if r[7] is not None
                else 0,
                "holiday_related": bool(r[8]),
                "member_count": len(mems),
                "max_score": max(m["score"] for m in mems),
                "day_types": {m["day_type"] for m in mems if m["day_type"] is not None},
                "holiday_windows": {m["holiday_window"] for m in mems},
            }
        )

    pct_map = compute_impact_percentiles(drafts)
    for idx, d in enumerate(drafts):
        d["impact_pct"] = pct_map[idx]

    ranked = rank_incidents(drafts, target_as_of, weights_cfg)
    for item in ranked:
        item["id"] = item["public_id"]

    return target_as_of, ranked


def list_incidents(
    session: Session,
    level: Optional[str] = None,
    incident_type: Optional[str] = None,
    status: Optional[str] = None,
    merchant: Optional[str] = None,
    category: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    date_as_of: Optional[str] = None,
    min_score: Optional[float] = None,
    include_low: bool = False,
    active_only: bool = False,
    cluster: Optional[int] = None,
    day_type: Optional[str] = None,
    holiday_window: Optional[bool] = None,
    holiday_related: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    """Filter and paginate incidents as of `date_as_of` while preserving global strict ranks."""
    if level is not None and level not in ALLOWED_LEVELS:
        raise HTTPException(
            status_code=422, detail=f"Invalid level '{level}'. Allowed values: {', '.join(ALLOWED_LEVELS)}."
        )
    if incident_type is not None and incident_type not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=422, detail=f"Invalid type '{incident_type}'. Allowed values: {', '.join(ALLOWED_TYPES)}."
        )
    if status is not None and status not in ALLOWED_STATUSES:
        raise HTTPException(
            status_code=422, detail=f"Invalid status '{status}'. Allowed values: {', '.join(ALLOWED_STATUSES)}."
        )
    if min_score is not None and (min_score < 0.0 or min_score > 1.0):
        raise HTTPException(status_code=422, detail="Invalid min_score: must be between 0 and 1.")

    if date_from is not None:
        try:
            f_dt = date.fromisoformat(date_from)
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Invalid 'from' date '{date_from}'. Expected YYYY-MM-DD.")
    else:
        f_dt = None
    if date_to is not None:
        try:
            t_dt = date.fromisoformat(date_to)
        except ValueError:
            raise HTTPException(status_code=422, detail=f"Invalid 'to' date '{date_to}'. Expected YYYY-MM-DD.")
    else:
        t_dt = None
    if f_dt is not None and t_dt is not None and f_dt > t_dt:
        raise HTTPException(status_code=422, detail=f"Invalid date range: 'from' ({date_from}) must be <= 'to' ({date_to}).")

    resolved_as_of, all_incs = incidents_as_of(session, date_as_of)

    category_merchants: Optional[set[str]] = None
    if category is not None:
        cat_rows = session.execute(
            text("SELECT merchant_id FROM merchants WHERE LOWER(category) = LOWER(:cat)"),
            {"cat": category},
        ).fetchall()
        category_merchants = {str(r[0]) for r in cat_rows}

    # Apply non-level, non-status filters
    base_filtered: List[Dict[str, Any]] = []
    for inc in all_incs:
        if not include_low and inc["level"] == "Low":
            continue
        if incident_type is not None and inc["type"] != incident_type:
            continue
        if merchant is not None and merchant not in inc["merchants"]:
            continue
        if category_merchants is not None:
            shared_match = (
                inc.get("scope") == "category_wide"
                and (inc.get("shared_factor") or "").lower() == category.lower()
            )
            if not shared_match and not any(m in category_merchants for m in inc["merchants"]):
                continue
        if date_from is not None and inc["end_date"] < date_from:
            continue
        if date_to is not None and inc["start_date"] > date_to:
            continue
        if min_score is not None and inc["max_score"] < min_score:
            continue
        if cluster is not None and inc["cluster_id"] != cluster:
            continue
        if day_type is not None and day_type not in inc["day_types"]:
            continue
        if holiday_window is not None and holiday_window not in inc["holiday_windows"]:
            continue
        if holiday_related is not None and inc["holiday_related"] != holiday_related:
            continue
        base_filtered.append(inc)

    # Compute counts over base_filtered (excluding level and status filters themselves)
    by_level = {lvl: 0 for lvl in ALLOWED_LEVELS}
    by_status = {st: 0 for st in ALLOWED_STATUSES}
    for inc in base_filtered:
        if inc["level"] in by_level:
            by_level[inc["level"]] += 1
        if inc["status"] in by_status:
            by_status[inc["status"]] += 1

    # Apply level, status, active_only, and default Dismissed hiding
    final_filtered: List[Dict[str, Any]] = []
    for inc in base_filtered:
        if status != "Dismissed" and inc["status"] == "Dismissed":
            continue
        if level is not None and inc["level"] != level:
            continue
        if status is not None and inc["status"] != status:
            continue
        if active_only and inc["status"] not in ACTIVE_STATUSES:
            continue
        final_filtered.append(inc)

    total = len(final_filtered)
    page_items = final_filtered[offset : offset + limit]

    return {
        "items": page_items,
        "total": total,
        "as_of": resolved_as_of,
        "counts": {
            "by_level": by_level,
            "by_status": by_status,
        },
    }


def get_incident_detail(
    session: Session,
    raw_id: str,
    date_as_of: Optional[str] = None,
) -> Dict[str, Any]:
    """Return full incident detail, member anomalies, stepper, timeline, and priority components."""
    num_id = parse_incident_id(raw_id)
    resolved_as_of, all_incs = incidents_as_of(session, date_as_of)

    inc = next((x for x in all_incs if x["num_id"] == num_id), None)
    if inc is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    weights_cfg = _load_config_json(session, "priority_weights")
    as_of_str = resolved_as_of or inc["end_date"]

    # Member anomalies up to as_of
    mem_rows = session.execute(
        text(
            """
            SELECT a.id, a.merchant_id, m.category, a.date, a.type, a.level,
                   a.score, a.impact_dzd, a.change_pct, a.confidence
            FROM anomalies a
            JOIN merchants m ON a.merchant_id = m.merchant_id
            WHERE a.incident_id = :iid AND a.is_flagged = 1 AND a.date <= :as_of
            ORDER BY a.date ASC, a.id ASC
            """
        ),
        {"iid": num_id, "as_of": as_of_str},
    ).fetchall()

    members = [
        {
            "id": format_anomaly_id(int(r[0])),
            "merchant_id": str(r[1]),
            "category": str(r[2]),
            "date": str(r[3]),
            "type": str(r[4]),
            "level": str(r[5]),
            "score": float(r[6]),
            "impact_dzd": round_money(r[7]),
            "change_pct": float(r[8]) if r[8] is not None else None,
            "confidence": str(r[9]),
        }
        for r in mem_rows
    ]

    # Member merchants details
    m_ids = inc["merchants"]
    merchants_detail: List[Dict[str, Any]] = []
    if m_ids:
        placeholders = ", ".join(f":m{i}" for i in range(len(m_ids)))
        m_params = {f"m{i}": mid for i, mid in enumerate(m_ids)}
        m_rows = session.execute(
            text(
                f"""
                SELECT merchant_id, category, health_score, health_band
                FROM merchants
                WHERE merchant_id IN ({placeholders})
                ORDER BY merchant_id ASC
                """
            ),
            m_params,
        ).fetchall()
        merchants_detail = [
            {
                "id": str(r[0]),
                "category": str(r[1]),
                "health_score": float(r[2]) if r[2] is not None else None,
                "health_band": str(r[3]) if r[3] is not None else None,
            }
            for r in m_rows
        ]

    # Dominant types sorted by frequency desc
    t_counts: Dict[str, int] = {}
    for m in members:
        t_counts[m["type"]] = t_counts.get(m["type"], 0) + 1
    dom_types = sorted(t_counts.keys(), key=lambda t: (-t_counts[t], t))

    data_as_of = _get_data_as_of(session)
    is_replay = data_as_of is not None and as_of_str < data_as_of

    # Timeline: derived detected + recovered + status_events (omitted in replay)
    timeline: List[Dict[str, Any]] = [
        {
            "ts": f"{inc['start_date']} 00:00:00",
            "event_type": "detected",
            "status": "Active",
            "actor": "system",
            "note": None,
        }
    ]
    if inc["recovered_on"]:
        timeline.append(
            {
                "ts": f"{inc['recovered_on']} 00:00:00",
                "event_type": "recovered",
                "status": "Resolved",
                "actor": "system",
                "note": None,
            }
        )
    if not is_replay:
        ev_rows = session.execute(
            text(
                """
                SELECT ts, event_type, status, actor, note
                FROM status_events
                WHERE incident_id = :iid
                ORDER BY ts ASC, id ASC
                """
            ),
            {"iid": num_id},
        ).fetchall()
        for er in ev_rows:
            timeline.append(
                {
                    "ts": str(er[0]),
                    "event_type": str(er[1]),
                    "status": str(er[2]) if er[2] is not None else None,
                    "actor": str(er[3]) if er[3] is not None else None,
                    "note": str(er[4]) if er[4] is not None else None,
                }
            )
    timeline.sort(key=lambda x: x["ts"])

    eff = inc["status"]
    urgency_val = (
        float(weights_cfg["urgency_ended"]) if eff == "Resolved" else float(weights_cfg["urgency_ongoing"])
    )
    time_since_start = (date.fromisoformat(as_of_str) - date.fromisoformat(inc["start_date"])).days + 1
    time_to_recovery = (
        (date.fromisoformat(inc["recovered_on"]) - date.fromisoformat(inc["start_date"])).days
        if inc["recovered_on"]
        else None
    )

    stepper = [
        {"stage": st, "current": (st == eff)}
        for st in ("Active", "Acknowledged", "Recovering", "Resolved")
    ]

    return {
        "rank": inc["rank"],
        "id": inc["id"],
        "level": inc["level"],
        "type": inc["type"],
        "scope": inc["scope"],
        "shared_factor": inc["shared_factor"],
        "merchants": merchants_detail,
        "merchant_count": inc["merchant_count"],
        "start_date": inc["start_date"],
        "end_date": inc["end_date"],
        "duration_days": inc["duration_days"],
        "impact_dzd": inc["impact_dzd"],
        "priority_score": inc["priority_score"],
        "status": eff,
        "who_acts": inc["who_acts"],
        "first_actions": [{"text": a, "done": False} for a in inc["first_actions"]],
        "confidence_score": inc["confidence_score"],
        "cluster_id": inc["cluster_id"],
        "holiday_related": inc["holiday_related"],
        "level_before_adjust": inc.get("level_before_adjust"),
        "member_count": inc["member_count"],
        "members": members,
        "diagnosis": {
            "scope": inc["scope"],
            "shared_factor": inc["shared_factor"],
            "merchant_count": inc["merchant_count"],
            "dominant_types": dom_types,
        },
        "priority_components": {
            "impact_pct": inc["impact_pct"],
            "urgency": urgency_val,
            "confidence": inc["confidence_score"],
            "actionability": inc["actionability"],
            "weights": {
                "impact": float(weights_cfg["impact"]),
                "urgency": float(weights_cfg["urgency"]),
                "confidence": float(weights_cfg["confidence"]),
                "actionability": float(weights_cfg["actionability"]),
            },
        },
        "time_since_start_days": time_since_start,
        "time_to_recovery_days": time_to_recovery,
        "recovered_on": inc["recovered_on"],
        "stepper": stepper,
        "timeline": timeline,
    }


def update_incident_status(
    session: Session,
    raw_id: str,
    new_status: str,
    note: Optional[str] = None,
    actor: Optional[str] = "operator",
    now_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Apply an operator status overlay in one transaction and return updated incident detail."""
    num_id = parse_incident_id(raw_id)

    if new_status in ("Recovering", "Resolved"):
        raise HTTPException(status_code=422, detail="Recovering and Resolved are set automatically and cannot be set by operator")
    if new_status not in ALLOWED_OPERATOR_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid status '{new_status}'. Allowed values: {', '.join(ALLOWED_OPERATOR_STATUSES)}.",
        )
    if new_status == "Dismissed" and (note is None or not note.strip()):
        raise HTTPException(status_code=422, detail="A non-empty note is required when dismissing an incident.")

    row = session.execute(
        text("SELECT auto_status, status FROM incidents WHERE id = :iid"),
        {"iid": num_id},
    ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Incident not found")

    auto_st, cur_st = str(row[0]), str(row[1])
    if cur_st == "Resolved" or auto_st == "Resolved":
        raise HTTPException(status_code=409, detail="Incident is already resolved")

    eff_st = effective_status(auto_st, new_status)
    ts_str = (now_dt or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M:%S")
    clean_actor = actor.strip() if actor and actor.strip() else "operator"
    clean_note = note.strip() if note and note.strip() else None

    try:
        session.execute(
            text(
                """
                INSERT INTO status_events (incident_id, event_type, status, actor, note, ts)
                VALUES (:iid, 'status_change', :st, :actor, :note, :ts)
                """
            ),
            {
                "iid": num_id,
                "st": new_status,
                "actor": clean_actor,
                "note": clean_note,
                "ts": ts_str,
            },
        )
        session.execute(
            text("UPDATE incidents SET status = :eff WHERE id = :iid"),
            {"eff": eff_st, "iid": num_id},
        )
        session.commit()
    except Exception:
        session.rollback()
        raise

    return get_incident_detail(session, raw_id)
