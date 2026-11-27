from datetime import date, timedelta
from itertools import combinations
from math import comb, erfc, sqrt
from statistics import median
from typing import Any, Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.clusters import list_clusters
from app.services.ids import format_anomaly_id, format_incident_id
from app.services.meta import get_filters

MIN_OBSERVATIONS = 7
SIGNIFICANCE_LEVEL = 0.05
EXACT_TEST_LIMIT = 100_000
CHANNEL_INSIGHT_MIN_DELTA = 10.0


def _mean(values: Sequence[Optional[float]]) -> Optional[float]:
    present = [float(value) for value in values if value is not None]
    return sum(present) / len(present) if present else None


def _rank_sum(values: List[Tuple[float, int]]) -> Tuple[List[float], float]:
    ordered = sorted(
        ((value, group, original_index) for original_index, (value, group) in enumerate(values)),
        key=lambda item: item[0],
    )
    ranks = [0.0] * len(ordered)
    tie_counts: List[int] = []
    index = 0
    while index < len(ordered):
        end = index + 1
        while end < len(ordered) and ordered[end][0] == ordered[index][0]:
            end += 1
        rank = (index + 1 + end) / 2
        for tied in range(index, end):
            ranks[ordered[tied][2]] = rank
        tie_counts.append(end - index)
        index = end
    return ranks, sum(count**3 - count for count in tie_counts)


def _mann_whitney(left: Sequence[Optional[float]], right: Sequence[Optional[float]]) -> Tuple[Optional[float], Optional[float]]:
    a = [float(value) for value in left if value is not None]
    b = [float(value) for value in right if value is not None]
    n_a, n_b = len(a), len(b)
    if n_a < MIN_OBSERVATIONS or n_b < MIN_OBSERVATIONS:
        return None, None

    pooled = [(value, 0) for value in a] + [(value, 1) for value in b]
    ranks, tie_sum = _rank_sum(pooled)
    rank_a = sum(rank for rank, (_, group) in zip(ranks, pooled) if group == 0)
    observed_u = rank_a - n_a * (n_a + 1) / 2
    center = n_a * n_b / 2

    wins = sum(1 for x in a for y in b if x > y)
    losses = sum(1 for x in a for y in b if x < y)
    effect_size = (wins - losses) / (n_a * n_b)

    total = n_a + n_b
    choices = comb(total, n_a)
    if choices <= EXACT_TEST_LIMIT:
        extreme = 0
        tolerance = 1e-12
        for selected in combinations(range(total), n_a):
            u_value = sum(ranks[index] for index in selected) - n_a * (n_a + 1) / 2
            if abs(u_value - center) + tolerance >= abs(observed_u - center):
                extreme += 1
        return extreme / choices, effect_size

    if total < 2:
        return None, effect_size
    variance = (n_a * n_b / 12) * (total + 1 - tie_sum / (total * (total - 1)))
    if variance <= 0:
        return 1.0, effect_size
    z = max(0.0, abs(observed_u - center) - 0.5) / sqrt(variance)
    return erfc(z / sqrt(2)), effect_size


def _compare_metric(
    key: str,
    metric_format: str,
    value_a: Optional[float],
    value_b: Optional[float],
    values_a: Sequence[Optional[float]],
    values_b: Sequence[Optional[float]],
) -> Dict[str, Any]:
    p_value, effect_size = _mann_whitney(values_a, values_b)
    diff = (value_a - value_b) / abs(value_b) if value_a is not None and value_b not in (None, 0) else None
    return {
        "key": key,
        "format": metric_format,
        "a": value_a,
        "b": value_b,
        "diff": diff,
        "p": p_value,
        "p_value": p_value,
        "p_adjusted": None,
        "effect_size": effect_size,
        "significant": False,
    }


def _side_metric(
    key: str,
    metric_format: str,
    value: Optional[float],
    samples: Sequence[Optional[float]],
) -> Dict[str, Any]:
    return {
        "key": key,
        "format": metric_format,
        "value": value,
        "samples": list(samples),
    }


