import json
from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.common import round_money, round_rate, safe_rate

ALLOWED_SCOPES = ("network", "merchant")
ALLOWED_METRICS = ("txn_count", "amount", "rejection_rate")
ALLOWED_ALERTS = ("expected_drop", "capacity_peak")
ALLOWED_ALERT_LEVELS = ("watch", "likely")
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _format_metric_val(metric: str, val: Optional[float]) -> Optional[float]:
    if val is None:
        return None
    if metric == "txn_count":
        return round(float(val), 2)
    if metric == "amount":
        return round_money(val)
    return round_rate(val)


def get_forecast(
    session: Session,
    scope: str = "network",
    merchant: Optional[str] = None,
    metric: str = "txn_count",
    history_days: int = 28,
) -> Dict[str, Any]:
    """Return historical series, 7-day forecast, look-ahead alerts, and backtest metadata."""
    if scope not in ALLOWED_SCOPES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid scope '{scope}'. Allowed values: {', '.join(ALLOWED_SCOPES)}.",
        )
    if metric not in ALLOWED_METRICS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid metric '{metric}'. Allowed values: {', '.join(ALLOWED_METRICS)}.",
        )
    if history_days < 7 or history_days > 90:
        raise HTTPException(status_code=422, detail="Invalid history_days: must be between 7 and 90.")

    if scope == "merchant":
        if not merchant:
            raise HTTPException(status_code=422, detail="Parameter 'merchant' is required when scope='merchant'.")
        m_exists = session.execute(
            text("SELECT 1 FROM merchants WHERE merchant_id = :mid"),
            {"mid": merchant},
        ).fetchone()
        if not m_exists:
            raise HTTPException(status_code=404, detail="Merchant not found")
    else:
        if merchant is not None:
            raise HTTPException(status_code=422, detail="Parameter 'merchant' must not be provided when scope='network'.")

    as_of_row = session.execute(text("SELECT MAX(date) FROM network_day")).fetchone()
    data_as_of = str(as_of_row[0]) if as_of_row and as_of_row[0] is not None else None

    if data_as_of is None:
        return {
            "scope": scope,
            "merchant_id": merchant,
            "metric": metric,
            "label": "estimate",
            "generated_at": None,
            "method": None,
            "low_history": False,
            "history": [],
            "forecast": [],
            "alerts": [],
            "backtest": None,
        }

    end_dt = date.fromisoformat(data_as_of)
    start_dt = end_dt - timedelta(days=history_days - 1)
    start_str = start_dt.isoformat()

    # 1. History (zero-filled over last history_days up to data_as_of)
    if scope == "network":
        hist_rows = session.execute(
            text(
                """
                SELECT date, txn_count, amount, rejection_rate
                FROM network_day
                WHERE date >= :start_d AND date <= :end_d
                ORDER BY date ASC
                """
            ),
            {"start_d": start_str, "end_d": data_as_of},
        ).fetchall()
        hist_map = {
            str(r[0]): (
                int(r[1] or 0),
                round_money(r[2]),
                round_rate(r[3]) if int(r[1] or 0) > 0 and r[3] is not None else None,
            )
            for r in hist_rows
        }
    else:
        hist_rows = session.execute(
            text(
                """
                SELECT date, txn_count, total_amount, rejected_count
                FROM merchant_day
                WHERE merchant_id = :mid AND date >= :start_d AND date <= :end_d
                ORDER BY date ASC
                """
            ),
            {"mid": merchant, "start_d": start_str, "end_d": data_as_of},
        ).fetchall()
        hist_map = {
            str(r[0]): (
                int(r[1] or 0),
                round_money(r[2]),
                safe_rate(int(r[3] or 0), int(r[1] or 0)),
            )
            for r in hist_rows
        }

    history: List[Dict[str, Any]] = []
    cur_dt = start_dt
    while cur_dt <= end_dt:
        d_str = cur_dt.isoformat()
        vals = hist_map.get(d_str)
        if vals is None:
            val: Optional[float] = None if metric == "rejection_rate" else (0 if metric == "txn_count" else 0.0)
        else:
            if metric == "txn_count":
                val = vals[0]
            elif metric == "amount":
                val = vals[1]
            else:
                val = vals[2]
        history.append({"date": d_str, "value": val})
        cur_dt += timedelta(days=1)

    # 2. Forecast (date > data_as_of, newest generated_at)
    fc_where = "scope = :scope AND metric = :metric AND date > :as_of"
    fc_params: Dict[str, Any] = {"scope": scope, "metric": metric, "as_of": data_as_of}
    if scope == "network":
        fc_where += " AND merchant_id IS NULL"
    else:
        fc_where += " AND merchant_id = :mid"
        fc_params["mid"] = merchant

    max_gen_row = session.execute(
        text(f"SELECT MAX(generated_at) FROM forecasts WHERE {fc_where}"),
        fc_params,
    ).fetchone()
    newest_gen = str(max_gen_row[0]) if max_gen_row and max_gen_row[0] is not None else None

    forecast_pts: List[Dict[str, Any]] = []
    method: Optional[str] = None
    low_history = False

    if newest_gen is not None:
        fc_rows = session.execute(
            text(
                f"""
                SELECT date, yhat, lower, upper, method, low_history
                FROM forecasts
                WHERE {fc_where} AND generated_at = :gen_at
                ORDER BY date ASC
                """
            ),
            {**fc_params, "gen_at": newest_gen},
        ).fetchall()
        for r in fc_rows:
            if method is None and r[4] is not None:
                method = str(r[4])
            if bool(r[5]):
                low_history = True
            forecast_pts.append(
                {
                    "date": str(r[0]),
                    "yhat": _format_metric_val(metric, r[1]) or 0.0,
                    "lower": _format_metric_val(metric, r[2]) or 0.0,
                    "upper": _format_metric_val(metric, r[3]) or 0.0,
                }
            )

    # 3. Alerts from look_ahead (no look_ahead for rejection_rate)
    alerts: List[Dict[str, Any]] = []
    if metric in ("txn_count", "amount"):
        la_where = "scope = :scope AND target = :target AND date > :as_of AND alert != 'none'"
        la_params: Dict[str, Any] = {"scope": scope, "target": metric, "as_of": data_as_of}
        if scope == "network":
            la_where += " AND merchant_id IS NULL"
        else:
            la_where += " AND merchant_id = :mid"
            la_params["mid"] = merchant

        max_la_gen = session.execute(
            text(f"SELECT MAX(generated_from) FROM look_ahead WHERE {la_where}"),
            la_params,
        ).fetchone()
        newest_la_gen = str(max_la_gen[0]) if max_la_gen and max_la_gen[0] is not None else None

        if newest_la_gen is not None:
            la_rows = session.execute(
                text(
                    f"""
                    SELECT date, alert, alert_level, message, p_below_normal, p_above_normal,
                           normal_low, normal_high, expected, low_history
                    FROM look_ahead
                    WHERE {la_where} AND generated_from = :gen_from
                    ORDER BY date ASC
                    """
                ),
                {**la_params, "gen_from": newest_la_gen},
            ).fetchall()
            for r in la_rows:
                alerts.append(
                    {
                        "date": str(r[0]),
                        "alert": str(r[1]),
                        "alert_level": str(r[2]) if r[2] is not None else None,
                        "message": str(r[3]) if r[3] is not None else None,
                        "p_below_normal": round_rate(r[4]),
                        "p_above_normal": round_rate(r[5]),
                        "normal_low": _format_metric_val(metric, r[6]),
                        "normal_high": _format_metric_val(metric, r[7]),
                        "expected": _format_metric_val(metric, r[8]),
                        "low_history": bool(r[9]),
                    }
                )

    # 4. Backtest from eval_results
    bt_row = session.execute(
        text("SELECT payload_json FROM eval_results WHERE name = 'backtest' LIMIT 1")
    ).fetchone()
    backtest = json.loads(bt_row[0]) if bt_row and bt_row[0] else None

    return {
        "scope": scope,
        "merchant_id": merchant,
        "metric": metric,
        "label": "estimate",
        "generated_at": newest_gen,
        "method": method,
        "low_history": low_history,
        "history": history,
        "forecast": forecast_pts,
        "alerts": alerts,
        "backtest": backtest,
    }


