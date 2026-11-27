import json
from typing import Any, Dict, List

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.ids import format_anomaly_id


def _cluster_stats(raw: str | None) -> Dict[str, Any]:
    return json.loads(raw) if raw else {}


def _cluster_response(row: Any) -> Dict[str, Any]:
    values = row._mapping if hasattr(row, "_mapping") else row
    stats = _cluster_stats(values["stats_json"])
    return {
        "id": int(values["id"]),
        "name": str(values["name"]),
        "size": int(values["size"]),
        "share": float(values["share"]) if values["share"] is not None else 0.0,
        "holiday_lift": (
            float(values["holiday_lift"])
            if values["holiday_lift"] is not None
            else None
        ),
        "silhouette": stats.get("silhouette"),
        "ari": stats.get("ari"),
        "low_quality": bool(stats.get("low_quality", True)),
        "small_cluster": bool(stats.get("small_cluster", False)),
    }


def list_clusters(session: Session) -> Dict[str, Any]:
    rows = session.execute(
        text(
            """
            SELECT id, name, size, share, holiday_lift, stats_json
            FROM anomaly_clusters
            ORDER BY id
            """
        )
    ).fetchall()
    return {
        "items": [_cluster_response(row) for row in rows],
        "total": len(rows),
    }


def get_cluster_detail(session: Session, cluster_id: int) -> Dict[str, Any]:
    row = session.execute(
        text(
            """
            SELECT id, name, size, share, holiday_lift, stats_json
            FROM anomaly_clusters
            WHERE id = :cluster_id
            """
        ),
        {"cluster_id": cluster_id},
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Cluster not found")

    values = row._mapping if hasattr(row, "_mapping") else row
    stats = _cluster_stats(values["stats_json"])
    detail = _cluster_response(row)
    detail.update(
        {
            "defining_features": stats.get("defining_features", []),
            "member_anomaly_ids": [
                format_anomaly_id(int(anomaly_id))
                for anomaly_id in stats.get("member_anomaly_ids", [])
            ],
            "outlier_anomaly_ids": [
                format_anomaly_id(int(anomaly_id))
                for anomaly_id in stats.get("outlier_anomaly_ids", [])
            ],
        }
    )
    return detail
