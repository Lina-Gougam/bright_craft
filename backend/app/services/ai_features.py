"""Services for the additive AI features merged into this repo (Tasks A, B, D, F, G, I).

Every read here is a plain query over tables the pipeline.ai_feature_merge step already
populated (new_merchant_estimates, contactless_alerts, shared_incidents, shared_incident_notes,
slow_degradation_warnings, threshold_simulation) or a tiny, append-only write
(anomaly_feedback) -- none of this changes is_anomaly, anomaly_score, or any detector output.
"""
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from pipeline import bank_report as bank_report_engine


def _as_dict(row) -> Dict[str, Any]:
    values = row._mapping if hasattr(row, "_mapping") else row
    return dict(values)


def _rows(session: Session, sql: str, params: Optional[dict] = None) -> List[Dict[str, Any]]:
    res = session.execute(text(sql), params or {})
    return [_as_dict(r) for r in res.fetchall()]


def _one(session: Session, sql: str, params: Optional[dict] = None) -> Optional[Dict[str, Any]]:
    row = session.execute(text(sql), params or {}).fetchone()
    return _as_dict(row) if row is not None else None


def _config(session: Session, key: str) -> dict:
    row = session.execute(text("SELECT value FROM config WHERE key = :k"), {"k": key}).fetchone()
    return json.loads(row[0]) if row and row[0] is not None else {}


# --------------------------------------------------------------------------- Task A
def new_merchant_baseline(session: Session, merchant_id: str) -> Dict[str, Any]:
    items = _rows(session, "SELECT merchant_id, date, active_days, own_weight, method, category, "
                           "neighbours_json, usual_count, usual_amount, low_confidence, explanation "
                           "FROM new_merchant_estimates WHERE merchant_id = :m ORDER BY date",
                 {"m": merchant_id})
    for it in items:
        it["neighbours"] = json.loads(it.pop("neighbours_json"))
        it["low_confidence"] = bool(it["low_confidence"])
    return {"merchant_id": merchant_id, "estimates": items}


def contactless_alerts(session: Session, limit: int = 50) -> List[Dict[str, Any]]:
    return _rows(session, "SELECT merchant_id, rank, queue_category, payments, first_date, last_date, "
                          "highest_amount, total_amount, recent_payments, recent_amount, other_attempts, "
                          "status, limit_dzd, message_en, message_fr FROM contactless_alerts "
                          "ORDER BY rank LIMIT :n", {"n": limit})


# --------------------------------------------------------------------------- Task B
def shared_incidents(session: Session, date_from: Optional[str] = None, date_to: Optional[str] = None) -> List[Dict[str, Any]]:
    where = "1=1"
    params: Dict[str, Any] = {}
    if date_from:
        where += " AND date >= :df"
        params["df"] = date_from
    if date_to:
        where += " AND date <= :dt"
        params["dt"] = date_to
    items = _rows(session, f"SELECT id, date, scope, value, observed_rate, usual_rate, n_affected, "
                          f"n_active_merchants, affected_share, affected_merchants_json, explanation, "
                          f"linked_anomaly_ids_json, n_linked_flags, incident_id FROM shared_incidents "
                          f"WHERE {where} ORDER BY date DESC", params)
    for it in items:
        it["affected_merchants"] = json.loads(it.pop("affected_merchants_json"))
        it["linked_anomaly_ids"] = json.loads(it.pop("linked_anomaly_ids_json"))
    return items


# --------------------------------------------------------------------------- Task D
def slow_degradation_warnings(session: Session, merchant_id: Optional[str] = None) -> List[Dict[str, Any]]:
    where = "1=1"
    params: Dict[str, Any] = {}
    if merchant_id:
        where += " AND merchant_id = :m"
        params["m"] = merchant_id
    return _rows(session, f"SELECT id, merchant_id, start_date, end_date, worst_signal, ratio_now, "
                         f"slope_7, projected_ratio_in_7_days, explanation FROM slow_degradation_warnings "
                         f"WHERE {where} ORDER BY start_date DESC", params)


# --------------------------------------------------------------------------- Task F
def threshold_simulation(session: Session) -> Dict[str, Any]:
    real = _rows(session, "SELECT unit_threshold, raw_threshold, is_saved_threshold, alerts, true_found, "
                         "missed, false_alarms, precision, recall, episode_precision, episode_recall, "
                         "review_minutes FROM threshold_simulation WHERE synthetic = 0 ORDER BY unit_threshold")
    synthetic = _rows(session, "SELECT unit_threshold, raw_threshold, is_saved_threshold, alerts, true_found, "
                              "missed, false_alarms, precision, recall, episode_precision, episode_recall, "
                              "review_minutes FROM threshold_simulation WHERE synthetic = 1 ORDER BY unit_threshold")
    for it in real + synthetic:
        it["is_saved_threshold"] = bool(it["is_saved_threshold"])
    return {"real": real, "synthetic": synthetic,
            "note": "Real-data rows use only real labelled training merchant-days; synthetic rows are a "
                    "clearly marked invented score distribution, never mixed with the real rows. Nothing "
                    "here changes the saved threshold, is_anomaly or anomaly_score."}


# --------------------------------------------------------------------------- Task G
VALID_FEEDBACK_ACTIONS = ("confirm", "dismiss", "undo")


