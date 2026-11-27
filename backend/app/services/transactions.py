import csv
import io
from typing import Any, Dict, Iterator, List, Optional, Tuple
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.api.deps import CommonFilters
from app.services.common import build_transactions_where, round_money, safe_rate

ALLOWED_STATUSES = ("success", "rejected", "cancelled", "other")
EXPORT_ROW_LIMIT = 100_000


def _validate_status(status: Optional[str]) -> None:
    if status is not None and status not in ALLOWED_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid status '{status}'. Allowed values: {', '.join(ALLOWED_STATUSES)}.",
        )


def list_transactions(
    session: Session,
    filters: CommonFilters,
    status: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
) -> Dict[str, Any]:
    """Return paginated transactions and full-filter summary."""
    _validate_status(status)
    where_sql, params = build_transactions_where(filters, status=status, tx_alias="t")

    summary_row = session.execute(
        text(
            f"""
            SELECT
                COUNT(*) AS cnt,
                COALESCE(SUM(CASE WHEN t.is_refund = 0 AND t.amount IS NOT NULL THEN t.amount ELSE 0.0 END), 0.0) AS amt,
                SUM(CASE WHEN t.status_group = 'rejected' THEN 1 ELSE 0 END) AS rej_cnt
            FROM transactions_clean t
            WHERE {where_sql}
            """
        ),
        params,
    ).fetchone()

    total = int(summary_row[0] or 0) if summary_row else 0
    total_amt = round_money(summary_row[1]) if summary_row else 0.0
    rej_cnt = int(summary_row[2] or 0) if summary_row else 0

    offset = (page - 1) * page_size
    page_params = {**params, "limit": page_size, "offset": offset}

    rows = session.execute(
        text(
            f"""
            SELECT t.ts, t.date, t.merchant_id, t.category, t.channel, t.status_group, t.amount, t.is_refund
            FROM transactions_clean t
            WHERE {where_sql}
            ORDER BY t.ts DESC, t.tx_id DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        page_params,
    ).fetchall()

    items: List[Dict[str, Any]] = []
    for r in rows:
        items.append(
            {
                "ts": str(r[0]),
                "date": str(r[1]),
                "merchant_id": str(r[2]),
                "category": str(r[3]),
                "channel": str(r[4]),
                "status_group": str(r[5]),
                "amount": round_money(r[6]) if r[6] is not None else None,
                "is_refund": bool(r[7]),
            }
        )

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": {
            "count": total,
            "amount": total_amt,
            "rejection_rate": safe_rate(rej_cnt, total),
        },
    }


def fetch_transactions_for_export(
    session: Session,
    filters: CommonFilters,
    status: Optional[str] = None,
) -> Tuple[List[Tuple[Any, ...]], bool]:
    """Fetch up to EXPORT_ROW_LIMIT rows and indicate if result was truncated."""
    _validate_status(status)
    where_sql, params = build_transactions_where(filters, status=status, tx_alias="t")
    export_params = {**params, "limit": EXPORT_ROW_LIMIT + 1}

    rows = session.execute(
        text(
            f"""
            SELECT t.ts, t.date, t.merchant_id, t.category, t.channel, t.status_group, t.amount, t.is_refund
            FROM transactions_clean t
            WHERE {where_sql}
            ORDER BY t.ts DESC, t.tx_id DESC
            LIMIT :limit
            """
        ),
        export_params,
    ).fetchall()

    truncated = len(rows) > EXPORT_ROW_LIMIT
    return rows[:EXPORT_ROW_LIMIT], truncated


def iter_transactions_csv(rows: List[Tuple[Any, ...]]) -> Iterator[str]:
    """Stream CSV chunks for transaction export."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ts", "date", "merchant_id", "category", "channel", "status_group", "amount", "is_refund"])
    yield buf.getvalue()
    buf.seek(0)
    buf.truncate(0)

    for idx, r in enumerate(rows, start=1):
        amt = round_money(r[6]) if r[6] is not None else ""
        writer.writerow([r[0], r[1], r[2], r[3], r[4], r[5], amt, int(r[7])])
        if idx % 1000 == 0:
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate(0)

    remaining = buf.getvalue()
    if remaining:
        yield remaining
