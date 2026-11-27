"""Endpoints for the additive AI features merged into this repo (Tasks A, B, D, F, G, I).
Every endpoint here is read-only or an append-only write (feedback); none of it changes
is_anomaly, anomaly_score, or any detector output."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_now
from app.services import ai_features as svc
from app.services.ids import format_anomaly_id, parse_anomaly_id, parse_incident_id

router = APIRouter()


@router.get("/new-merchant/{merchant_id}", summary="Task A: cold-start baseline estimate for a new merchant")
def read_new_merchant_baseline(merchant_id: str, db: Session = Depends(get_db)):
    return svc.new_merchant_baseline(db, merchant_id)


@router.get("/contactless-alerts", summary="Task A: contactless limit watch list (unconfirmed drafts)")
def read_contactless_alerts(limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db)):
    return {"items": svc.contactless_alerts(db, limit=limit)}


@router.get("/shared-incidents", summary="Task B: multi-merchant outage / shared incident detector")
def read_shared_incidents(
    date_from: Optional[str] = Query(default=None, alias="from"),
    date_to: Optional[str] = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
):
    return {"items": svc.shared_incidents(db, date_from=date_from, date_to=date_to)}


@router.get("/slow-degradation", summary="Task D: slow degradation warnings")
def read_slow_degradation(merchant: Optional[str] = Query(default=None), db: Session = Depends(get_db)):
    return {"items": svc.slow_degradation_warnings(db, merchant_id=merchant)}


@router.get("/threshold-simulation", summary="Task F: alert threshold simulator (real + synthetic)")
def read_threshold_simulation(db: Session = Depends(get_db)):
    return svc.threshold_simulation(db)


@router.get("/bank-report/{merchant_id}", summary="Task I: one-click merchant brief for the bank")
def read_bank_report(merchant_id: str, db: Session = Depends(get_db)):
    return svc.bank_report(db, merchant_id)


class FeedbackRequest(BaseModel):
    anomaly_id: str  # public format, e.g. "a_0036"
    action: str
    reason: Optional[str] = None
    actor: Optional[str] = None


@router.post("/anomaly-feedback", summary="Task G: confirm / dismiss / undo operator feedback on a flagged day")
def create_feedback(payload: FeedbackRequest, db: Session = Depends(get_db), now=Depends(get_now)):
    num_id = parse_anomaly_id(payload.anomaly_id)
    result = svc.submit_feedback(db, num_id, payload.action, payload.reason, payload.actor, now)
    result["anomaly_id"] = format_anomaly_id(result["anomaly_id"])
    return result


@router.get("/anomaly-feedback", summary="Task G: operator feedback log")
def read_feedback(anomaly_id: Optional[str] = Query(default=None), db: Session = Depends(get_db)):
    num_id = parse_anomaly_id(anomaly_id) if anomaly_id is not None else None
    items = svc.feedback_log(db, anomaly_id=num_id)
    for it in items:
        it["anomaly_id"] = format_anomaly_id(it["anomaly_id"])
    return {"items": items}


@router.get(
    "/incidents/{incident_id}/feedback-adjustment",
    summary="Task G: the small priority_score nudge operator feedback on this incident's flagged "
            "days would add, per feedback_weights -- informational, shown alongside the "
            "incident's existing priority_score/rank rather than folded into them",
)
def read_feedback_adjustment(incident_id: str, db: Session = Depends(get_db)):
    num_id = parse_incident_id(incident_id)
    exists = db.execute(text("SELECT 1 FROM incidents WHERE id = :i"), {"i": num_id}).fetchone()
    if not exists:
        raise HTTPException(404, f"unknown incident id: {incident_id}")
    return {"incident_id": incident_id, "priority_score_adjustment": svc.feedback_priority_adjustment(db, num_id)}