def _date_spine(session: Session, date_from: str, date_to: str) -> List[str]:
    rows = session.execute(
        text(
            """
            SELECT date
            FROM network_day
            WHERE date >= :date_from AND date <= :date_to
            ORDER BY date ASC
            """
        ),
        {"date_from": date_from, "date_to": date_to},
    ).fetchall()
    return [str(row[0]) for row in rows]


def _merchant_ids(session: Session, mode: str, value: str) -> List[str]:
    if mode == "merchant":
        rows = session.execute(
            text("SELECT merchant_id FROM merchants WHERE merchant_id = :value"),
            {"value": value},
        ).fetchall()
    else:
        rows = session.execute(
            text("SELECT merchant_id FROM merchants WHERE category = :value ORDER BY merchant_id"),
            {"value": value},
        ).fetchall()
    ids = [str(row[0]) for row in rows]
    if not ids:
        resource = "Merchant" if mode == "merchant" else "Category"
        raise HTTPException(status_code=404, detail=f"{resource} not found")
    return ids


def _first_seen(session: Session, merchant_id: str) -> str:
    row = session.execute(
        text("SELECT first_seen FROM merchants WHERE merchant_id = :merchant_id"),
        {"merchant_id": merchant_id},
    ).fetchone()
    return str(row[0]) if row and row[0] is not None else ""


def _query_group_daily(
    session: Session,
    merchant_ids: Sequence[str],
    date_from: str,
    date_to: str,
) -> Dict[str, Any]:
    dates = _date_spine(session, date_from, date_to)
    daily = {
        day: {"count": 0, "amount": 0.0, "rejected": 0, "anomaly_count": 0}
        for day in dates
    }
    if not merchant_ids or not dates:
        return {"dates": dates, "daily": daily, "anomalies": []}

    params: Dict[str, Any] = {"date_from": date_from, "date_to": date_to}
    placeholders = []
    for index, merchant_id in enumerate(merchant_ids):
        key = f"merchant_{index}"
        placeholders.append(f":{key}")
        params[key] = merchant_id
    merchant_clause = ", ".join(placeholders)

    rows = session.execute(
        text(
            f"""
            SELECT date, SUM(txn_count), SUM(total_amount), SUM(rejected_count)
            FROM merchant_day
            WHERE merchant_id IN ({merchant_clause})
              AND date >= :date_from AND date <= :date_to
            GROUP BY date
            ORDER BY date ASC
            """
        ),
        params,
    ).fetchall()
    for row in rows:
        day = str(row[0])
        if day in daily:
            daily[day].update(
                count=int(row[1] or 0),
                amount=float(row[2] or 0.0),
                rejected=int(row[3] or 0),
            )

    anomaly_rows = session.execute(
        text(
            f"""
            SELECT id, date, type, impact_dzd, incident_id
            FROM anomalies
            WHERE is_flagged = 1 AND merchant_id IN ({merchant_clause})
              AND date >= :date_from AND date <= :date_to
            ORDER BY date ASC, id ASC
            """
        ),
        params,
    ).fetchall()
    anomalies = []
    for row in anomaly_rows:
        day = str(row[1])
        if day in daily:
            daily[day]["anomaly_count"] += 1
        anomalies.append(
            {
                "id": format_anomaly_id(int(row[0])),
                "date": day,
                "type": str(row[2]),
                "impact": float(row[3] or 0.0),
                "incident_id": format_incident_id(int(row[4])) if row[4] is not None else None,
            }
        )
    return {"dates": dates, "daily": daily, "anomalies": anomalies}


def _regular_side(
    session: Session,
    merchant_ids: Sequence[str],
    date_from: str,
    date_to: str,
) -> Dict[str, Any]:
    group = _query_group_daily(session, merchant_ids, date_from, date_to)
    dates = group["dates"]
    daily = group["daily"]
    counts = [daily[day]["count"] for day in dates]
    amounts = [daily[day]["amount"] for day in dates]
    rejected = [daily[day]["rejected"] for day in dates]
    rates = [
        daily[day]["rejected"] / daily[day]["count"] if daily[day]["count"] else None
        for day in dates
    ]
    tickets = [
        daily[day]["amount"] / daily[day]["count"] if daily[day]["count"] else None
        for day in dates
    ]
    anomaly_counts = [daily[day]["anomaly_count"] for day in dates]
    total_count = sum(counts)
    total_amount = sum(amounts)
    total_rejected = sum(rejected)

    return {
        "dates": dates,
        "series": {
            "count": counts,
            "amount": amounts,
            "rate": rates,
        },
        "kpis": [
            _side_metric("txn", "num", _mean(counts), counts),
            _side_metric("amount", "money", _mean(amounts), amounts),
            _side_metric(
                "rate",
                "pct",
                total_rejected / total_count if total_count else None,
                rates,
            ),
            _side_metric(
                "ticket",
                "money",
                total_amount / total_count if total_count else None,
                tickets,
            ),
            _side_metric("anomalies", "num", float(sum(anomaly_counts)), anomaly_counts),
        ],
        "anomalies": group["anomalies"],
    }


