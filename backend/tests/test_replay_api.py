def test_replay_time_isolation_and_in_sample(engine_client):
    # Range is [2026-03-24, 2026-03-29], trained_through is 2026-03-28
    res_past = engine_client.get("/api/replay", params={"date": "2026-03-25"})
    assert res_past.status_code == 200
    d_past = res_past.json()
    assert d_past["date"] == "2026-03-25"
    assert d_past["range"] == {"from": "2026-03-24", "to": "2026-03-29"}
    assert d_past["detector_trained_through"] == "2026-03-28"
    assert d_past["in_sample"] is True
    # Only M_01 anomaly (2026-03-25) fired on this date; future anomalies (03-27, 03-28, 03-29) must not appear
    assert len(d_past["alerts_fired"]) == 1
    assert d_past["alerts_fired"][0]["id"] == "a_0001"
    # merchant_states ordered lowest score first
    scores = [m["score"] for m in d_past["merchant_states"] if m["score"] is not None]
    assert scores == sorted(scores)

    # 2026-03-29 is after trained_through (2026-03-28) -> in_sample=False
    res_last = engine_client.get("/api/replay", params={"date": "2026-03-29"})
    assert res_last.status_code == 200
    assert res_last.json()["in_sample"] is False

    # Out of range -> 422 with allowed range
    res_oob = engine_client.get("/api/replay", params={"date": "2026-03-01"})
    assert res_oob.status_code == 422
    assert "2026-03-24" in res_oob.json()["detail"]


def test_replay_days_matches_replay_endpoint(engine_client):
    days_res = engine_client.get("/api/replay/days")
    assert days_res.status_code == 200
    days_items = {it["date"]: it for it in days_res.json()["items"]}
    assert len(days_items) == 6

    for sample_date in ["2026-03-25", "2026-03-27", "2026-03-29"]:
        r = engine_client.get("/api/replay", params={"date": sample_date}).json()
        d = days_items[sample_date]
        assert d["active_incidents"] == r["incidents_active"]["total"]
        assert d["alerts_fired"] == len(r["alerts_fired"])
        assert d["network_health"] == r["network_health"]
