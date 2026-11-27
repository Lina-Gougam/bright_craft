from datetime import date, datetime, timezone
from typing import Optional
from fastapi import HTTPException, Query
from app.db import get_session as get_db  # noqa: F401  re-exported for router deps and test overrides


def get_now() -> datetime:
    """Injectable UTC clock dependency for deterministic testing."""
    return datetime.now(timezone.utc)


def _parse_iso_date(value: str, param_name: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid '{param_name}' date format '{value}'. Expected YYYY-MM-DD.",
        )


class CommonFilters:
    """Shared query filter dependency across analytics and transaction endpoints."""

    def __init__(
        self,
        date_from: Optional[str] = Query(default=None, alias="from", description="Start date (YYYY-MM-DD)"),
        date_to: Optional[str] = Query(default=None, alias="to", description="End date (YYYY-MM-DD)"),
        merchant: Optional[str] = Query(default=None, description="Merchant ID filter"),
        category: Optional[str] = Query(default=None, description="Merchant category filter"),
        channel: Optional[str] = Query(default=None, description="Payment channel filter"),
    ) -> None:
        parsed_from: Optional[date] = None
        parsed_to: Optional[date] = None

        if date_from is not None:
            parsed_from = _parse_iso_date(date_from, "from")
        if date_to is not None:
            parsed_to = _parse_iso_date(date_to, "to")

        if parsed_from is not None and parsed_to is not None and parsed_from > parsed_to:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid date range: 'from' ({date_from}) must be <= 'to' ({date_to}).",
            )

        self.date_from = date_from
        self.date_to = date_to
        self.merchant = merchant
        self.category = category
        self.channel = channel
