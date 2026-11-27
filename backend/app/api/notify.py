from datetime import datetime
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_now
from app.schemas import NotifyDraftRequest, NotifyDraftResponse
from app.services.notify import create_notify_draft

router = APIRouter()


@router.post(
    "/notify-draft",
    response_model=NotifyDraftResponse,
    summary="Generate and log a merchant or acquiring-bank notification draft for an anomaly",
)
def post_notify_draft(
    body: NotifyDraftRequest,
    db: Session = Depends(get_db),
    now_dt: datetime = Depends(get_now),
):
    return create_notify_draft(
        db,
        raw_anomaly_id=body.anomaly_id,
        recipient=body.recipient,
        language=body.language,
        now_dt=now_dt,
    )