def _channel_mix(
    session: Session,
    merchant_ids: Sequence[str],
    date_from: str,
    date_to: str,
    anomaly_cluster: Optional[int] = None,
) -> Dict[str, float]:
    if not merchant_ids:
        return {}
    params: Dict[str, Any] = {"date_from": date_from, "date_to": date_to}
    placeholders = []
    for index, merchant_id in enumerate(merchant_ids):
        key = f"merchant_{index}"
        placeholders.append(f":{key}")
        params[key] = merchant_id
    clause = ", ".join(placeholders)
    cluster_join = ""
    cluster_filter = ""
    if anomaly_cluster is not None:
        cluster_join = """
            JOIN anomalies a
              ON a.merchant_id = mcd.merchant_id AND a.date = mcd.date
        """
        cluster_filter = "AND a.cluster_id = :cluster_id AND a.is_flagged = 1"
        params["cluster_id"] = anomaly_cluster
    rows = session.execute(
        text(
            f"""
            SELECT mcd.channel, SUM(mcd.txn_count)
            FROM merchant_channel_day mcd
            {cluster_join}
            WHERE mcd.merchant_id IN ({clause})
              AND mcd.date >= :date_from AND mcd.date <= :date_to
              {cluster_filter}
            GROUP BY mcd.channel
            ORDER BY mcd.channel
            """
        ),
        params,
    ).fetchall()
    counts = {str(row[0]): int(row[1] or 0) for row in rows}
    total = sum(counts.values())
    return {key: (value / total * 100 if total else 0.0) for key, value in counts.items()}


def _weekday_profile(
    session: Session,
    merchant_ids: Sequence[str],
    date_from: str,
    date_to: str,
    anomaly_cluster: Optional[int] = None,
) -> List[List[float]]:
    matrix = [[0.0] * 7 for _ in range(4)]
    if not merchant_ids:
        return matrix
    params: Dict[str, Any] = {"date_from": date_from, "date_to": date_to}
    placeholders = []
    for index, merchant_id in enumerate(merchant_ids):
        key = f"merchant_{index}"
        placeholders.append(f":{key}")
        params[key] = merchant_id
    clause = ", ".join(placeholders)
    cluster_join = ""
    cluster_filter = ""
    if anomaly_cluster is not None:
        cluster_join = """
            JOIN anomalies a
              ON a.merchant_id = mh.merchant_id AND a.date = mh.date
        """
        cluster_filter = "AND a.cluster_id = :cluster_id AND a.is_flagged = 1"
        params["cluster_id"] = anomaly_cluster
    rows = session.execute(
        text(
            f"""
            SELECT md.weekday, CAST(mh.hour / 6 AS INTEGER), SUM(mh.txn_count)
            FROM merchant_hour mh
            JOIN merchant_day md
              ON md.merchant_id = mh.merchant_id AND md.date = mh.date
            {cluster_join}
            WHERE mh.merchant_id IN ({clause})
              AND mh.date >= :date_from AND mh.date <= :date_to
              {cluster_filter}
            GROUP BY md.weekday, CAST(mh.hour / 6 AS INTEGER)
            """
        ),
        params,
    ).fetchall()
    # merchant_day.weekday uses Monday=0; the comparison heatmap is Sunday-first.
    for row in rows:
        monday_index = int(row[0])
        slot = int(row[1])
        if 0 <= slot < 4 and 0 <= monday_index < 7:
            sunday_index = (monday_index + 1) % 7
            matrix[slot][sunday_index] = float(row[2] or 0.0)
    maximum = max((value for row in matrix for value in row), default=0.0)
    if maximum:
        matrix = [[round(value / maximum, 4) for value in row] for row in matrix]
    return matrix


