from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas import SummaryResponse
from app.services.summary import get_summary

router = APIRouter()


@router.get(
    "/summary",
    response_model=SummaryResponse,
    summary="Return executive summary banner, active incident counts, money at risk, and network health",
)
def read_summary(
    date: Optional[str] = Query(default=None, description="As-of date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
):
    return get_summary(db, date_as_of=date)
