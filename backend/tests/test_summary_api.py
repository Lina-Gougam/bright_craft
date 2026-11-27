import pytest

def test_summary_empty_db(empty_client):
    res = empty_client.get("/api/summary")
    assert res.status_code == 200
    data = res.json()
    assert data["date"] is None
    assert data["text"] == "No data loaded yet."
    assert data["status"] is None
    assert data["active_incidents"]["total"] == 0
    assert data["money_at_risk"] == 0.0

def test_summary_populated(engine_client):
    res = engine_client.get("/api/summary")
    assert res.status_code == 200
    data = res.json()
    assert data["date"] is not None
    assert data["status"] in ["Stable", "Watch", "Disrupted"]
    assert "text" in data
    assert len(data["text"]) > 0
    assert "active_incidents" in data
    assert "money_at_risk" in data
    assert data["money_at_risk"] >= 0.0

    # Test as_of parameter
    res_as_of = engine_client.get("/api/summary?date=2026-03-25")
    assert res_as_of.status_code == 200
    assert res_as_of.json()["date"] == "2026-03-25"

    # Future as_of raises 422
    res_future = engine_client.get("/api/summary?date=2099-01-01")
    assert res_future.status_code == 422


def test_summary_forecast_warning_rules(engine_client):
    from sqlalchemy import text
    from app.main import app
    from app.api.deps import get_db

    # 1. With default config (horizon=7, min_alert_level='likely', min_merchants=3):
    # Network expected_drop on 2026-03-31 (Tuesday) is earliest and preferred over 2026-04-02 merchant drops!
    res = engine_client.get("/api/summary")
    assert res.status_code == 200
    data = res.json()
    fw = data["forecast_warning"]
    assert fw is not None
    assert fw["date"] == "2026-03-31"
    assert fw["weekday"] == "Tuesday"
    assert fw["scope"] == "network"
    assert fw["alert"] == "expected_drop"
    assert "Expected drop on Tuesday." in data["text"]

    # Forbidden-word & jargon scan on generated summary text
    bad_terms = ["fr" + "aud", "z_score", "isolation_forest", "hdbscan", "kmeans", "p_value", "out_of_fold", "model_prob", "rule_score"]
    low_txt = data["text"].lower()
    for term in bad_terms:
        assert term not in low_txt

    # 2. Remove network alert and verify merchant-count fallback (>=3 on 2026-04-02 Thursday, skipping 2026-04-01 single merchant)
    override = app.dependency_overrides.get(get_db)
    db = next(override())
    db.execute(text("DELETE FROM look_ahead WHERE scope = 'network' AND alert != 'none'"))
    db.commit()
    db.close()

    res_m = engine_client.get("/api/summary")
    assert res_m.status_code == 200
    fw_m = res_m.json()["forecast_warning"]
    assert fw_m["date"] == "2026-04-02"
    assert fw_m["weekday"] == "Thursday"
    assert fw_m["scope"] == "merchant"
    assert fw_m["merchants_count"] == 3
    assert "3 merchants expected below normal on Thursday." in res_m.json()["text"]

    # 3. Raise merchant_alert_min_count to 5 -> no qualifying alert -> forecast_warning is None
    db = next(override())
    db.execute(
        text(
            """
            UPDATE config
            SET value = '{"horizon_days": 7, "min_alert_level": "likely", "merchant_alert_min_count": 5}'
            WHERE key = 'summary_forecast_rules'
            """
        )
    )
    db.commit()
    db.close()

    res_none = engine_client.get("/api/summary")
    assert res_none.status_code == 200
    assert res_none.json()["forecast_warning"] is None
    assert "expected below normal" not in res_none.json()["text"]
    assert "Expected drop" not in res_none.json()["text"]
