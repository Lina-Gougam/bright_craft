from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas import ForecastAlertsResponse, ForecastResponse
from app.services.forecast import get_forecast, list_forecast_alerts

router = APIRouter()


@router.get(
    "/forecast",
    response_model=ForecastResponse,
    summary="Return historical series, 7-day forecast, look-ahead alerts, and backtest summary",
)
def read_forecast(
    scope: str = Query(default="network", description="network | merchant"),
    merchant: Optional[str] = Query(default=None, description="Merchant ID (required when scope=merchant)"),
    metric: str = Query(default="txn_count", description="txn_count | amount | rejection_rate"),
    history_days: int = Query(default=28, ge=7, le=90, description="Trailing history days (7..90)"),
    db: Session = Depends(get_db),
):
    return get_forecast(db, scope=scope, merchant=merchant, metric=metric, history_days=history_days)


@router.get(
    "/forecast/alerts",
    response_model=ForecastAlertsResponse,
    summary="List upcoming look-ahead watch-list alerts (extension for expected drops and capacity peaks)",
)
def read_forecast_alerts(
    days: int = Query(default=7, ge=1, le=14, description="Look-ahead horizon in days (1..14)"),
    alert: Optional[str] = Query(default=None, description="expected_drop | capacity_peak"),
    alert_level: Optional[str] = Query(default=None, description="watch | likely"),
    scope: Optional[str] = Query(default=None, description="network | merchant"),
    include_low_history: bool = Query(default=False, description="Include low_history alerts"),
    limit: int = Query(default=100, ge=1, le=500, description="Max items to return (max 500)"),
    offset: int = Query(default=0, ge=0, description="Offset for pagination"),
    db: Session = Depends(get_db),
):
    return list_forecast_alerts(
        db,
        days=days,
        alert=alert,
        alert_level=alert_level,
        scope=scope,
        include_low_history=include_low_history,
        limit=limit,
        offset=offset,
    )
