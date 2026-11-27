def test_trends_day_zero_filled_and_no_future_dates(client):
    # Filter to M_02 which has a zero-day on 2026-03-28
    resp = client.get("/api/trends", params={"metric": "rejection_rate", "merchant": "M_02"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["metric"] == "rejection_rate"
    assert data["granularity"] == "day"
    assert len(data["points"]) == 6
    dates = [p["date"] for p in data["points"]]
    assert dates == [
        "2026-03-24",
        "2026-03-25",
        "2026-03-26",
        "2026-03-27",
        "2026-03-28",
        "2026-03-29",
    ]
    # Zero-day (2026-03-28) has rate == None
    mar28 = [p for p in data["points"] if p["date"] == "2026-03-28"][0]
    assert mar28["value"] is None

    # Count on zero-day is 0
    resp_cnt = client.get("/api/trends", params={"metric": "count", "merchant": "M_02"})
    mar28_cnt = [p for p in resp_cnt.json()["points"] if p["date"] == "2026-03-28"][0]
    assert mar28_cnt["value"] == 0


def test_trends_hour_granularity_ok_and_422_when_null_hours(client):
    # 2026-03-24 has valid hourly timestamps
    resp_ok = client.get(
        "/api/trends",
        params={"metric": "amount", "granularity": "hour", "from": "2026-03-24", "to": "2026-03-24"},
    )
    assert resp_ok.status_code == 200
    pts = resp_ok.json()["points"]
    assert len(pts) == 3
    assert pts[0]["ts"] == "2026-03-24 09:00"

    # 2026-03-26 only has date-only timestamps (hour IS NULL) -> 422
    resp_422 = client.get(
        "/api/trends",
        params={"metric": "count", "granularity": "hour", "from": "2026-03-26", "to": "2026-03-26"},
    )
    assert resp_422.status_code == 422
    assert "no time part" in resp_422.json()["detail"].lower()


def test_trends_invalid_metric_returns_422(client):
    resp = client.get("/api/trends", params={"metric": "invalid_metric"})
    assert resp.status_code == 422


def test_trends_anomaly_markers_match_anomalies_api(engine_client):
    t_resp = engine_client.get("/api/trends")
    assert t_resp.status_code == 200
    markers = t_resp.json()["anomaly_markers"]

    a_resp = engine_client.get("/api/anomalies")
    assert a_resp.status_code == 200
    assert len(markers) == a_resp.json()["total"]
    assert markers[0]["anomaly_id"] == "a_0001"
    assert markers[0]["merchant_id"] == "M_01"
