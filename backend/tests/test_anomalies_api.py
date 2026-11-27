import pytest

def test_list_anomalies_empty(empty_client):
    res = empty_client.get("/api/anomalies")
    assert res.status_code == 200
    data = res.json()
    assert data["items"] == []
    assert data["total"] == 0

def test_list_anomalies_populated(engine_client):
    res = engine_client.get("/api/anomalies")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] > 0
    assert len(data["items"]) == data["total"]
    
    first = data["items"][0]
    assert first["id"].startswith("a_")
    assert "date" in first
    assert "merchant_id" in first
    assert "type" in first
    assert "score" in first
    assert "level" in first
    assert "impact_dzd" in first
    assert "incident_id" in first
    assert first["incident_id"].startswith("i_")
    assert "status" in first
    assert "day_type" in first
    assert "holiday_window" in first

def test_list_anomalies_filter_level(engine_client):
    res = engine_client.get("/api/anomalies?level=Critical")
    assert res.status_code == 200
    data = res.json()
    for item in data["items"]:
        assert item["level"] == "Critical"

def test_list_anomalies_filter_min_score(engine_client):
    res = engine_client.get("/api/anomalies?min_score=0.8")
    assert res.status_code == 200
    data = res.json()
    for item in data["items"]:
        assert item["score"] >= 0.8

def test_list_anomalies_filter_include_watch(engine_client):
    # Without include_watch (default false)
    res_no_watch = engine_client.get("/api/anomalies")
    for item in res_no_watch.json()["items"]:
        assert item["is_flagged"] is True

    # With include_watch
    res_watch = engine_client.get("/api/anomalies?include_watch=true")
    assert res_watch.status_code == 200

def test_list_anomalies_sorting(engine_client):
    # Sort by score desc
    res = engine_client.get("/api/anomalies?sort=score&order=desc")
    assert res.status_code == 200
    items = res.json()["items"]
    scores = [it["score"] for it in items]
    assert scores == sorted(scores, reverse=True)

    # Sort by level desc (Critical > High > Medium > Low)
    res = engine_client.get("/api/anomalies?sort=level&order=desc&include_watch=true")
    assert res.status_code == 200
    items = res.json()["items"]
    level_order = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}
    level_ranks = [level_order.get(it["level"], 0) for it in items]
    assert level_ranks == sorted(level_ranks, reverse=True)

def test_list_anomalies_pagination(engine_client):
    res = engine_client.get("/api/anomalies?limit=1&offset=0")
    assert res.status_code == 200
    data = res.json()
    assert len(data["items"]) == 1
    assert data["total"] >= 1

def test_list_anomalies_invalid_params(engine_client):
    # Invalid date range
    res = engine_client.get("/api/anomalies?from=2026-03-10&to=2026-03-01")
    assert res.status_code == 422

    # Invalid level
    res = engine_client.get("/api/anomalies?level=UnknownLevel")
    assert res.status_code == 422
    assert "Invalid level" in res.json()["detail"]

    # Invalid sort
    res = engine_client.get("/api/anomalies?sort=non_existent")
    assert res.status_code == 422
    assert "Invalid sort" in res.json()["detail"]
