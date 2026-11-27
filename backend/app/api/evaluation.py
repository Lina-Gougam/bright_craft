from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas import EvaluationResponse
from app.services.evaluation import get_evaluation

router = APIRouter()


@router.get(
    "/evaluation",
    response_model=EvaluationResponse,
    summary="Return data-quality cleaning logs, AI evaluation metrics, backtest results, and blind spots",
)
def read_evaluation(db: Session = Depends(get_db)):
    return get_evaluation(db)
