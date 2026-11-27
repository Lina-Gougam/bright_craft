def test_config_returns_parsed_json_and_null_threshold(client):
    resp = client.get("/api/config")
    assert resp.status_code == 200
    data = resp.json()

    assert data["threshold"] is None
    assert isinstance(data["bands"], dict)
    assert data["bands"]["critical_score"] == 0.85
    assert isinstance(data["costs"], dict)
    assert "all" in data
    assert data["all"]["cluster_min_size"]["value"] == 5
    assert data["all"]["dashboard_banner"]["value"] == "Welcome to SATIM Analytics"
