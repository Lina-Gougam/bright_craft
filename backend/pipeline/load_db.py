import datetime
import json
import logging
import re
import sqlite3
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple, Union

import pandas as pd

from app.services.common import compute_history_confidence
from pipeline.type_mapping import map_detector_type

logger = logging.getLogger(__name__)

_ANOMALY_ID_RE = re.compile(r"^(?:a_)?(\d+)$")

PROHIBITED_CARD_COLUMNS = {"masked_pan", "pan", "card", "card_number"}

# Note: In merchant_day.csv, the columns:
#   category, expected_txn_count, expected_amount, expected_rejection_rate, uses_peer_reference
# are ignored on purpose during merchant_day loading because:
#   - category belongs to the merchants dimension table
#   - expected_* and uses_peer_reference feed merchant_day_scores in later pipeline stages.


def _check_prohibited_columns(df: pd.DataFrame, file_path: Path) -> None:
    """Aborts if any sensitive card-number or PAN columns are present in the dataset."""
    for col in df.columns:
        if str(col).strip().lower() in PROHIBITED_CARD_COLUMNS:
            raise ValueError(
                f"Security policy violation: Prohibited card column '{col}' detected in {file_path.name}. Aborting load."
            )


def _clean_str(val: Any) -> Optional[str]:
    if pd.isna(val):
        return None
    s = str(val).strip()
    return s if s else None


def _clean_float(val: Any) -> Optional[float]:
    if pd.isna(val):
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _clean_int(val: Any) -> Optional[int]:
    if pd.isna(val):
        return None
    try:
        return int(round(float(val)))
    except (ValueError, TypeError):
        return None


def _clean_bool(val: Any) -> int:
    if pd.isna(val):
        return 0
    if isinstance(val, (bool, int)):
        return 1 if val else 0
    s = str(val).strip().lower()
    return 1 if s in ("1", "true", "t", "yes") else 0


def _clean_date_str(val: Any) -> str:
    if pd.isna(val):
        raise ValueError("Missing required date value")
    s = str(val).strip()
    if len(s) >= 10:
        return s[:10]
    return s


def _chunked(items: List[Any], chunk_size: int = 5000):
    for i in range(0, len(items), chunk_size):
        yield items[i : i + chunk_size]


def load_all(
    conn: sqlite3.Connection,
    export_dir: Union[str, Path],
    raw_dir: Union[str, Path],
    stub_anomalies: Optional[bool] = None,
    anomaly_type_map_path: Optional[Union[str, Path]] = None,
    load_anomalies: bool = True,
) -> Dict[str, Any]:
    """Loads all data files into the database inside a single transaction."""
    export_dir = Path(export_dir)
    raw_dir = Path(raw_dir)
    should_load_anomalies = load_anomalies if stub_anomalies is None else bool(stub_anomalies)

    started_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    logger.info("Beginning database load from %s (raw dir: %s)...", export_dir, raw_dir)

    report: Dict[str, Any] = {
        "merchants": {"read": 0, "inserted": 0, "skipped": 0},
        "calendar": {"read": 0, "inserted": 0, "skipped": 0},
        "merchant_day": {"read": 0, "inserted": 0, "skipped": 0},
        "merchant_day_expected": {"read": 0, "inserted": 0, "skipped": 0},
        "transactions_clean": {"read": 0, "inserted": 0, "skipped": 0},
        "merchant_channel_day": {"read": 0, "inserted": 0, "skipped": 0},
        "network_day": {"read": 0, "inserted": 0, "skipped": 0},
        "config": {"read": 0, "inserted": 0, "skipped": 0},
        "forecasts": {"read": 0, "inserted": 0, "skipped": 0, "skipped_by_metric": {}},
        "look_ahead": {"read": 0, "inserted": 0, "skipped": 0},
        "anomalies": {"read": 0, "inserted": 0, "skipped": 0},
        "merchant_day_scores": {"read": 0, "inserted": 0, "skipped": 0},
        "pipeline_runs": {"read": 0, "inserted": 0, "skipped": 0},
    }

    try:
        # 1. Load merchants and merchant_day (and interim merchant_day_expected)
        _load_merchants_and_calendar_and_merchant_day(
            conn, export_dir, report
        )

        # 1b. Load optional merchant_day_scores
        _load_merchant_day_scores(conn, export_dir, raw_dir, report)

        # 2. Load transactions_clean
        _load_transactions_clean(conn, export_dir, report)

        # 3. Load merchant_channel_day
        _load_merchant_channel_day(conn, export_dir, report)

        # 4. Load network_day
        _load_network_day(conn, export_dir, report)

        # 5. Load config CSV and ensure threshold key exists
        _load_config_csv(conn, export_dir, report)

        # 6. Load forecasts
        _load_forecasts(conn, export_dir, report)

        # 6b. Load look_ahead (optional early-warning watch list)
        _load_look_ahead(conn, export_dir, report)

        # 7. Load anomalies (loaded by default; enriched by pipeline.enrich)
        if should_load_anomalies:
            _load_anomalies_stub(conn, export_dir, report, anomaly_type_map_path)
        else:
            logger.info("Anomalies loading skipped (--no-anomalies).")

        # 8. Cross-check merchant_day_scores against config threshold and anomalies
        _validate_scores_cross_warnings(conn)

        # 8b. Cross-check optional AI CSVs (merchants.csv, calendar.csv) - log only
        _cross_check_optional_csvs(conn, export_dir)

        # 9. Record pipeline_runs
        _record_pipeline_run(conn, export_dir, started_at, should_load_anomalies, report)

        conn.commit()
        logger.info("Database transaction committed successfully.")
        return report

    except Exception as exc:
        conn.rollback()
        logger.error("Error during load_all: %s. Transaction rolled back.", exc, exc_info=True)
        raise


