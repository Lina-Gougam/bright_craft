from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.api.deps import CommonFilters
from app.services.ids import format_anomaly_id
from app.services.common import (
    build_anomalies_where,
    build_merchant_channel_day_where,
    build_merchant_day_where,
    build_transactions_where,
    date_spine,
    round_money,
    round_rate,
    safe_rate,
)

ALLOWED_METRICS = ("count", "amount", "rejection_rate")
ALLOWED_GRANULARITIES = ("day", "hour")
ALLOWED_BREAKDOWN_BY = ("channel", "category", "merchant")


def get_kpis(session: Session, filters: CommonFilters) -> Dict[str, Any]:
    """Compute aggregate KPIs respecting CommonFilters, switching source when channel is set."""
    if filters.channel is not None:
        where_sql, params = build_merchant_channel_day_where(filters)
        sql = text(
            f"""
            SELECT
                COALESCE(SUM(mcd.txn_count), 0) AS total_cnt,
                COALESCE(SUM(mcd.amount), 0.0) AS total_amt,
                COALESCE(SUM(mcd.rejected_count), 0) AS rej_cnt,
                MIN(mcd.date) AS min_date,
                MAX(mcd.date) AS max_date
            FROM merchant_channel_day mcd
            JOIN merchants m ON mcd.merchant_id = m.merchant_id
            WHERE {where_sql}
            """
        )
        row = session.execute(sql, params).fetchone()
        count = int(row[0] or 0) if row else 0
        amount = round_money(row[1]) if row else 0.0
        success_amount = None
        rej_cnt = int(row[2] or 0) if row else 0
        min_date = str(row[3]) if row and row[3] is not None else None
        max_date = str(row[4]) if row and row[4] is not None else None
    else:
        where_sql, params = build_merchant_day_where(filters)
        sql = text(
            f"""
            SELECT
                COALESCE(SUM(md.txn_count), 0) AS total_cnt,
                COALESCE(SUM(md.total_amount), 0.0) AS total_amt,
                COALESCE(SUM(md.success_amount), 0.0) AS succ_amt,
                COALESCE(SUM(md.rejected_count), 0) AS rej_cnt,
                MIN(md.date) AS min_date,
                MAX(md.date) AS max_date,
                SUM(CASE WHEN mde.expected_count IS NOT NULL THEN md.txn_count ELSE 0 END) AS vs_cnt_act,
                SUM(CASE WHEN mde.expected_count IS NOT NULL THEN mde.expected_count ELSE 0.0 END) AS vs_cnt_exp,
                SUM(CASE WHEN mde.expected_amount IS NOT NULL THEN md.total_amount ELSE 0.0 END) AS vs_amt_act,
                SUM(CASE WHEN mde.expected_amount IS NOT NULL THEN mde.expected_amount ELSE 0.0 END) AS vs_amt_exp,
                SUM(CASE WHEN mde.expected_rej_rate IS NOT NULL AND md.txn_count > 0 THEN md.rejected_count ELSE 0 END) AS vs_rej_num,
                SUM(CASE WHEN mde.expected_rej_rate IS NOT NULL AND md.txn_count > 0 THEN md.txn_count ELSE 0 END) AS vs_rej_den,
                SUM(CASE WHEN mde.expected_rej_rate IS NOT NULL AND md.txn_count > 0 THEN mde.expected_rej_rate * md.txn_count ELSE 0.0 END) AS vs_rej_exp_num
            FROM merchant_day md
            JOIN merchants m ON md.merchant_id = m.merchant_id
            LEFT JOIN merchant_day_expected mde
              ON md.merchant_id = mde.merchant_id AND md.date = mde.date
            WHERE {where_sql}
            """
        )
        row = session.execute(sql, params).fetchone()
        count = int(row[0] or 0) if row else 0
        amount = round_money(row[1]) if row else 0.0
        success_amount = round_money(row[2]) if row else 0.0
        rej_cnt = int(row[3] or 0) if row else 0
        min_date = str(row[4]) if row and row[4] is not None else None
        max_date = str(row[5]) if row and row[5] is not None else None

        vs_count = None
        vs_amount = None
        vs_rej = None
        if row:
            cnt_act, cnt_exp = float(row[6] or 0.0), float(row[7] or 0.0)
            if cnt_exp > 0:
                vs_count = round((cnt_act - cnt_exp) / cnt_exp, 4)

            amt_act, amt_exp = float(row[8] or 0.0), float(row[9] or 0.0)
            if amt_exp > 0:
                vs_amount = round((amt_act - amt_exp) / amt_exp, 4)

            rej_den = float(row[11] or 0.0)
            if rej_den > 0:
                act_r = float(row[10] or 0.0) / rej_den
                exp_r = float(row[12] or 0.0) / rej_den
                vs_rej = round(act_r - exp_r, 4)

    rejection_rate = safe_rate(rej_cnt, count)

    if filters.channel is not None:
        vs_usual = {"count": None, "amount": None, "rejection_rate": None}
    else:
        vs_usual = {"count": vs_count, "amount": vs_amount, "rejection_rate": vs_rej}

    return {
        "count": count,
        "amount": amount,
        "success_amount": success_amount,
        "rejection_rate": rejection_rate,
        "vs_usual": vs_usual,
        "period": {
            "from": min_date,
            "to": max_date,
        },
    }