def _holiday_windows(session: Session, date_from: str, date_to: str) -> List[Dict[str, str]]:
    rows = session.execute(
        text(
            """
            SELECT date, holiday_name
            FROM calendar
            WHERE is_holiday = 1 AND date >= :date_from AND date <= :date_to
            ORDER BY date ASC
            """
        ),
        {"date_from": date_from, "date_to": date_to},
    ).fetchall()
    holidays = []
    for row in rows:
        day = str(row[0])
        holidays.append(
            {
                "name": str(row[1]) if row[1] is not None else "Holiday",
                "from": day,
                "to": day,
            }
        )
    return holidays


def _cluster_rows(session: Session, cluster_id: int) -> List[Dict[str, Any]]:
    rows = session.execute(
        text(
            """
            SELECT id, merchant_id, date, type, impact_dzd, incident_id,
                   duration_days, observed, expected
            FROM anomalies
            WHERE cluster_id = :cluster_id AND is_flagged = 1
            ORDER BY date ASC, id ASC
            """
        ),
        {"cluster_id": cluster_id},
    ).fetchall()
    return [
        {
            "id": format_anomaly_id(int(row[0])),
            "merchant_id": str(row[1]),
            "date": str(row[2]),
            "type": str(row[3]),
            "impact": float(row[4] or 0.0),
            "incident_id": format_incident_id(int(row[5])) if row[5] is not None else None,
            "duration": float(row[6]) if row[6] is not None else None,
            "deviation": abs(float(row[7]) / float(row[8]) - 1.0)
            if row[7] is not None and row[8] not in (None, 0)
            else None,
        }
        for row in rows
    ]


def _weekly_cluster_side(
    rows: Sequence[Dict[str, Any]],
    dates: Sequence[str],
    start: date,
) -> Dict[str, Any]:
    counts = [0] * len(dates)
    impacts = [0.0] * len(dates)
    for anomaly in rows:
        bucket = (date.fromisoformat(anomaly["date"]) - start).days // 7
        if 0 <= bucket < len(dates):
            counts[bucket] += 1
            impacts[bucket] += anomaly["impact"]
    impact_values = [anomaly["impact"] for anomaly in rows]
    durations = [anomaly["duration"] for anomaly in rows if anomaly["duration"] is not None]
    deviations = [anomaly["deviation"] for anomaly in rows if anomaly["deviation"] is not None]
    return {
        "dates": list(dates),
        "series": {"anomalies": counts, "impact": impacts},
        "kpis": [
            {"key": "n", "format": "num", "value": float(len(rows)), "samples": counts},
            {"key": "impact", "format": "money", "value": _mean(impact_values), "samples": impact_values},
            {"key": "duration", "format": "days", "value": median(durations) if durations else None, "samples": durations},
            {"key": "deviation", "format": "pct", "value": _mean(deviations), "samples": deviations},
        ],
        "anomalies": [
            {
                "date": anomaly["date"],
                "type": anomaly["type"],
                "impact": anomaly["impact"],
                "incident_id": anomaly["incident_id"],
            }
            for anomaly in rows
        ],
        "merchant_ids": sorted({anomaly["merchant_id"] for anomaly in rows}),
    }


def _cluster_names(session: Session) -> Dict[str, str]:
    clusters = list_clusters(session)["items"]
    return {str(cluster["id"]): str(cluster["name"]) for cluster in clusters}


def get_compare_options(session: Session) -> Dict[str, Any]:
    filters = get_filters(session)
    cluster_names = _cluster_names(session)
    return {
        "merchants": [merchant["id"] for merchant in filters["merchants"]],
        "categories": filters["categories"],
        "clusters": sorted(cluster_names, key=lambda item: int(item)),
        "cluster_names": cluster_names,
        "date_min": filters["date_min"],
        "date_max": filters["date_max"],
    }


