def _assert_no_card_keys(obj):
    forbidden_keys = {"masked_pan", "pan", "card", "card_number"}
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert str(k).lower() not in forbidden_keys, f"Forbidden card key found: {k}"
            _assert_no_card_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_card_keys(item)


def test_all_endpoints_safe_on_empty_db(empty_client):
    endpoints_200 = [
        ("/api/health", {}),
        ("/api/filters", {}),
        ("/api/compare/options", {}),
        ("/api/compare", {"mode": "merchant", "a": "M_01", "b": "M_02"}),
        ("/api/kpis", {}),
        ("/api/trends", {}),
        ("/api/trends", {"granularity": "hour"}),
        ("/api/breakdown", {"by": "channel"}),
        ("/api/breakdown", {"by": "category"}),
        ("/api/breakdown", {"by": "merchant"}),
        ("/api/merchants", {}),
        ("/api/transactions", {}),
        ("/api/config", {}),
        ("/api/anomalies", {}),
        ("/api/incidents", {}),
        ("/api/summary", {}),
        ("/api/forecast", {}),
        ("/api/forecast/alerts", {}),
        ("/api/replay", {"date": "2026-03-29"}),
        ("/api/replay/days", {}),
        ("/api/evaluation", {}),
    ]

    for path, params in endpoints_200:
        resp = empty_client.get(path, params=params)
        assert resp.status_code == 200, f"{path} failed on empty DB: {resp.text}"
        _assert_no_card_keys(resp.json())

    assert empty_client.get("/api/summary").json()["text"] == "No data loaded yet."

    # Export CSV on empty DB returns 200 with header only
    r_exp = empty_client.get("/api/transactions/export")
    assert r_exp.status_code == 200
    assert r_exp.text.strip() == "ts,date,merchant_id,category,channel,status_group,amount,is_refund"

    r_exp_an = empty_client.get("/api/export/anomalies.csv")
    assert r_exp_an.status_code == 200
    assert r_exp_an.text.strip().startswith("id,merchant_id,date,anomaly_score")

    # Unknown resources return 404, not 500
    assert empty_client.get("/api/merchants/M_01").status_code == 404
    assert empty_client.get("/api/compare/peers", params={"merchant": "M_01"}).status_code == 404
    assert empty_client.get("/api/merchants/M_01/series").status_code == 404
    assert empty_client.get("/api/anomalies/a_0001").status_code == 404
    assert empty_client.get("/api/anomalies/a_0001/evidence").status_code == 404
    assert empty_client.post("/api/notify-draft", json={"anomaly_id": "a_0001", "recipient": "merchant", "language": "en"}).status_code == 404
    assert empty_client.get("/api/incidents/i_001").status_code == 404
