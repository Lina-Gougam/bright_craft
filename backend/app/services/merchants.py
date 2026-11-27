from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.services.common import round_money, round_rate, safe_rate
from app.services.ids import format_anomaly_id, format_incident_id

ALLOWED_SORTS = ("id", "health", "volume", "anomalies")
ALLOWED_ORDERS = ("asc", "desc")
ALLOWED_METRICS = ("count", "amount", "rejection_rate")


def list_merchants(
    session: Session,
    search: Optional[str] = None,
    category: Optional[str] = None,
    sort: str = "id",
    order: str = "asc",
) -> Dict[str, Any]:
    """List merchants with search, category filter, and whitelisted sorting (NULL health last)."""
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

    clauses: List[str] = []
    params: Dict[str, Any] = {}
    if search is not None and search.strip():
        clauses.append("LOWER(m.merchant_id) LIKE :search")
        params["search"] = f"%{search.strip().lower()}%"
    if category is not None:
        clauses.append("m.category = :category")
        params["category"] = category

    where_sql = " AND ".join(clauses) if clauses else "1=1"
    direction = "DESC" if order == "desc" else "ASC"

    if sort == "id":
        order_sql = f"m.merchant_id {direction}"
    elif sort == "health":
        order_sql = (
            f"CASE WHEN m.health_score IS NULL THEN 1 ELSE 0 END ASC, "
            f"m.health_score {direction}, m.merchant_id ASC"
        )
    elif sort == "volume":
        order_sql = f"txn_count_total {direction}, m.merchant_id ASC"
    else:  # sort == "anomalies"
        order_sql = f"active_anomalies {direction}, m.merchant_id ASC"

    sql = text(
        f"""
        SELECT
            m.merchant_id,
            m.category,
            m.first_seen,
            m.active_days,
            m.is_new,
            m.health_score,
            m.health_band,
            COALESCE(aa.active_cnt, 0) AS active_anomalies,
            COALESCE(md.txn_total, 0) AS txn_count_total
        FROM merchants m
        LEFT JOIN (
            SELECT merchant_id, SUM(txn_count) AS txn_total
            FROM merchant_day
            GROUP BY merchant_id
        ) md ON m.merchant_id = md.merchant_id
        LEFT JOIN (
            SELECT a.merchant_id, COUNT(*) AS active_cnt
            FROM anomalies a
            LEFT JOIN incidents i ON a.incident_id = i.id
            WHERE a.is_flagged = 1
              AND (a.incident_id IS NULL OR i.status IN ('Active', 'Acknowledged', 'Recovering'))
            GROUP BY a.merchant_id
        ) aa ON m.merchant_id = aa.merchant_id
        WHERE {where_sql}
        ORDER BY {order_sql}
        """
    )

    rows = session.execute(sql, params).fetchall()
    items: List[Dict[str, Any]] = []
    for r in rows:
        items.append(
            {
                "id": str(r[0]),
                "category": str(r[1]),
                "first_seen": str(r[2]),
                "active_days": int(r[3] or 0),
                "is_new": bool(r[4]),
                "health": {
                    "score": float(r[5]) if r[5] is not None else None,
                    "band": str(r[6]) if r[6] is not None else None,
                },
                "active_anomalies": int(r[7] or 0),
                "txn_count_total": int(r[8] or 0),
            }
        )

    return {"items": items, "total": len(items)}


def _validate_date(value: Optional[str], name: str) -> Optional[date]:
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid '{name}' date format '{value}'. Expected YYYY-MM-DD.",
        )


