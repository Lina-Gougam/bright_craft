from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas import ReplayDaysResponse, ReplayResponse
from app.services.replay import get_replay, get_replay_days

router = APIRouter()


@router.get(
    "/replay",
    response_model=ReplayResponse,
    summary="Return full historical network, incident, and merchant state as of a target date",
)
def read_replay(
    date: str = Query(..., description="Target replay date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
):
    return get_replay(db, target_date=date)


@router.get(
    "/replay/days",
    response_model=ReplayDaysResponse,
    summary="Return per-day active incident, alert, and network health counts for replay slider markers",
)
def read_replay_days(
    date_from: Optional[str] = Query(default=None, alias="from", description="Start date (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(default=None, alias="to", description="End date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
):
    return get_replay_days(db, date_from=date_from, date_to=date_to)