def _load_merchants_and_calendar_and_merchant_day(
    conn: sqlite3.Connection,
    export_dir: Path,
    report: Dict[str, Any],
) -> None:
    merchant_day_file = export_dir / "merchant_day.csv"
    if not merchant_day_file.exists():
        raise FileNotFoundError(f"Required file not found: {merchant_day_file}")

    df_md = pd.read_csv(merchant_day_file)
    _check_prohibited_columns(df_md, merchant_day_file)

    req_md_cols = {
        "merchant_id",
        "date",
        "split",
        "txn_count",
        "success_count",
        "rejected_count",
        "cancelled_count",
        "total_amount",
        "success_amount",
        "zero_day",
        "weekday",
        "is_weekend",
        "days_since_first_seen",
    }
    missing_md = req_md_cols - set(df_md.columns)
    if missing_md:
        raise ValueError(f"merchant_day.csv missing required columns: {sorted(missing_md)}")

    # Log ignored columns (only category on merchant_day, as expected_* go into merchant_day_expected)
    ignored_md_cols = {"category"}.intersection(df_md.columns)
    if ignored_md_cols:
        logger.info(
            "merchant_day.csv: Column %s mapped to merchants table (ignored on merchant_day).",
            sorted(ignored_md_cols),
        )

    # Gather auxiliary merchant appearances from transactions_clean, forecasts, look_ahead, anomalies if present
    other_merchants: Dict[str, str] = {}
    for other_name, cat_col in [
        ("transactions_clean.csv", "category"),
        ("forecasts.csv", None),
        ("look_ahead.csv", None),
        ("anomalies.csv", None),
    ]:
        fpath = export_dir / other_name
        if fpath.exists():
            df_other = pd.read_csv(fpath)
            _check_prohibited_columns(df_other, fpath)
            if "merchant_id" in df_other.columns:
                for _, r in df_other.iterrows():
                    m_id = _clean_str(r["merchant_id"])
                    if m_id and m_id not in other_merchants:
                        cat_val = _clean_str(r.get(cat_col)) if cat_col and cat_col in r else None
                        other_merchants[m_id] = cat_val or "unknown"

    # Read min_active_days from config table
    cur = conn.cursor()
    cur.execute("SELECT value FROM config WHERE key = 'new_merchant_rules'")
    row = cur.fetchone()
    min_active_days = 14
    if row and row[0]:
        try:
            cfg = json.loads(row[0])
            min_active_days = int(cfg.get("min_active_days", 14))
        except Exception:
            pass

    # 1. Build merchants table
    merchants_records = []
    # Group merchant_day by merchant_id
    md_grouped = df_md.groupby("merchant_id")
    seen_merchants: Set[str] = set()

    for m_id, grp in md_grouped:
        m_id_str = str(m_id).strip()
        seen_merchants.add(m_id_str)

        # Category from merchant_day if present
        first_cat = None
        if "category" in grp.columns:
            non_empty_cats = grp["category"].dropna().astype(str).str.strip()
            non_empty_cats = non_empty_cats[non_empty_cats != ""]
            if not non_empty_cats.empty:
                first_cat = non_empty_cats.iloc[0]
        if not first_cat:
            first_cat = other_merchants.get(m_id_str, "unknown")

        active_mask = grp["txn_count"] > 0
        active_days = int(active_mask.sum())

        dates_active = grp.loc[active_mask, "date"]
        all_dates = grp["date"]
        if not dates_active.empty:
            first_seen = str(dates_active.min())[:10]
            last_seen = str(dates_active.max())[:10]
        else:
            first_seen = str(all_dates.min())[:10]
            last_seen = str(all_dates.max())[:10]

        in_train = 1 if (grp["split"] == "train").any() else 0
        is_new = 1 if active_days < min_active_days else 0

        merchants_records.append((m_id_str, first_cat, first_seen, last_seen, active_days, in_train, is_new, None, None))

    # Any merchant only in other files
    for m_id_str, cat in other_merchants.items():
        if m_id_str not in seen_merchants:
            seen_merchants.add(m_id_str)
            merchants_records.append((m_id_str, cat, "2026-01-01", "2026-11-20", 0, 0, 1, None, None))

    insert_merchants_sql = """
        INSERT INTO merchants (
            merchant_id, category, first_seen, last_seen, active_days, in_train, is_new, health_score, health_band
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    for chunk in _chunked(merchants_records):
        cur.executemany(insert_merchants_sql, chunk)

    report["merchants"]["read"] = len(seen_merchants)
    report["merchants"]["inserted"] = len(merchants_records)
    logger.info("Loaded %d merchants.", len(merchants_records))

    # 2. Build calendar table
    all_md_dates = pd.to_datetime(df_md["date"].apply(_clean_date_str)).sort_values()
    min_date = all_md_dates.min()
    max_date = all_md_dates.max()
    end_date = max_date + datetime.timedelta(days=7)

    # Sanity check: merchant_day.is_weekend in AI export vs (weekday in (4, 5))
    df_md["parsed_date"] = pd.to_datetime(df_md["date"].apply(_clean_date_str))
    df_md["calc_weekday"] = df_md["parsed_date"].dt.weekday
    df_md["calc_weekend"] = df_md["calc_weekday"].isin([4, 5]).astype(int)
    disagreements = (df_md["is_weekend"].astype(int) != df_md["calc_weekend"]).sum()
    if disagreements > 0:
        logger.warning(
            "merchant_day.csv sanity check: %d rows have is_weekend differing from expected Friday/Saturday (weekday in 4,5).",
            disagreements,
        )

    # TODO: The cited public holiday calendar is not available yet.
    # Populate calendar dates
    calendar_records = []
    curr = min_date
    while curr <= end_date:
        d_str = curr.strftime("%Y-%m-%d")
        w = curr.weekday()
        dom = curr.day
        if dom <= 10:
            mb = "start"
        elif dom <= 20:
            mb = "middle"
        else:
            mb = "end"
        is_wknd = 1 if w in (4, 5) else 0
        if w == 4:
            dtype = "friday"
        elif w == 5:
            dtype = "saturday"
        else:
            dtype = "working"

        # holiday fields default to 0/None
        calendar_records.append((d_str, w, dtype, is_wknd, 0, None, None, None, 0, mb, dom, 0))
        curr += datetime.timedelta(days=1)

    insert_calendar_sql = """
        INSERT INTO calendar (
            date, weekday, day_type, is_weekend, is_holiday, holiday_name, source,
            holiday_distance, holiday_window, month_bucket, day_of_month, is_bridge_day
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    for chunk in _chunked(calendar_records):
        cur.executemany(insert_calendar_sql, chunk)

    report["calendar"]["read"] = len(calendar_records)
    report["calendar"]["inserted"] = len(calendar_records)
    logger.info("Loaded %d calendar days (extended to %s).", len(calendar_records), end_date.strftime("%Y-%m-%d"))

    # 3. Insert merchant_day
    md_records = []
    for _, r in df_md.iterrows():
        m_id = str(r["merchant_id"]).strip()
        d_str = _clean_date_str(r["date"])
        split_val = str(r["split"]).strip()
        w = _clean_int(r["weekday"])
        if w is None:
            w = pd.to_datetime(d_str).weekday()

        if w == 4:
            dtype = "friday"
        elif w == 5:
            dtype = "saturday"
        else:
            dtype = "working"

        dom = pd.to_datetime(d_str).day
        if dom <= 10:
            mb = "start"
        elif dom <= 20:
            mb = "middle"
        else:
            mb = "end"

        # Silent gap hours
        gap_col = "longest_gap_hours" if "longest_gap_hours" in r else "silent_gap_hours"
        silent_gap = _clean_float(r.get(gap_col))

        refunded = _clean_int(r.get("refunded_count"))
        if refunded is None:
            refunded = 0

        md_records.append(
            (
                m_id,
                d_str,
                split_val,
                dtype,
                _clean_int(r["txn_count"]),
                _clean_int(r["success_count"]),
                _clean_int(r["rejected_count"]),
                _clean_int(r["cancelled_count"]),
                _clean_float(r.get("rejection_rate")),
                _clean_float(r["total_amount"]),
                _clean_float(r["success_amount"]),
                _clean_float(r.get("mean_amount")),
                _clean_int(r.get("n_channels")),
                _clean_bool(r["zero_day"]),
                silent_gap,
                w,
                _clean_bool(r["is_weekend"]),
                0,  # is_holiday
                _clean_int(r["days_since_first_seen"]),
                None,  # holiday_name
                None,  # holiday_distance
                0,     # holiday_window
                mb,    # month_bucket
                dom,   # day_of_month
                0,     # is_bridge_day
                refunded,
                _clean_float(r.get("share_ecom")),
                _clean_float(r.get("share_pos")),
                _clean_float(r.get("share_mobile")),
                _clean_float(r.get("share_nfc")),
                _clean_float(r.get("share_transfer")),
                _clean_float(r.get("share_unknown")),
            )
        )

    insert_md_sql = """
        INSERT INTO merchant_day (
            merchant_id, date, split, day_type, txn_count, success_count, rejected_count, cancelled_count,
            rejection_rate, total_amount, success_amount, mean_amount, n_channels, zero_day, silent_gap_hours,
            weekday, is_weekend, is_holiday, days_since_first_seen, holiday_name, holiday_distance,
            holiday_window, month_bucket, day_of_month, is_bridge_day, refunded_count,
            share_ecom, share_pos, share_mobile, share_nfc, share_transfer, share_unknown
        ) VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
    """
    for chunk in _chunked(md_records):
        cur.executemany(insert_md_sql, chunk)

    report["merchant_day"]["read"] = len(df_md)
    report["merchant_day"]["inserted"] = len(md_records)
    logger.info("Loaded %d merchant_day rows.", len(md_records))

    # 4. Insert interim merchant_day_expected
    mde_records = []
    for _, r in df_md.iterrows():
        m_id = str(r["merchant_id"]).strip()
        d_str = _clean_date_str(r["date"])
        exp_cnt = _clean_float(r.get("expected_txn_count"))
        exp_amt = _clean_float(r.get("expected_amount"))
        exp_rej = _clean_float(r.get("expected_rejection_rate"))
        peer_ref = _clean_bool(r.get("uses_peer_reference")) if "uses_peer_reference" in r and pd.notna(r.get("uses_peer_reference")) else 0
        mde_records.append((m_id, d_str, exp_cnt, exp_amt, exp_rej, peer_ref))

    insert_mde_sql = """
        INSERT INTO merchant_day_expected (
            merchant_id, date, expected_count, expected_amount, expected_rej_rate, uses_peer_reference
        ) VALUES (?, ?, ?, ?, ?, ?)
    """
    for chunk in _chunked(mde_records):
        cur.executemany(insert_mde_sql, chunk)

    report["merchant_day_expected"]["read"] = len(df_md)
    report["merchant_day_expected"]["inserted"] = len(mde_records)
    logger.info("Loaded %d merchant_day_expected rows.", len(mde_records))


def _load_merchant_day_scores(
    conn: sqlite3.Connection,
    export_dir: Path,
    raw_dir: Path,
    report: Dict[str, Any],
) -> None:
    scores_file = export_dir / "merchant_day_scores.csv"
    if not scores_file.exists():
        logger.info(
            "merchant_day_scores.csv not present in %s; skipping merchant_day_scores load (expected values remain in interim merchant_day_expected).",
            export_dir,
        )
        return

    df_sc = pd.read_csv(scores_file)
    _check_prohibited_columns(df_sc, scores_file)

    req_cols = {"merchant_id", "date", "anomaly_score", "is_anomaly"}
    missing = req_cols - set(df_sc.columns)
    if missing:
        raise ValueError(f"merchant_day_scores.csv missing required columns: {sorted(missing)}")

    cur = conn.cursor()

    # Load confidence_rules from config for shared baseline_confidence derivation
    cur.execute("SELECT value FROM config WHERE key = 'confidence_rules'")
    cfg_row = cur.fetchone()
    if not cfg_row or not cfg_row[0]:
        raise ValueError("Missing required config key 'confidence_rules'.")
    conf_rules = json.loads(cfg_row[0])

    # Pre-fetch merchant_day and merchant_day_expected
    cur.execute("SELECT merchant_id, date, split, txn_count FROM merchant_day ORDER BY merchant_id ASC, date ASC")
    md_info: Dict[Tuple[str, str], str] = {}
    active_dates_by_m: Dict[str, List[str]] = {}
    for m_id, d_str, split_val, txn_cnt in cur.fetchall():
        md_info[(m_id, d_str)] = str(split_val)
        if int(txn_cnt or 0) > 0:
            active_dates_by_m.setdefault(m_id, []).append(d_str)

    cur.execute(
        "SELECT merchant_id, date, expected_count, expected_amount, expected_rej_rate, uses_peer_reference FROM merchant_day_expected"
    )
    mde_info: Dict[Tuple[str, str], Tuple[Optional[float], Optional[float], Optional[float], int]] = {
        (r[0], r[1]): (r[2], r[3], r[4], int(r[5] or 0)) for r in cur.fetchall()
    }

    seen_pairs: Set[Tuple[str, str]] = set()
    test_pairs_loaded: Set[Tuple[str, str]] = set()
    records = []

    for _, r in df_sc.iterrows():
        m_id = str(r["merchant_id"]).strip()
        d_str = _clean_date_str(r["date"])
        pair = (m_id, d_str)

        if pair in seen_pairs:
            raise ValueError(f"Duplicate (merchant_id, date) in merchant_day_scores.csv: {pair}")
        seen_pairs.add(pair)

        if pair not in md_info:
            raise ValueError(f"merchant_day_scores.csv pair missing from merchant_day: {pair}")

        score = _clean_float(r["anomaly_score"])
        if score is None or score < 0.0 or score > 1.0:
            raise ValueError(f"merchant_day_scores.csv anomaly_score outside [0, 1] for {pair}: {r['anomaly_score']}")

        is_anom_raw = _clean_int(r["is_anomaly"])
        if is_anom_raw not in (0, 1):
            raise ValueError(f"merchant_day_scores.csv is_anomaly must be 0 or 1 for {pair}: {r['is_anomaly']}")

        split_val = _clean_str(r.get("split")) or md_info[pair]
        if split_val not in ("train", "test"):
            raise ValueError(f"merchant_day_scores.csv invalid split '{split_val}' for {pair}")

        score_source = _clean_str(r.get("score_source"))
        if not score_source:
            score_source = "test" if split_val == "test" else "out_of_fold"

        mde_vals = mde_info.get(pair, (None, None, None, 0))
        exp_cnt, exp_amt, exp_rej, uses_peer = mde_vals
        baseline_source = "peers" if uses_peer == 1 else "own_history"

        prior_active = sum(1 for dd in active_dates_by_m.get(m_id, []) if dd < d_str)
        baseline_conf = compute_history_confidence(prior_active, uses_peer, conf_rules)

        # Optional features_json validation
        features_json = None
        raw_feat = r.get("features_json")
        if pd.notna(raw_feat) and str(raw_feat).strip():
            json.loads(str(raw_feat).strip())
            features_json = str(raw_feat).strip()

        if split_val == "test":
            test_pairs_loaded.add(pair)

        records.append(
            (
                m_id,
                d_str,
                split_val,
                score_source,
                baseline_source,
                baseline_conf,
                _clean_str(r.get("baseline_window_start")),
                _clean_str(r.get("baseline_window_end")),
                exp_cnt,
                _clean_float(r.get("lower_count")),
                _clean_float(r.get("upper_count")),
                exp_amt,
                exp_rej,
                _clean_float(r.get("ratio_count")),
                _clean_float(r.get("ratio_amount")),
                _clean_float(r.get("z_count")),
                _clean_float(r.get("z_amount")),
                _clean_float(r.get("z_rej")),
                _clean_float(r.get("rej_delta")),
                _clean_float(r.get("rule_score")),
                _clean_float(r.get("model_prob")),
                score,
                is_anom_raw,
                features_json,
            )
        )

    # Verify all template pairs are present in split='test'
    template_file = raw_dir / "y_pred_template.csv"
    if template_file.exists():
        df_tpl = pd.read_csv(template_file)
        _check_prohibited_columns(df_tpl, template_file)
        missing_tpl = []
        for _, tr in df_tpl.iterrows():
            tp = (str(tr["merchant_id"]).strip(), _clean_date_str(tr["date"]))
            if tp not in test_pairs_loaded:
                missing_tpl.append(tp)
        if missing_tpl:
            raise ValueError(
                f"merchant_day_scores.csv missing {len(missing_tpl)} template test pairs (first 5: {missing_tpl[:5]})"
            )

    insert_sql = """
        INSERT INTO merchant_day_scores (
            merchant_id, date, split, score_source, baseline_source, baseline_confidence,
            baseline_window_start, baseline_window_end, expected_count, lower_count, upper_count,
            expected_amount, expected_rej_rate, ratio_count, ratio_amount, z_count, z_amount,
            z_rej, rej_delta, rule_score, model_prob, anomaly_score, is_anomaly, features_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    for chunk in _chunked(records):
        cur.executemany(insert_sql, chunk)

    report["merchant_day_scores"]["read"] = len(df_sc)
    report["merchant_day_scores"]["inserted"] = len(records)
    logger.info("Loaded %d merchant_day_scores rows.", len(records))


def _validate_scores_cross_warnings(conn: sqlite3.Connection) -> None:
    """Warn on threshold disagreements and anomalies/scores mismatches when merchant_day_scores is loaded."""
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM merchant_day_scores")
    if cur.fetchone()[0] == 0:
        return

    cur.execute("SELECT value FROM config WHERE key = 'threshold'")
    thr_row = cur.fetchone()
    if thr_row and thr_row[0] is not None:
        thr = float(json.loads(thr_row[0]))
        disagreements = cur.execute(
            """
            SELECT merchant_id, date, anomaly_score, is_anomaly
            FROM merchant_day_scores
            WHERE is_anomaly != (CASE WHEN anomaly_score >= ? THEN 1 ELSE 0 END)
            """,
            (thr,),
        ).fetchall()
        if disagreements:
            examples = [(r[0], r[1], r[2], r[3]) for r in disagreements[:5]]
            logger.warning(
                "merchant_day_scores: %d rows have is_anomaly != (anomaly_score >= %.4f). Examples: %s",
                len(disagreements),
                thr,
                examples,
            )

    mismatches = cur.execute(
        """
        SELECT a.merchant_id, a.date, a.score, s.anomaly_score, s.is_anomaly
        FROM anomalies a
        LEFT JOIN merchant_day_scores s
          ON a.merchant_id = s.merchant_id AND a.date = s.date
        WHERE a.is_flagged = 1
          AND (s.merchant_id IS NULL OR s.is_anomaly != 1 OR ABS(a.score - s.anomaly_score) > 1e-6)
        """
    ).fetchall()
    if mismatches:
        examples = [(r[0], r[1], r[2], r[3], r[4]) for r in mismatches[:5]]
        logger.warning(
            "merchant_day_scores vs anomalies: %d flagged anomalies lack matching score row with is_anomaly=1 or differ by >1e-6. Examples: %s",
            len(mismatches),
            examples,
        )


def _load_transactions_clean(
    conn: sqlite3.Connection,
    export_dir: Path,
    report: Dict[str, Any],
) -> None:
    tx_file = export_dir / "transactions_clean.csv"
    if not tx_file.exists():
        raise FileNotFoundError(f"Required file not found: {tx_file}")

    df_tx = pd.read_csv(tx_file)
    _check_prohibited_columns(df_tx, tx_file)

    req_tx_cols = {"merchant_id", "ts", "date", "channel", "status_group", "status_raw"}
    missing_tx = req_tx_cols - set(df_tx.columns)
    if missing_tx:
        raise ValueError(f"transactions_clean.csv missing required columns: {sorted(missing_tx)}")

    # Pre-fetch merchant_day (merchant_id, date) -> split
    cur = conn.cursor()
    cur.execute("SELECT merchant_id, date, split FROM merchant_day")
    md_split_map = {(r[0], r[1]): r[2] for r in cur.fetchall()}

    # Determine first test date
    cur.execute("SELECT MIN(date) FROM merchant_day WHERE split = 'test'")
    row_first_test = cur.fetchone()
    first_test_date = row_first_test[0] if row_first_test and row_first_test[0] else None

    # Pre-fetch merchant categories
    cur.execute("SELECT merchant_id, category FROM merchants")
    merchant_cat_map = {r[0]: r[1] for r in cur.fetchall()}

    filled_channels = 0
    filled_statuses = 0

    tx_records = []
    for _, r in df_tx.iterrows():
        m_id = str(r["merchant_id"]).strip()
        ts_str = str(r["ts"]).strip()
        d_str = _clean_date_str(r["date"])

        # Hour derivation
        hour_val = None
        if len(ts_str) > 10 and (" " in ts_str or "T" in ts_str):
            try:
                hour_val = pd.to_datetime(ts_str).hour
            except Exception:
                hour_val = None

        amt = _clean_float(r.get("amount"))

        # Channel (strip + lowercase)
        raw_ch = _clean_str(r.get("channel"))
        if not raw_ch:
            ch = "unknown"
            filled_channels += 1
        else:
            ch = raw_ch.lower()

        sg = str(r["status_group"]).strip()
        sr = _clean_str(r.get("status_raw"))
        if not sr:
            sr = "unknown"
            filled_statuses += 1

        # Category
        cat = _clean_str(r.get("category"))
        if not cat:
            cat = merchant_cat_map.get(m_id, "unknown")

        is_ref = _clean_bool(r.get("is_refund", 0))

        # Split determination
        split_val = md_split_map.get((m_id, d_str))
        if not split_val:
            if first_test_date is not None:
                split_val = "test" if d_str >= first_test_date else "train"
            else:
                raise ValueError(
                    f"Unable to decide split for transaction merchant={m_id}, date={d_str}"
                )

        tx_records.append((m_id, ts_str, d_str, hour_val, amt, ch, sg, sr, cat, is_ref, split_val))

    if filled_channels > 0:
        logger.info("transactions_clean: filled %d empty channel rows with 'unknown'.", filled_channels)
    if filled_statuses > 0:
        logger.info("transactions_clean: filled %d empty status_raw rows with 'unknown'.", filled_statuses)

    insert_tx_sql = """
        INSERT INTO transactions_clean (
            merchant_id, ts, date, hour, amount, channel, status_group, status_raw, category, is_refund, split
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    for chunk in _chunked(tx_records):
        cur.executemany(insert_tx_sql, chunk)

    report["transactions_clean"]["read"] = len(df_tx)
    report["transactions_clean"]["inserted"] = len(tx_records)
    distinct_tx_channels = sorted({rec[5] for rec in tx_records})
    logger.info("Loaded %d transactions_clean rows. Distinct normalized channels: %s", len(tx_records), distinct_tx_channels)


def _load_merchant_channel_day(
    conn: sqlite3.Connection,
    export_dir: Path,
    report: Dict[str, Any],
) -> None:
    mcd_file = export_dir / "merchant_channel_day.csv"
    if not mcd_file.exists():
        raise FileNotFoundError(f"Required file not found: {mcd_file}")

    df_mcd = pd.read_csv(mcd_file)
    _check_prohibited_columns(df_mcd, mcd_file)

    req_cols = {"merchant_id", "date", "channel", "txn_count", "rejected_count", "amount"}
    missing = req_cols - set(df_mcd.columns)
    if missing:
        raise ValueError(f"merchant_channel_day.csv missing required columns: {sorted(missing)}")

    records = []
    for _, r in df_mcd.iterrows():
        raw_ch = _clean_str(r.get("channel"))
        ch = raw_ch.lower() if raw_ch else "unknown"
        records.append(
            (
                str(r["merchant_id"]).strip(),
                _clean_date_str(r["date"]),
                ch,
                _clean_int(r["txn_count"]),
                _clean_int(r["rejected_count"]),
                _clean_float(r["amount"]),
            )
        )

    cur = conn.cursor()
    insert_sql = """
        INSERT INTO merchant_channel_day (
            merchant_id, date, channel, txn_count, rejected_count, amount
        ) VALUES (?, ?, ?, ?, ?, ?)
    """
    for chunk in _chunked(records):
        cur.executemany(insert_sql, chunk)

    report["merchant_channel_day"]["read"] = len(df_mcd)
    report["merchant_channel_day"]["inserted"] = len(records)
    distinct_mcd_channels = sorted({rec[2] for rec in records})
    logger.info("Loaded %d merchant_channel_day rows. Distinct normalized channels: %s", len(records), distinct_mcd_channels)


def _load_network_day(
    conn: sqlite3.Connection,
    export_dir: Path,
    report: Dict[str, Any],
) -> None:
    nd_file = export_dir / "network_day.csv"
    if not nd_file.exists():
        raise FileNotFoundError(f"Required file not found: {nd_file}")

    df_nd = pd.read_csv(nd_file)
    _check_prohibited_columns(df_nd, nd_file)

    req_cols = {"date", "txn_count", "amount", "merchants_active"}
    missing = req_cols - set(df_nd.columns)
    if missing:
        raise ValueError(f"network_day.csv missing required columns: {sorted(missing)}")

    records = []
    for _, r in df_nd.iterrows():
        records.append(
            (
                _clean_date_str(r["date"]),
                _clean_int(r["txn_count"]),
                _clean_float(r["amount"]),
                _clean_float(r.get("rejection_rate")),
                _clean_int(r["merchants_active"]),
                None,  # expected_count
                None,  # expected_amount
            )
        )

    cur = conn.cursor()
    insert_sql = """
        INSERT INTO network_day (
            date, txn_count, amount, rejection_rate, merchants_active, expected_count, expected_amount
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
    """
    for chunk in _chunked(records):
        cur.executemany(insert_sql, chunk)

    report["network_day"]["read"] = len(df_nd)
    report["network_day"]["inserted"] = len(records)
    logger.info("Loaded %d network_day rows.", len(records))


def _load_config_csv(
    conn: sqlite3.Connection,
    export_dir: Path,
    report: Dict[str, Any],
) -> None:
    cfg_file = export_dir / "config.csv"
    cur = conn.cursor()
    cur.execute("SELECT key FROM config")
    existing_keys = {r[0] for r in cur.fetchall()}

    if not cfg_file.exists():
        logger.info("config.csv not present in %s; keeping seed configuration.", export_dir)
    else:
        df_cfg = pd.read_csv(cfg_file)
        _check_prohibited_columns(df_cfg, cfg_file)

        req_cols = {"key", "value"}
        missing = req_cols - set(df_cfg.columns)
        if missing:
            raise ValueError(f"config.csv missing required columns: {sorted(missing)}")

        read_count = len(df_cfg)
        inserted_count = 0
        skipped_count = 0

        for _, r in df_cfg.iterrows():
            k = str(r["key"]).strip()
            raw_val = r["value"]

            # Check JSON validity of value
            is_json = False
            val_str = ""
            if pd.notna(raw_val):
                val_str = str(raw_val).strip()
                try:
                    json.loads(val_str)
                    is_json = True
                except Exception:
                    is_json = False

            if not is_json:
                logger.warning("config.csv: key '%s' has non-JSON value. Wrapping in json.dumps.", k)
                val_str = json.dumps(val_str)

            if k in existing_keys:
                logger.warning("config.csv collision: key '%s' already exists in seed. Keeping seed value.", k)
                skipped_count += 1
            else:
                cur.execute("INSERT INTO config (key, value, description) VALUES (?, ?, NULL)", (k, val_str))
                existing_keys.add(k)
                inserted_count += 1

        report["config"]["read"] = read_count
        report["config"]["inserted"] = inserted_count
        report["config"]["skipped"] = skipped_count
        logger.info("Config CSV processed: %d read, %d inserted, %d skipped.", read_count, inserted_count, skipped_count)

    # Ensure threshold key exists (from AI config.csv if present, otherwise default 0.5)
    if "threshold" not in existing_keys:
        cur.execute(
            "INSERT INTO config (key, value, description) VALUES (?, ?, ?)",
            (
                "threshold",
                "0.5",
                "AI score scale: 0.5 is the flag threshold (source: AI DATABASE_GUIDE section 4, anomalies.score)",
            ),
        )
        logger.info("Inserted default config key 'threshold' = 0.5 (AI score scale).")


def _load_forecasts(
    conn: sqlite3.Connection,
    export_dir: Path,
    report: Dict[str, Any],
) -> None:
    fc_file = export_dir / "forecasts.csv"
    if not fc_file.exists():
        raise FileNotFoundError(f"Required file not found: {fc_file}")

    df_fc = pd.read_csv(fc_file)
    _check_prohibited_columns(df_fc, fc_file)

    req_cols = {"scope", "target", "date", "yhat", "lower", "upper"}
    missing = req_cols - set(df_fc.columns)
    if missing:
        raise ValueError(f"forecasts.csv missing required columns: {sorted(missing)}")

    target_map = {
        "transaction_count": "txn_count",
        "total_amount": "amount",
        "rejection_rate": "rejection_rate",
    }

    # Verify merchant_id foreign key existence
    cur = conn.cursor()
    cur.execute("SELECT merchant_id FROM merchants")
    valid_merchants = {r[0] for r in cur.fetchall()}

    records = []
    skipped_count = 0
    skipped_by_metric: Dict[str, int] = {}

    for _, r in df_fc.iterrows():
        raw_target = str(r["target"]).strip()
        if raw_target not in target_map:
            raise ValueError(f"forecasts.csv invalid target metric '{raw_target}'. Expected one of {sorted(target_map.keys())}")
        metric = target_map[raw_target]

        scope = str(r["scope"]).strip()
        m_id = _clean_str(r.get("merchant_id"))
        if scope == "network":
            m_id = None
        elif scope == "merchant":
            if not m_id:
                raise ValueError("forecasts.csv: merchant_id is required when scope='merchant'")
            if m_id not in valid_merchants:
                skipped_count += 1
                skipped_by_metric[metric] = skipped_by_metric.get(metric, 0) + 1
                continue

        # Check yhat, lower, upper are NOT NULL
        yhat = _clean_float(r["yhat"])
        lower = _clean_float(r["lower"])
        upper = _clean_float(r["upper"])
        if yhat is None or lower is None or upper is None:
            skipped_count += 1
            skipped_by_metric[metric] = skipped_by_metric.get(metric, 0) + 1
            continue

        d_str = _clean_date_str(r["date"])
        gen_at = _clean_str(r.get("generated_at")) or datetime.datetime.now(datetime.timezone.utc).isoformat()
        method = _clean_str(r.get("method"))
        low_hist = _clean_int(r.get("low_history")) or 0

        records.append((scope, m_id, metric, d_str, yhat, lower, upper, None, gen_at, method, low_hist))

    insert_sql = """
        INSERT INTO forecasts (
            scope, merchant_id, metric, date, yhat, lower, upper, alert, generated_at, method, low_history
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    for chunk in _chunked(records):
        cur.executemany(insert_sql, chunk)

    report["forecasts"]["read"] = len(df_fc)
    report["forecasts"]["inserted"] = len(records)
    report["forecasts"]["skipped"] = skipped_count
    report["forecasts"]["skipped_by_metric"] = skipped_by_metric

    if skipped_count > 0:
        logger.warning(
            "forecasts.csv: Skipped %d rows due to empty bounds or unknown merchant. Per metric: %s",
            skipped_count,
            skipped_by_metric,
        )
    logger.info("Loaded %d forecasts rows (%d skipped).", len(records), skipped_count)


def _load_look_ahead(
    conn: sqlite3.Connection,
    export_dir: Path,
    report: Dict[str, Any],
) -> None:
    la_file = export_dir / "look_ahead.csv"
    if not la_file.exists():
        logger.info("look_ahead.csv not present in %s; skipping look_ahead load.", export_dir)
        return

    df_la = pd.read_csv(la_file)
    _check_prohibited_columns(df_la, la_file)

    req_cols = {"scope", "target", "date", "alert", "generated_from"}
    missing = req_cols - set(df_la.columns)
    if missing:
        raise ValueError(f"look_ahead.csv missing required columns: {sorted(missing)}")

    target_map = {
        "transaction_count": "txn_count",
        "total_amount": "amount",
    }
    valid_alerts = {"none", "expected_drop", "capacity_peak"}
    valid_alert_levels = {"watch", "likely"}

    cur = conn.cursor()
    cur.execute("SELECT merchant_id FROM merchants")
    valid_merchants = {r[0] for r in cur.fetchall()}

    records = []
    skipped_count = 0

    for _, r in df_la.iterrows():
        raw_target = str(r["target"]).strip()
        if raw_target not in target_map:
            raise ValueError(
                f"look_ahead.csv invalid target '{raw_target}'. Expected one of {sorted(target_map.keys())}"
            )
        target = target_map[raw_target]

        scope = str(r["scope"]).strip()
        m_id = _clean_str(r.get("merchant_id"))
        if scope == "network":
            m_id = None
        elif scope == "merchant":
            if not m_id:
                raise ValueError("look_ahead.csv: merchant_id is required when scope='merchant'")
            if m_id not in valid_merchants:
                skipped_count += 1
                continue
        else:
            raise ValueError(f"look_ahead.csv invalid scope '{scope}'")

        alert = _clean_str(r.get("alert")) or "none"
        if alert not in valid_alerts:
            raise ValueError(
                f"look_ahead.csv invalid alert '{alert}'. Expected one of {sorted(valid_alerts)}"
            )

        alert_level = _clean_str(r.get("alert_level"))
        if alert_level is not None and alert_level not in valid_alert_levels:
            raise ValueError(
                f"look_ahead.csv invalid alert_level '{alert_level}'. Expected one of {sorted(valid_alert_levels)}"
            )

        d_str = _clean_date_str(r["date"])
        expected = _clean_float(r.get("expected"))
        lower = _clean_float(r.get("lower"))
        upper = _clean_float(r.get("upper"))
        normal_low = _clean_float(r.get("normal_low"))
        normal_high = _clean_float(r.get("normal_high"))
        p_below = _clean_float(r.get("p_below_normal"))
        p_above = _clean_float(r.get("p_above_normal"))
        low_hist = _clean_int(r.get("low_history")) or 0
        message = _clean_str(r.get("message"))
        gen_from = _clean_date_str(r["generated_from"])

        records.append(
            (
                scope,
                m_id,
                target,
                d_str,
                expected,
                lower,
                upper,
                normal_low,
                normal_high,
                p_below,
                p_above,
                alert,
                alert_level,
                low_hist,
                message,
                gen_from,
            )
        )

    insert_sql = """
        INSERT INTO look_ahead (
            scope, merchant_id, target, date, expected, lower, upper,
            normal_low, normal_high, p_below_normal, p_above_normal,
            alert, alert_level, low_history, message, generated_from
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    for chunk in _chunked(records):
        cur.executemany(insert_sql, chunk)

    report["look_ahead"]["read"] = len(df_la)
    report["look_ahead"]["inserted"] = len(records)
    report["look_ahead"]["skipped"] = skipped_count
    if skipped_count > 0:
        logger.warning("look_ahead.csv: Skipped %d rows due to unknown merchant.", skipped_count)
    logger.info("Loaded %d look_ahead rows (%d skipped).", len(records), skipped_count)


def _parse_anomaly_id(raw_val: Any) -> int:
    if pd.isna(raw_val):
        raise ValueError("Missing anomaly id in anomalies.csv")
    s = str(raw_val).strip()
    m = _ANOMALY_ID_RE.match(s)
    if not m:
        raise ValueError(f"Invalid anomaly id '{s}' in anomalies.csv (expected 'a_<digits>' or plain digits)")
    num = int(m.group(1))
    if num <= 0:
        raise ValueError(f"Anomaly id must be positive, got '{s}'")
    return num


def _load_anomalies_stub(
    conn: sqlite3.Connection,
    export_dir: Path,
    report: Dict[str, Any],
    anomaly_type_map_path: Optional[Union[str, Path]] = None,
) -> None:
    logger.info("Loading anomalies from anomalies.csv...")

    an_file = export_dir / "anomalies.csv"
    if not an_file.exists():
        logger.info("anomalies.csv not present in %s; skipping anomalies load.", export_dir)
        return

    df_an = pd.read_csv(an_file)
    _check_prohibited_columns(df_an, an_file)

    req_cols = {"id", "merchant_id", "date", "score", "type", "is_flagged"}
    missing = req_cols - set(df_an.columns)
    if missing:
        raise ValueError(f"anomalies.csv missing required columns: {sorted(missing)}")

    # Print/log DISTINCT raw type values with counts before mapping
    raw_type_counts = df_an["type"].astype(str).str.strip().value_counts().to_dict()
    logger.info("anomalies.csv distinct raw types (with counts): %s", raw_type_counts)

    # Pre-fetch merchant_day (zero_day, txn_count) for contextual type mapping
    cur = conn.cursor()
    cur.execute("SELECT merchant_id, date, zero_day, txn_count FROM merchant_day")
    md_ctx_map: Dict[Tuple[str, str], Tuple[int, int]] = {
        (r[0], r[1]): (int(r[2] or 0), int(r[3] or 0)) for r in cur.fetchall()
    }

    # Parse IDs, check duplicates, map types, and map detector_agreement
    seen_ids: Set[int] = set()
    unmapped_counts: Dict[str, int] = {}
    unexpected_conf_vals: Dict[str, int] = {}
    mapped_type_counts: Dict[str, int] = {}
    records = []

    for _, r in df_an.iterrows():
        a_id = _parse_anomaly_id(r["id"])
        if a_id in seen_ids:
            raise ValueError(f"Duplicate parsed anomaly id {a_id} in anomalies.csv")
        seen_ids.add(a_id)

        m_id = str(r["merchant_id"]).strip()
        d_str = _clean_date_str(r["date"])
        score = _clean_float(r["score"])
        raw_type = str(r["type"]).strip()
        ratio = _clean_float(r.get("ratio"))

        zero_day, txn_count = md_ctx_map.get((m_id, d_str), (0, 0))
        try:
            canonical_type = map_detector_type(
                raw_type, ratio=ratio, zero_day=zero_day, txn_count=txn_count
            )
        except ValueError:
            unmapped_counts[raw_type] = unmapped_counts.get(raw_type, 0) + 1
            continue

        mapped_type_counts[f"{raw_type} -> {canonical_type}"] = (
            mapped_type_counts.get(f"{raw_type} -> {canonical_type}", 0) + 1
        )

        # Map CSV confidence ('high' -> 'both', 'review' -> 'one') to detector_agreement
        # NEVER copy CSV confidence into anomalies.confidence
        raw_conf = _clean_str(r.get("confidence"))
        if raw_conf is None:
            det_agreement = None
        else:
            low_conf = raw_conf.lower()
            if low_conf == "high":
                det_agreement = "both"
            elif low_conf == "review":
                det_agreement = "one"
            else:
                det_agreement = None
                unexpected_conf_vals[raw_conf] = unexpected_conf_vals.get(raw_conf, 0) + 1

        ind = _clean_str(r.get("indicator"))
        obs = _clean_float(r.get("observed"))
        exp = _clean_float(r.get("expected"))

        # factors_json validation
        factors_json = None
        raw_factors = r.get("factors_json")
        if pd.notna(raw_factors) and str(raw_factors).strip():
            try:
                json.loads(str(raw_factors))
                factors_json = str(raw_factors).strip()
            except Exception:
                logger.warning("anomalies row id=%s has invalid factors_json. Setting NULL.", a_id)
                factors_json = None

        expl = _clean_str(r.get("explanation")) or "(no explanation provided)"
        is_flg = _clean_bool(r["is_flagged"])

        records.append(
            (
                a_id,
                m_id,
                d_str,
                score,
                "Medium",         # level stub (computed by enrich)
                canonical_type,
                raw_type,         # detector_type
                ind,
                obs,
                exp,
                ratio,
                None,             # change_pct
                0.0,              # impact_dzd stub
                0,                # impact_txn stub
                "STUB_pending_backend_calc",  # impact_method stub
                None,             # episode_start
                factors_json,
                expl,
                None,             # recommended_action
                "low",            # confidence stub (computed by enrich from history length)
                None,             # confidence_score
                det_agreement,    # detector_agreement
                is_flg,
                None,             # incident_id
                None,             # cluster_id
                0,                # holiday_window
                0,                # holiday_related
                None,             # month_bucket (derived by enrich from calendar, CSV ignored)
                None,             # day_type
                None,             # duration_days
                None,             # dominant_channel
                None,             # peer_share_deviating
            )
        )

    if unmapped_counts:
        lines = [f"  '{k}': {v} rows" for k, v in unmapped_counts.items()]
        raise ValueError(
            "Unmapped raw anomaly detector types found in anomalies.csv:\n"
            + "\n".join(lines)
            + "\nPlease add mapping entries for these types to config/anomaly_type_map.json."
        )

    if unexpected_conf_vals:
        logger.warning(
            "anomalies.csv: unexpected 'confidence' values mapped to detector_agreement=NULL: %s",
            unexpected_conf_vals,
        )

    logger.info("anomalies.csv type mapping summary: %s", mapped_type_counts)

    insert_sql = """
        INSERT INTO anomalies (
            id, merchant_id, date, score, level, type, detector_type, indicator, observed, expected,
            ratio, change_pct, impact_dzd, impact_txn, impact_method, episode_start, factors_json,
            explanation, recommended_action, confidence, confidence_score, detector_agreement, is_flagged, incident_id,
            cluster_id, holiday_window, holiday_related, month_bucket, day_type, duration_days,
            dominant_channel, peer_share_deviating
        ) VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
    """
    for chunk in _chunked(records):
        cur.executemany(insert_sql, chunk)

    report["anomalies"]["read"] = len(df_an)
    report["anomalies"]["inserted"] = len(records)
    logger.info("Loaded %d anomalies.", len(records))


def _cross_check_optional_csvs(conn: sqlite3.Connection, export_dir: Path) -> None:
    """Log-only cross-checks against optional merchants.csv and calendar.csv."""
    cur = conn.cursor()

    merchants_csv = export_dir / "merchants.csv"
    if merchants_csv.exists():
        try:
            df_m = pd.read_csv(merchants_csv)
            _check_prohibited_columns(df_m, merchants_csv)
            if "merchant_id" in df_m.columns:
                cur.execute("SELECT merchant_id, is_new FROM merchants")
                db_m = {str(r[0]): int(r[1]) for r in cur.fetchall()}
                csv_ids = {str(x).strip() for x in df_m["merchant_id"].dropna()}
                extra_in_csv = sorted(csv_ids - set(db_m.keys()))
                missing_in_csv = sorted(set(db_m.keys()) - csv_ids)
                is_new_diff = 0
                if "history_days" in df_m.columns:
                    for _, r in df_m.iterrows():
                        mid = str(r["merchant_id"]).strip()
                        if mid in db_m and pd.notna(r["history_days"]):
                            ai_is_new = 1 if float(r["history_days"]) < 14 else 0
                            if ai_is_new != db_m[mid]:
                                is_new_diff += 1
                logger.info(
                    "Cross-check merchants.csv: extra_in_csv=%d, missing_in_csv=%d, is_new_mismatches=%d",
                    len(extra_in_csv),
                    len(missing_in_csv),
                    is_new_diff,
                )
        except Exception as exc:
            logger.warning("Cross-check merchants.csv failed (non-fatal): %s", exc)

    calendar_csv = export_dir / "calendar.csv"
    if calendar_csv.exists():
        try:
            df_c = pd.read_csv(calendar_csv)
            _check_prohibited_columns(df_c, calendar_csv)
            if "date" in df_c.columns:
                cur.execute("SELECT date, weekday, day_type FROM calendar")
                db_cal = {str(r[0]): (int(r[1]), str(r[2])) for r in cur.fetchall()}
                wd_diff = 0
                dt_diff = 0
                for _, r in df_c.iterrows():
                    d_str = _clean_date_str(r["date"])
                    if d_str in db_cal:
                        if "weekday" in df_c.columns and pd.notna(r["weekday"]):
                            if int(r["weekday"]) != db_cal[d_str][0]:
                                wd_diff += 1
                        if "day_type" in df_c.columns and pd.notna(r["day_type"]):
                            if str(r["day_type"]).strip() != db_cal[d_str][1]:
                                dt_diff += 1
                logger.info(
                    "Cross-check calendar.csv: weekday_mismatches=%d, day_type_mismatches=%d",
                    wd_diff,
                    dt_diff,
                )
        except Exception as exc:
            logger.warning("Cross-check calendar.csv failed (non-fatal): %s", exc)


def _record_pipeline_run(
    conn: sqlite3.Connection,
    export_dir: Path,
    started_at: str,
    stub_anomalies: bool,
    report: Dict[str, Any],
) -> None:
    finished_at = datetime.datetime.now(datetime.timezone.utc).isoformat()

    # Get git commit
    git_commit = None
    try:
        git_commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        git_commit = None

    cur = conn.cursor()
    cur.execute("SELECT MAX(date) FROM network_day")
    row = cur.fetchone()
    data_as_of = row[0] if row and row[0] else None
    if not data_as_of:
        cur.execute("SELECT MAX(date) FROM merchant_day")
        row = cur.fetchone()
        data_as_of = row[0] if row and row[0] else None

    params = {
        "loader": "load_db",
        "export_dir": str(export_dir),
        "stub_anomalies": bool(stub_anomalies),
    }

    cur.execute("SELECT value FROM config WHERE key = 'threshold'")
    thr_row = cur.fetchone()
    threshold_val = None
    if thr_row and thr_row[0] is not None:
        try:
            threshold_val = float(json.loads(thr_row[0]))
        except Exception:
            threshold_val = None

    cur.execute(
        """
        INSERT INTO pipeline_runs (
            started_at, finished_at, git_commit, data_as_of, threshold, params_json
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (started_at, finished_at, git_commit, data_as_of, threshold_val, json.dumps(params)),
    )
    report["pipeline_runs"]["inserted"] = 1
    logger.info("pipeline_runs record created (data_as_of=%s, git_commit=%s).", data_as_of, git_commit)


def verify(
    conn: sqlite3.Connection,
    raw_dir: Union[str, Path],
    report: Dict[str, Any],
    check_engine: bool = False,
) -> None:
    """Performs post-load integrity checks and template coverage verification."""
    raw_dir = Path(raw_dir)
    cur = conn.cursor()

    # 1. PRAGMA integrity_check
    cur.execute("PRAGMA integrity_check")
    rows = cur.fetchall()
    if not rows or rows[0][0] != "ok":
        raise RuntimeError(f"Database integrity_check failed: {rows}")
    logger.info("PRAGMA integrity_check: ok")

    # 2. PRAGMA foreign_key_check
    cur.execute("PRAGMA foreign_key_check")
    fk_errors = cur.fetchall()
    if fk_errors:
        raise RuntimeError(f"Foreign key violations detected: {fk_errors}")
    logger.info("PRAGMA foreign_key_check: no errors")

    # 3. Row count audit: read == inserted + skipped
    for table_name in [
        "merchant_day",
        "merchant_day_expected",
        "transactions_clean",
        "merchant_channel_day",
        "network_day",
        "config",
        "forecasts",
        "look_ahead",
        "merchant_day_scores",
    ]:
        if table_name in report and report[table_name]["read"] > 0:
            read_count = report[table_name]["read"]
            inserted_count = report[table_name]["inserted"]
            skipped_count = report[table_name].get("skipped", 0)
            if read_count != (inserted_count + skipped_count):
                raise ValueError(
                    f"Count mismatch in {table_name}: read {read_count} != inserted {inserted_count} + skipped {skipped_count}"
                )

    # 4. y_pred_template coverage
    template_file = raw_dir / "y_pred_template.csv"
    if template_file.exists():
        df_tpl = pd.read_csv(template_file)
        _check_prohibited_columns(df_tpl, template_file)
        cur.execute("SELECT merchant_id, date FROM merchant_day")
        md_pairs = {(r[0], r[1]) for r in cur.fetchall()}

        missing_pairs = 0
        total_pairs = len(df_tpl)
        for _, r in df_tpl.iterrows():
            pair = (str(r["merchant_id"]).strip(), _clean_date_str(r["date"]))
            if pair not in md_pairs:
                missing_pairs += 1

        found_pairs = total_pairs - missing_pairs
        logger.info(
            "y_pred_template check: %d pairs found in merchant_day, %d missing (total %d).",
            found_pairs,
            missing_pairs,
            total_pairs,
        )
        if missing_pairs > 0:
            raise ValueError(
                f"Coverage failure: {missing_pairs} pairs from {template_file.name} are missing from merchant_day"
            )
    else:
        logger.warning("y_pred_template.csv not found at %s. Skipping template coverage check.", template_file)

    # 5. Engine post-conditions (when engine steps ran)
    if check_engine:
        cur.execute(
            "SELECT COUNT(*) FROM anomalies WHERE is_flagged = 1 AND impact_method = 'STUB_pending_backend_calc'"
        )
        stub_left = cur.fetchone()[0]
        if stub_left > 0:
            raise ValueError(f"Engine verification failed: {stub_left} flagged anomalies still have STUB impact_method")

        cur.execute("SELECT COUNT(*) FROM anomalies WHERE is_flagged = 1 AND incident_id IS NULL")
        unlinked = cur.fetchone()[0]
        if unlinked > 0:
            raise ValueError(f"Engine verification failed: {unlinked} flagged anomalies have incident_id IS NULL")

        cur.execute("SELECT COUNT(*) FROM incidents WHERE merchant_count != json_array_length(merchants_json)")
        bad_mc = cur.fetchone()[0]
        if bad_mc > 0:
            raise ValueError(f"Engine verification failed: {bad_mc} incidents have merchant_count != len(merchants_json)")

        cur.execute("SELECT rank FROM incidents ORDER BY rank ASC")
        ranks = [r[0] for r in cur.fetchall()]
        if ranks and ranks != list(range(1, len(ranks) + 1)):
            raise ValueError(f"Engine verification failed: incident ranks are not strict 1..n: {ranks[:10]}")

        cur.execute("SELECT COUNT(*) FROM merchant_health_daily WHERE score < 0 OR score > 100")
        bad_scores = cur.fetchone()[0]
        if bad_scores > 0:
            raise ValueError(f"Engine verification failed: {bad_scores} health rows have score outside [0, 100]")

        cur.execute(
            """
            SELECT COUNT(*) FROM merchants m
            WHERE EXISTS (SELECT 1 FROM merchant_day md WHERE md.merchant_id = m.merchant_id)
              AND m.health_score IS NULL
            """
        )
        missing_health = cur.fetchone()[0]
        if missing_health > 0:
            raise ValueError(f"Engine verification failed: {missing_health} merchants with data have NULL health_score")

        cur.execute("SELECT COALESCE(SUM(impact_dzd), 0.0) FROM incidents")
        inc_impact_sum = float(cur.fetchone()[0] or 0.0)
        cur.execute("SELECT COALESCE(SUM(impact_dzd), 0.0) FROM anomalies WHERE incident_id IS NOT NULL")
        an_impact_sum = float(cur.fetchone()[0] or 0.0)
        if abs(inc_impact_sum - an_impact_sum) > 0.05:
            raise ValueError(
                f"Engine verification failed: incident impact sum ({inc_impact_sum}) != anomaly impact sum ({an_impact_sum})"
            )

    # 6. Log merchant_day counts by split, anomaly level distribution, look_ahead alerts, and merchant count
    cur.execute("SELECT COUNT(*) FROM merchants")
    n_merchants = cur.fetchone()[0]

    cur.execute("SELECT split, COUNT(*) FROM merchant_day GROUP BY split")
    split_counts = dict(cur.fetchall())

    cur.execute("SELECT level, COUNT(*) FROM anomalies WHERE is_flagged = 1 GROUP BY level")
    level_counts = dict(cur.fetchall())

    cur.execute("SELECT alert, COUNT(*) FROM look_ahead GROUP BY alert")
    la_alert_counts = dict(cur.fetchall())

    logger.info(
        "Data verification passed: %d merchants, merchant_day splits: %s, flagged anomaly levels: %s, look_ahead alerts: %s",
        n_merchants,
        split_counts,
        level_counts,
        la_alert_counts,
    )
