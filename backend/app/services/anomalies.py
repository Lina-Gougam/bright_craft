import json
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CommonFilters
from app.services.calendar import get_holiday_context_for_date
from app.services.common import round_money, round_rate
from app.services.ids import format_anomaly_id, format_incident_id, parse_anomaly_id
from app.services.incident_rules import lookup_playbook

ALLOWED_TYPES = ("sudden_drop", "surge", "rejection_rise", "interruption", "atypical", "gradual_decline")
ALLOWED_LEVELS = ("Critical", "High", "Medium", "Low")
ALLOWED_STATUSES = ("Active", "Acknowledged", "Recovering", "Resolved", "Dismissed")
ALLOWED_SORTS = ("date", "score", "impact", "level")
ALLOWED_ORDERS = ("asc", "desc")


def build_anomalies_filter_where(
    filters: CommonFilters,
    anomaly_type: Optional[str] = None,
    level: Optional[str] = None,
    min_score: Optional[float] = None,
    status: Optional[str] = None,
    cluster: Optional[int] = None,
    day_type: Optional[str] = None,
    holiday_window: Optional[bool] = None,
    holiday_related: Optional[bool] = None,
    include_watch: bool = False,
) -> Tuple[str, Dict[str, Any]]:
    """Validate anomaly filter params and build parameterized WHERE SQL + params."""
    if anomaly_type is not None and anomaly_type not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid type '{anomaly_type}'. Allowed values: {', '.join(ALLOWED_TYPES)}.",
        )
    if level is not None and level not in ALLOWED_LEVELS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid level '{level}'. Allowed values: {', '.join(ALLOWED_LEVELS)}.",
        )
    if min_score is not None and (min_score < 0.0 or min_score > 1.0):
        raise HTTPException(status_code=422, detail="Invalid min_score: must be between 0 and 1.")
    if status is not None and status not in ALLOWED_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid status '{status}'. Allowed values: {', '.join(ALLOWED_STATUSES)}.",
        )

    clauses: List[str] = []
    params: Dict[str, Any] = {}

    if not include_watch:
        clauses.append("a.is_flagged = 1")
    if filters.date_from is not None:
        clauses.append("a.date >= :date_from")
        params["date_from"] = filters.date_from
    if filters.date_to is not None:
        clauses.append("a.date <= :date_to")
        params["date_to"] = filters.date_to
    if filters.merchant is not None:
        clauses.append("a.merchant_id = :merchant")
        params["merchant"] = filters.merchant
    if filters.category is not None:
        clauses.append("m.category = :category")
        params["category"] = filters.category
    if filters.channel is not None:
        clauses.append("a.dominant_channel = :channel")
        params["channel"] = filters.channel
    if anomaly_type is not None:
        clauses.append("a.type = :anomaly_type")
        params["anomaly_type"] = anomaly_type
    if level is not None:
        clauses.append("a.level = :level")
        params["level"] = level
    if min_score is not None:
        clauses.append("a.score >= :min_score")
        params["min_score"] = min_score
    if status is not None:
        clauses.append("COALESCE(i.status, 'Active') = :status")
        params["status"] = status
    if cluster is not None:
        clauses.append("a.cluster_id = :cluster")
        params["cluster"] = cluster
    if day_type is not None:
        clauses.append("a.day_type = :day_type")
        params["day_type"] = day_type
    if holiday_window is not None:
        clauses.append("a.holiday_window = :holiday_window")
        params["holiday_window"] = 1 if holiday_window else 0
    if holiday_related is not None:
        clauses.append("a.holiday_related = :holiday_related")
        params["holiday_related"] = 1 if holiday_related else 0

    where_sql = " AND ".join(clauses) if clauses else "1=1"
    return where_sql, params


