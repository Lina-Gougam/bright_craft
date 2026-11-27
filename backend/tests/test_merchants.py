from sqlalchemy import text
from app.api.deps import get_db
from app.main import app


def test_merchants_search_filter_and_sort_options(client):
    # Search
    r_search = client.get("/api/merchants", params={"search": "m_02"})
    assert r_search.status_code == 200
    assert [m["id"] for m in r_search.json()["items"]] == ["M_02"]

    # Category filter
    r_cat = client.get("/api/merchants", params={"category": "retail"})
    assert r_cat.status_code == 200
    assert [m["id"] for m in r_cat.json()["items"]] == ["M_01", "M_03"]

    # Volume desc
    r_vol = client.get("/api/merchants", params={"sort": "volume", "order": "desc"})
    assert r_vol.status_code == 200
    vols = [m["txn_count_total"] for m in r_vol.json()["items"]]
    assert vols == sorted(vols, reverse=True)

    # Anomalies desc
    r_an = client.get("/api/merchants", params={"sort": "anomalies", "order": "desc"})
    assert r_an.status_code == 200
    assert r_an.json()["items"][0]["id"] == "M_01"
    assert r_an.json()["items"][0]["active_anomalies"] == 2


def test_merchants_null_health_sorts_last_in_both_directions(client):
    # Set health_score on M_01 and M_03, leave M_02 NULL
    override_gen = app.dependency_overrides[get_db]()
    db = next(override_gen)
    try:
        db.execute(text("UPDATE merchants SET health_score = 85.0, health_band = 'green' WHERE merchant_id = 'M_01'"))
        db.execute(text("UPDATE merchants SET health_score = 60.0, health_band = 'amber' WHERE merchant_id = 'M_03'"))
        db.commit()
    finally:
        try:
            next(override_gen)
        except StopIteration:
            pass

    r_asc = client.get("/api/merchants", params={"sort": "health", "order": "asc"})
    assert r_asc.status_code == 200
    assert [m["id"] for m in r_asc.json()["items"]] == ["M_03", "M_01", "M_02"]

    r_desc = client.get("/api/merchants", params={"sort": "health", "order": "desc"})
    assert r_desc.status_code == 200
    assert [m["id"] for m in r_desc.json()["items"]] == ["M_01", "M_03", "M_02"]


def test_merchant_detail_and_404(client):
    r_ok = client.get("/api/merchants/M_02")
    assert r_ok.status_code == 200
    data = r_ok.json()
    assert data["profile"]["id"] == "M_02"
    assert len(data["weekday_profile"]) == 7
    assert [w["weekday"] for w in data["weekday_profile"]] == list(range(7))
    # Saturday (weekday=5) was a zero-day for M_02, so n_days=0 and nulls
    sat = data["weekday_profile"][5]
    assert sat["n_days"] == 0
    assert sat["avg_count"] is None
    assert data["segment"] is None
    assert isinstance(data["anomalies"], list)

    r_404 = client.get("/api/merchants/UNKNOWN_MERCHANT")
    assert r_404.status_code == 404
    assert r_404.json()["detail"] == "Merchant not found"


def test_merchant_series_aligned_and_404(client):
    r_ok = client.get("/api/merchants/M_01/series", params={"metric": "count"})
    assert r_ok.status_code == 200
    data = r_ok.json()
    n = len(data["points"])
    assert n == 6
    assert len(data["expected"]) == n
    assert len(data["lower"]) == n
    assert len(data["upper"]) == n
    assert all(v is not None for v in data["expected"])
    assert all(v is None for v in data["lower"])
    assert all(v is None for v in data["upper"])
    assert len(data["anomalies"]) == 2
    assert data["anomalies"][0]["anomaly_id"] in ("a_0001", "a_0004")

    r_404 = client.get("/api/merchants/UNKNOWN_MERCHANT/series")
    assert r_404.status_code == 404


def test_merchant_series_lower_upper_when_scores_loaded(scores_client):
    r_cnt = scores_client.get("/api/merchants/M_01/series", params={"metric": "count"})
    assert r_cnt.status_code == 200
    d_cnt = r_cnt.json()
    # 2026-03-24, 2026-03-25, 2026-03-29 have scores in scores_csv_dir
    dates = [p["date"] for p in d_cnt["points"]]
    idx24 = dates.index("2026-03-24")
    idx26 = dates.index("2026-03-26")
    assert d_cnt["lower"][idx24] == 1.0
    assert d_cnt["upper"][idx24] == 4.0
    assert d_cnt["lower"][idx26] is None
    assert d_cnt["upper"][idx26] is None

    # Non-count metric stays null
    r_amt = scores_client.get("/api/merchants/M_01/series", params={"metric": "amount"})
    assert r_amt.status_code == 200
    assert all(v is None for v in r_amt.json()["lower"])
