from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy import text
from sqlalchemy.orm import Session
from app.api.deps import CommonFilters


def round_money(val: Optional[float]) -> float:
    if val is None:
        return 0.0
    return round(float(val), 2)


def round_rate(val: Optional[float]) -> Optional[float]:
    if val is None:
        return None
    return round(float(val), 4)


def safe_rate(num: Optional[float], den: Optional[float]) -> Optional[float]:
    if den is None or den == 0:
        return None
    if num is None:
        return 0.0
    return round(float(num) / float(den), 4)


def build_merchant_day_where(
    filters: CommonFilters,
    md_alias: str = "md",
    m_alias: str = "m",
) -> Tuple[str, Dict[str, Any]]:
    """Build parameterized WHERE clause for queries against merchant_day (joined with merchants)."""
    clauses: List[str] = []
    params: Dict[str, Any] = {}

    if filters.date_from is not None:
        clauses.append(f"{md_alias}.date >= :date_from")
        params["date_from"] = filters.date_from
    if filters.date_to is not None:
        clauses.append(f"{md_alias}.date <= :date_to")
        params["date_to"] = filters.date_to
    if filters.merchant is not None:
        clauses.append(f"{md_alias}.merchant_id = :merchant")
        params["merchant"] = filters.merchant
    if filters.category is not None:
        clauses.append(f"{m_alias}.category = :category")
        params["category"] = filters.category

    where_sql = " AND ".join(clauses) if clauses else "1=1"
    return where_sql, params


def build_merchant_channel_day_where(
    filters: CommonFilters,
    mcd_alias: str = "mcd",
    m_alias: str = "m",
) -> Tuple[str, Dict[str, Any]]:
    """Build parameterized WHERE clause for queries against merchant_channel_day (joined with merchants)."""
    clauses: List[str] = []
    params: Dict[str, Any] = {}

    if filters.date_from is not None:
        clauses.append(f"{mcd_alias}.date >= :date_from")
        params["date_from"] = filters.date_from
    if filters.date_to is not None:
        clauses.append(f"{mcd_alias}.date <= :date_to")
        params["date_to"] = filters.date_to
    if filters.merchant is not None:
        clauses.append(f"{mcd_alias}.merchant_id = :merchant")
        params["merchant"] = filters.merchant
    if filters.channel is not None:
        clauses.append(f"{mcd_alias}.channel = :channel")
        params["channel"] = filters.channel
    if filters.category is not None:
        clauses.append(f"{m_alias}.category = :category")
        params["category"] = filters.category

    where_sql = " AND ".join(clauses) if clauses else "1=1"
    return where_sql, params


def build_transactions_where(
    filters: CommonFilters,
    status: Optional[str] = None,
    tx_alias: str = "t",
) -> Tuple[str, Dict[str, Any]]:
    """Build parameterized WHERE clause for queries against transactions_clean."""
    clauses: List[str] = []
    params: Dict[str, Any] = {}

    if filters.date_from is not None:
        clauses.append(f"{tx_alias}.date >= :date_from")
        params["date_from"] = filters.date_from
    if filters.date_to is not None:
        clauses.append(f"{tx_alias}.date <= :date_to")
        params["date_to"] = filters.date_to
    if filters.merchant is not None:
        clauses.append(f"{tx_alias}.merchant_id = :merchant")
        params["merchant"] = filters.merchant
    if filters.channel is not None:
        clauses.append(f"{tx_alias}.channel = :channel")
        params["channel"] = filters.channel
    if filters.category is not None:
        clauses.append(f"{tx_alias}.category = :category")
        params["category"] = filters.category
    if status is not None:
        clauses.append(f"{tx_alias}.status_group = :status")
        params["status"] = status

    where_sql = " AND ".join(clauses) if clauses else "1=1"
    return where_sql, params


def build_anomalies_where(
    filters: CommonFilters,
    a_alias: str = "a",
    m_alias: str = "m",
) -> Tuple[str, Dict[str, Any]]:
    """Build parameterized WHERE clause for queries against anomalies (joined with merchants)."""
    clauses: List[str] = []
    params: Dict[str, Any] = {}

    if filters.date_from is not None:
        clauses.append(f"{a_alias}.date >= :date_from")
        params["date_from"] = filters.date_from
    if filters.date_to is not None:
        clauses.append(f"{a_alias}.date <= :date_to")
        params["date_to"] = filters.date_to
    if filters.merchant is not None:
        clauses.append(f"{a_alias}.merchant_id = :merchant")
        params["merchant"] = filters.merchant
    if filters.category is not None:
        clauses.append(f"{m_alias}.category = :category")
        params["category"] = filters.category
    if filters.channel is not None:
        clauses.append(f"{a_alias}.dominant_channel = :channel")
        params["channel"] = filters.channel

    where_sql = " AND ".join(clauses) if clauses else "1=1"
    return where_sql, params


def date_spine(session: Session, filters: CommonFilters) -> List[str]:
    """
    Returns ordered list of real data dates from network_day within [from, to].
    Does NOT use calendar (which includes 7 future days for forecasting).
    """
    clauses: List[str] = []
    params: Dict[str, Any] = {}
    if filters.date_from is not None:
        clauses.append("date >= :date_from")
        params["date_from"] = filters.date_from
    if filters.date_to is not None:
        clauses.append("date <= :date_to")
        params["date_to"] = filters.date_to

    where_sql = " AND ".join(clauses) if clauses else "1=1"
    sql = text(f"SELECT date FROM network_day WHERE {where_sql} ORDER BY date ASC")
    rows = session.execute(sql, params).fetchall()
    return [str(r[0]) for r in rows]


_CONF_TIER_ORDER = {"low": 0, "medium": 1, "high": 2}
_CONF_TIER_NAMES = {0: "low", 1: "medium", 2: "high"}


def compute_history_confidence(
    prior_active_days: int,
    uses_peer_reference: int,
    conf_rules: Dict[str, Any],
) -> str:
    """Shared confidence tier rule from history length and peer reference cap."""
    high_min_days = int(conf_rules["high_min_days"])
    med_min_days = int(conf_rules["medium_min_days"])
    peer_cap_str = str(conf_rules["peer_reference_max"])
    peer_cap_tier = _CONF_TIER_ORDER[peer_cap_str]

    if prior_active_days >= high_min_days:
        tier = _CONF_TIER_ORDER["high"]
    elif prior_active_days >= med_min_days:
        tier = _CONF_TIER_ORDER["medium"]
    else:
        tier = _CONF_TIER_ORDER["low"]

    if int(uses_peer_reference or 0) == 1:
        tier = min(tier, peer_cap_tier)
    return _CONF_TIER_NAMES[tier]
