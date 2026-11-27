from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.api.deps import get_db
from app.schemas import MerchantDetailResponse, MerchantSeriesResponse, MerchantsListResponse
from app.services.merchants import get_merchant_detail, get_merchant_series, list_merchants

router = APIRouter()


@router.get(
    "/merchants",
    response_model=MerchantsListResponse,
    summary="List merchants with search, category filtering, and sorting",
)
def read_merchants(
    search: Optional[str] = Query(default=None, description="Case-insensitive merchant ID substring"),
    category: Optional[str] = Query(default=None, description="Category filter"),
    sort: str = Query(default="id", description="id | health | volume | anomalies"),
    order: str = Query(default="asc", description="asc | desc"),
    db: Session = Depends(get_db),
):
    return list_merchants(db, search=search, category=category, sort=sort, order=order)


@router.get(
    "/merchants/{merchant_id}",
    response_model=MerchantDetailResponse,
    summary="Return profile, KPIs, weekday profile, and channel split for a merchant",
)
def read_merchant_detail(
    merchant_id: str,
    date_from: Optional[str] = Query(default=None, alias="from", description="KPI start date (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(default=None, alias="to", description="KPI end date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
):
    return get_merchant_detail(db, merchant_id=merchant_id, date_from=date_from, date_to=date_to)


@router.get(
    "/merchants/{merchant_id}/series",
    response_model=MerchantSeriesResponse,
    summary="Return daily metric time series for a single merchant",
)
def read_merchant_series(
    merchant_id: str,
    metric: str = Query(default="count", description="count | amount | rejection_rate"),
    date_from: Optional[str] = Query(default=None, alias="from", description="Start date (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(default=None, alias="to", description="End date (YYYY-MM-DD)"),
    db: Session = Depends(get_db),
):
    return get_merchant_series(
        db,
        merchant_id=merchant_id,
        metric=metric,
        date_from=date_from,
        date_to=date_to,
    )
