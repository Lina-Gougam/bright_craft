import json
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import PROJECT_ROOT
from app.db import get_raw_connection, init_db
from pipeline.holiday_calendar import DEFAULT_HOLIDAYS_PATH, load_holidays_json, populate_holiday_calendar


def _seed_calendar_range(conn, start: str, end: str) -> None:
    d = date.fromisoformat(start)
    end_d = date.fromisoformat(end)
    while d <= end_d:
        wd = d.weekday()
        is_wknd = 1 if wd in (4, 5) else 0
        day_type = "friday" if wd == 4 else ("saturday" if wd == 5 else "working")
        mb = "start" if d.day <= 10 else ("middle" if d.day <= 20 else "end")
        conn.execute(
            """
            INSERT INTO calendar (
                date, weekday, day_type, is_weekend, is_holiday, holiday_name, source,
                holiday_distance, holiday_window, month_bucket, day_of_month, is_bridge_day
            ) VALUES (?, ?, ?, ?, 0, NULL, NULL, NULL, 0, ?, ?, 0)
            """,
            (d.isoformat(), wd, day_type, is_wknd, mb, d.day),
        )
        d += timedelta(days=1)
    conn.commit()


def test_fixed_holidays_json_dates():
    entries = load_holidays_json(DEFAULT_HOLIDAYS_PATH)
    by_date = {e["date"]: e for e in entries}
    for d in ("2026-01-01", "2026-01-12", "2026-05-01", "2026-07-05", "2026-11-01"):
        assert d in by_date
        assert by_date[d]["kind"] == "fixed"


def test_nov1_window_and_distance_clipping(tmp_db_path: Path):
    init_db(tmp_db_path, reset=True)
    conn = get_raw_connection(tmp_db_path)
    try:
        _seed_calendar_range(conn, "2026-10-25", "2026-11-10")
        res = populate_holiday_calendar(conn)
        assert res["calendar_updated"] == 17

        rows = {
            r["date"]: dict(r)
            for r in conn.execute("SELECT * FROM calendar ORDER BY date").fetchall()
        }
        assert rows["2026-11-01"]["is_holiday"] == 1
        assert rows["2026-11-01"]["day_type"] == "holiday"
        assert rows["2026-11-01"]["holiday_distance"] == 0

        for d in ("2026-10-30", "2026-10-31", "2026-11-01", "2026-11-02", "2026-11-03"):
            assert rows[d]["holiday_window"] == 1

        assert rows["2026-10-29"]["holiday_window"] == 0
        assert rows["2026-10-29"]["holiday_distance"] == -3
        assert rows["2026-11-04"]["holiday_window"] == 0
        assert rows["2026-11-04"]["holiday_distance"] == 3

        assert rows["2026-10-28"]["holiday_distance"] is None
        assert rows["2026-11-05"]["holiday_distance"] is None
    finally:
        conn.close()


def test_bridge_day_rule_algerian_weekend(tmp_db_path: Path, tmp_path: Path):
    init_db(tmp_db_path, reset=True)
    conn = get_raw_connection(tmp_db_path)
    try:
        # 2026-04-08 is Wednesday, 2026-04-09 is Thursday (bridge between Wed holiday and Fri/Sat weekend)
        # 2026-04-13 is Monday, 2026-04-12 is Sunday (working day in DZ, bridge between Sat weekend and Mon holiday)
        _seed_calendar_range(conn, "2026-04-06", "2026-04-15")
        hol_file = tmp_path / "custom_holidays.json"
        hol_file.write_text(
            json.dumps(
                {
                    "holidays": [
                        {"date": "2026-04-08", "name": "Test Wed Holiday", "kind": "fixed", "source": "test"},
                        {"date": "2026-04-13", "name": "Test Mon Holiday", "kind": "fixed", "source": "test"},
                    ]
                }
            ),
            encoding="utf-8",
        )
        populate_holiday_calendar(conn, holidays_path=hol_file)
        rows = {
            r["date"]: dict(r)
            for r in conn.execute("SELECT date, day_type, is_bridge_day FROM calendar").fetchall()
        }
        assert rows["2026-04-09"]["is_bridge_day"] == 1
        assert rows["2026-04-12"]["day_type"] == "working"
        assert rows["2026-04-12"]["is_bridge_day"] == 1
        assert rows["2026-04-10"]["is_bridge_day"] == 0  # Friday weekend
        assert rows["2026-04-07"]["is_bridge_day"] == 0  # Tuesday not adjacent to weekend
    finally:
        conn.close()


