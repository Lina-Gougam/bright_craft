from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.api.deps import get_db
from app.schemas import ConfigResponse, FiltersResponse
from app.services.meta import get_config, get_filters

router = APIRouter()


@router.get(
    "/filters",
    response_model=FiltersResponse,
    summary="List available filter options and dataset date bounds",
)
def read_filters(db: Session = Depends(get_db)):
    return get_filters(db)


@router.get(
    "/config",
    response_model=ConfigResponse,
    summary="Return parsed configuration settings and scoring bands",
)
def read_config(db: Session = Depends(get_db)):
    return get_config(db)