def list_anomalies(
    session: Session,
    filters: CommonFilters,
    anomaly_type: Optional[str] = None,
    level: Optional[str] = None,
    min_score: Optional[float] = None,
    status: Optional[str] = None,
    cluster: Optional[int] = None,
    day_type: Optional[str] = None,
    holiday_window: Optional[bool] = None,
    holiday_related: Optional[bool] = None,
    include_watch: bool = False,
    sort: str = "date",
    order: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    """List anomalies with filtering, severity/impact/score/date sorting, and pagination."""
    if sort not in ALLOWED_SORTS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid sort '{sort}'. Allowed values: {', '.join(ALLOWED_SORTS)}.",
        )
    if order not in ALLOWED_ORDERS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid order '{order}'. Allowed values: {', '.join(ALLOWED_ORDERS)}.",
        )

    where_sql, params = build_anomalies_filter_where(
        filters,
        anomaly_type=anomaly_type,
        level=level,
        min_score=min_score,
        status=status,
        cluster=cluster,
        day_type=day_type,
        holiday_window=holiday_window,
        holiday_related=holiday_related,
        include_watch=include_watch,
    )

    direction = "DESC" if order == "desc" else "ASC"
    sort_map = {
        "date": f"a.date {direction}, a.id {direction}",
        "score": f"a.score {direction}, a.id ASC",
        "impact": f"a.impact_dzd {direction}, a.id ASC",
        "level": (
            f"CASE a.level WHEN 'Critical' THEN 4 WHEN 'High' THEN 3 "
            f"WHEN 'Medium' THEN 2 WHEN 'Low' THEN 1 ELSE 0 END {direction}, a.score DESC, a.id ASC"
        ),
    }
    order_sql = sort_map[sort]

    total = int(
        session.execute(
            text(
                f"""
                SELECT COUNT(*)
                FROM anomalies a
                JOIN merchants m ON a.merchant_id = m.merchant_id
                LEFT JOIN incidents i ON a.incident_id = i.id
                WHERE {where_sql}
                """
            ),
            params,
        ).scalar()
        or 0
    )

    rows = session.execute(
        text(
            f"""
            SELECT
                a.id, a.merchant_id, m.category, a.date, a.type, a.level, a.score,
                a.indicator, a.observed, a.expected, a.change_pct, a.impact_dzd,
                a.impact_txn, a.confidence, a.is_flagged, a.incident_id,
                COALESCE(i.status, 'Active') AS eff_status,
                a.cluster_id, a.day_type, a.holiday_window
            FROM anomalies a
            JOIN merchants m ON a.merchant_id = m.merchant_id
            LEFT JOIN incidents i ON a.incident_id = i.id
            WHERE {where_sql}
            ORDER BY {order_sql}
            LIMIT :limit OFFSET :offset
            """
        ),
        {**params, "limit": limit, "offset": offset},
    ).fetchall()

    items: List[Dict[str, Any]] = []
    for r in rows:
        items.append(
            {
                "id": format_anomaly_id(int(r[0])),
                "merchant_id": str(r[1]),
                "category": str(r[2]),
                "date": str(r[3]),
                "type": str(r[4]),
                "level": str(r[5]),
                "score": float(r[6]),
                "indicator": str(r[7]) if r[7] is not None else None,
                "observed": float(r[8]) if r[8] is not None else None,
                "expected": float(r[9]) if r[9] is not None else None,
                "change_pct": float(r[10]) if r[10] is not None else None,
                "impact_dzd": round_money(r[11]),
                "impact_txn": int(r[12] or 0),
                "confidence": str(r[13]),
                "is_flagged": bool(r[14]),
                "incident_id": format_incident_id(int(r[15])) if r[15] is not None else None,
                "status": str(r[16]) if r[16] is not None else "Active",
                "cluster_id": int(r[17]) if r[17] is not None else None,
                "day_type": str(r[18]) if r[18] is not None else None,
                "holiday_window": bool(r[19]),
            }
        )

    return {"items": items, "total": total}


