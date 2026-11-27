"""Cluster persisted anomaly rows and store deterministic cluster metadata."""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score
from sklearn.preprocessing import StandardScaler

logger = logging.getLogger(__name__)

NUMERIC_FEATURES = (
    "score",
    "observed",
    "expected",
    "ratio",
    "change_pct",
    "impact_dzd",
    "impact_txn",
    "confidence_score",
    "holiday_window",
    "holiday_related",
    "duration_days",
    "peer_share_deviating",
    "rejection_rate",
    "weekday",
)
CATEGORICAL_FEATURES = (
    "type",
    "detector_type",
    "level",
    "indicator",
    "day_type",
    "dominant_channel",
    "category",
)
FEATURE_LABELS = {
    "score": "anomaly score",
    "observed": "observed value",
    "expected": "expected value",
    "ratio": "observed-to-expected ratio",
    "change_pct": "change from expected",
    "impact_dzd": "amount impact",
    "impact_txn": "transaction impact",
    "confidence_score": "confidence score",
    "holiday_window": "holiday window",
    "holiday_related": "holiday-related",
    "duration_days": "duration",
    "peer_share_deviating": "peer deviation share",
    "rejection_rate": "rejection rate",
    "weekday": "weekday",
}
RANDOM_STATE = 42
MAX_CLUSTERS = 6
LOW_SILHOUETTE_THRESHOLD = 0.25
LOW_STABILITY_THRESHOLD = 0.5