def test_calendar_extends_seven_days_past_data_as_of(tmp_db_path: Path):
    init_db(tmp_db_path, reset=True)
    conn = get_raw_connection(tmp_db_path)
    try:
        _seed_calendar_range(conn, "2026-10-25", "2026-11-13")
        conn.execute(
            "INSERT INTO pipeline_runs (started_at, data_as_of, threshold, git_commit) VALUES ('2026-11-13T00:00:00Z', '2026-11-13', 0.5, 'test')"
        )
        conn.commit()
        res = populate_holiday_calendar(conn)
        assert res["calendar_extended"] == 7
        max_date = conn.execute("SELECT MAX(date) FROM calendar").fetchone()[0]
        assert max_date == "2026-11-20"
    finally:
        conn.close()


def test_merchant_day_propagation_and_api_endpoints(engine_client: TestClient, tmp_path: Path):
    from sqlalchemy import text
    from app.api.deps import get_db
    from app.main import app

    override = app.dependency_overrides.get(get_db)
    db = next(override())
    raw_conn = db.connection().connection

    # Add a holiday on 2026-03-27 (inside fixture range 2026-03-24..2026-03-29)
    hol_file = tmp_path / "fixture_holidays.json"
    hol_file.write_text(
        json.dumps(
            {
                "holidays": [
                    {"date": "2026-03-27", "name": "Fixture Holiday", "kind": "fixed", "source": "test"}
                ]
            }
        ),
        encoding="utf-8",
    )
    populate_holiday_calendar(raw_conn, holidays_path=hol_file)

    md_row = db.execute(
        text(
            "SELECT day_type, is_holiday, holiday_name, holiday_distance, holiday_window "
            "FROM merchant_day WHERE merchant_id = 'M_01' AND date = '2026-03-27'"
        )
    ).fetchone()
    assert md_row is not None
    assert md_row[0] == "holiday"
    assert md_row[1] == 1
    assert md_row[2] == "Fixture Holiday"
    assert md_row[3] == 0
    assert md_row[4] == 1
    db.close()

    cal_res = engine_client.get("/api/calendar?from=2026-03-26&to=2026-03-28")
    assert cal_res.status_code == 200
    cal_data = cal_res.json()
    assert cal_data["total"] == 3
    by_day = {d["date"]: d for d in cal_data["days"]}
    assert by_day["2026-03-27"]["day_type"] == "holiday"
    assert by_day["2026-03-27"]["holiday_name"] == "Fixture Holiday"
    assert by_day["2026-03-27"]["holiday_window"] is True

    trends_res = engine_client.get("/api/trends?from=2026-03-24&to=2026-03-29")
    assert trends_res.status_code == 200
    markers = trends_res.json()["holiday_markers"]
    assert markers == [{"date": "2026-03-27", "name": "Fixture Holiday"}]

    sum_res = engine_client.get("/api/summary?date=2026-03-27")
    assert sum_res.status_code == 200
    assert sum_res.json()["holiday"] == {
        "in_window": True,
        "name": "Fixture Holiday",
        "distance": 0,
    }


def test_calendar_and_summary_empty_db(empty_client: TestClient):
    cal_res = empty_client.get("/api/calendar")
    assert cal_res.status_code == 200
    assert cal_res.json() == {"days": [], "total": 0}

    trends_res = empty_client.get("/api/trends")
    assert trends_res.status_code == 200
    assert trends_res.json()["holiday_markers"] == []

    sum_res = empty_client.get("/api/summary")
    assert sum_res.status_code == 200
    assert sum_res.json()["holiday"] is None


def test_no_forbidden_word_in_new_holiday_files():
    bad_word = "fr" + "aud"
    paths = [
        PROJECT_ROOT / "config" / "holidays_dz.json",
        PROJECT_ROOT / "backend" / "pipeline" / "holiday_calendar.py",
        PROJECT_ROOT / "backend" / "app" / "api" / "calendar.py",
        PROJECT_ROOT / "backend" / "app" / "services" / "calendar.py",
    ]
    for p in paths:
        assert bad_word not in p.read_text(encoding="utf-8").lower()
