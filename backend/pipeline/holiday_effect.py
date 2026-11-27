"""Compute weekday-matched holiday effects, tag holiday_related anomalies, and adjust criticality."""

import argparse
import json
import logging
import sqlite3
import statistics
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from app.config import PROJECT_ROOT, get_settings
from app.db import get_raw_connection

logger = logging.getLogger("pipeline.holiday_effect")

DEFAULT_HOLIDAYS_PATH = PROJECT_ROOT / "config" / "holidays_dz.json"
WEEKEND_WEEKDAYS = {4, 5}
DOWN_TYPES = {"sudden_drop", "interruption", "gradual_decline"}
UP_TYPES = {"surge"}
STEP_DOWN = {"Critical": "High", "High": "Medium", "Medium": "Medium", "Low": "Low"}
BLIND_SPOT_ITEM = "Holiday effect estimated from a single holiday (1 November 2026); the training period has no holiday."


def _read_config_json(conn: sqlite3.Connection, key: str, default: Any) -> Any:
    row = conn.execute("SELECT value FROM config WHERE key = ?", (key,)).fetchone()
    if not row or row[0] is None:
        return default
    try:
        return json.loads(str(row[0]))
    except Exception:
        return default


def _median_or_none(values: List[float]) -> Optional[float]:
    if not values:
        return None
    return round(float(statistics.median(values)), 6)


def _mean_or_none(values: List[float]) -> Optional[float]:
    if not values:
        return None
    return round(float(sum(values) / len(values)), 4)


def _safe_div(num: Optional[float], den: Optional[float], digits: int = 4) -> Optional[float]:
    if num is None or den is None or den == 0:
        return None
    return round(float(num) / float(den), digits)


def _anomaly_direction(canonical_type: str) -> str:
    if canonical_type in DOWN_TYPES:
        return "down"
    if canonical_type in UP_TYPES:
        return "up"
    if canonical_type == "rejection_rise":
        return "rejections"
    return "atypical"


def _resolve_nearest_holiday_name(
    d_str: str,
    cal_map: Dict[str, Tuple[int, Optional[str], Optional[int], int]],
) -> str:
    info = cal_map.get(d_str)
    if info and info[1]:
        return info[1]
    if info and info[2] is not None:
        hd = (date.fromisoformat(d_str) - timedelta(days=info[2])).isoformat()
        h_info = cal_map.get(hd)
        if h_info and h_info[1]:
            return h_info[1]
    return "Public Holiday"


def _compute_entity_effect(
    ratios_rows: List[Tuple[str, int, int, int, float]],
    anom_rows: List[Tuple[int, Optional[float]]],
    min_window_days: int,
) -> Dict[str, Any]:
    """
    ratios_rows: list of (date, weekday, holiday_window, is_holiday, ratio_count)
    anom_rows: list of (holiday_window, abs_change_pct_or_none) for is_flagged=1
    """
    win_ratios = [r[4] for r in ratios_rows if r[2] == 1]
    win_weekdays = {r[1] for r in ratios_rows if r[2] == 1}
    norm_ratios_matched = [
        r[4] for r in ratios_rows if r[2] == 0 and r[3] == 0 and r[1] in win_weekdays
    ]
    all_norm_days = [r for r in ratios_rows if r[2] == 0 and r[3] == 0]

    # Weekend proxy: Friday/Saturday vs working days
    wknd_ratios = [r[4] for r in ratios_rows if r[1] in WEEKEND_WEEKDAYS]
    work_ratios = [r[4] for r in ratios_rows if r[1] not in WEEKEND_WEEKDAYS]
    wknd_med = _median_or_none(wknd_ratios)
    work_med = _median_or_none(work_ratios)
    weekend_proxy_effect = _safe_div(wknd_med, work_med, digits=4)

    n_win_ratios = len(win_ratios)
    n_norm_matched = len(norm_ratios_matched)

    if n_win_ratios >= min_window_days and norm_ratios_matched:
        data_source = "holiday_data"
        normal_median = _median_or_none(norm_ratios_matched)
        holiday_median = _median_or_none(win_ratios)
        effect = _safe_div(holiday_median, normal_median, digits=4)
    else:
        data_source = "weekend_proxy"
        normal_median = work_med
        holiday_median = wknd_med
        effect = weekend_proxy_effect

    # Anomaly rates & sizes use flagged anomalies vs total merchant-days in/out of window
    # Note: callers pass total merchant-day counts separately when available; here we also accept counts via wrapper
    win_anoms = [a for a in anom_rows if a[0] == 1]
    norm_anoms = [a for a in anom_rows if a[0] == 0]
    mean_size_holiday = _mean_or_none([a[1] for a in win_anoms if a[1] is not None])
    mean_size_normal = _mean_or_none([a[1] for a in norm_anoms if a[1] is not None])

    return {
        "normal_median": round(normal_median, 4) if normal_median is not None else None,
        "holiday_median": round(holiday_median, 4) if holiday_median is not None else None,
        "effect": effect,
        "mean_size_normal": mean_size_normal,
        "mean_size_holiday": mean_size_holiday,
        "data_source": data_source,
        "weekend_proxy_effect": weekend_proxy_effect,
        "n_win_ratios": n_win_ratios,
        "n_norm_matched": n_norm_matched,
        "n_norm_total": len(all_norm_days),
        "win_anom_count": len(win_anoms),
        "norm_anom_count": len(norm_anoms),
    }


