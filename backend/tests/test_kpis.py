def test_kpis_unfiltered_hand_computed(client):
    resp = client.get("/api/kpis")
    assert resp.status_code == 200
    data = resp.json()

    # Hand-computed from conftest.py:
    # 18 transactions total; 1 refund (-300) excluded from amount -> sum of non-refund amounts = 26900.0
    # rejected count = 4 (M_01 2026-03-24, M_01 2026-03-25, M_03 2026-03-27, M_03 2026-03-29)
    # weighted rejection_rate = 4 / 18 = 0.2222
    assert data["count"] == 18
    assert data["amount"] == 26900.0
    assert data["rejection_rate"] == 0.2222
    assert data["vs_usual"] == {"count": 0.0, "amount": 0.0, "rejection_rate": 0.1722}
    assert data["period"] == {"from": "2026-03-24", "to": "2026-03-29"}


def test_kpis_filters_change_numbers_and_channel_uses_channel_table(client):
    # Merchant filter
    r_m = client.get("/api/kpis", params={"merchant": "M_02"})
    assert r_m.status_code == 200
    d_m = r_m.json()
    assert d_m["count"] == 6
    assert d_m["amount"] == 8800.0
    assert d_m["rejection_rate"] == 0.0

    # Category filter
    r_cat = client.get("/api/kpis", params={"category": "grocery"})
    assert r_cat.status_code == 200
    assert r_cat.json()["count"] == 6

    # Channel filter (switches to merchant_channel_day, success_amount becomes None)
    r_ch = client.get("/api/kpis", params={"channel": "ecom"})
    assert r_ch.status_code == 200
    d_ch = r_ch.json()
    assert d_ch["count"] == 7
    assert d_ch["success_amount"] is None
    assert round(d_ch["rejection_rate"], 4) == round(1 / 7, 4)
    assert d_ch["vs_usual"] == {"count": None, "amount": None, "rejection_rate": None}

    # Date range filter
    r_dt = client.get("/api/kpis", params={"from": "2026-03-28", "to": "2026-03-29"})
    assert r_dt.status_code == 200
    assert r_dt.json()["count"] == 5
    assert r_dt.json()["period"] == {"from": "2026-03-28", "to": "2026-03-29"}


def test_kpis_consistency_with_transactions_summary(client):
    for params in [
        {},
        {"merchant": "M_01"},
        {"category": "retail"},
        {"channel": "pos"},
        {"from": "2026-03-25", "to": "2026-03-27"},
    ]:
        kpis = client.get("/api/kpis", params=params).json()
        txns = client.get("/api/transactions", params=params).json()
        assert kpis["count"] == txns["summary"]["count"]


def test_kpis_bad_date_params_return_422(client):
    r1 = client.get("/api/kpis", params={"from": "not-a-date"})
    assert r1.status_code == 422

    r2 = client.get("/api/kpis", params={"from": "2026-03-29", "to": "2026-03-24"})
    assert r2.status_code == 422