def get_merchant_detail(
    session: Session,
    merchant_id: str,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    """Return full merchant profile, KPIs (default last 7 days), 7-day weekday profile, and channels."""
    parsed_from = _validate_date(date_from, "from")
    parsed_to = _validate_date(date_to, "to")
    if parsed_from is not None and parsed_to is not None and parsed_from > parsed_to:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid date range: 'from' ({date_from}) must be <= 'to' ({date_to}).",
        )

    m_row = session.execute(
        text(
            """
            SELECT merchant_id, category, first_seen, last_seen, active_days,
                   is_new, in_train, health_score, health_band
            FROM merchants
            WHERE merchant_id = :merchant_id
            """
        ),
        {"merchant_id": merchant_id},
    ).fetchone()

    if not m_row:
        raise HTTPException(status_code=404, detail="Merchant not found")

    profile = {
        "id": str(m_row[0]),
        "category": str(m_row[1]),
        "first_seen": str(m_row[2]),
        "last_seen": str(m_row[3]),
        "active_days": int(m_row[4] or 0),
        "is_new": bool(m_row[5]),
        "in_train": bool(m_row[6]),
    }
    health = {
        "score": float(m_row[7]) if m_row[7] is not None else None,
        "band": str(m_row[8]) if m_row[8] is not None else None,
    }

    # Determine KPI date range (default: last 7 days ending at data_as_of)
    kpi_clauses = ["merchant_id = :merchant_id"]
    kpi_params: Dict[str, Any] = {"merchant_id": merchant_id}

    if date_from is None and date_to is None:
        run_row = session.execute(
            text("SELECT data_as_of FROM pipeline_runs ORDER BY run_id DESC LIMIT 1")
        ).fetchone()
        end_str = str(run_row[0]) if run_row and run_row[0] is not None else profile["last_seen"]
        end_dt = date.fromisoformat(end_str)
        start_dt = end_dt - timedelta(days=6)
        kpi_clauses.append("date >= :kpi_from")
        kpi_clauses.append("date <= :kpi_to")
        kpi_params["kpi_from"] = start_dt.isoformat()
        kpi_params["kpi_to"] = end_dt.isoformat()
    else:
        if date_from is not None:
            kpi_clauses.append("date >= :kpi_from")
            kpi_params["kpi_from"] = date_from
        if date_to is not None:
            kpi_clauses.append("date <= :kpi_to")
            kpi_params["kpi_to"] = date_to

    kpi_row = session.execute(
        text(
            f"""
            SELECT
                COALESCE(SUM(txn_count), 0),
                COALESCE(SUM(total_amount), 0.0),
                COALESCE(SUM(rejected_count), 0),
                MIN(date),
                MAX(date)
            FROM merchant_day
            WHERE {" AND ".join(kpi_clauses)}
            """
        ),
        kpi_params,
    ).fetchone()

    kpi_cnt = int(kpi_row[0] or 0) if kpi_row else 0
    kpi_amt = round_money(kpi_row[1]) if kpi_row else 0.0
    kpi_rej = int(kpi_row[2] or 0) if kpi_row else 0
    kpis = {
        "count": kpi_cnt,
        "amount": kpi_amt,
        "rejection_rate": safe_rate(kpi_rej, kpi_cnt),
        "vs_usual": {"count": None, "amount": None, "rejection_rate": None},
        "period": {
            "from": str(kpi_row[3]) if kpi_row and kpi_row[3] is not None else None,
            "to": str(kpi_row[4]) if kpi_row and kpi_row[4] is not None else None,
        },
    }

    # Weekday profile: all non-zero days of the merchant, always 7 items (0=Monday..6=Sunday)
    wd_rows = session.execute(
        text(
            """
            SELECT
                weekday,
                AVG(txn_count) AS avg_cnt,
                AVG(total_amount) AS avg_amt,
                SUM(rejected_count) AS sum_rej,
                SUM(txn_count) AS sum_cnt,
                COUNT(*) AS n_days
            FROM merchant_day
            WHERE merchant_id = :merchant_id AND zero_day = 0 AND txn_count > 0
            GROUP BY weekday
            """
        ),
        {"merchant_id": merchant_id},
    ).fetchall()
    wd_map = {
        int(r[0]): {
            "avg_count": round(float(r[1]), 2),
            "avg_amount": round_money(r[2]),
            "avg_rejection_rate": safe_rate(r[3], r[4]),
            "n_days": int(r[5]),
        }
        for r in wd_rows
    }

    weekday_profile: List[Dict[str, Any]] = []
    for wd in range(7):
        if wd in wd_map:
            weekday_profile.append({"weekday": wd, **wd_map[wd]})
        else:
            weekday_profile.append(
                {
                    "weekday": wd,
                    "avg_count": None,
                    "avg_amount": None,
                    "avg_rejection_rate": None,
                    "n_days": 0,
                }
            )

    # Channel breakdown
    ch_rows = session.execute(
        text(
            """
            SELECT
                channel,
                COALESCE(SUM(txn_count), 0) AS cnt,
                COALESCE(SUM(amount), 0.0) AS amt,
                COALESCE(SUM(rejected_count), 0) AS rej
            FROM merchant_channel_day
            WHERE merchant_id = :merchant_id
            GROUP BY channel
            ORDER BY cnt DESC, channel ASC
            """
        ),
        {"merchant_id": merchant_id},
    ).fetchall()

    total_ch_cnt = sum(int(r[1] or 0) for r in ch_rows)
    channels: List[Dict[str, Any]] = []
    for r in ch_rows:
        cnt = int(r[1] or 0)
        amt = round_money(r[2])
        rej = int(r[3] or 0)
        share = round_rate(cnt / total_ch_cnt) if total_ch_cnt > 0 else 0.0
        channels.append(
            {
                "channel": str(r[0]),
                "count": cnt,
                "amount": amt,
                "rejection_rate": safe_rate(rej, cnt),
                "share": share if share is not None else 0.0,
            }
        )

    an_hist_rows = session.execute(
        text(
            """
            SELECT a.id, a.date, a.type, a.level, a.score, a.impact_dzd, a.incident_id,
                   COALESCE(i.status, 'Active') AS eff_status
            FROM anomalies a
            LEFT JOIN incidents i ON a.incident_id = i.id
            WHERE a.merchant_id = :merchant_id AND a.is_flagged = 1
            ORDER BY a.date DESC, a.id DESC
            LIMIT 20
            """
        ),
        {"merchant_id": merchant_id},
    ).fetchall()
    recent_anomalies = [
        {
            "id": format_anomaly_id(int(r[0])),
            "date": str(r[1]),
            "type": str(r[2]),
            "level": str(r[3]),
            "score": float(r[4]),
            "impact_dzd": round_money(r[5]),
            "incident_id": format_incident_id(int(r[6])) if r[6] is not None else None,
            "status": str(r[7]) if r[7] is not None else "Active",
        }
        for r in an_hist_rows
    ]

    return {
        "profile": profile,
        "health": health,
        "kpis": kpis,
        "weekday_profile": weekday_profile,
        "channels": channels,
        # TODO: fill segment when merchant_segments is loaded
        "segment": None,
        "anomalies": recent_anomalies,
    }


