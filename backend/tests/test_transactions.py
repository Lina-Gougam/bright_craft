import csv
import io


def _assert_no_card_keys(obj):
    forbidden_keys = {"masked_pan", "pan", "card", "card_number"}
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert str(k).lower() not in forbidden_keys, f"Forbidden card key found: {k}"
            _assert_no_card_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_card_keys(item)


def test_transactions_pagination_and_full_summary(client):
    p1 = client.get("/api/transactions", params={"page": 1, "page_size": 5})
    p2 = client.get("/api/transactions", params={"page": 2, "page_size": 5})
    assert p1.status_code == 200
    assert p2.status_code == 200

    d1, d2 = p1.json(), p2.json()
    _assert_no_card_keys(d1)

    assert len(d1["items"]) == 5
    assert len(d2["items"]) == 5
    assert d1["items"] != d2["items"]
    assert d1["total"] == 18
    assert d2["total"] == 18
    # Summary covers all 18 rows, excluding the -300 refund from amount
    assert d1["summary"] == d2["summary"]
    assert d1["summary"]["count"] == 18
    assert d1["summary"]["amount"] == 26900.0
    assert d1["summary"]["rejection_rate"] == 0.2222


def test_transactions_page_size_over_200_returns_422(client):
    resp = client.get("/api/transactions", params={"page_size": 201})
    assert resp.status_code == 422


def test_transactions_status_filter_and_bad_status(client):
    r_rej = client.get("/api/transactions", params={"status": "rejected"})
    assert r_rej.status_code == 200
    assert r_rej.json()["total"] == 4

    r_bad = client.get("/api/transactions", params={"status": "bogus"})
    assert r_bad.status_code == 422


def test_transactions_export_csv_and_no_card_column(client):
    resp = client.get("/api/transactions/export")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    assert "attachment" in resp.headers["content-disposition"]

    reader = csv.reader(io.StringIO(resp.text))
    rows = list(reader)
    header = rows[0]
    assert header == ["ts", "date", "merchant_id", "category", "channel", "status_group", "amount", "is_refund"]
    for col in header:
        assert col.lower() not in {"masked_pan", "pan", "card", "card_number"}
    assert len(rows) == 19  # 1 header + 18 rows