def get_anomaly_detail(session: Session, raw_id: str) -> Dict[str, Any]:
    """Return full anomaly detail including merchant info, factors, playbook, and holiday context."""
    a_id = parse_anomaly_id(raw_id)

    row = session.execute(
        text(
            """
            SELECT
                a.id, a.merchant_id, m.category, m.is_new,
                a.date, a.type, a.detector_type, a.level, a.score,
                a.indicator, a.observed, a.expected, a.ratio, a.change_pct,
                a.impact_dzd, a.impact_txn, a.impact_method,
                a.confidence, a.confidence_score, a.factors_json, a.explanation,
                a.episode_start, a.duration_days, a.incident_id,
                COALESCE(i.status, 'Active') AS eff_status,
                i.who_acts, i.first_actions_json, a.recommended_action,
                a.holiday_window, c.holiday_name, c.holiday_distance, a.holiday_related,
                a.cluster_id, cl.name, cl.size, cl.share, cl.holiday_lift, cl.stats_json,
                a.peer_share_deviating, a.dominant_channel, a.level_before_adjust
            FROM anomalies a
            JOIN merchants m ON a.merchant_id = m.merchant_id
            LEFT JOIN incidents i ON a.incident_id = i.id
            LEFT JOIN calendar c ON a.date = c.date
            LEFT JOIN anomaly_clusters cl ON a.cluster_id = cl.id
            WHERE a.id = :a_id
            """
        ),
        {"a_id": a_id},
    ).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Anomaly not found")

    factors = json.loads(row[19]) if row[19] is not None else None
    cluster_stats = json.loads(row[37]) if row[37] is not None else {}

    who_acts = str(row[25]) if row[25] is not None else None
    first_actions: List[str] = json.loads(row[26]) if row[26] is not None else []
    if row[23] is None or who_acts is None:
        pb_row = session.execute(
            text("SELECT value FROM config WHERE key = 'playbook'")
        ).fetchone()
        playbook_cfg = json.loads(pb_row[0]) if pb_row and pb_row[0] else {}
        who_acts, first_actions, _ = lookup_playbook(
            "single", str(row[5]), bool(row[31]), playbook_cfg
        )

    rec_action = (
        str(row[27])
        if row[27] is not None
        else (first_actions[0] if first_actions else None)
    )

    hol_ctx = get_holiday_context_for_date(session, str(row[4]))
    hol_name = (
        str(row[29])
        if row[29] is not None
        else (hol_ctx["name"] if hol_ctx is not None else None)
    )
    hol_distance = (
        int(row[30])
        if row[30] is not None
        else (hol_ctx["distance"] if hol_ctx is not None else None)
    )

    return {
        "id": format_anomaly_id(int(row[0])),
        "merchant": {
            "id": str(row[1]),
            "category": str(row[2]),
            "is_new": bool(row[3]),
        },
        "date": str(row[4]),
        "type": str(row[5]),
        "detector_type": str(row[6]) if row[6] is not None else None,
        "level": str(row[7]),
        "level_before_adjust": str(row[40]) if row[40] is not None else None,
        "score": float(row[8]),
        "indicator": str(row[9]) if row[9] is not None else None,
        "observed": float(row[10]) if row[10] is not None else None,
        "expected": float(row[11]) if row[11] is not None else None,
        "ratio": float(row[12]) if row[12] is not None else None,
        "change_pct": float(row[13]) if row[13] is not None else None,
        "impact_dzd": round_money(row[14]),
        "impact_txn": int(row[15] or 0),
        "impact_method": str(row[16]) if row[16] is not None else None,
        "confidence": str(row[17]),
        "confidence_score": float(row[18]) if row[18] is not None else None,
        "factors": factors,
        "explanation": str(row[20]),
        "episode_start": str(row[21]) if row[21] is not None else None,
        "duration_days": int(row[22]) if row[22] is not None else None,
        "incident_id": format_incident_id(int(row[23])) if row[23] is not None else None,
        "status": str(row[24]),
        "who_acts": who_acts,
        "first_actions": first_actions,
        "recommended_action": rec_action,
        "holiday": {
            "in_window": bool(row[28]),
            "name": hol_name,
            "distance": hol_distance,
            # Stays False until the holiday-effect step exists
            "related": bool(row[31]),
        },
        "cluster": (
            {
                "id": int(row[32]),
                "name": str(row[33]),
                "size": int(row[34]),
                "share": float(row[35]) if row[35] is not None else 0.0,
                "holiday_lift": float(row[36]) if row[36] is not None else None,
                "silhouette": cluster_stats.get("silhouette"),
                "ari": cluster_stats.get("ari"),
                "low_quality": bool(cluster_stats.get("low_quality", True)),
                "small_cluster": bool(cluster_stats.get("small_cluster", False)),
                "is_outlier": int(row[0])
                in cluster_stats.get("outlier_anomaly_ids", []),
            }
            if row[32] is not None
            else None
        ),
        "peer_share_deviating": float(row[38]) if row[38] is not None else None,
        "dominant_channel": str(row[39]) if row[39] is not None else None,
    }


