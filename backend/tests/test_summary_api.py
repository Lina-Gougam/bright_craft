import pytest

def test_summary_empty_db(empty_client):
    res = empty_client.get("/api/summary")
    assert res.status_code == 200
    data = res.json()
    assert data["date"] is None
    assert data["text"] == "No data loaded yet."
    assert data["status"] is None
    assert data["active_incidents"]["total"] == 0
    assert data["money_at_risk"] == 0.0

def test_summary_populated(engine_client):
    res = engine_client.get("/api/summary")
    assert res.status_code == 200
    data = res.json()
    assert data["date"] is not None
    assert data["status"] in ["Stable", "Watch", "Disrupted"]
    assert "text" in data
    assert len(data["text"]) > 0
    assert "active_incidents" in data
    assert "money_at_risk" in data
    assert data["money_at_risk"] >= 0.0

    # Test as_of parameter
    res_as_of = engine_client.get("/api/summary?date=2026-03-25")
    assert res_as_of.status_code == 200
    assert res_as_of.json()["date"] == "2026-03-25"

    # Future as_of raises 422
    res_future = engine_client.get("/api/summary?date=2099-01-01")
    assert res_future.status_code == 422