def get_merchant_series(
    session: Session,
    merchant_id: str,
    metric: str = "count",
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    """Return daily series for a single merchant with aligned expected/lower/upper arrays."""
    if metric not in ALLOWED_METRICS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid metric '{metric}'. Allowed values: {', '.join(ALLOWED_METRICS)}.",
        )
    parsed_from = _validate_date(date_from, "from")
    parsed_to = _validate_date(date_to, "to")
    if parsed_from is not None and parsed_to is not None and parsed_from > parsed_to:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid date range: 'from' ({date_from}) must be <= 'to' ({date_to}).",
        )

    exists = session.execute(
        text("SELECT 1 FROM merchants WHERE merchant_id = :merchant_id"),
        {"merchant_id": merchant_id},
    ).fetchone()
    if not exists:
        raise HTTPException(status_code=404, detail="Merchant not found")

    clauses = ["md.merchant_id = :merchant_id"]
    params: Dict[str, Any] = {"merchant_id": merchant_id}
    if date_from is not None:
        clauses.append("md.date >= :date_from")
        params["date_from"] = date_from
    if date_to is not None:
        clauses.append("md.date <= :date_to")
        params["date_to"] = date_to

    where_sql = " AND ".join(clauses)
    rows = session.execute(
        text(
            f"""
            SELECT md.date, md.txn_count, md.total_amount, md.rejected_count,
                   mde.expected_count, mde.expected_amount, mde.expected_rej_rate,
                   mds.lower_count, mds.upper_count
            FROM merchant_day md
            LEFT JOIN merchant_day_expected mde
              ON md.merchant_id = mde.merchant_id AND md.date = mde.date
            LEFT JOIN merchant_day_scores mds
              ON md.merchant_id = mds.merchant_id AND md.date = mds.date
            WHERE {where_sql}
            ORDER BY md.date ASC
            """
        ),
        params,
    ).fetchall()

    points: List[Dict[str, Any]] = []
    expected: List[Optional[float]] = []
    lower: List[Optional[float]] = []
    upper: List[Optional[float]] = []
    for r in rows:
        d = str(r[0])
        cnt = int(r[1] or 0)
        amt = float(r[2] or 0.0)
        rej = int(r[3] or 0)
        if metric == "count":
            val: Optional[float] = cnt
            exp_val: Optional[float] = round(float(r[4]), 2) if r[4] is not None else None
            low_val: Optional[float] = round(float(r[7]), 2) if r[7] is not None else None
            upp_val: Optional[float] = round(float(r[8]), 2) if r[8] is not None else None
        elif metric == "amount":
            val = round_money(amt)
            exp_val = round_money(r[5]) if r[5] is not None else None
            low_val = None
            upp_val = None
        else:
            val = safe_rate(rej, cnt)
            exp_val = round_rate(r[6]) if r[6] is not None else None
            low_val = None
            upp_val = None
        points.append({"date": d, "value": val})
        expected.append(exp_val)
        lower.append(low_val)
        upper.append(upp_val)

    an_clauses = ["merchant_id = :merchant_id"]
    if date_from is not None:
        an_clauses.append("date >= :date_from")
    if date_to is not None:
        an_clauses.append("date <= :date_to")

    an_rows = session.execute(
        text(
            f"""
            SELECT date, id, level, score
            FROM anomalies
            WHERE {" AND ".join(an_clauses)} AND is_flagged = 1
            ORDER BY date ASC
            """
        ),
        params,
    ).fetchall()
    anomalies = [
        {
            "date": str(r[0]),
            "anomaly_id": format_anomaly_id(int(r[1])),
            "level": str(r[2]),
            "score": float(r[3]),
        }
        for r in an_rows
    ]

    return {
        "merchant_id": merchant_id,
        "metric": metric,
        "points": points,
        "expected": expected,
        "lower": lower,
        "upper": upper,
        "anomalies": anomalies,
    }
