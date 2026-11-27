from app.db import get_raw_connection
from pipeline.cluster import cluster_anomalies


def test_cluster_list_detail_and_anomaly_detail(engine_client, engine_db):
    conn = get_raw_connection(engine_db)
    try:
        cluster_anomalies(conn)
    finally:
        conn.close()

    listed = engine_client.get("/api/clusters")
    assert listed.status_code == 200
    data = listed.json()
    assert data["total"] > 0
    cluster = data["items"][0]
    assert {
        "id",
        "name",
        "size",
        "share",
        "holiday_lift",
        "silhouette",
        "ari",
        "low_quality",
        "small_cluster",
    }.issubset(cluster)

    detail_res = engine_client.get(f"/api/clusters/{cluster['id']}")
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert len(detail["member_anomaly_ids"]) == detail["size"]
    assert "defining_features" in detail
    assert "outlier_anomaly_ids" in detail

    anomaly_id = detail["member_anomaly_ids"][0]
    anomaly_res = engine_client.get(f"/api/anomalies/{anomaly_id}")
    assert anomaly_res.status_code == 200
    anomaly_detail = anomaly_res.json()
    assert anomaly_detail["cluster"]["id"] == cluster["id"]
    assert anomaly_detail["level_before_adjust"] in (
        None,
        "Critical",
        "High",
        "Medium",
        "Low",
    )


def test_unknown_cluster_returns_404(engine_client):
    response = engine_client.get("/api/clusters/999999")

    assert response.status_code == 404
    assert response.json()["detail"] == "Cluster not found"


def test_empty_cluster_list(empty_client):
    response = empty_client.get("/api/clusters")

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0}
