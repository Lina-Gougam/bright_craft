import csv
import io
from typing import Any, Iterator, List, Optional, Tuple
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import CommonFilters
from app.services.anomalies import ALLOWED_ORDERS, ALLOWED_SORTS, build_anomalies_filter_where
from app.services.common import round_money
from app.services.ids import format_anomaly_id

EXPORT_ROW_LIMIT = 100_000


def fetch_anomalies_for_export(
    session: Session,
    filters: CommonFilters,
    anomaly_type: Optional[str] = None,
    level: Optional[str] = None,
    min_score: Optional[float] = None,
    status: Optional[str] = None,
    cluster: Optional[int] = None,
    day_type: Optional[str] = None,
    holiday_window: Optional[bool] = None,
    include_watch: bool = False,
    sort: str = "date",
    order: str = "desc",
    row_limit: int = EXPORT_ROW_LIMIT,
) -> Tuple[List[Tuple[Any, ...]], bool]:
    """Fetch anomalies directly from anomalies+incidents for CSV export (no card columns)."""
    if sort not in ALLOWED_SORTS:
        sort = "date"
    if order not in ALLOWED_ORDERS:
        order = "desc"

    where_sql, params = build_anomalies_filter_where(
        filters,
        anomaly_type=anomaly_type,
        level=level,
        min_score=min_score,
        status=status,
        cluster=cluster,
        day_type=day_type,
        holiday_window=holiday_window,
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

    rows = session.execute(
        text(
            f"""
            SELECT
                a.id,
                a.merchant_id,
                a.date,
                a.score AS anomaly_score,
                a.is_flagged AS is_anomaly,
                a.type AS anomaly_type,
                a.level AS severity,
                a.confidence,
                a.indicator,
                a.observed AS observed_value,
                a.expected AS expected_value,
                a.change_pct AS deviation,
                a.impact_dzd,
                a.impact_txn,
                a.factors_json AS contributing_factors,
                a.explanation,
                COALESCE(
                    a.recommended_action,
                    CASE
                        WHEN i.id IS NOT NULL AND i.who_acts IS NOT NULL
                        THEN i.who_acts || ': ' || COALESCE(json_extract(i.first_actions_json, '$[0]'), '')
                        ELSE NULL
                    END
                ) AS recommended_action
            FROM anomalies a
            JOIN merchants m ON a.merchant_id = m.merchant_id
            LEFT JOIN incidents i ON a.incident_id = i.id
            WHERE {where_sql}
            ORDER BY {sort_map[sort]}
            LIMIT :limit
            """
        ),
        {**params, "limit": row_limit + 1},
    ).fetchall()

    truncated = len(rows) > row_limit
    return rows[:row_limit], truncated


def iter_anomalies_csv(rows: List[Tuple[Any, ...]]) -> Iterator[str]:
    """Stream CSV chunks with the exact 17 export columns in order."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "merchant_id",
            "date",
            "anomaly_score",
            "is_anomaly",
            "anomaly_type",
            "severity",
            "confidence",
            "indicator",
            "observed_value",
            "expected_value",
            "deviation",
            "impact_dzd",
            "impact_txn",
            "contributing_factors",
            "explanation",
            "recommended_action",
        ]
    )
    yield buf.getvalue()
    buf.seek(0)
    buf.truncate(0)

    for idx, r in enumerate(rows, start=1):
        writer.writerow(
            [
                format_anomaly_id(int(r[0])),
                r[1],
                r[2],
                r[3],
                int(r[4]),
                r[5],
                r[6],
                r[7],
                r[8] if r[8] is not None else "",
                r[9] if r[9] is not None else "",
                r[10] if r[10] is not None else "",
                r[11] if r[11] is not None else "",
                round_money(r[12]),
                int(r[13] or 0),
                r[14] if r[14] is not None else "",
                r[15] if r[15] is not None else "",
                r[16] if r[16] is not None else "",
            ]
        )
        if idx % 1000 == 0:
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate(0)

    remaining = buf.getvalue()
    if remaining:
        yield remaining
