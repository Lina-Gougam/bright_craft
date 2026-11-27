from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.deps import _parse_iso_date, get_db
from app.schemas import CalendarResponse, HolidayEffectResponse
from app.services.calendar import get_calendar_days, get_holiday_effect

router = APIRouter()


@router.get(
    "/calendar",
    response_model=CalendarResponse,
    summary="Return calendar days with holiday context and daily anomaly totals",
)
def read_calendar(
    date_from: Optional[str] = Query(default=None, alias="from", description="Start date (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(default=None, alias="to", description="End date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
):
    parsed_from = _parse_iso_date(date_from, "from") if date_from is not None else None
    parsed_to = _parse_iso_date(date_to, "to") if date_to is not None else None
    if parsed_from is not None and parsed_to is not None and parsed_from > parsed_to:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid date range: 'from' ({date_from}) must be <= 'to' ({date_to}).",
        )
    return get_calendar_days(db, date_from=date_from, date_to=date_to)


@router.get(
    "/holiday-effect",
    response_model=HolidayEffectResponse,
    summary="Return weekday-matched holiday effect summary for network or merchant",
)
def read_holiday_effect(
    scope: str = Query(default="network", description="network | merchant"),
    id: Optional[str] = Query(default=None, description="Merchant ID (required when scope=merchant)"),
    db: Session = Depends(get_db),
):
    return get_holiday_effect(db, scope=scope, merchant_id=id)