def _rows_for_clustering(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    cur = conn.execute(
        """
        SELECT a.id, a.merchant_id, a.date, a.score, a.level, a.type,
               a.detector_type, a.indicator, a.observed, a.expected, a.ratio,
               a.change_pct, a.impact_dzd, a.impact_txn, a.confidence_score,
               a.holiday_window, a.holiday_related, a.duration_days,
               a.peer_share_deviating, a.day_type, a.dominant_channel,
               m.category, md.rejection_rate, md.weekday
        FROM anomalies AS a
        LEFT JOIN merchants AS m ON m.merchant_id = a.merchant_id
        LEFT JOIN merchant_day AS md
          ON md.merchant_id = a.merchant_id AND md.date = a.date
        ORDER BY a.id
        """
    )
    columns = [column[0] for column in cur.description]
    return [
        dict(row) if isinstance(row, sqlite3.Row) else dict(zip(columns, row))
        for row in cur.fetchall()
    ]


def _build_feature_matrix(
    rows: list[dict[str, Any]],
) -> tuple[list[str], np.ndarray]:
    frame = pd.DataFrame(rows)
    numeric = pd.DataFrame(index=frame.index)
    for column in NUMERIC_FEATURES:
        values = pd.to_numeric(frame[column], errors="coerce").replace(
            [np.inf, -np.inf], np.nan
        )
        median = values.median()
        numeric[column] = values.fillna(median if pd.notna(median) else 0.0)

    categorical = pd.DataFrame(index=frame.index)
    for column in CATEGORICAL_FEATURES:
        categorical[column] = frame[column].map(
            lambda value: "unknown"
            if pd.isna(value) or not str(value).strip()
            else str(value).strip().lower()
        )
    encoded = pd.get_dummies(
        categorical,
        prefix=CATEGORICAL_FEATURES,
        prefix_sep="=",
        dtype=float,
    )
    features = pd.concat([numeric, encoded], axis=1).astype(float)
    matrix = StandardScaler().fit_transform(features.to_numpy())
    return [str(column) for column in features.columns], matrix


def _silhouette(matrix: np.ndarray, labels: np.ndarray) -> float | None:
    distinct = len(np.unique(labels))
    if distinct < 2 or distinct >= len(labels):
        return None
    try:
        return float(silhouette_score(matrix, labels))
    except ValueError:
        return None


def _select_clusters(
    matrix: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, float | None, float | None]:
    count = len(matrix)
    unique_count = len(np.unique(matrix, axis=0))
    if count < 3 or unique_count < 2:
        return (
            np.zeros(count, dtype=int),
            matrix.mean(axis=0, keepdims=True),
            None,
            None,
        )

    best: tuple[float, int, KMeans, np.ndarray] | None = None
    max_k = min(MAX_CLUSTERS, count - 1, unique_count - 1)
    for k in range(2, max_k + 1):
        model = KMeans(n_clusters=k, n_init=20, random_state=RANDOM_STATE)
        labels = model.fit_predict(matrix)
        score = _silhouette(matrix, labels)
        if score is None:
            continue
        candidate = (score, -k, model, labels)
        if best is None or candidate[:2] > best[:2]:
            best = candidate

    if best is None:
        model = KMeans(n_clusters=2, n_init=20, random_state=RANDOM_STATE)
        labels = model.fit_predict(matrix)
        return labels, model.cluster_centers_, None, None

    silhouette, _, model, labels = best
    alternate = KMeans(
        n_clusters=model.n_clusters, n_init=20, random_state=RANDOM_STATE + 1
    ).fit_predict(matrix)
    ari = float(adjusted_rand_score(labels, alternate))
    return labels, model.cluster_centers_, silhouette, ari


def _feature_description(feature: str, difference: float) -> str:
    direction = "high" if difference > 0 else "low"
    if "=" in feature:
        field, value = feature.split("=", 1)
        value = value.replace("_", " ")
        if difference < 0:
            return f"fewer {value} {field.replace('_', ' ')}"
        if field == "type":
            return f"{value} pattern"
        if field == "detector_type":
            return f"{value} detector"
        if field == "level":
            return f"{value} severity"
        if field == "day_type":
            return f"{value} day"
        if field == "indicator":
            if value.startswith("dzd"):
                value = "DZD" + value[3:]
            return f"{value} signal"
        if field == "dominant_channel":
            return f"{value} channel"
        if field == "category":
            return f"{value} merchants"
        return f"{value} {field.replace('_', ' ')}"
    return f"{direction} {FEATURE_LABELS.get(feature, feature.replace('_', ' '))}"


def _defining_features(
    feature_names: list[str],
    matrix: np.ndarray,
    center: np.ndarray,
) -> list[dict[str, Any]]:
    global_mean = matrix.mean(axis=0)
    differences = center - global_mean
    indices = sorted(
        range(len(feature_names)),
        key=lambda index: (-abs(float(differences[index])), feature_names[index]),
    )[:3]
    return [
        {
            "feature": feature_names[index],
            "cluster_mean": round(float(center[index]), 4),
            "global_mean": round(float(global_mean[index]), 4),
            "difference": round(float(differences[index]), 4),
        }
        for index in indices
    ]


def _cluster_name(features: list[dict[str, Any]], size: int) -> str:
    descriptions = [
        _feature_description(item["feature"], float(item["difference"]))
        for item in features
    ]
    name = ", ".join(descriptions) if descriptions else "general anomaly pattern"
    if size < 3:
        return f"Small cluster (n={size}): {name}"
    return name[:1].upper() + name[1:]


def _holiday_lift(
    cluster_rows: list[dict[str, Any]], overall_holiday_share: float
) -> float | None:
    if not cluster_rows or overall_holiday_share <= 0:
        return None
    cluster_share = sum(bool(row["holiday_related"]) for row in cluster_rows) / len(
        cluster_rows
    )
    return round(cluster_share / overall_holiday_share, 6)


def _week_key(raw_date: str) -> tuple[int, int]:
    iso = date.fromisoformat(raw_date).isocalendar()
    return iso.year, iso.week


def cluster_anomalies(conn: sqlite3.Connection) -> dict[str, Any]:
    """Rebuild anomaly clusters and persist assignments plus explanatory metadata."""
    try:
        rows = _rows_for_clustering(conn)
        conn.execute("UPDATE anomalies SET cluster_id = NULL")
        conn.execute("DELETE FROM anomaly_clusters")
        if not rows:
            conn.commit()
            return {
                "clusters": [],
                "anomalies": 0,
                "silhouette": None,
                "ari": None,
                "low_quality": True,
            }

        feature_names, matrix = _build_feature_matrix(rows)
        labels, centers, silhouette, ari = _select_clusters(matrix)
        overall_holiday_share = sum(
            bool(row["holiday_related"]) for row in rows
        ) / len(rows)
        distances = np.linalg.norm(matrix - centers[labels], axis=1)
        q1, q3 = np.percentile(distances, [25, 75])
        outlier_limit = float(q3 + 1.5 * (q3 - q1))
        outlier_indices = {
            index
            for index, distance in enumerate(distances)
            if distance > outlier_limit and distance > 0
        }
        low_quality = (
            silhouette is None
            or silhouette < LOW_SILHOUETTE_THRESHOLD
            or ari is None
            or ari < LOW_STABILITY_THRESHOLD
        )
        cluster_ids = labels.astype(int) + 1
        groups: list[dict[str, Any]] = []

        for label in sorted(np.unique(labels).tolist()):
            member_indices = [
                index for index, current_label in enumerate(labels) if current_label == label
            ]
            member_rows = [rows[index] for index in member_indices]
            cluster_id = int(label) + 1
            defining = _defining_features(
                feature_names, matrix, centers[int(label)]
            )
            size = len(member_rows)
            outlier_ids = [
                int(rows[index]["id"])
                for index in member_indices
                if index in outlier_indices
            ]
            recurrence_weeks = len(
                {_week_key(str(row["date"])) for row in member_rows}
            )
            stats = {
                "silhouette": round(silhouette, 6) if silhouette is not None else None,
                "ari": round(ari, 6) if ari is not None else None,
                "low_quality": low_quality,
                "small_cluster": size < 3,
                "defining_features": defining,
                "member_anomaly_ids": [int(row["id"]) for row in member_rows],
                "outlier_anomaly_ids": outlier_ids,
                "recurrence_weeks": recurrence_weeks,
            }
            centroid = {
                feature_names[index]: round(float(centers[int(label)][index]), 6)
                for index in range(len(feature_names))
            }
            holiday_lift = _holiday_lift(member_rows, overall_holiday_share)
            share = size / len(rows)
            name = _cluster_name(defining, size)
            conn.execute(
                """
                INSERT INTO anomaly_clusters
                    (id, name, size, share, stats_json, centroid_json, holiday_lift, algorithm)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'kmeans')
                """,
                (
                    cluster_id,
                    name,
                    size,
                    share,
                    json.dumps(stats, sort_keys=True, allow_nan=False),
                    json.dumps(centroid, sort_keys=True, allow_nan=False),
                    holiday_lift,
                ),
            )
            groups.append(
                {
                    "id": cluster_id,
                    "name": name,
                    "size": size,
                    "share": round(share, 6),
                    "holiday_lift": holiday_lift,
                    "silhouette": stats["silhouette"],
                    "ari": stats["ari"],
                    "low_quality": low_quality,
                    "small_cluster": size < 3,
                    "defining_features": defining,
                    "member_anomaly_ids": stats["member_anomaly_ids"],
                    "outlier_anomaly_ids": outlier_ids,
                }
            )

        conn.executemany(
            "UPDATE anomalies SET cluster_id = ? WHERE id = ?",
            [
                (int(cluster_ids[index]), int(row["id"]))
                for index, row in enumerate(rows)
            ],
        )
        conn.commit()
        logger.info(
            "Clustered %d anomalies into %d groups (silhouette=%s, ARI=%s).",
            len(rows),
            len(groups),
            silhouette,
            ari,
        )
        return {
            "clusters": groups,
            "anomalies": len(rows),
            "silhouette": round(silhouette, 6) if silhouette is not None else None,
            "ari": round(ari, 6) if ari is not None else None,
            "low_quality": low_quality,
        }
    except Exception:
        conn.rollback()
        raise
