import logging
import sqlite3
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from app.services.health import compute_merchant_health_row
from pipeline.enrich import _load_required_config

logger = logging.getLogger(__name__)


def compute_health(conn: sqlite3.Connection, as_of: Optional[str] = None) -> Dict[str, Any]:
    """
    Computes daily merchant health scores across all merchant_day rows,
    populates merchant_health_daily, and updates merchants.health_score / health_band.
    """
    try:
        cfg = _load_required_config(conn, ["health_score"])["health_score"]
        window_days = int(cfg["window_days"])
        green_min = float(cfg["green_min"])
        amber_min = float(cfg["amber_min"])

        cur = conn.cursor()

        if as_of is None:
            cur.execute("SELECT MAX(date) FROM network_day")
            r = cur.fetchone()
            as_of = str(r[0]) if r and r[0] is not None else None

        cur.execute("DELETE FROM merchant_health_daily")
        cur.execute("UPDATE merchants SET health_score = NULL, health_band = NULL")

        cur.execute(
            """
            SELECT COUNT(*)
            FROM merchant_day_expected
            WHERE expected_count IS NOT NULL OR expected_rej_rate IS NOT NULL
            """
        )
        has_expected = int(cur.fetchone()[0] or 0) > 0
        if not has_expected:
            logger.warning(
                "merchant_day_expected has no expected values; activity and rejection health penalties set to 0."
            )

        # Load merchant_day joined with merchant_day_expected
        cur.execute(
            """
            SELECT md.merchant_id, md.date, md.txn_count, md.rejected_count,
                   mde.expected_count, mde.expected_rej_rate
            FROM merchant_day md
            LEFT JOIN merchant_day_expected mde
              ON md.merchant_id = mde.merchant_id AND md.date = mde.date
            ORDER BY md.merchant_id ASC, md.date ASC
            """
        )
        by_merchant: Dict[str, List[Dict[str, Any]]] = {}
        for r in cur.fetchall():
            by_merchant.setdefault(str(r[0]), []).append(
                {
                    "date": str(r[1]),
                    "txn_count": int(r[2] or 0),
                    "rejected_count": int(r[3] or 0),
                    "expected_count": float(r[4]) if r[4] is not None else None,
                    "expected_rej_rate": float(r[5]) if r[5] is not None else None,
                }
            )

        # Load flagged anomalies for severity penalties
        cur.execute(
            """
            SELECT merchant_id, date, level
            FROM anomalies
            WHERE is_flagged = 1
            """
        )
        an_by_merchant: Dict[str, List[Tuple[str, str]]] = {}
        for r in cur.fetchall():
            an_by_merchant.setdefault(str(r[0]), []).append((str(r[1]), str(r[2])))

        daily_inserts: List[Tuple[str, str, float, float, float, float]] = []
        latest_by_merchant: Dict[str, Tuple[str, float, str]] = {}
        as_of_by_merchant: Dict[str, Tuple[float, str]] = {}

        for m_id, rows in by_merchant.items():
            m_anoms = an_by_merchant.get(m_id, [])
            for idx, row in enumerate(rows):
                d_str = row["date"]
                win_start = (date.fromisoformat(d_str) - timedelta(days=max(window_days - 1, 0))).isoformat()

                # Trailing window rows up to and including d_str
                win_rows = [
                    rows[j] for j in range(max(0, idx - window_days + 1), idx + 1)
                    if win_start <= rows[j]["date"] <= d_str
                ]
                win_sevs = [lvl for ad, lvl in m_anoms if win_start <= ad <= d_str]

                score, band, act_p, rej_p, sev_p = compute_merchant_health_row(
                    win_rows, win_sevs, cfg, has_expected_data=has_expected
                )
                daily_inserts.append((m_id, d_str, score, act_p, rej_p, sev_p))

                latest_by_merchant[m_id] = (d_str, score, band)
                if as_of is not None and d_str == as_of:
                    as_of_by_merchant[m_id] = (score, band)

        cur.executemany(
            """
            INSERT INTO merchant_health_daily (
                merchant_id, date, score, activity_penalty, rejection_penalty, severity_penalty
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            daily_inserts,
        )

        # Update merchants table with value at as_of (or latest if as_of missing for that merchant)
        merchant_updates: List[Tuple[float, str, str]] = []
        band_counts = {"green": 0, "amber": 0, "red": 0}
        for m_id, (_, latest_score, latest_band) in latest_by_merchant.items():
            score, band = as_of_by_merchant.get(m_id, (latest_score, latest_band))
            merchant_updates.append((score, band, m_id))
            band_counts[band] = band_counts.get(band, 0) + 1

        cur.executemany(
            "UPDATE merchants SET health_score = ?, health_band = ? WHERE merchant_id = ?",
            merchant_updates,
        )

        conn.commit()
        logger.info(
            "Computed %d merchant_health_daily rows (%d merchants updated; bands=%s).",
            len(daily_inserts),
            len(merchant_updates),
            band_counts,
        )
        return {
            "health_rows": len(daily_inserts),
            "merchants_updated": len(merchant_updates),
            "band_counts": band_counts,
        }

    except Exception:
        conn.rollback()
        raise
