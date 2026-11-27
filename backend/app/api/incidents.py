from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_now
from app.schemas import IncidentDetailResponse, IncidentsListResponse, IncidentStatusUpdateRequest
from app.services.incidents import get_incident_detail, list_incidents, update_incident_status

router = APIRouter()


@router.get(
    "/incidents",
    response_model=IncidentsListResponse,
    summary="List prioritized incidents as of a given date with global ranks and filter counts",
)
def read_incidents(
    level: Optional[str] = Query(default=None, description="Critical | High | Medium | Low"),
    type: Optional[str] = Query(default=None, description="Dominant canonical anomaly type"),
    status: Optional[str] = Query(default=None, description="Active | Acknowledged | Recovering | Resolved | Dismissed"),
    merchant: Optional[str] = Query(default=None, description="Filter incidents involving this merchant ID"),
    category: Optional[str] = Query(default=None, description="Filter incidents involving merchants in this category"),
    date_from: Optional[str] = Query(default=None, alias="from", description="Period overlap start (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(default=None, alias="to", description="Period overlap end (YYYY-MM-DD)"),
    date: Optional[str] = Query(default=None, description="As-of date for replay (YYYY-MM-DD)"),
    min_score: Optional[float] = Query(default=None, description="Minimum max member score (0 to 1)"),
    include_low: bool = Query(default=False, description="Include Low severity incidents"),
    active_only: bool = Query(default=False, description="Keep only Active, Acknowledged, or Recovering"),
    cluster: Optional[int] = Query(default=None, description="Cluster ID"),
    day_type: Optional[str] = Query(default=None, description="Member anomaly day_type"),
    holiday_window: Optional[bool] = Query(default=None, description="Member anomaly holiday_window"),
    holiday_related: Optional[bool] = Query(default=None, description="Filter by holiday_related"),
    limit: int = Query(default=50, ge=1, le=200, description="Max items to return (max 200)"),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
    db: Session = Depends(get_db),
):
    return list_incidents(
        db,
        level=level,
        incident_type=type,
        status=status,
        merchant=merchant,
        category=category,
        date_from=date_from,
        date_to=date_to,
        date_as_of=date,
        min_score=min_score,
        include_low=include_low,
        active_only=active_only,
        cluster=cluster,
        day_type=day_type,
        holiday_window=holiday_window,
        holiday_related=holiday_related,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/incidents/{incident_id}",
    response_model=IncidentDetailResponse,
    summary="Return full incident detail, members, stepper, timeline, and priority breakdown",
)
def read_incident_detail(
    incident_id: str,
    date: Optional[str] = Query(default=None, description="As-of date for replay (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
):
    return get_incident_detail(db, raw_id=incident_id, date_as_of=date)


@router.post(
    "/incidents/{incident_id}/status",
    response_model=IncidentDetailResponse,
    summary="Apply an operator status overlay (Acknowledged, Dismissed, or Active reopen)",
)
def post_incident_status(
    incident_id: str,
    body: IncidentStatusUpdateRequest,
    db: Session = Depends(get_db),
    now_dt: datetime = Depends(get_now),
):
    return update_incident_status(
        db,
        raw_id=incident_id,
        new_status=body.status,
        note=body.note,
        actor=body.actor,
        now_dt=now_dt,
    )
