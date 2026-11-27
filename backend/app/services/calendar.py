from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.common import round_money


def get_holiday_context_for_date(session: Session, target_date: str) -> Optional[Dict[str, Any]]:
    """Return {in_window, name, distance} for target_date, or None when not near any holiday."""
    row = session.execute(
        text(
            """
            SELECT holiday_window, holiday_name, holiday_distance
            FROM calendar
            WHERE date = :d
            """
        ),
        {"d": target_date},
    ).fetchone()
    if not row:
        return None

    in_window = bool(row[0])
    name = str(row[1]) if row[1] is not None else None
    distance = int(row[2]) if row[2] is not None else None

    if not in_window and distance is None and name is None:
        return None

    # Resolve nearest holiday name when target_date is in window/distance but not the holiday itself
    if name is None and distance is not None:
        nearest_date = (date.fromisoformat(target_date) - timedelta(days=distance)).isoformat()
        h_row = session.execute(
            text("SELECT holiday_name FROM calendar WHERE date = :hd AND is_holiday = 1"),
            {"hd": nearest_date},
        ).fetchone()
        if h_row and h_row[0] is not None:
            name = str(h_row[0])

    return {
        "in_window": in_window,
        "name": name,
        "distance": distance,
    }


def get_calendar_days(
    session: Session,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    """Return calendar days with holiday context and flagged anomaly counts/impact."""
    clauses: List[str] = []
    params: Dict[str, Any] = {}
    if date_from is not None:
        clauses.append("c.date >= :date_from")
        params["date_from"] = date_from
    if date_to is not None:
        clauses.append("c.date <= :date_to")
        params["date_to"] = date_to

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = session.execute(
        text(
            f"""
            SELECT
                c.date,
                c.day_type,
                c.holiday_name,
                c.holiday_window,
                COUNT(a.id) AS anomaly_count,
                COALESCE(SUM(a.impact_dzd), 0.0) AS impact_dzd
            FROM calendar c
            LEFT JOIN anomalies a
                ON a.date = c.date AND a.is_flagged = 1
            {where_sql}
            GROUP BY c.date, c.day_type, c.holiday_name, c.holiday_window
            ORDER BY c.date ASC
            """
        ),
        params,
    ).fetchall()

    days = [
        {
            "date": str(r[0]),
            "day_type": str(r[1]),
            "holiday_name": str(r[2]) if r[2] is not None else None,
            "holiday_window": bool(r[3]),
            "anomaly_count": int(r[4] or 0),
            "impact_dzd": round_money(r[5]),
        }
        for r in rows
    ]
    return {"days": days, "total": len(days)}


def get_holiday_effect(
    session: Session,
    scope: str = "network",
    merchant_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Return weekday-matched holiday_effect row for network or a specific merchant."""
    if scope not in ("network", "merchant"):
        raise HTTPException(
            status_code=422,
            detail=f"Invalid scope '{scope}'. Allowed values: network, merchant.",
        )

    if scope == "network":
        if merchant_id is not None:
            raise HTTPException(
                status_code=422,
                detail="Parameter 'id' must not be provided when scope='network'.",
            )
        row = session.execute(
            text(
                """
                SELECT scope, merchant_id, effect, normal_median, holiday_median,
                       anomaly_rate_normal, anomaly_rate_holiday, amplification,
                       data_source, note
                FROM holiday_effect
                WHERE scope = 'network' AND merchant_id IS NULL
                """
            )
        ).fetchone()
        if not row:
            return {
                "scope": "network",
                "merchant_id": None,
                "effect": None,
                "normal_median": None,
                "holiday_median": None,
                "anomaly_rate_normal": None,
                "anomaly_rate_holiday": None,
                "amplification": None,
                "data_source": None,
                "note": "No holiday effect data loaded yet.",
            }
    else:
        if merchant_id is None or not merchant_id.strip():
            raise HTTPException(
                status_code=422,
                detail="Parameter 'id' is required when scope='merchant'.",
            )
        m_exists = session.execute(
            text("SELECT 1 FROM merchants WHERE merchant_id = :mid"),
            {"mid": merchant_id},
        ).fetchone()
        if not m_exists:
            raise HTTPException(status_code=404, detail=f"Merchant '{merchant_id}' not found.")
        row = session.execute(
            text(
                """
                SELECT scope, merchant_id, effect, normal_median, holiday_median,
                       anomaly_rate_normal, anomaly_rate_holiday, amplification,
                       data_source, note
                FROM holiday_effect
                WHERE scope = 'merchant' AND merchant_id = :mid
                """
            ),
            {"mid": merchant_id},
        ).fetchone()
        if not row:
            return {
                "scope": "merchant",
                "merchant_id": merchant_id,
                "effect": None,
                "normal_median": None,
                "holiday_median": None,
                "anomaly_rate_normal": None,
                "anomaly_rate_holiday": None,
                "amplification": None,
                "data_source": None,
                "note": "No holiday effect data loaded for this merchant yet.",
            }

    return {
        "scope": str(row[0]),
        "merchant_id": str(row[1]) if row[1] is not None else None,
        "effect": float(row[2]) if row[2] is not None else None,
        "normal_median": float(row[3]) if row[3] is not None else None,
        "holiday_median": float(row[4]) if row[4] is not None else None,
        "anomaly_rate_normal": float(row[5]) if row[5] is not None else None,
        "anomaly_rate_holiday": float(row[6]) if row[6] is not None else None,
        "amplification": float(row[7]) if row[7] is not None else None,
        "data_source": str(row[8]) if row[8] is not None else None,
        "note": str(row[9]) if row[9] is not None else None,
    }