def list_forecast_alerts(
    session: Session,
    days: int = 7,
    alert: Optional[str] = None,
    alert_level: Optional[str] = None,
    scope: Optional[str] = None,
    include_low_history: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> Dict[str, Any]:
    """List upcoming look-ahead watch-list alerts sorted by date, alert_level, and probability."""
    if days < 1 or days > 14:
        raise HTTPException(status_code=422, detail="Invalid days: must be between 1 and 14.")
    if alert is not None and alert not in ALLOWED_ALERTS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid alert '{alert}'. Allowed values: {', '.join(ALLOWED_ALERTS)}.",
        )
    if alert_level is not None and alert_level not in ALLOWED_ALERT_LEVELS:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid alert_level '{alert_level}'. Allowed values: {', '.join(ALLOWED_ALERT_LEVELS)}.",
        )
    if scope is not None and scope not in ALLOWED_SCOPES:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid scope '{scope}'. Allowed values: {', '.join(ALLOWED_SCOPES)}.",
        )

    as_of_row = session.execute(text("SELECT MAX(date) FROM network_day")).fetchone()
    data_as_of = str(as_of_row[0]) if as_of_row and as_of_row[0] is not None else None
    if data_as_of is None:
        return {
            "items": [],
            "total": 0,
            "generated_from": None,
            "note": "Early warnings: a watch list, not confirmed incidents.",
        }

    max_gen_row = session.execute(text("SELECT MAX(generated_from) FROM look_ahead")).fetchone()
    newest_gen = str(max_gen_row[0]) if max_gen_row and max_gen_row[0] is not None else None
    if newest_gen is None:
        return {
            "items": [],
            "total": 0,
            "generated_from": None,
            "note": "Early warnings: a watch list, not confirmed incidents.",
        }

    max_date_str = (date.fromisoformat(data_as_of) + timedelta(days=days)).isoformat()

    clauses = [
        "la.generated_from = :gen_from",
        "la.date > :as_of",
        "la.date <= :max_d",
        "la.alert != 'none'",
    ]
    params: Dict[str, Any] = {
        "gen_from": newest_gen,
        "as_of": data_as_of,
        "max_d": max_date_str,
    }
    if not include_low_history:
        clauses.append("la.low_history = 0")
    if alert is not None:
        clauses.append("la.alert = :alert")
        params["alert"] = alert
    if alert_level is not None:
        clauses.append("la.alert_level = :alert_level")
        params["alert_level"] = alert_level
    if scope is not None:
        clauses.append("la.scope = :scope")
        params["scope"] = scope

    where_sql = " AND ".join(clauses)

    total_row = session.execute(
        text(f"SELECT COUNT(*) FROM look_ahead la WHERE {where_sql}"),
        params,
    ).fetchone()
    total = int(total_row[0]) if total_row else 0

    rows = session.execute(
        text(
            f"""
            SELECT
                la.scope, la.merchant_id, m.category, la.target, la.date,
                la.alert, la.alert_level, la.message, la.expected,
                la.normal_low, la.normal_high, la.p_below_normal, la.p_above_normal,
                la.low_history
            FROM look_ahead la
            LEFT JOIN merchants m ON la.merchant_id = m.merchant_id
            WHERE {where_sql}
            ORDER BY
                la.date ASC,
                CASE la.alert_level WHEN 'likely' THEN 0 ELSE 1 END ASC,
                CASE WHEN la.alert = 'expected_drop' THEN COALESCE(la.p_below_normal, 0)
                     ELSE COALESCE(la.p_above_normal, 0) END DESC,
                la.merchant_id ASC
            LIMIT :limit OFFSET :offset
            """
        ),
        {**params, "limit": limit, "offset": offset},
    ).fetchall()

    items: List[Dict[str, Any]] = []
    for r in rows:
        target = str(r[3])
        d_str = str(r[4])
        wd_name = WEEKDAYS[date.fromisoformat(d_str).weekday()]
        items.append(
            {
                "scope": str(r[0]),
                "merchant_id": str(r[1]) if r[1] is not None else None,
                "category": str(r[2]) if r[2] is not None else None,
                "target": target,
                "date": d_str,
                "weekday": wd_name,
                "alert": str(r[5]),
                "alert_level": str(r[6]) if r[6] is not None else None,
                "message": str(r[7]) if r[7] is not None else None,
                "expected": _format_metric_val(target, r[8]),
                "normal_low": _format_metric_val(target, r[9]),
                "normal_high": _format_metric_val(target, r[10]),
                "p_below_normal": round_rate(r[11]),
                "p_above_normal": round_rate(r[12]),
                "low_history": bool(r[13]),
            }
        )

    return {
        "items": items,
        "total": total,
        "generated_from": newest_gen,
        "note": "Early warnings: a watch list, not confirmed incidents.",
    }
