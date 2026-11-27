"""Populate Algerian public holiday and time-context columns in calendar and merchant_day."""

import argparse
import json
import logging
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.config import PROJECT_ROOT, get_settings
from app.db import get_raw_connection

logger = logging.getLogger("pipeline.holiday_calendar")

DEFAULT_HOLIDAYS_PATH = PROJECT_ROOT / "config" / "holidays_dz.json"
MAX_DISTANCE_DAYS = 3
WEEKEND_WEEKDAYS = {4, 5}  # Friday = 4, Saturday = 5 (Algerian weekend)


def _month_bucket(day_of_month: int) -> str:
    if day_of_month <= 10:
        return "start"
    if day_of_month <= 20:
        return "middle"
    return "end"


def _base_day_type(weekday: int) -> str:
    if weekday == 4:
        return "friday"
    if weekday == 5:
        return "saturday"
    return "working"


def load_holidays_json(holidays_path: Optional[Path] = None) -> List[Dict[str, str]]:
    """Load holiday entries from config/holidays_dz.json."""
    path = holidays_path or DEFAULT_HOLIDAYS_PATH
    if not path.exists():
        raise FileNotFoundError(f"Holiday calendar file not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    entries = payload.get("holidays", [])
    if not isinstance(entries, list):
        raise ValueError(f"Invalid holiday JSON format in {path}: 'holidays' must be a list")
    return entries


def _read_holiday_window_days(conn: sqlite3.Connection, default: int = 2) -> int:
    row = conn.execute("SELECT value FROM config WHERE key = 'holiday_window_days'").fetchone()
    if not row or row[0] is None:
        return default
    try:
        return max(0, int(json.loads(str(row[0]))))
    except Exception:
        try:
            return max(0, int(row[0]))
        except Exception:
            return default


def _ensure_calendar_extends_past_data_as_of(conn: sqlite3.Connection) -> int:
    """Ensure calendar extends at least 7 days past data_as_of (keep existing rule)."""
    row = conn.execute("SELECT MAX(data_as_of) FROM pipeline_runs").fetchone()
    data_as_of_str = row[0] if row and row[0] else None
    if not data_as_of_str:
        md_row = conn.execute("SELECT MAX(date) FROM merchant_day").fetchone()
        data_as_of_str = md_row[0] if md_row and md_row[0] else None
    if not data_as_of_str:
        return 0

    target_end = date.fromisoformat(data_as_of_str) + timedelta(days=7)
    cal_bounds = conn.execute("SELECT MIN(date), MAX(date) FROM calendar").fetchone()
    if not cal_bounds or not cal_bounds[1]:
        return 0

    current_max = date.fromisoformat(cal_bounds[1])
    if current_max >= target_end:
        return 0

    inserted = 0
    d = current_max + timedelta(days=1)
    while d <= target_end:
        wd = d.weekday()
        is_wknd = 1 if wd in WEEKEND_WEEKDAYS else 0
        conn.execute(
            """
            INSERT OR IGNORE INTO calendar (
                date, weekday, day_type, is_weekend, is_holiday, holiday_name, source,
                holiday_distance, holiday_window, month_bucket, day_of_month, is_bridge_day
            ) VALUES (?, ?, ?, ?, 0, NULL, NULL, NULL, 0, ?, ?, 0)
            """,
            (d.isoformat(), wd, _base_day_type(wd), is_wknd, _month_bucket(d.day), d.day),
        )
        inserted += 1
        d += timedelta(days=1)
    return inserted


def _compute_distance_and_window(
    d: date,
    holiday_dates: List[date],
    window_days: int,
) -> Tuple[Optional[int], int]:
    """Return (clipped_distance_or_none, holiday_window_flag) for date d."""
    if not holiday_dates:
        return None, 0

    best_diff: Optional[int] = None
    best_abs = 10**9
    for hd in holiday_dates:
        diff = (d - hd).days
        abs_diff = abs(diff)
        if abs_diff < best_abs or (abs_diff == best_abs and diff >= 0):
            best_abs = abs_diff
            best_diff = diff

    clipped = best_diff if best_abs <= MAX_DISTANCE_DAYS else None
    in_window = 1 if best_abs <= window_days else 0
    return clipped, in_window


def populate_holiday_calendar(
    conn: sqlite3.Connection,
    holidays_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Fill holiday and time-context columns on calendar and propagate to merchant_day."""
    entries = load_holidays_json(holidays_path)
    holiday_map: Dict[date, Dict[str, str]] = {
        date.fromisoformat(str(item["date"])): {
            "name": str(item["name"]),
            "source": str(item["source"]),
        }
        for item in entries
    }
    holiday_dates = sorted(holiday_map.keys())
    window_days = _read_holiday_window_days(conn, default=2)
    extended_rows = _ensure_calendar_extends_past_data_as_of(conn)

    cal_rows = conn.execute("SELECT date, weekday FROM calendar ORDER BY date ASC").fetchall()
    if not cal_rows:
        logger.info("Holiday calendar: calendar table is empty; nothing to update.")
        return {
            "holidays_loaded": len(holiday_map),
            "calendar_updated": 0,
            "calendar_extended": extended_rows,
            "merchant_day_updated": 0,
            "holiday_window_days": window_days,
        }

    updates: List[Tuple[int, Optional[str], Optional[str], Optional[int], int, int, str, str]] = []
    for row in cal_rows:
        d_str = str(row[0])
        wd = int(row[1])
        d = date.fromisoformat(d_str)

        hol_info = holiday_map.get(d)
        is_hol = 1 if hol_info is not None else 0
        hol_name = hol_info["name"] if hol_info else None
        hol_source = hol_info["source"] if hol_info else None
        day_type = "holiday" if is_hol else _base_day_type(wd)

        dist, in_win = _compute_distance_and_window(d, holiday_dates, window_days)

        # Bridge day: working day sitting strictly between a holiday and a weekend (Fri/Sat)
        is_bridge = 0
        if day_type == "working":
            prev_d = d - timedelta(days=1)
            next_d = d + timedelta(days=1)
            prev_is_hol = prev_d in holiday_map
            next_is_hol = next_d in holiday_map
            prev_is_wknd = prev_d.weekday() in WEEKEND_WEEKDAYS
            next_is_wknd = next_d.weekday() in WEEKEND_WEEKDAYS
            if (prev_is_hol and next_is_wknd) or (prev_is_wknd and next_is_hol):
                is_bridge = 1

        updates.append((is_hol, hol_name, hol_source, dist, in_win, is_bridge, day_type, d_str))

    conn.executemany(
        """
        UPDATE calendar
        SET is_holiday = ?,
            holiday_name = ?,
            source = ?,
            holiday_distance = ?,
            holiday_window = ?,
            is_bridge_day = ?,
            day_type = ?
        WHERE date = ?
        """,
        updates,
    )

    # Propagate calendar holiday fields to merchant_day by joining on date
    cur = conn.execute(
        """
        UPDATE merchant_day
        SET is_holiday = (SELECT c.is_holiday FROM calendar c WHERE c.date = merchant_day.date),
            holiday_name = (SELECT c.holiday_name FROM calendar c WHERE c.date = merchant_day.date),
            holiday_distance = (SELECT c.holiday_distance FROM calendar c WHERE c.date = merchant_day.date),
            holiday_window = (SELECT c.holiday_window FROM calendar c WHERE c.date = merchant_day.date),
            is_bridge_day = (SELECT c.is_bridge_day FROM calendar c WHERE c.date = merchant_day.date),
            day_type = (SELECT c.day_type FROM calendar c WHERE c.date = merchant_day.date)
        WHERE EXISTS (SELECT 1 FROM calendar c WHERE c.date = merchant_day.date)
        """
    )
    md_updated = cur.rowcount if cur.rowcount is not None else 0
    conn.commit()

    logger.info(
        "Holiday calendar populated: %d calendar rows updated (%d extended), %d merchant_day rows updated (window=%d days).",
        len(updates),
        extended_rows,
        md_updated,
        window_days,
    )
    return {
        "holidays_loaded": len(holiday_map),
        "calendar_updated": len(updates),
        "calendar_extended": extended_rows,
        "merchant_day_updated": md_updated,
        "holiday_window_days": window_days,
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Populate Algerian holiday calendar in SQLite")
    parser.add_argument("--db", type=Path, default=settings.db_path, help="SQLite DB path")
    parser.add_argument("--holidays", type=Path, default=DEFAULT_HOLIDAYS_PATH, help="Holidays JSON path")
    args = parser.parse_args()

    conn = get_raw_connection(args.db)
    try:
        res = populate_holiday_calendar(conn, holidays_path=args.holidays)
        logger.info("Done: %s", res)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
