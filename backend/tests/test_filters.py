def test_filters_returns_expected_options(client):
    resp = client.get("/api/filters")
    assert resp.status_code == 200
    data = resp.json()

    assert len(data["merchants"]) == 3
    assert [m["id"] for m in data["merchants"]] == ["M_01", "M_02", "M_03"]
    assert data["categories"] == ["grocery", "retail"]
    assert data["channels"] == ["ecom", "pos", "unknown"]
    assert data["date_min"] == "2026-03-24"
    assert data["date_max"] == "2026-03-29"
    assert data["data_as_of"] == "2026-03-29"