def submit_feedback(session: Session, anomaly_id: int, action: str, reason: Optional[str], actor: Optional[str],
                    now: datetime) -> Dict[str, Any]:
    if action not in VALID_FEEDBACK_ACTIONS:
        raise HTTPException(422, f"action must be one of {VALID_FEEDBACK_ACTIONS}")
    exists = session.execute(text("SELECT 1 FROM anomalies WHERE id = :id"), {"id": anomaly_id}).fetchone()
    if not exists:
        raise HTTPException(404, f"unknown anomaly id: {anomaly_id}")
    ts = now.astimezone(timezone.utc).isoformat(timespec="seconds")
    session.execute(
        text("INSERT INTO anomaly_feedback (anomaly_id, action, reason, actor, ts) "
            "VALUES (:a, :act, :r, :actor, :ts)"),
        {"a": anomaly_id, "act": action, "r": reason, "actor": actor, "ts": ts},
    )
    session.commit()
    return {"anomaly_id": anomaly_id, "action": action, "reason": reason, "actor": actor, "ts": ts}


def feedback_log(session: Session, anomaly_id: Optional[int] = None) -> List[Dict[str, Any]]:
    where, params = "1=1", {}
    if anomaly_id is not None:
        where, params = "anomaly_id = :a", {"a": anomaly_id}
    return _rows(session, f"SELECT id, anomaly_id, action, reason, actor, ts FROM anomaly_feedback "
                         f"WHERE {where} ORDER BY ts DESC", params)


def feedback_priority_adjustment(session: Session, incident_id: int) -> float:
    """Small, config-driven nudge (never a replacement) to an incident's existing priority_score:
    confirmed_boost * (confirmed share of its flagged days) - dismissed_penalty * (dismissed
    share). 'undo' cancels the most recent confirm/dismiss for that anomaly before the share is
    computed. Returns 0.0 if there is no feedback yet for this incident's anomalies."""
    weights = _config(session, "feedback_weights")
    boost = float(weights.get("confirmed_boost", 0.05))
    penalty = float(weights.get("dismissed_penalty", 0.15))
    flagged = _rows(session, "SELECT id FROM anomalies WHERE incident_id = :i AND is_flagged = 1", {"i": incident_id})
    if not flagged:
        return 0.0
    ids = [r["id"] for r in flagged]
    placeholders = ", ".join(f":a{i}" for i in range(len(ids)))
    params = {f"a{i}": v for i, v in enumerate(ids)}
    log = _rows(session, f"SELECT anomaly_id, action, ts FROM anomaly_feedback "
                        f"WHERE anomaly_id IN ({placeholders}) ORDER BY ts", params)
    effective: Dict[int, Optional[str]] = {}
    for row in log:
        if row["action"] == "undo":
            effective[row["anomaly_id"]] = None
        else:
            effective[row["anomaly_id"]] = row["action"]
    confirmed = sum(1 for v in effective.values() if v == "confirm")
    dismissed = sum(1 for v in effective.values() if v == "dismiss")
    n = len(ids)
    return round(boost * (confirmed / n) - penalty * (dismissed / n), 4)


# --------------------------------------------------------------------------- Task I
def bank_report(session: Session, merchant_id: str) -> Dict[str, Any]:
    m = _one(session, "SELECT merchant_id, category, first_seen, last_seen, active_days, is_new "
                      "FROM merchants WHERE merchant_id = :m", {"m": merchant_id})
    if not m:
        raise HTTPException(404, f"unknown merchant: {merchant_id}")

    anomalies = _rows(session, "SELECT date, type, level, impact_dzd FROM anomalies WHERE merchant_id = :m "
                               "AND is_flagged = 1 ORDER BY date DESC", {"m": merchant_id})
    impact_row = session.execute(
        text("SELECT COALESCE(SUM(impact_dzd), 0) FROM anomalies WHERE merchant_id = :m AND is_flagged = 1"),
        {"m": merchant_id},
    ).fetchone()
    impact = float(impact_row[0]) if impact_row and impact_row[0] is not None else 0.0
    active_incidents_row = session.execute(
        text("SELECT COUNT(DISTINCT incident_id) FROM anomalies WHERE merchant_id = :m AND is_flagged = 1 "
            "AND incident_id IS NOT NULL"),
        {"m": merchant_id},
    ).fetchone()
    active_incidents = int(active_incidents_row[0]) if active_incidents_row and active_incidents_row[0] else 0

    baseline = _one(session, "SELECT method, own_weight, usual_count, usual_amount, explanation FROM "
                             "new_merchant_estimates WHERE merchant_id = :m ORDER BY date DESC LIMIT 1",
                    {"m": merchant_id})

    contactless = _one(session, "SELECT payments, limit_dzd, first_date, last_date FROM contactless_alerts "
                                "WHERE merchant_id = :m", {"m": merchant_id})

    slow = _rows(session, "SELECT worst_signal, start_date, ratio_now, projected_ratio_in_7_days FROM "
                          "slow_degradation_warnings WHERE merchant_id = :m ORDER BY start_date DESC",
                {"m": merchant_id})

    shared = []
    for s in _rows(session, "SELECT date, scope, value, observed_rate, usual_rate, affected_merchants_json "
                            "FROM shared_incidents ORDER BY date DESC"):
        affected = json.loads(s.pop("affected_merchants_json"))
        if merchant_id in affected:
            shared.append(s)

    forecast = _rows(session, "SELECT date, yhat AS value, lower AS low, upper AS high, alert FROM forecasts "
                              "WHERE scope = 'merchant' AND merchant_id = :m AND metric = 'txn_count' "
                              "ORDER BY date LIMIT 7", {"m": merchant_id})

    data = {"merchant": m, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "anomalies": anomalies, "anomaly_count": len(anomalies), "total_impact_dzd": round(impact, 2),
            "active_incident_count": active_incidents, "new_merchant_baseline": baseline,
            "contactless": contactless, "slow_degradation": slow, "shared_incidents": shared,
            "forecast": forecast}
    return {"merchant_id": merchant_id, "generated_at": data["generated_at"],
            "markdown": bank_report_engine.render(data)}
