def test_forecast_alerts_filtering_and_ordering(engine_client):
    # Default: include_low_history=False -> hides M_01 2026-03-30 (low_history=1) and alert='none'
    res = engine_client.get("/api/forecast/alerts", params={"days": 7})
    assert res.status_code == 200
    data = res.json()
    assert data["note"] == "Early warnings: a watch list, not confirmed incidents."
    assert data["total"] == 5
    items = data["items"]
    assert all(not it["low_history"] for it in items)
    # Ordered by date ASC, then p_below/p_above DESC on 2026-04-02
    assert items[0]["date"] == "2026-03-31"
    assert items[0]["weekday"] == "Tuesday"
    assert items[1]["date"] == "2026-04-01"
    assert items[1]["alert"] == "capacity_peak"
    apr2 = [it for it in items if it["date"] == "2026-04-02"]
    assert [it["merchant_id"] for it in apr2] == ["M_01", "M_02", "M_03"]

    # Filter by alert=capacity_peak
    res_cp = engine_client.get("/api/forecast/alerts", params={"alert": "capacity_peak"})
    assert res_cp.status_code == 200
    assert res_cp.json()["total"] == 1
    assert res_cp.json()["items"][0]["merchant_id"] == "M_02"

    # include_low_history=True brings back M_01 2026-03-30
    res_lh = engine_client.get("/api/forecast/alerts", params={"include_low_history": True})
    assert res_lh.status_code == 200
    assert res_lh.json()["total"] == 6


def test_forecast_alerts_validation(engine_client):
    assert engine_client.get("/api/forecast/alerts", params={"days": 0}).status_code == 422
    assert engine_client.get("/api/forecast/alerts", params={"alert": "bad"}).status_code == 422
    assert engine_client.get("/api/forecast/alerts", params={"alert_level": "bad"}).status_code == 422
    assert engine_client.get("/api/forecast/alerts", params={"scope": "bad"}).status_code == 422
