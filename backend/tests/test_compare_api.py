import pytest

from app.db import get_raw_connection
from app.services.compare import _join_metrics, _mann_whitney
from pipeline.cluster import cluster_anomalies


def test_compare_options_and_regular_modes_use_loaded_data(engine_client):
    options_response = engine_client.get("/api/compare/options")

    assert options_response.status_code == 200
    options = options_response.json()
    assert options["merchants"] == ["M_01", "M_02", "M_03"]
    assert options["categories"] == ["grocery", "retail"]
    assert options["date_min"] == "2026-03-24"
    assert options["date_max"] == "2026-03-29"

    merchant_response = engine_client.get(
        "/api/compare",
        params={"mode": "merchant", "a": "M_01", "b": "M_02"},
    )
    assert merchant_response.status_code == 200
    merchant = merchant_response.json()
    assert merchant["status"] == "not_enough_history"
    assert merchant["days"] == {"a": 6, "b": 6}
    assert merchant["dates"]["a"][0] == options["date_min"]
    assert merchant["dates"]["a"][-1] == options["date_max"]
    assert set(merchant["channels"]["a"]) == {"pos"}
    assert set(merchant["channels"]["b"]) == {"ecom"}
    assert len(merchant["weekday"]["a"]) == 4
    assert len(merchant["weekday"]["a"][0]) == 7

    category_response = engine_client.get(
        "/api/compare",
        params={"mode": "category", "a": "retail", "b": "grocery"},
    )
    assert category_response.status_code == 200
    assert category_response.json()["names"] == {"a": "retail", "b": "grocery"}

    period_response = engine_client.get(
        "/api/compare/periods",
        params={
            "from_a": "2026-03-24",
            "to_a": "2026-03-28",
            "from_b": "2026-03-25",
            "to_b": "2026-03-29",
            "merchant": "M_01",
        },
    )
    assert period_response.status_code == 200
    period = period_response.json()
    assert period["status"] == "not_enough_history"
    assert len(period["dates"]["a"]) == 5
    assert period["names"]["a"] == "2026-03-24 – 2026-03-28"


def test_compare_rejects_unknown_selections_and_out_of_range_dates(engine_client):
    unknown_merchant = engine_client.get(
        "/api/compare",
        params={"mode": "merchant", "a": "MISSING", "b": "M_02"},
    )
    assert unknown_merchant.status_code == 404

    invalid_period = engine_client.get(
        "/api/compare",
        params={
            "mode": "period",
            "a": "2026-03-29_2026-03-24",
            "b": "2026-03-24_2026-03-29",
        },
    )
    assert invalid_period.status_code == 422

    outside_range = engine_client.get(
        "/api/compare/periods",
        params={
            "from_a": "2026-03-23",
            "to_a": "2026-03-25",
            "from_b": "2026-03-25",
            "to_b": "2026-03-29",
        },
    )
    assert outside_range.status_code == 422


def test_cluster_compare_uses_persisted_cluster_names(engine_client, engine_db):
    conn = get_raw_connection(engine_db)
    try:
        cluster_anomalies(conn)
    finally:
        conn.close()

    options = engine_client.get("/api/compare/options").json()
    assert options["clusters"]
    cluster_id = options["clusters"][0]

    response = engine_client.get(
        "/api/compare",
        params={"mode": "cluster", "a": cluster_id, "b": cluster_id},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["step"] == 7
    assert result["names"]["a"] == options["cluster_names"][cluster_id]
    assert result["days"]["a"] > 0


def test_mann_whitney_exact_probability_and_effect_size():
    p_value, effect_size = _mann_whitney(range(7), range(7, 14))

    assert p_value == pytest.approx(2 / 3432)
    assert effect_size == -1


def test_mann_whitney_tied_values_have_no_effect():
    p_value, effect_size = _mann_whitney([1] * 7, [1] * 7)

    assert p_value == 1
    assert effect_size == 0


def test_mann_whitney_uses_normal_approximation_for_large_samples():
    p_value, effect_size = _mann_whitney(range(200), range(200, 400))

    assert p_value is not None and p_value < 0.001
    assert effect_size == -1


def test_compare_applies_bonferroni_to_testable_metrics():
    side_a = {
        "kpis": [
            {"key": "separated", "format": "num", "value": 1.0, "samples": list(range(7))},
            {"key": "tied", "format": "num", "value": 1.0, "samples": [1] * 7},
        ]
    }
    side_b = {
        "kpis": [
            {"key": "separated", "format": "num", "value": 2.0, "samples": list(range(7, 14))},
            {"key": "tied", "format": "num", "value": 1.0, "samples": [1] * 7},
        ]
    }

    metrics = _join_metrics(side_a, side_b)

    assert metrics[0]["p_adjusted"] == pytest.approx(metrics[0]["p_value"] * 2)
    assert metrics[0]["significant"] is True
    assert metrics[1]["p_adjusted"] == 1
