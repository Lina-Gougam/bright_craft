import sqlite3
from typing import Optional
from fastapi import APIRouter
from pydantic import BaseModel
from app.config import get_settings

router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    data_as_of: Optional[str] = None


@router.get("/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    settings = get_settings()
    data_as_of: Optional[str] = None
    if settings.db_path.exists():
        try:
            conn = sqlite3.connect(str(settings.db_path))
            try:
                cur = conn.cursor()
                cur.execute("SELECT data_as_of FROM pipeline_runs ORDER BY run_id DESC LIMIT 1")
                row = cur.fetchone()
                if row and row[0]:
                    data_as_of = str(row[0])
            finally:
                conn.close()
        except sqlite3.Error:
            data_as_of = None

    return HealthResponse(
        status="ok",
        data_as_of=data_as_of,
    )