def get_anomaly_evidence(session: Session, raw_id: str) -> Dict[str, Any]:
    """Return aggregated evidence drawer data for an anomaly (no raw transactions or card columns)."""
    a_id = parse_anomaly_id(raw_id)

    row = session.execute(
        text(
            """
            SELECT
                a.id, a.merchant_id, a.date, a.type, a.episode_start,
                a.impact_dzd, a.impact_method,
                m.first_seen, m.category,
                md.txn_count, md.success_count, md.rejected_count, md.cancelled_count,
                md.total_amount, md.success_amount, md.rejection_rate,
                mde.expected_count, mde.expected_amount, mde.expected_rej_rate
            FROM anomalies a
            JOIN merchants m ON a.merchant_id = m.merchant_id
            LEFT JOIN merchant_day md ON a.merchant_id = md.merchant_id AND a.date = md.date
            LEFT JOIN merchant_day_expected mde ON a.merchant_id = mde.merchant_id AND a.date = mde.date
            WHERE a.id = :a_id
            """
        ),
        {"a_id": a_id},
    ).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Anomaly not found")

    m_id = str(row[1])
    a_date = str(row[2])
    a_type = str(row[3])
    ep_start = str(row[4]) if row[4] is not None else None
    first_seen = str(row[7])
    category = str(row[8])

    obs_from = ep_start if (a_type == "gradual_decline" and ep_start) else a_date
    if first_seen < a_date:
        base_from: Optional[str] = first_seen
        base_to: Optional[str] = (date.fromisoformat(a_date) - timedelta(days=1)).isoformat()
    else:
        base_from = None
        base_to = None

    base_row = session.execute(
        text(
            """
            SELECT
                COUNT(CASE WHEN txn_count > 0 THEN 1 END) AS active_days,
                COALESCE(SUM(txn_count), 0) AS total_txns
            FROM merchant_day
            WHERE merchant_id = :m_id AND date < :a_date
            """
        ),
        {"m_id": m_id, "a_date": a_date},
    ).fetchone()
    base_active_days = int(base_row[0] or 0) if base_row else 0
    base_txns = int(base_row[1] or 0) if base_row else 0

    obs_txns_used = int(
        session.execute(
            text(
                "SELECT COUNT(*) FROM transactions_clean WHERE merchant_id = :m_id AND date = :a_date"
            ),
            {"m_id": m_id, "a_date": a_date},
        ).scalar()
        or 0
    )

    txn_count = int(row[9] or 0)
    success_count = int(row[10] or 0)
    rejected_count = int(row[11] or 0)
    cancelled_count = int(row[12] or 0)
    total_amount = round_money(row[13])
    success_amount = round_money(row[14])
    mean_ticket = round_money(success_amount / success_count) if success_count > 0 else None

    ch_rows = session.execute(
        text(
            """
            SELECT channel, txn_count, rejected_count, amount
            FROM merchant_channel_day
            WHERE merchant_id = :m_id AND date = :a_date
            ORDER BY txn_count DESC, channel ASC
            """
        ),
        {"m_id": m_id, "a_date": a_date},
    ).fetchall()
    total_ch_txns = sum(int(c[1] or 0) for c in ch_rows)
    channels = [
        {
            "channel": str(c[0]),
            "txn_count": int(c[1] or 0),
            "rejected_count": int(c[2] or 0),
            "amount": round_money(c[3]),
            "share_of_count": round_rate(int(c[1] or 0) / total_ch_txns) if total_ch_txns > 0 else 0.0,
        }
        for c in ch_rows
    ]

    peers_active = int(
        session.execute(
            text(
                """
                SELECT COUNT(DISTINCT md.merchant_id)
                FROM merchant_day md
                JOIN merchants m ON md.merchant_id = m.merchant_id
                WHERE m.category = :cat AND md.date = :a_date AND md.txn_count > 0 AND md.merchant_id != :m_id
                """
            ),
            {"cat": category, "a_date": a_date, "m_id": m_id},
        ).scalar()
        or 0
    )
    peers_flagged = int(
        session.execute(
            text(
                """
                SELECT COUNT(DISTINCT a.merchant_id)
                FROM anomalies a
                JOIN merchants m ON a.merchant_id = m.merchant_id
                WHERE m.category = :cat AND a.date = :a_date AND a.is_flagged = 1 AND a.merchant_id != :m_id
                """
            ),
            {"cat": category, "a_date": a_date, "m_id": m_id},
        ).scalar()
        or 0
    )

    return {
        "windows": {
            "observed": {"from": obs_from, "to": a_date},
            "baseline": {
                "from": base_from,
                "to": base_to,
                "kind": "expanding_history",
                "note": "The AI baseline is an expanding median of all earlier active days up to the day before the anomaly.",
            },
        },
        "counts": {
            "txn_count": txn_count,
            "success_count": success_count,
            "rejected_count": rejected_count,
            "cancelled_count": cancelled_count,
            "expected_count": float(row[16]) if row[16] is not None else None,
            "baseline_active_days": base_active_days,
            "transactions_used_observed": obs_txns_used,
            "transactions_used_baseline": base_txns,
        },
        "amounts": {
            "total_amount": total_amount,
            "success_amount": success_amount,
            "expected_amount": round_money(row[17]) if row[17] is not None else None,
            "impact_dzd": round_money(row[5]),
            "impact_method": str(row[6]) if row[6] is not None else None,
            "mean_ticket": mean_ticket,
        },
        "rates": {
            "rejection_rate": round_rate(row[15]) if row[15] is not None else None,
            "expected_rej_rate": round_rate(row[18]) if row[18] is not None else None,
        },
        "channels": channels,
        "peers": {
            "category": category,
            "merchants_active_that_day": peers_active,
            "merchants_flagged_that_day": peers_flagged,
        },
    }
