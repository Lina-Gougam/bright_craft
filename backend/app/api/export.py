from typing import Optional
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import CommonFilters, get_db
from app.services.export import fetch_anomalies_for_export, iter_anomalies_csv

router = APIRouter()


@router.get(
    "/export/anomalies.csv",
    summary="Stream filtered anomalies as a 17-column CSV download (capped at 100,000 rows)",
)
def export_anomalies_csv(
    filters: CommonFilters = Depends(),
    type: Optional[str] = Query(default=None, description="Canonical anomaly type"),
    level: Optional[str] = Query(default=None, description="Critical | High | Medium | Low"),
    min_score: Optional[float] = Query(default=None, description="Minimum anomaly score (0 to 1)"),
    status: Optional[str] = Query(default=None, description="Effective status of parent incident"),
    cluster: Optional[int] = Query(default=None, description="Cluster ID"),
    day_type: Optional[str] = Query(default=None, description="working | friday | saturday | holiday"),
    holiday_window: Optional[bool] = Query(default=None, description="Filter by holiday window"),
    include_watch: bool = Query(default=False, description="Include watch items (is_flagged=0)"),
    sort: str = Query(default="date", description="date | score | impact | level"),
    order: str = Query(default="desc", description="asc | desc"),
    db: Session = Depends(get_db),
):
    rows, truncated = fetch_anomalies_for_export(
        db,
        filters,
        anomaly_type=type,
        level=level,
        min_score=min_score,
        status=status,
        cluster=cluster,
        day_type=day_type,
        holiday_window=holiday_window,
        include_watch=include_watch,
        sort=sort,
        order=order,
    )
    headers = {"Content-Disposition": "attachment; filename=anomalies.csv"}
    if truncated:
        headers["X-Truncated"] = "true"

    return StreamingResponse(
        iter_anomalies_csv(rows),
        media_type="text/csv",
        headers=headers,
    )
