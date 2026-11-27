import pytest

def test_list_incidents_empty(empty_client):
    res = empty_client.get("/api/incidents")
    assert res.status_code == 200
    data = res.json()
    assert data["items"] == []
    assert data["total"] == 0

def test_list_incidents_populated(engine_client):
    res = engine_client.get("/api/incidents")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] > 0
    first = data["items"][0]
    assert first["id"].startswith("i_")
    assert "rank" in first
    assert "type" in first
    assert "level" in first
    assert "status" in first
    assert "priority_score" in first
    assert "impact_dzd" in first
    assert "merchants" in first
    assert isinstance(first["merchants"], list)
    assert "first_actions" in first

def test_list_incidents_active_only(engine_client):
    res = engine_client.get("/api/incidents?active_only=true")
    assert res.status_code == 200
    items = res.json()["items"]
    for it in items:
        assert it["status"] in ["Active", "Acknowledged", "Recovering"]

def test_list_incidents_filter_status(engine_client):
    # Default list excludes Dismissed unless status=Dismissed
    res = engine_client.get("/api/incidents?status=Active")
    assert res.status_code == 200
    for it in res.json()["items"]:
        assert it["status"] == "Active"

def test_list_incidents_as_of_replay(engine_client):
    # as_of = 2026-03-25 (past date)
    res = engine_client.get("/api/incidents?date=2026-03-25")
    assert res.status_code == 200
    data = res.json()
    for it in data["items"]:
        assert it["start_date"] <= "2026-03-25"

def test_list_incidents_future_as_of_422(engine_client):
    res = engine_client.get("/api/incidents?date=2099-01-01")
    assert res.status_code == 422
    assert "cannot be after latest data date" in res.json()["detail"]

def test_incident_detail_success(engine_client):
    list_res = engine_client.get("/api/incidents")
    assert list_res.status_code == 200
    iid = list_res.json()["items"][0]["id"]

    res = engine_client.get(f"/api/incidents/{iid}")
    assert res.status_code == 200
    detail = res.json()
    assert detail["id"] == iid
    assert "priority_components" in detail
    assert "impact_pct" in detail["priority_components"]
    assert "merchants" in detail
    assert "stepper" in detail
    assert "timeline" in detail

def test_incident_detail_not_found(engine_client):
    res = engine_client.get("/api/incidents/i_999")
    assert res.status_code == 404
    assert res.json()["detail"] == "Incident not found"
