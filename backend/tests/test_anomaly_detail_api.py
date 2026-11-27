import pytest

def test_anomaly_detail_not_found(engine_client):
    res = engine_client.get("/api/anomalies/a_9999")
    assert res.status_code == 404
    assert res.json()["detail"] == "Anomaly not found"

def test_anomaly_detail_invalid_id(engine_client):
    res = engine_client.get("/api/anomalies/bad_id")
    assert res.status_code == 422
    assert "Invalid anomaly id format" in res.json()["detail"]

def test_anomaly_detail_success(engine_client):
    list_res = engine_client.get("/api/anomalies")
    assert list_res.status_code == 200
    first_item = list_res.json()["items"][0]
    aid = first_item["id"]

    res = engine_client.get(f"/api/anomalies/{aid}")
    assert res.status_code == 200
    detail = res.json()
    assert detail["id"] == aid
    assert detail["merchant"]["id"] == first_item["merchant_id"]
    assert "level" in detail
    assert "score" in detail
    assert "observed" in detail
    assert "expected" in detail
    assert "impact_dzd" in detail
    assert "incident_id" in detail
    assert "who_acts" in detail
    assert "first_actions" in detail
    assert "holiday" in detail

def test_anomaly_evidence_success(engine_client):
    list_res = engine_client.get("/api/anomalies")
    assert list_res.status_code == 200
    aid = list_res.json()["items"][0]["id"]

    res = engine_client.get(f"/api/anomalies/{aid}/evidence")
    assert res.status_code == 200
    ev = res.json()
    assert "windows" in ev
    assert "counts" in ev
    assert "amounts" in ev
    assert "rates" in ev
    assert "channels" in ev
    assert "peers" in ev
    assert isinstance(ev["channels"], list)
