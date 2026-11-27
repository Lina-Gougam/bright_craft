from typing import Optional
from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from app.api.deps import CommonFilters, get_db
from app.schemas import TransactionsResponse
from app.services.transactions import (
    fetch_transactions_for_export,
    iter_transactions_csv,
    list_transactions,
)

router = APIRouter()


@router.get(
    "/transactions",
    response_model=TransactionsResponse,
    summary="Return paginated transactions and summary metrics for the selected filters",
)
def read_transactions(
    filters: CommonFilters = Depends(),
    status: Optional[str] = Query(default=None, description="success | rejected | cancelled | other"),
    page: int = Query(default=1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(default=50, ge=1, le=200, description="Items per page (max 200)"),
    db: Session = Depends(get_db),
):
    return list_transactions(db, filters, status=status, page=page, page_size=page_size)


@router.get(
    "/transactions/export",
    summary="Stream filtered transactions as a CSV download (capped at 100,000 rows)",
)
def export_transactions(
    filters: CommonFilters = Depends(),
    status: Optional[str] = Query(default=None, description="success | rejected | cancelled | other"),
    db: Session = Depends(get_db),
):
    rows, truncated = fetch_transactions_for_export(db, filters, status=status)
    headers = {
        "Content-Disposition": "attachment; filename=transactions.csv",
    }
    if truncated:
        headers["X-Truncated"] = "true"

    return StreamingResponse(
        iter_transactions_csv(rows),
        media_type="text/csv",
        headers=headers,
    )
