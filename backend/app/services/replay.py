import json
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.services.common import round_money
from app.services.health import network_health, network_health_change
from app.services.ids import format_anomaly_id, format_incident_id
from app.services.incident_rules import anomaly_direction, auto_status_as_of
from app.services.incidents import ACTIVE_STATUSES, incidents_as_of


def _parse_iso(val: str, param: str = "date") -> date:
    try:
        return date.fromisoformat(val)
    except ValueError:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid '{param}' date format '{val}'. Expected YYYY-MM-DD.",
        )


def _get_replay_range(session: Session) -> Tuple[Optional[str], Optional[str]]:
    as_of_row = session.execute(text("SELECT MAX(date) FROM network_day")).fetchone()
    data_as_of = str(as_of_row[0]) if as_of_row and as_of_row[0] is not None else None
    if data_as_of is None:
        return None, None

    min_row = session.execute(text("SELECT MIN(date) FROM merchant_health_daily")).fetchone()
    min_date = str(min_row[0]) if min_row and min_row[0] is not None else None
    if min_date is None:
        nd_min_row = session.execute(text("SELECT MIN(date) FROM network_day")).fetchone()
        min_date = str(nd_min_row[0]) if nd_min_row and nd_min_row[0] is not None else data_as_of
    return min_date, data_as_of


def _get_trained_through(session: Session) -> Optional[str]:
    row = session.execute(text("SELECT value FROM config WHERE key = 'trained_through'")).fetchone()
    if not row or row[0] is None:
        return None
    try:
        val = json.loads(row[0])
        return str(val)[:10] if val is not None else None
    except Exception:
        return str(row[0])[:10]


def get_replay(session: Session, target_date: str) -> Dict[str, Any]:
    """Return full historical network & merchant state as of `target_date`."""
    _parse_iso(target_date, "date")
    min_date, data_as_of = _get_replay_range(session)
    trained_through = _get_trained_through(session)
    in_sample = (target_date <= trained_through) if trained_through is not None else None

    empty_levels = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    if min_date is None or data_as_of is None:
        return {
            "date": target_date,
            "range": None,
            "network_health": None,
            "network_health_change": None,
            "incidents_active": {"total": 0, "by_level": empty_levels},
            "money_at_risk": 0.0,
            "merchant_states": [],
            "alerts_fired": [],
            "holiday": None,
            "detector_trained_through": trained_through,
            "in_sample": in_sample,
        }

    if target_date < min_date or target_date > data_as_of:
        raise HTTPException(
            status_code=422,
            detail=f"Date '{target_date}' is outside allowed replay range [{min_date}, {data_as_of}].",
        )

    # Reuse incidents_as_of and health services (no duplicated logic, no operator overlays on past dates)
    _, all_incs = incidents_as_of(session, target_date)
    active_incs = [inc for inc in all_incs if inc["status"] in ACTIVE_STATUSES]

    by_level = dict(empty_levels)
    active_merchants = set()
    for inc in active_incs:
        if inc["level"] in by_level:
            by_level[inc["level"]] += 1
        for mid in inc["merchants"]:
            active_merchants.add(mid)

    money_at_risk = round_money(sum(inc["impact_dzd"] for inc in active_incs))
    nh = network_health(session, target_date)
    nh_chg = network_health_change(session, target_date)

    # Flagged anomalies on target_date
    an_rows = session.execute(
        text(
            """
            SELECT id, merchant_id, level, type, score, incident_id
            FROM anomalies
            WHERE date = :dt AND is_flagged = 1
            ORDER BY score DESC, id ASC
            """
        ),
        {"dt": target_date},
    ).fetchall()

    alert_merchants = {str(r[1]) for r in an_rows}
    alerts_fired = [
        {
            "id": format_anomaly_id(int(r[0])),
            "merchant_id": str(r[1]),
            "level": str(r[2]),
            "type": str(r[3]),
            "score": float(r[4]),
            "incident_id": format_incident_id(int(r[5])) if r[5] is not None else None,
        }
        for r in an_rows
    ]

    # Health band thresholds from config
    hs_row = session.execute(text("SELECT value FROM config WHERE key = 'health_score'")).fetchone()
    if not hs_row or not hs_row[0]:
        raise ValueError("Missing required config key 'health_score'.")
    hs_cfg = json.loads(hs_row[0])
    green_min = float(hs_cfg["green_min"])
    amber_min = float(hs_cfg["amber_min"])

    m_rows = session.execute(
        text(
            """
            SELECT m.merchant_id, m.category, mhd.score
            FROM merchants m
            LEFT JOIN merchant_health_daily mhd
              ON m.merchant_id = mhd.merchant_id AND mhd.date = :dt
            ORDER BY CASE WHEN mhd.score IS NULL THEN 1 ELSE 0 END ASC,
                     mhd.score ASC,
                     m.merchant_id ASC
            """
        ),
        {"dt": target_date},
    ).fetchall()

    merchant_states: List[Dict[str, Any]] = []
    for r in m_rows:
        mid = str(r[0])
        sc = round(float(r[2]), 1) if r[2] is not None else None
        if sc is None:
            state = None
        elif sc >= green_min:
            state = "green"
        elif sc >= amber_min:
            state = "amber"
        else:
            state = "red"
        merchant_states.append(
            {
                "merchant_id": mid,
                "category": str(r[1]),
                "state": state,
                "score": sc,
                "has_alert": mid in alert_merchants,
                "in_active_incident": mid in active_merchants,
            }
        )

    return {
        "date": target_date,
        "range": {"from": min_date, "to": data_as_of},
        "network_health": nh,
        "network_health_change": nh_chg,
        "incidents_active": {"total": len(active_incs), "by_level": by_level},
        "money_at_risk": money_at_risk,
        "merchant_states": merchant_states,
        "alerts_fired": alerts_fired,
        "holiday": None,
        "detector_trained_through": trained_through,
        "in_sample": in_sample,
    }


