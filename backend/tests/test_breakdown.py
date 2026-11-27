def test_breakdown_dimensions_and_shares_sum_to_one(client):
    for by in ("channel", "category", "merchant"):
        resp = client.get("/api/breakdown", params={"by": by})
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == len(data["items"])
        assert data["total"] > 0

        # Shares sum to ~1.0 (allowing rounding to 4 decimals)
        total_share = sum(item["share_of_count"] for item in data["items"])
        assert abs(total_share - 1.0) < 0.001

        # Sorted by count desc
        counts = [item["count"] for item in data["items"]]
        assert counts == sorted(counts, reverse=True)


def test_breakdown_merchant_includes_anomaly_count(client):
    resp = client.get("/api/breakdown", params={"by": "merchant"})
    assert resp.status_code == 200
    by_key = {item["key"]: item for item in resp.json()["items"]}
    assert by_key["M_01"]["anomalies"] == 2
    assert by_key["M_02"]["anomalies"] == 2


def test_breakdown_invalid_dimension_returns_422(client):
    resp = client.get("/api/breakdown", params={"by": "invalid_dim"})
    assert resp.status_code == 422
