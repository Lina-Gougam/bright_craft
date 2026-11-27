from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas import CompareOptionsResponse, ComparePeersResponse, CompareResponse
from app.services.compare import compare_groups, compare_periods, get_compare_options, get_compare_peers

router = APIRouter()


@router.get("/compare/options", response_model=CompareOptionsResponse)
def read_compare_options(db: Session = Depends(get_db)):
    return get_compare_options(db)


@router.get("/compare/peers", response_model=ComparePeersResponse)
def read_compare_peers(
    merchant: str = Query(min_length=1),
    db: Session = Depends(get_db),
):
    return get_compare_peers(db, merchant)


@router.get("/compare/periods", response_model=CompareResponse)
def read_compare_periods(
    from_a: str = Query(alias="from_a"),
    to_a: str = Query(alias="to_a"),
    from_b: str = Query(alias="from_b"),
    to_b: str = Query(alias="to_b"),
    merchant: str = Query(default="all", min_length=1),
    db: Session = Depends(get_db),
):
    return compare_periods(db, from_a, to_a, from_b, to_b, merchant)


@router.get("/compare", response_model=CompareResponse)
def read_compare(
    mode: Literal["merchant", "category", "cluster", "period"],
    a: str = Query(min_length=1),
    b: str = Query(min_length=1),
    m: str = Query(default="all", min_length=1),
    db: Session = Depends(get_db),
):
    return compare_groups(db, mode, a, b, m)
