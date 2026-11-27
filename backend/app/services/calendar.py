from datetime import date, timedelta
from typing import Any, Dict, List, Optional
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