def get_compare_peers(session: Session, merchant_id: str) -> Dict[str, Any]:
    target = session.execute(
        text("SELECT category FROM merchants WHERE merchant_id = :merchant_id"),
        {"merchant_id": merchant_id},
    ).fetchone()
    if target is None:
        raise HTTPException(status_code=404, detail="Merchant not found")
    rows = session.execute(
        text(
            """
            SELECT merchant_id, category, health_score
            FROM merchants
            WHERE merchant_id != :merchant_id AND health_score >= 80
            ORDER BY CASE WHEN category = :category THEN 0 ELSE 1 END,
                     health_score DESC, merchant_id ASC
            LIMIT 3
            """
        ),
        {"merchant_id": merchant_id, "category": str(target[0])},
    ).fetchall()
    return {
        "items": [
            {
                "id": str(row[0]),
                "category": str(row[1]),
                "health": float(row[2]),
            }
            for row in rows
        ]
    }


def _parse_period(value: str, name: str) -> Tuple[str, str]:
    parts = value.split("_")
    if len(parts) != 2:
        raise HTTPException(status_code=422, detail=f"Invalid '{name}' range. Expected YYYY-MM-DD_YYYY-MM-DD.")
    try:
        start = date.fromisoformat(parts[0])
        end = date.fromisoformat(parts[1])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid '{name}' range. Expected YYYY-MM-DD_YYYY-MM-DD.") from exc
    if start > end:
        raise HTTPException(status_code=422, detail=f"Invalid '{name}' range: start must be <= end.")
    return start.isoformat(), end.isoformat()


def _validate_bounds(start: str, end: str, data_min: Optional[str], data_max: Optional[str], name: str) -> None:
    if data_min is None or data_max is None:
        return
    if start < data_min or end > data_max:
        raise HTTPException(
            status_code=422,
            detail=f"'{name}' must be within the available date range {data_min} through {data_max}.",
        )