def _append_sentence_once(explanation: str, sentence: str, prefix: str) -> str:
    if prefix in explanation:
        return explanation
    sep = " " if explanation and not explanation.endswith(" ") else ""
    return f"{explanation}{sep}{sentence}"


def compute_holiday_effect(conn: sqlite3.Connection) -> Dict[str, Any]:
    """Compute holiday_effect rows, tag holiday_related anomalies, adjust levels, and update eval_results."""
    peer_share_min = float(_read_config_json(conn, "holiday_peer_share_min", 0.5))
    shift_cfg = _read_config_json(conn, "holiday_peer_shift_ratio", {"down_max": 0.85, "up_min": 1.15})
    down_max = float(shift_cfg.get("down_max", 0.85))
    up_min = float(shift_cfg.get("up_min", 1.15))
    min_window_days = int(_read_config_json(conn, "holiday_effect_min_window_days", 3))

    cur = conn.cursor()

    # 1. Load calendar context
    cal_map: Dict[str, Tuple[int, Optional[str], Optional[int], int]] = {}
    for r in cur.execute(
        "SELECT date, weekday, holiday_name, holiday_distance, holiday_window FROM calendar"
    ).fetchall():
        cal_map[str(r[0])] = (int(r[1]), str(r[2]) if r[2] is not None else None, r[3], int(r[4] or 0))

    # 2. Load merchant_day joined to merchant_day_expected
    md_rows = cur.execute(
        """
        SELECT md.merchant_id, md.date, md.weekday, md.holiday_window, md.is_holiday,
               md.txn_count, mde.expected_count
        FROM merchant_day md
        LEFT JOIN merchant_day_expected mde
            ON md.merchant_id = mde.merchant_id AND md.date = mde.date
        ORDER BY md.merchant_id ASC, md.date ASC
        """
    ).fetchall()

    all_merchants = [r[0] for r in cur.execute("SELECT merchant_id FROM merchants ORDER BY merchant_id").fetchall()]

    ratios_by_merchant: Dict[str, List[Tuple[str, int, int, int, float]]] = {m: [] for m in all_merchants}
    all_ratios: List[Tuple[str, int, int, int, float]] = []
    day_counts_by_merchant: Dict[str, List[int]] = {m: [0, 0] for m in all_merchants}  # [win_days, norm_days]
    total_win_md = 0
    total_norm_md = 0
    nov1_shifted = 0
    nov1_total = 0

    for m_id, d_str, wd, hw, ih, txn_cnt, exp_cnt in md_rows:
        hw_i = int(hw or 0)
        ih_i = int(ih or 0)
        if hw_i == 1:
            day_counts_by_merchant.setdefault(m_id, [0, 0])[0] += 1
            total_win_md += 1
        elif hw_i == 0 and ih_i == 0:
            day_counts_by_merchant.setdefault(m_id, [0, 0])[1] += 1
            total_norm_md += 1

        if exp_cnt is not None and float(exp_cnt) > 0:
            ratio = float(txn_cnt or 0) / float(exp_cnt)
            tup = (str(d_str), int(wd), hw_i, ih_i, ratio)
            ratios_by_merchant.setdefault(m_id, []).append(tup)
            all_ratios.append(tup)
            if str(d_str) == "2026-11-01":
                nov1_total += 1
                if ratio <= down_max or ratio >= up_min:
                    nov1_shifted += 1

    # 3. Load flagged anomalies for rate & size stats
    flagged_anoms = cur.execute(
        """
        SELECT merchant_id, holiday_window, change_pct
        FROM anomalies
        WHERE is_flagged = 1
        """
    ).fetchall()
    anoms_by_merchant: Dict[str, List[Tuple[int, Optional[float]]]] = {m: [] for m in all_merchants}
    all_anom_stats: List[Tuple[int, Optional[float]]] = []
    for m_id, hw, chg in flagged_anoms:
        t = (int(hw or 0), abs(float(chg)) if chg is not None else None)
        anoms_by_merchant.setdefault(str(m_id), []).append(t)
        all_anom_stats.append(t)

    # 4. Populate holiday_effect table
    cur.execute("DELETE FROM holiday_effect")

    def _build_row(
        scope: str,
        merchant_id: Optional[str],
        r_list: List[Tuple[str, int, int, int, float]],
        a_list: List[Tuple[int, Optional[float]]],
        win_md_cnt: int,
        norm_md_cnt: int,
    ) -> Dict[str, Any]:
        stats = _compute_entity_effect(r_list, a_list, min_window_days=min_window_days)
        rate_win = round(stats["win_anom_count"] / win_md_cnt, 6) if win_md_cnt > 0 else None
        rate_norm = round(stats["norm_anom_count"] / norm_md_cnt, 6) if norm_md_cnt > 0 else None
        amp = _safe_div(rate_win, rate_norm, digits=4)

        note_parts = [
            f"Based on {stats['n_win_ratios']} holiday-window days and {stats['n_norm_matched']} weekday-matched normal days.",
            "Training period (2026-09-01 to 2026-10-24) has no public holiday; estimate rests on a single holiday (2026-11-01).",
        ]
        if rate_norm == 0:
            note_parts.append("Normal anomaly rate is 0, so amplification is not defined.")
        if scope == "network":
            wp_str = f"{stats['weekend_proxy_effect']:.4f}" if stats["weekend_proxy_effect"] is not None else "N/A"
            note_parts.append(f"Weekend proxy effect (Fri/Sat vs working days): {wp_str}.")
            if nov1_total > 0:
                pct = round(100.0 * nov1_shifted / nov1_total, 1)
                note_parts.append(f"Peer shift on 2026-11-01: {nov1_shifted}/{nov1_total} merchants ({pct}%) shifted.")
            else:
                note_parts.append("Peer shift on 2026-11-01: no merchant-days with expected_count > 0.")

        return {
            "scope": scope,
            "merchant_id": merchant_id,
            "normal_median": stats["normal_median"],
            "holiday_median": stats["holiday_median"],
            "effect": stats["effect"],
            "anomaly_rate_normal": rate_norm,
            "anomaly_rate_holiday": rate_win,
            "mean_size_normal": stats["mean_size_normal"],
            "mean_size_holiday": stats["mean_size_holiday"],
            "amplification": amp,
            "data_source": stats["data_source"],
            "note": " ".join(note_parts),
        }

    network_row = _build_row("network", None, all_ratios, all_anom_stats, total_win_md, total_norm_md)
    merchant_rows = [
        _build_row(
            "merchant",
            m_id,
            ratios_by_merchant.get(m_id, []),
            anoms_by_merchant.get(m_id, []),
            day_counts_by_merchant.get(m_id, [0, 0])[0],
            day_counts_by_merchant.get(m_id, [0, 0])[1],
        )
        for m_id in all_merchants
    ]

    insert_sql = """
        INSERT INTO holiday_effect (
            scope, merchant_id, normal_median, holiday_median, effect,
            anomaly_rate_normal, anomaly_rate_holiday, mean_size_normal, mean_size_holiday,
            amplification, data_source, note
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    for row in [network_row] + merchant_rows:
        cur.execute(
            insert_sql,
            (
                row["scope"],
                row["merchant_id"],
                row["normal_median"],
                row["holiday_median"],
                row["effect"],
                row["anomaly_rate_normal"],
                row["anomaly_rate_holiday"],
                row["mean_size_normal"],
                row["mean_size_holiday"],
                row["amplification"],
                row["data_source"],
                row["note"],
            ),
        )

    # 5. Per-anomaly tagging, one-step criticality reduction (idempotent), and explanation sentences
    anom_rows = cur.execute(
        """
        SELECT id, merchant_id, date, type, level, level_before_adjust,
               is_flagged, holiday_window, peer_share_deviating, explanation
        FROM anomalies
        ORDER BY id ASC
        """
    ).fetchall()

    net_amp = network_row["amplification"]
    tagged_count = 0
    reduced_count = 0
    updates: List[Tuple[int, str, Optional[str], str, int]] = []

    for a_id, m_id, a_date, a_type, cur_level, lvl_before, is_flagged, hw, peer_share, expl in anom_rows:
        orig_level = str(lvl_before) if lvl_before is not None else str(cur_level)
        hw_i = int(hw or 0)
        flagged_i = int(is_flagged or 0)
        direction = _anomaly_direction(str(a_type))

        # Tag holiday_related only inside holiday window when peer_share >= min and direction is down/up
        if (
            hw_i == 1
            and peer_share is not None
            and float(peer_share) >= peer_share_min
            and direction in ("down", "up")
        ):
            hol_rel = 1
            tagged_count += 1
        else:
            hol_rel = 0

        if flagged_i == 1 and hol_rel == 1:
            new_level = STEP_DOWN.get(orig_level, orig_level)
            new_lvl_before: Optional[str] = orig_level if new_level != orig_level else None
            if new_lvl_before is not None:
                reduced_count += 1
        else:
            new_level = orig_level
            new_lvl_before = None

        new_expl = str(expl or "")
        if hw_i == 1:
            if net_amp is not None:
                h_name = _resolve_nearest_holiday_name(str(a_date), cal_map)
                amp_str = f"{net_amp:.2f}".rstrip("0").rstrip(".")
                sent_win = (
                    f"This happened during a public holiday week ({h_name}). "
                    f"Drops of this size are about {amp_str} times more common in such weeks."
                )
                new_expl = _append_sentence_once(new_expl, sent_win, "This happened during a public holiday week (")

            if hol_rel == 1:
                pct = int(round(float(peer_share) * 100))
                sent_rel = f"Most other merchants shifted the same way ({pct}% of peers), so this is probably a holiday effect."
                new_expl = _append_sentence_once(new_expl, sent_rel, "Most other merchants shifted the same way (")
            else:
                sent_no = "Other merchants did not shift, so the holiday does not explain this."
                new_expl = _append_sentence_once(new_expl, sent_no, sent_no)

        updates.append((hol_rel, new_level, new_lvl_before, new_expl, int(a_id)))

    cur.executemany(
        """
        UPDATE anomalies
        SET holiday_related = ?,
            level = ?,
            level_before_adjust = ?,
            explanation = ?
        WHERE id = ?
        """,
        updates,
    )

    # 6. Write eval_results 'holiday_effect' payload & append to 'blind_spots'
    if DEFAULT_HOLIDAYS_PATH.exists():
        mtime = DEFAULT_HOLIDAYS_PATH.stat().st_mtime
        created_at = datetime.fromtimestamp(mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    else:
        created_at = "2026-01-01T00:00:00Z"

    ds_counts: Dict[str, int] = {}
    for mr in merchant_rows:
        ds_counts[mr["data_source"]] = ds_counts.get(mr["data_source"], 0) + 1

    eval_payload = {
        "rows": [network_row],
        "merchant_count": len(merchant_rows),
        "merchant_data_sources": ds_counts,
        "data_source": network_row["data_source"],
        "limitation": "Holiday effect estimated from a single holiday (2026-11-01); the training period (2026-09-01 to 2026-10-24) contains no Algerian public holiday.",
        "source": "holiday calendar config/holidays_dz.json",
    }
    cur.execute("DELETE FROM eval_results WHERE name = 'holiday_effect'")
    cur.execute(
        "INSERT INTO eval_results (name, payload_json, created_at) VALUES (?, ?, ?)",
        ("holiday_effect", json.dumps(eval_payload), created_at),
    )

    bs_row = cur.execute("SELECT payload_json, created_at FROM eval_results WHERE name = 'blind_spots'").fetchone()
    if bs_row and bs_row[0]:
        bs_payload = json.loads(bs_row[0])
        items = bs_payload.get("items", [])
        if BLIND_SPOT_ITEM not in items:
            items.append(BLIND_SPOT_ITEM)
            bs_payload["items"] = items
            cur.execute(
                "UPDATE eval_results SET payload_json = ? WHERE name = 'blind_spots'",
                (json.dumps(bs_payload),),
            )

    conn.commit()
    logger.info(
        "Holiday effect computed: 1 network + %d merchant rows (sources=%s); %d anomalies tagged holiday_related, %d reduced.",
        len(merchant_rows),
        ds_counts,
        tagged_count,
        reduced_count,
    )
    return {
        "network_data_source": network_row["data_source"],
        "merchant_rows": len(merchant_rows),
        "merchant_data_sources": ds_counts,
        "tagged_anomalies": tagged_count,
        "reduced_anomalies": reduced_count,
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Compute holiday_effect and adjust holiday_related anomalies")
    parser.add_argument("--db", type=Path, default=settings.db_path, help="SQLite DB path")
    args = parser.parse_args()

    conn = get_raw_connection(args.db)
    try:
        res = compute_holiday_effect(conn)
        logger.info("Done: %s", res)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
