import pytest
from sqlalchemy import text
from app.db import get_session

def test_incident_status_update_flow(engine_client):
    list_res = engine_client.get("/api/incidents")
    assert list_res.status_code == 200
    items = list_res.json()["items"]
    resolved_items = [it for it in items if it["status"] == "Resolved"]
    if resolved_items:
        res_conflict = engine_client.post(f"/api/incidents/{resolved_items[0]['id']}/status", json={"status": "Acknowledged", "actor": "agent_smith"})
        assert res_conflict.status_code == 409
        assert "Incident is already resolved" in res_conflict.json()["detail"]

    iid = items[0]["id"]
    if items[0]["status"] == "Resolved":
        from app.main import app
        from app.api.deps import get_db
        override = app.dependency_overrides.get(get_db)
        session = next(override())
        num_id = int(iid.split("_")[1])
        session.execute(text("UPDATE incidents SET auto_status = 'Active', status = 'Active' WHERE id = :iid"), {"iid": num_id})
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