def _join_metrics(
    side_a: Dict[str, Any],
    side_b: Dict[str, Any],
    key_map: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    metrics_a = {metric["key"]: metric for metric in side_a["kpis"]}
    metrics_b = {metric["key"]: metric for metric in side_b["kpis"]}
    joined = []
    for key in metrics_a:
        if key not in metrics_b:
            continue
        left, right = metrics_a[key], metrics_b[key]
        joined.append(
            _compare_metric(
                key_map.get(key, key) if key_map else key,
                left["format"],
                left["value"],
                right["value"],
                left["samples"],
                right["samples"],
            )
        )
    tested = sum(metric["p_value"] is not None for metric in joined)
    for metric in joined:
        raw_p = metric["p_value"]
        adjusted_p = min(1.0, raw_p * tested) if raw_p is not None and tested else None
        metric["p"] = adjusted_p
        metric["p_adjusted"] = adjusted_p
        metric["significant"] = (
            adjusted_p is not None
            and adjusted_p < SIGNIFICANCE_LEVEL
            and metric["diff"] is not None
        )
    return joined


def _insights(
    kpis: Sequence[Dict[str, Any]],
    channels: Dict[str, Dict[str, float]],
    shared: Sequence[str],
    anomalies: Dict[str, List[Dict[str, Any]]],
    merchant_links: Sequence[str],
) -> List[Dict[str, Any]]:
    links = [{"type": "merchant", "id": merchant_id} for merchant_id in merchant_links]
    all_anomalies = anomalies["a"] + anomalies["b"]
    incident = next((row["incident_id"] for row in reversed(all_anomalies) if row.get("incident_id")), None)
    if incident:
        links.append({"type": "incident", "id": incident})

    ranked_kpis = sorted(
        (metric for metric in kpis if metric["significant"]),
        key=lambda metric: metric["p"],
    )
    insights: List[Dict[str, Any]] = [
        {
            "id": metric["key"],
            "key": metric["key"],
            "a": metric["a"],
            "b": metric["b"],
            "format": metric["format"],
            "diff": metric["diff"],
            "p": metric["p"],
            "links": links,
        }
        for metric in ranked_kpis
    ]
    channel_names = sorted(set(channels["a"]) | set(channels["b"]))
    if channel_names:
        channel = max(
            channel_names,
            key=lambda key: abs(channels["a"].get(key, 0.0) - channels["b"].get(key, 0.0)),
        )
        delta = channels["a"].get(channel, 0.0) - channels["b"].get(channel, 0.0)
        if abs(delta) >= CHANNEL_INSIGHT_MIN_DELTA:
            insights.append(
                {
                    "id": "channel",
                    "channel": channel,
                    "share_a": channels["a"].get(channel, 0.0),
                    "share_b": channels["b"].get(channel, 0.0),
                    "diff": delta,
                    "links": links,
                }
            )
    if shared:
        insights.append({"id": "shared", "count": len(shared), "links": links})
    return insights


def _base_response(
    mode: str,
    names: Dict[str, str],
    side_a: Dict[str, Any],
    side_b: Dict[str, Any],
    min_days_a: int,
    min_days_b: int,
    min_days: int,
) -> Dict[str, Any]:
    return {
        "mode": mode,
        "names": names,
        "days": {"a": min_days_a, "b": min_days_b},
        "min_days": min_days,
        "status": "ok" if min(min_days_a, min_days_b) >= min_days else "not_enough_history",
        "step": side_a.get("step", 1),
        "dates": {"a": side_a["dates"], "b": side_b["dates"]},
        "series": {
            key: {"a": side_a["series"][key], "b": side_b["series"][key]}
            for key in side_a["series"]
            if key in side_b["series"]
        },
        "channels": {"a": side_a.get("channels", {}), "b": side_b.get("channels", {})},
        "weekday": {"a": side_a.get("weekday", []), "b": side_b.get("weekday", [])},
        "anomalies": {"a": side_a["anomalies"], "b": side_b["anomalies"]},
        "kpis": [],
        "shared": [],
        "holidays": [],
        "insights": [],
        "alpha": SIGNIFICANCE_LEVEL,
        "test_method": "two-sided Mann-Whitney U; exact permutation when at most 100,000 assignments, otherwise tie-corrected normal approximation; Bonferroni-adjusted p-values; effect size is Cliff's delta",
    }


def compare_groups(
    session: Session,
    mode: str,
    value_a: str,
    value_b: str,
    merchant: str = "all",
) -> Dict[str, Any]:
    if mode not in ("merchant", "category", "cluster", "period"):
        raise HTTPException(status_code=422, detail="Invalid comparison mode")

    options = get_compare_options(session)
    if not options["date_min"] or not options["date_max"]:
        empty_side = {
            "dates": [],
            "series": {},
            "anomalies": [],
            "kpis": [],
        }
        response = _base_response(mode, {"a": value_a, "b": value_b}, empty_side, empty_side, 0, 0, MIN_OBSERVATIONS)
        response["status"] = "not_enough_history"
        return response

    data_min, data_max = options["date_min"], options["date_max"]

    if mode == "cluster":
        try:
            cluster_a, cluster_b = int(value_a), int(value_b)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Cluster selections must be integer IDs.") from exc
        clusters = set(options["clusters"])
        if str(cluster_a) not in clusters or str(cluster_b) not in clusters:
            raise HTTPException(status_code=404, detail="Cluster not found")
        rows_a, rows_b = _cluster_rows(session, cluster_a), _cluster_rows(session, cluster_b)
        all_dates = [row["date"] for row in rows_a + rows_b]
        if not all_dates:
            empty_side = {"dates": [], "series": {}, "anomalies": [], "kpis": []}
            response = _base_response(
                mode,
                {"a": options["cluster_names"][str(cluster_a)], "b": options["cluster_names"][str(cluster_b)]},
                empty_side,
                empty_side,
                0,
                0,
                MIN_OBSERVATIONS,
            )
            response["status"] = "not_enough_history"
            return response

        start = min(date.fromisoformat(day) for day in all_dates)
        start -= timedelta(days=start.weekday())
        end = max(date.fromisoformat(day) for day in all_dates)
        week_dates = []
        cursor = start
        while cursor <= end:
            week_dates.append(cursor.isoformat())
            cursor += timedelta(days=7)
        side_a = _weekly_cluster_side(rows_a, week_dates, start)
        side_b = _weekly_cluster_side(rows_b, week_dates, start)
        for side, cluster_id, rows in ((side_a, cluster_a, rows_a), (side_b, cluster_b, rows_b)):
            ids = sorted({row["merchant_id"] for row in rows})
            side["channels"] = _channel_mix(session, ids, start.isoformat(), end.isoformat(), cluster_id)
            side["weekday"] = _weekday_profile(session, ids, start.isoformat(), end.isoformat(), cluster_id)
            side["step"] = 7
        names = {
            "a": options["cluster_names"][str(cluster_a)],
            "b": options["cluster_names"][str(cluster_b)],
        }
        days_a, days_b = len(rows_a), len(rows_b)
        response = _base_response(mode, names, side_a, side_b, days_a, days_b, MIN_OBSERVATIONS)
        response["step"] = 7
        response["kpis"] = _join_metrics(side_a, side_b, {"n": "n"})
        response["shared"] = sorted(set(row["date"] for row in rows_a) & set(row["date"] for row in rows_b))
        response["holidays"] = _holiday_windows(session, start.isoformat(), end.isoformat())
        response["insights"] = _insights(
            response["kpis"],
            response["channels"],
            response["shared"],
            response["anomalies"],
            [],
        )
        return response

    if mode == "period":
        from_a, to_a = _parse_period(value_a, "a")
        from_b, to_b = _parse_period(value_b, "b")
        _validate_bounds(from_a, to_a, data_min, data_max, "a")
        _validate_bounds(from_b, to_b, data_min, data_max, "b")
        ranges = ((from_a, to_a), (from_b, to_b))
        if merchant == "all":
            ids = [
                str(row[0])
                for row in session.execute(text("SELECT merchant_id FROM merchants ORDER BY merchant_id")).fetchall()
            ]
        else:
            ids = _merchant_ids(session, "merchant", merchant)
            first_seen = _first_seen(session, merchant)
            ranges = tuple((max(start, first_seen), end) for start, end in ranges)
        names = {"a": f"{from_a} – {to_a}", "b": f"{from_b} – {to_b}"}
    else:
        ids_a = _merchant_ids(session, mode, value_a)
        ids_b = _merchant_ids(session, mode, value_b)
        if mode == "merchant":
            common_start = max(_first_seen(session, value_a), _first_seen(session, value_b), data_min)
        else:
            common_start = data_min
        ranges = ((common_start, data_max), (common_start, data_max))
        ids = []
        names = {"a": value_a, "b": value_b}

    if mode == "period":
        groups = ((ids, ranges[0]), (ids, ranges[1]))
    else:
        groups = ((ids_a, ranges[0]), (ids_b, ranges[1]))

    side_a = _regular_side(session, groups[0][0], *groups[0][1])
    side_b = _regular_side(session, groups[1][0], *groups[1][1])
    for side, group_ids, date_range in (
        (side_a, groups[0][0], groups[0][1]),
        (side_b, groups[1][0], groups[1][1]),
    ):
        side["channels"] = _channel_mix(session, group_ids, *date_range)
        side["weekday"] = _weekday_profile(session, group_ids, *date_range)

    days_a, days_b = len(side_a["dates"]), len(side_b["dates"])
    response = _base_response(mode, names, side_a, side_b, days_a, days_b, MIN_OBSERVATIONS)
    response["kpis"] = _join_metrics(side_a, side_b)
    response["shared"] = sorted(
        {row["date"] for row in side_a["anomalies"]}
        & {row["date"] for row in side_b["anomalies"]}
    )
    holiday_start = min(ranges[0][0], ranges[1][0])
    holiday_end = max(ranges[0][1], ranges[1][1])
    response["holidays"] = _holiday_windows(session, holiday_start, holiday_end)
    merchant_links = [value_a, value_b] if mode == "merchant" else ([merchant] if mode == "period" and merchant != "all" else [])
    response["insights"] = _insights(
        response["kpis"],
        response["channels"],
        response["shared"],
        response["anomalies"],
        merchant_links,
    )
    return response


def compare_periods(
    session: Session,
    from_a: str,
    to_a: str,
    from_b: str,
    to_b: str,
    merchant: str = "all",
) -> Dict[str, Any]:
    return compare_groups(
        session,
        mode="period",
        value_a=f"{from_a}_{to_a}",
        value_b=f"{from_b}_{to_b}",
        merchant=merchant,
    )