def _get_holiday_markers(session: Session, filters: CommonFilters, spine: List[str]) -> List[Dict[str, Any]]:
    clauses: List[str] = ["is_holiday = 1"]
    params: Dict[str, Any] = {}

    if filters.date_from is not None:
        clauses.append("date >= :date_from")
        params["date_from"] = filters.date_from
    elif spine:
        clauses.append("date >= :spine_start")
        params["spine_start"] = spine[0]

    if filters.date_to is not None:
        clauses.append("date <= :date_to")
        params["date_to"] = filters.date_to
    elif spine:
        clauses.append("date <= :spine_end")
        params["spine_end"] = spine[-1]
    else:
        return []

    where_sql = " AND ".join(clauses)
    rows = session.execute(
        text(f"SELECT date, holiday_name FROM calendar WHERE {where_sql} ORDER BY date ASC"),
        params,
    ).fetchall()
    return [{"date": str(r[0]), "name": str(r[1]) if r[1] is not None else None} for r in rows]


def get_trends(
    session: Session,
    filters: CommonFilters,
    metric: str = "count",
    granularity: str = "day",
) -> Dict[str, Any]:
    """Return time-series trend points by day (zero-filled over date_spine) or hour."""
    if metric not in ALLOWED_METRICS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid metric '{metric}'. Allowed values: {', '.join(ALLOWED_METRICS)}.",
        )
    if granularity not in ALLOWED_GRANULARITIES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid granularity '{granularity}'. Allowed values: {', '.join(ALLOWED_GRANULARITIES)}.",
        )

    spine = date_spine(session, filters)
    points: List[Dict[str, Any]] = []

    if granularity == "day":
        if filters.channel is not None:
            where_sql, params = build_merchant_channel_day_where(filters)
            sql = text(
                f"""
                SELECT
                    mcd.date,
                    COALESCE(SUM(mcd.txn_count), 0) AS cnt,
                    COALESCE(SUM(mcd.amount), 0.0) AS amt,
                    COALESCE(SUM(mcd.rejected_count), 0) AS rej
                FROM merchant_channel_day mcd
                JOIN merchants m ON mcd.merchant_id = m.merchant_id
                WHERE {where_sql}
                GROUP BY mcd.date
                ORDER BY mcd.date ASC
                """
            )
        else:
            where_sql, params = build_merchant_day_where(filters)
            sql = text(
                f"""
                SELECT
                    md.date,
                    COALESCE(SUM(md.txn_count), 0) AS cnt,
                    COALESCE(SUM(md.total_amount), 0.0) AS amt,
                    COALESCE(SUM(md.rejected_count), 0) AS rej
                FROM merchant_day md
                JOIN merchants m ON md.merchant_id = m.merchant_id
                WHERE {where_sql}
                GROUP BY md.date
                ORDER BY md.date ASC
                """
            )

        agg_rows = session.execute(sql, params).fetchall()
        by_date = {str(r[0]): (int(r[1] or 0), float(r[2] or 0.0), int(r[3] or 0)) for r in agg_rows}

        for d in spine:
            cnt, amt, rej = by_date.get(d, (0, 0.0, 0))
            if metric == "count":
                val: Optional[float] = cnt
            elif metric == "amount":
                val = round_money(amt)
            else:
                val = safe_rate(rej, cnt)
            points.append({"date": d, "value": val})

    else:
        where_sql, params = build_transactions_where(filters, tx_alias="t")
        check_row = session.execute(
            text(
                f"""
                SELECT COUNT(*), COUNT(t.hour)
                FROM transactions_clean t
                WHERE {where_sql}
                """
            ),
            params,
        ).fetchone()
        total_tx = int(check_row[0] or 0) if check_row else 0
        non_null_hour = int(check_row[1] or 0) if check_row else 0

        if total_tx > 0 and non_null_hour == 0:
            raise HTTPException(
                status_code=422,
                detail="Hourly granularity is not available: timestamps have no time part",
            )

        if non_null_hour > 0:
            hr_rows = session.execute(
                text(
                    f"""
                    SELECT
                        t.date,
                        t.hour,
                        COUNT(*) AS cnt,
                        COALESCE(SUM(CASE WHEN t.is_refund = 0 AND t.amount IS NOT NULL THEN t.amount ELSE 0.0 END), 0.0) AS amt,
                        SUM(CASE WHEN t.status_group = 'rejected' THEN 1 ELSE 0 END) AS rej
                    FROM transactions_clean t
                    WHERE {where_sql} AND t.hour IS NOT NULL
                    GROUP BY t.date, t.hour
                    ORDER BY t.date ASC, t.hour ASC
                    """
                ),
                params,
            ).fetchall()

            for r in hr_rows:
                ts_str = f"{r[0]} {int(r[1]):02d}:00"
                cnt = int(r[2] or 0)
                amt = float(r[3] or 0.0)
                rej = int(r[4] or 0)
                if metric == "count":
                    val = cnt
                elif metric == "amount":
                    val = round_money(amt)
                else:
                    val = safe_rate(rej, cnt)
                points.append({"ts": ts_str, "value": val})

    holiday_markers = _get_holiday_markers(session, filters, spine)

    an_where, an_params = build_anomalies_where(filters)
    an_rows = session.execute(
        text(
            f"""
            SELECT a.date, a.id, a.merchant_id, a.level, a.score, a.type
            FROM anomalies a
            JOIN merchants m ON a.merchant_id = m.merchant_id
            WHERE a.is_flagged = 1 AND ({an_where})
            ORDER BY a.date ASC, a.id ASC
            """
        ),
        an_params,
    ).fetchall()
    anomaly_markers = [
        {
            "date": str(r[0]),
            "anomaly_id": format_anomaly_id(int(r[1])),
            "merchant_id": str(r[2]),
            "level": str(r[3]),
            "score": float(r[4]),
            "type": str(r[5]),
        }
        for r in an_rows
    ]

    return {
        "metric": metric,
        "granularity": granularity,
        "points": points,
        # TODO: fill expected_band from merchant_day_scores
        "expected_band": [],
        "anomaly_markers": anomaly_markers,
        "holiday_markers": holiday_markers,
    }


