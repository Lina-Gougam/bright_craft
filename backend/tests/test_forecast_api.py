from sqlalchemy import text
from app.main import app
from app.api.deps import get_db


def test_forecast_network_and_merchant(engine_client):
    # 1. Network txn_count
    res = engine_client.get("/api/forecast", params={"scope": "network", "metric": "txn_count", "history_days": 7})
    assert res.status_code == 200
    data = res.json()
    assert data["scope"] == "network"
    assert data["metric"] == "txn_count"
    assert data["label"] == "estimate"
    assert len(data["history"]) == 7
    assert data["history"][-1]["date"] == "2026-03-29"
    assert len(data["forecast"]) == 1
    assert data["forecast"][0]["date"] == "2026-03-30"
    assert data["forecast"][0]["yhat"] == 130.0
    # Alerts: network expected_drop on 2026-03-31 (alert='none' on 03-30 excluded)
    assert len(data["alerts"]) == 1
    assert data["alerts"][0]["date"] == "2026-03-31"
    assert data["backtest"] is None

    # 2. Merchant rejection_rate -> alerts must be empty
    res_rej = engine_client.get("/api/forecast", params={"scope": "merchant", "merchant": "M_02", "metric": "rejection_rate"})
    assert res_rej.status_code == 200
    d_rej = res_rej.json()
    assert d_rej["alerts"] == []
    assert len(d_rej["forecast"]) == 1
    assert d_rej["forecast"][0]["yhat"] == 0.015

    # 3. Insert eval_results backtest row and verify returned
    override = app.dependency_overrides.get(get_db)
    db = next(override())
    db.execute(
        text("INSERT INTO eval_results (name, payload_json, created_at) VALUES ('backtest', '{\"mae\": 2.5}', '2026-03-29T00:00:00Z')")
    )
    db.commit()
    db.close()

    res_bt = engine_client.get("/api/forecast", params={"scope": "network", "metric": "txn_count"})
    assert res_bt.status_code == 200
    assert res_bt.json()["backtest"] == {"mae": 2.5}


def test_forecast_validation_errors(engine_client):
    assert engine_client.get("/api/forecast", params={"scope": "bad"}).status_code == 422
    assert engine_client.get("/api/forecast", params={"metric": "bad"}).status_code == 422
    assert engine_client.get("/api/forecast", params={"scope": "merchant"}).status_code == 422
    assert engine_client.get("/api/forecast", params={"scope": "network", "merchant": "M_01"}).status_code == 422
    assert engine_client.get("/api/forecast", params={"scope": "merchant", "merchant": "UNKNOWN"}).status_code == 404
