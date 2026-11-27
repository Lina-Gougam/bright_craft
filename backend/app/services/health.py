from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple
from sqlalchemy import text
from sqlalchemy.orm import Session


def _clamp(val: float, low: float, high: float) -> float:
    return max(low, min(high, val))


def compute_merchant_health_row(
    window_rows: List[Dict[str, Any]],
    window_severities: Iterable[str],
    cfg: Dict[str, Any],
    has_expected_data: bool = True,
) -> Tuple[float, str, float, float, float]:
    """
    Pure merchant health score calculation (spec 5.5).
    Returns (score, band, activity_penalty, rejection_penalty, severity_penalty).
    """
    max_act = float(cfg["max_activity_penalty"])
    max_rej = float(cfg["max_rejection_penalty"])
    max_sev = float(cfg["max_severity_penalty"])
    rej_excess_full = float(cfg["rejection_excess_full"])
    sev_points = cfg["severity_points"]
    green_min = float(cfg["green_min"])
    amber_min = float(cfg["amber_min"])

    if not has_expected_data or not window_rows:
        act_pen = 0.0
        rej_pen = 0.0
    else:
        exp_cnt_sum = sum(float(r["expected_count"]) for r in window_rows if r.get("expected_count") is not None)
        act_cnt_sum = sum(float(r["txn_count"]) for r in window_rows if r.get("expected_count") is not None)
        if exp_cnt_sum > 0:
            ratio = act_cnt_sum / exp_cnt_sum
            act_pen = max_act * _clamp(1.0 - ratio, 0.0, 1.0)
        else:
            act_pen = 0.0

        rej_rows = [
            r for r in window_rows
            if r.get("expected_rej_rate") is not None and float(r.get("txn_count", 0)) > 0
        ]
        tot_rej_txns = sum(float(r["txn_count"]) for r in rej_rows)
        if tot_rej_txns > 0 and rej_excess_full > 0:
            actual_rej_rate = sum(float(r["rejected_count"]) for r in rej_rows) / tot_rej_txns
            exp_rej_rate = (
                sum(float(r["expected_rej_rate"]) * float(r["txn_count"]) for r in rej_rows)
                / tot_rej_txns
            )
            excess = max(actual_rej_rate - exp_rej_rate, 0.0)
            rej_pen = max_rej * min(excess / rej_excess_full, 1.0)
        else:
            rej_pen = 0.0

    sev_pen = max((float(sev_points.get(lvl, 0.0)) for lvl in window_severities), default=0.0)
    sev_pen = min(sev_pen, max_sev)

    raw_score = 100.0 - act_pen - rej_pen - sev_pen
    score = round(_clamp(raw_score, 0.0, 100.0), 1)

    if score >= green_min:
        band = "green"
    elif score >= amber_min:
        band = "amber"
    else:
        band = "red"

    return score, band, round(act_pen, 2), round(rej_pen, 2), round(sev_pen, 2)


def network_health(
    session: Session,
    target_date: str,
    window_days: int = 7,
) -> Optional[float]:
    """
    Mean of merchant health scores on `target_date`, weighted by each merchant's
    total_amount over the trailing `window_days` window (plain mean if all weights are 0).
    Returns None if no scores exist for `target_date`.
    """
    win_start = (date.fromisoformat(target_date) - timedelta(days=max(window_days - 1, 0))).isoformat()

    rows = session.execute(
        text(
            """
            SELECT h.merchant_id, h.score, COALESCE(SUM(md.total_amount), 0.0) AS weight_amt
            FROM merchant_health_daily h
            LEFT JOIN merchant_day md
              ON h.merchant_id = md.merchant_id
             AND md.date >= :win_start
             AND md.date <= :target_date
            WHERE h.date = :target_date
            GROUP BY h.merchant_id, h.score
            """
        ),
        {"target_date": target_date, "win_start": win_start},
    ).fetchall()

    if not rows:
        return None

    scores = [float(r[1]) for r in rows]
    weights = [max(float(r[2] or 0.0), 0.0) for r in rows]
    total_w = sum(weights)

    if total_w > 0:
        weighted = sum(s * w for s, w in zip(scores, weights)) / total_w
        return round(weighted, 1)
    return round(sum(scores) / len(scores), 1)


def network_health_change(
    session: Session,
    target_date: str,
    window_days: int = 7,
) -> Optional[float]:
    """Difference between network_health at `target_date` and 7 days earlier (None if unavailable)."""
    cur = network_health(session, target_date, window_days=window_days)
    if cur is None:
        return None
    prev_date = (date.fromisoformat(target_date) - timedelta(days=7)).isoformat()
    prev = network_health(session, prev_date, window_days=window_days)
    if prev is None:
        return None
    return round(cur - prev, 1)
