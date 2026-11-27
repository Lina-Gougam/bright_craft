from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import CommonFilters, get_db
from app.schemas import AnomaliesListResponse, AnomalyDetailResponse, AnomalyEvidenceResponse
from app.services.anomalies import get_anomaly_detail, get_anomaly_evidence, list_anomalies

router = APIRouter()


@router.get(
    "/anomalies",
    response_model=AnomaliesListResponse,
    summary="List anomalies with filtering, severity sorting, and pagination",
)
def read_anomalies(
    filters: CommonFilters = Depends(),
    type: Optional[str] = Query(default=None, description="Canonical anomaly type"),
    level: Optional[str] = Query(default=None, description="Critical | High | Medium | Low"),
    min_score: Optional[float] = Query(default=None, description="Minimum anomaly score (0 to 1)"),
    status: Optional[str] = Query(default=None, description="Effective status of parent incident"),
    cluster: Optional[int] = Query(default=None, description="Cluster ID"),
    day_type: Optional[str] = Query(default=None, description="working | friday | saturday | holiday"),
    holiday_window: Optional[bool] = Query(default=None, description="Filter by holiday window"),
    holiday_related: Optional[bool] = Query(default=None, description="Filter by holiday_related"),
    include_watch: bool = Query(default=False, description="Include watch items (is_flagged=0)"),
    sort: str = Query(default="date", description="date | score | impact | level"),
    order: str = Query(default="desc", description="asc | desc"),
    limit: int = Query(default=50, ge=1, le=200, description="Max items to return (max 200)"),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
    db: Session = Depends(get_db),
):
    return list_anomalies(
        db,
        filters,
        anomaly_type=type,
        level=level,
        min_score=min_score,
        status=status,
        cluster=cluster,
        day_type=day_type,
        holiday_window=holiday_window,
        holiday_related=holiday_related,
        include_watch=include_watch,
        sort=sort,
        order=order,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/anomalies/{anomaly_id}",
    response_model=AnomalyDetailResponse,
    summary="Return full detail, factors, and playbook guidance for an anomaly",
)
def read_anomaly_detail(
    anomaly_id: str,
    db: Session = Depends(get_db),
):
    return get_anomaly_detail(db, raw_id=anomaly_id)


@router.get(
    "/anomalies/{anomaly_id}/evidence",
    response_model=AnomalyEvidenceResponse,
    summary="Return aggregated evidence drawer data for an anomaly",
)
def read_anomaly_evidence(
    anomaly_id: str,
    db: Session = Depends(get_db),
):
    return get_anomaly_evidence(db, raw_id=anomaly_id)