def get_replay_days(
    session: Session,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute per-day slider markers (active_incidents, alerts_fired, network_health) in one pass."""
    if date_from is not None:
        _parse_iso(date_from, "from")
    if date_to is not None:
        _parse_iso(date_to, "to")
    if date_from is not None and date_to is not None and date_from > date_to:
        raise HTTPException(
            status_code=422,
            detail=f"Invalid date range: 'from' ({date_from}) must be <= 'to' ({date_to}).",
        )

    min_date, data_as_of = _get_replay_range(session)
    if min_date is None or data_as_of is None:
        return {"items": [], "total": 0}

    start_str = max(min_date, date_from) if date_from is not None else min_date
    end_str = min(data_as_of, date_to) if date_to is not None else data_as_of
    if start_str > end_str:
        return {"items": [], "total": 0}

    # 1. Preload dates in range
    date_rows = session.execute(
        text("SELECT date FROM network_day WHERE date >= :s AND date <= :e ORDER BY date ASC"),
        {"s": start_str, "e": end_str},
    ).fetchall()
    target_dates = [str(r[0]) for r in date_rows]
    if not target_dates:
        return {"items": [], "total": 0}

    # 2. Preload alerts_fired counts per date
    an_count_rows = session.execute(
        text(
            """
            SELECT date, COUNT(*)
            FROM anomalies
            WHERE is_flagged = 1 AND date >= :s AND date <= :e
            GROUP BY date
            """
        ),
        {"s": start_str, "e": end_str},
    ).fetchall()
    alerts_by_date = {str(r[0]): int(r[1]) for r in an_count_rows}

    # 3. Preload health scores and 7-day rolling weights for network_health in one pass
    hs_cfg_row = session.execute(text("SELECT value FROM config WHERE key = 'health_score'")).fetchone()
    win_days = int(json.loads(hs_cfg_row[0]).get("window_days", 7)) if hs_cfg_row and hs_cfg_row[0] else 7

    mhd_rows = session.execute(
        text("SELECT date, merchant_id, score FROM merchant_health_daily WHERE date >= :s AND date <= :e"),
        {"s": start_str, "e": end_str},
    ).fetchall()
    health_by_date: Dict[str, List[Tuple[str, float]]] = {}
    for r in mhd_rows:
        health_by_date.setdefault(str(r[0]), []).append((str(r[1]), float(r[2])))

    # Preload merchant_day + merchant_day_expected for both weights and incident status
    md_rows = session.execute(
        text(
            """
            SELECT md.merchant_id, md.date, md.txn_count, md.total_amount, md.rejection_rate,
                   mde.expected_count, mde.expected_rej_rate
            FROM merchant_day md
            LEFT JOIN merchant_day_expected mde
              ON md.merchant_id = mde.merchant_id AND md.date = mde.date
            WHERE md.date <= :e
            """
        ),
        {"e": end_str},
    ).fetchall()
    amt_by_m_date: Dict[Tuple[str, str], float] = {}
    daily_rows: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for r in md_rows:
        mid, d_str = str(r[0]), str(r[1])
        amt_by_m_date[(mid, d_str)] = float(r[3] or 0.0)
        daily_rows.setdefault(d_str, {})[mid] = {
            "txn_count": int(r[2] or 0),
            "rejection_rate": float(r[4]) if r[4] is not None else None,
            "expected_count": float(r[5]) if r[5] is not None else None,
            "expected_rej_rate": float(r[6]) if r[6] is not None else None,
        }

    # 4. Preload incidents and member anomalies once
    status_cfg_row = session.execute(text("SELECT value FROM config WHERE key = 'status_rules'")).fetchone()
    if not status_cfg_row or not status_cfg_row[0]:
        raise ValueError("Missing required config key 'status_rules'.")
    status_cfg = json.loads(status_cfg_row[0])

    inc_rows = session.execute(
        text("SELECT id, start_date, status FROM incidents WHERE start_date <= :e"),
        {"e": end_str},
    ).fetchall()
    mem_rows = session.execute(
        text(
            """
            SELECT incident_id, merchant_id, date, type, change_pct
            FROM anomalies
            WHERE incident_id IS NOT NULL AND is_flagged = 1 AND date <= :e
            ORDER BY date ASC, id ASC
            """
        ),
        {"e": end_str},
    ).fetchall()

    members_by_inc: Dict[int, List[Dict[str, Any]]] = {}
    for mr in mem_rows:
        members_by_inc.setdefault(int(mr[0]), []).append(
            {
                "merchant_id": str(mr[1]),
                "date": str(mr[2]),
                "type": str(mr[3]),
                "change_pct": float(mr[4]) if mr[4] is not None else None,
            }
        )

    items: List[Dict[str, Any]] = []
    for d_str in target_dates:
        # Network health for d_str
        mhd_list = health_by_date.get(d_str, [])
        if not mhd_list:
            nh_val = None
        else:
            d_dt = date.fromisoformat(d_str)
            win_dates = [(d_dt - timedelta(days=k)).isoformat() for k in range(max(win_days, 1))]
            pairs = [(mid, sc, sum(amt_by_m_date.get((mid, wd), 0.0) for wd in win_dates)) for mid, sc in mhd_list]
            tot_w = sum(w for _, _, w in pairs)
            if tot_w > 0:
                nh_val = round(sum(sc * w for _, sc, w in pairs) / tot_w, 1)
            else:
                nh_val = round(sum(sc for _, sc, _ in pairs) / len(pairs), 1)

        # Active incidents for d_str
        active_cnt = 0
        for ir in inc_rows:
            iid, s_date, cur_st = int(ir[0]), str(ir[1]), str(ir[2])
            if s_date > d_str:
                continue
            mems_up_to = [m for m in members_by_inc.get(iid, []) if m["date"] <= d_str]
            if not mems_up_to:
                continue
            if d_str == data_as_of:
                if cur_st in ACTIVE_STATUSES:
                    active_cnt += 1
            else:
                e_date = max(m["date"] for m in mems_up_to)
                merchants = sorted({m["merchant_id"] for m in mems_up_to})
                direction = anomaly_direction(mems_up_to[0]["type"], mems_up_to[0]["change_pct"])
                auto_st, _ = auto_status_as_of(
                    {"end_date": e_date, "direction": direction, "merchants": merchants},
                    daily_rows,
                    d_str,
                    status_cfg,
                )
                if auto_st in ACTIVE_STATUSES:
                    active_cnt += 1

        items.append(
            {
                "date": d_str,
                "active_incidents": active_cnt,
                "alerts_fired": alerts_by_date.get(d_str, 0),
                "network_health": nh_val,
            }
        )

    return {"items": items, "total": len(items)}
