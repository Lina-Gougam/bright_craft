import pytest
from sqlalchemy import text
from app.db import get_session

def test_incident_status_update_flow(engine_client):
    list_res = engine_client.get("/api/incidents")
    assert list_res.status_code == 200
    iid = list_res.json()["items"][0]["id"]

    # In engine_db, the incident's anomaly was on 2026-03-25, so by 2026-03-29 it auto-resolved (409 on resolved).
    res_conflict = engine_client.post(f"/api/incidents/{iid}/status", json={"status": "Acknowledged", "actor": "agent_smith"})
    assert res_conflict.status_code == 409
    assert "Incident is already resolved" in res_conflict.json()["detail"]

    # Reopen / set auto_status to Active in DB to test operator state transitions
    from app.main import app
    from app.api.deps import get_db
    override = app.dependency_overrides.get(get_db)
    session = next(override())
    session.execute(text("UPDATE incidents SET auto_status = 'Active', status = 'Active' WHERE id = 1"))
    session.commit()
    session.close()

    # 1. Acknowledge
    ack_res = engine_client.post(f"/api/incidents/{iid}/status", json={"status": "Acknowledged", "actor": "agent_smith"})
    assert ack_res.status_code == 200
    ack_data = ack_res.json()
    assert ack_data["id"] == iid
    assert ack_data["status"] == "Acknowledged"

    # Verify detail shows updated status and timeline
    det_res = engine_client.get(f"/api/incidents/{iid}")
    assert det_res.status_code == 200
    assert det_res.json()["status"] == "Acknowledged"
    timeline = det_res.json()["timeline"]
    assert len(timeline) >= 1
    assert timeline[-1]["status"] == "Acknowledged"
    assert timeline[-1]["actor"] == "agent_smith"

    # 2. Reopen back to Active
    act_res = engine_client.post(f"/api/incidents/{iid}/status", json={"status": "Active", "actor": "agent_smith", "note": "Reopening"})
    assert act_res.status_code == 200
    assert act_res.json()["status"] == "Active"

    # 3. Dismiss requires a non-empty note
    dis_fail = engine_client.post(f"/api/incidents/{iid}/status", json={"status": "Dismissed", "actor": "agent_smith", "note": ""})
    assert dis_fail.status_code == 422
    assert "A non-empty note is required when dismissing an incident." in dis_fail.json()["detail"]

    # 4. Dismiss successfully
    dis_res = engine_client.post(f"/api/incidents/{iid}/status", json={"status": "Dismissed", "actor": "agent_smith", "note": "False positive"})
    assert dis_res.status_code == 200
    assert dis_res.json()["status"] == "Dismissed"

def test_incident_status_forbidden_transitions(engine_client):
    list_res = engine_client.get("/api/incidents")
    iid = list_res.json()["items"][0]["id"]

    # Operator cannot set Recovering or Resolved directly
    for forbidden_st in ["Recovering", "Resolved"]:
        res = engine_client.post(f"/api/incidents/{iid}/status", json={"status": forbidden_st, "actor": "agent_smith"})
        assert res.status_code == 422
        assert "cannot be set by operator" in res.json()["detail"]

    # Unknown status
    res = engine_client.post(f"/api/incidents/{iid}/status", json={"status": "Closed", "actor": "agent_smith"})
    assert res.status_code == 422