def get_breakdown(
    session: Session,
    filters: CommonFilters,
    by: str,
) -> Dict[str, Any]:
    """Break down counts, amounts, weighted rejection rates, and flagged anomalies by dimension."""
    if by not in ALLOWED_BREAKDOWN_BY:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid 'by' dimension '{by}'. Allowed values: {', '.join(ALLOWED_BREAKDOWN_BY)}.",
        )

    if by == "channel":
        where_sql, params = build_merchant_channel_day_where(filters)
        sql = text(
            f"""
            SELECT
                mcd.channel AS grp_key,
                COALESCE(SUM(mcd.txn_count), 0) AS cnt,
                COALESCE(SUM(mcd.amount), 0.0) AS amt,
                COALESCE(SUM(mcd.rejected_count), 0) AS rej
            FROM merchant_channel_day mcd
            JOIN merchants m ON mcd.merchant_id = m.merchant_id
            WHERE {where_sql}
            GROUP BY mcd.channel
            ORDER BY cnt DESC, grp_key ASC
            """
        )
        an_group_expr = "a.dominant_channel"
    elif by == "category":
        if filters.channel is not None:
            where_sql, params = build_merchant_channel_day_where(filters)
            sql = text(
                f"""
                SELECT
                    m.category AS grp_key,
                    COALESCE(SUM(mcd.txn_count), 0) AS cnt,
                    COALESCE(SUM(mcd.amount), 0.0) AS amt,
                    COALESCE(SUM(mcd.rejected_count), 0) AS rej
                FROM merchant_channel_day mcd
                JOIN merchants m ON mcd.merchant_id = m.merchant_id
                WHERE {where_sql}
                GROUP BY m.category
                ORDER BY cnt DESC, grp_key ASC
                """
            )
        else:
            where_sql, params = build_merchant_day_where(filters)
            sql = text(
                f"""
                SELECT
                    m.category AS grp_key,
                    COALESCE(SUM(md.txn_count), 0) AS cnt,
                    COALESCE(SUM(md.total_amount), 0.0) AS amt,
                    COALESCE(SUM(md.rejected_count), 0) AS rej
                FROM merchant_day md
                JOIN merchants m ON md.merchant_id = m.merchant_id
                WHERE {where_sql}
                GROUP BY m.category
                ORDER BY cnt DESC, grp_key ASC
                """
            )
        an_group_expr = "m.category"
    else:  # by == "merchant"
        if filters.channel is not None:
            where_sql, params = build_merchant_channel_day_where(filters)
            sql = text(
                f"""
                SELECT
                    mcd.merchant_id AS grp_key,
                    COALESCE(SUM(mcd.txn_count), 0) AS cnt,
                    COALESCE(SUM(mcd.amount), 0.0) AS amt,
                    COALESCE(SUM(mcd.rejected_count), 0) AS rej
                FROM merchant_channel_day mcd
                JOIN merchants m ON mcd.merchant_id = m.merchant_id
                WHERE {where_sql}
                GROUP BY mcd.merchant_id
                ORDER BY cnt DESC, grp_key ASC
                """
            )
        else:
            where_sql, params = build_merchant_day_where(filters)
            sql = text(
                f"""
                SELECT
                    md.merchant_id AS grp_key,
                    COALESCE(SUM(md.txn_count), 0) AS cnt,
                    COALESCE(SUM(md.total_amount), 0.0) AS amt,
                    COALESCE(SUM(md.rejected_count), 0) AS rej
                FROM merchant_day md
                JOIN merchants m ON md.merchant_id = m.merchant_id
                WHERE {where_sql}
                GROUP BY md.merchant_id
                ORDER BY cnt DESC, grp_key ASC
                """
            )
        an_group_expr = "a.merchant_id"

    rows = session.execute(sql, params).fetchall()

    # Flagged anomalies matching the same filters
    an_where, an_params = build_anomalies_where(filters)
    an_sql = text(
        f"""
        SELECT {an_group_expr} AS grp_key, COUNT(*) AS an_cnt
        FROM anomalies a
        JOIN merchants m ON a.merchant_id = m.merchant_id
        WHERE a.is_flagged = 1 AND ({an_where})
        GROUP BY {an_group_expr}
        """
    )
    an_rows = session.execute(an_sql, an_params).fetchall()
    an_map = {str(r[0]): int(r[1] or 0) for r in an_rows if r[0] is not None}

    total_count = sum(int(r[1] or 0) for r in rows)

    items: List[Dict[str, Any]] = []
    for r in rows:
        key = str(r[0])
        cnt = int(r[1] or 0)
        amt = round_money(r[2])
        rej = int(r[3] or 0)
        share = round_rate(cnt / total_count) if total_count > 0 else 0.0
        items.append(
            {
                "key": key,
                "label": key,
                "count": cnt,
                "amount": amt,
                "rejection_rate": safe_rate(rej, cnt),
                "share_of_count": share if share is not None else 0.0,
                "anomalies": an_map.get(key, 0),
            }
        )

    return {
        "items": items,
        "total": len(items),
    }
