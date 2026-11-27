from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.api.deps import CommonFilters, get_db
from app.schemas import BreakdownResponse, KpisResponse, TrendsResponse
from app.services.analytics import get_breakdown, get_kpis, get_trends

router = APIRouter()


@router.get(
    "/kpis",
    response_model=KpisResponse,
    summary="Aggregate transaction KPIs for the selected filters",
)
def read_kpis(
    filters: CommonFilters = Depends(),
    db: Session = Depends(get_db),
):
    return get_kpis(db, filters)


@router.get(
    "/trends",
    response_model=TrendsResponse,
    summary="Daily or hourly time-series trends for count, amount, or rejection rate",
)
def read_trends(
    metric: str = Query(default="count", description="count | amount | rejection_rate"),
    granularity: str = Query(default="day", description="day | hour"),
    filters: CommonFilters = Depends(),
    db: Session = Depends(get_db),
):
    return get_trends(db, filters, metric=metric, granularity=granularity)


@router.get(
    "/breakdown",
    response_model=BreakdownResponse,
    summary="Aggregate breakdown by channel, category, or merchant",
)
def read_breakdown(
    by: str = Query(..., description="channel | category | merchant"),
    filters: CommonFilters = Depends(),
    db: Session = Depends(get_db),
):
    return get_breakdown(db, filters, by=by)
