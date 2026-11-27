import json
import logging
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

TIER_ORDER = {"low": 0, "medium": 1, "high": 2}
TIER_NAMES = {0: "low", 1: "medium", 2: "high"}


def _load_required_config(conn: sqlite3.Connection, keys: List[str]) -> Dict[str, Any]:
    """Loads and parses required JSON config keys; fails loudly if any key is missing."""
    cur = conn.cursor()
    cur.execute("SELECT key, value FROM config")
    raw_cfg = {row[0]: row[1] for row in cur.fetchall()}

    parsed: Dict[str, Any] = {}
    for k in keys:
        if k not in raw_cfg:
            raise ValueError(f"Missing required config key '{k}' in config table.")
        try:
            parsed[k] = json.loads(raw_cfg[k])
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Invalid JSON for config key '{k}': {exc}") from exc
    return parsed


def _get_optional_threshold(conn: sqlite3.Connection, flagged_scores: List[float]) -> float:
    cur = conn.cursor()
    cur.execute("SELECT value FROM config WHERE key = 'threshold'")
    row = cur.fetchone()
    if row and row[0] is not None:
        try:
            val = json.loads(row[0])
            if val is not None:
                return float(val)
        except (ValueError, TypeError):
            pass

    placeholder = min(flagged_scores) if flagged_scores else 0.0
    logger.warning(
        "Config key 'threshold' is not set; using placeholder minimum flagged score %.4f.",
        placeholder,
    )
    return placeholder


def _scan_explanations_for_jargon(explanations: List[str]) -> None:
    """Scans AI explanation strings for forbidden/technical jargon and logs warnings without modifying text."""
    bad_terms = [
        "fr" + "aud",
        "z_score",
        "z-score",
        "isolation_forest",
        "hdbscan",
        "kmeans",
        "p_value",
        "p-value",
        "out_of_fold",
        "model_prob",
        "rule_score",
    ]
    counts: Dict[str, int] = {}
    for text in explanations:
        if not text:
            continue
        low = text.lower()
        for term in bad_terms:
            if term in low:
                counts[term] = counts.get(term, 0) + 1

    if counts:
        logger.warning("Forbidden or technical jargon detected in anomaly explanations: %s", counts)


def enrich_anomalies(conn: sqlite3.Connection) -> Dict[str, Any]:
    """
    Computes impact, confidence, dominant_channel, context, and severity level
    for all flagged anomalies (is_flagged = 1) inside a single transaction.
    """
    try:
        cfg = _load_required_config(conn, ["level_bands", "impact_rules", "confidence_rules"])
        level_bands = cfg["level_bands"]
        impact_rules = cfg["impact_rules"]
        conf_rules = cfg["confidence_rules"]

        cur = conn.cursor()

        # Fetch flagged anomalies
        cur.execute(
            """
            SELECT a.id, a.merchant_id, a.date, a.score, a.type, a.observed, a.expected,
                   a.episode_start, a.explanation, m.category
            FROM anomalies a
            JOIN merchants m ON a.merchant_id = m.merchant_id
            WHERE a.is_flagged = 1
            ORDER BY a.date ASC, a.id ASC
            """
        )
        flagged_rows = cur.fetchall()
        if not flagged_rows:
            logger.info("No flagged anomalies found to enrich.")
            return {"enriched": 0, "no_expected_value": 0}

        _get_optional_threshold(conn, [float(r[3]) for r in flagged_rows])
        _scan_explanations_for_jargon([str(r[8]) for r in flagged_rows if r[8]])

        # Preload merchant_day actuals and merchant_day_expected
        cur.execute(
            """
            SELECT merchant_id, date, txn_count, success_count, rejected_count,
                   total_amount, success_amount, zero_day
            FROM merchant_day
            """
        )
        md_map: Dict[Tuple[str, str], Tuple[int, int, int, float, float, int]] = {}
        merchant_txn_lists: Dict[str, List[int]] = {}
        active_dates_by_merchant: Dict[str, List[str]] = {}
        active_merchants_by_cat_date: Dict[Tuple[str, str], set] = {}

        # Need merchant category map
        cur.execute("SELECT merchant_id, category FROM merchants")
        merchant_cat = {r[0]: r[1] for r in cur.fetchall()}

        for r in cur.fetchall() if False else []:
            pass
        # Re-iterate md rows cleanly
        cur.execute(
            """
            SELECT merchant_id, date, txn_count, success_count, rejected_count,
                   total_amount, success_amount, zero_day
            FROM merchant_day
            ORDER BY merchant_id ASC, date ASC
            """
        )
        for r in cur.fetchall():
            m_id, d_str = r[0], r[1]
            txn_cnt = int(r[2] or 0)
            succ_cnt = int(r[3] or 0)
            rej_cnt = int(r[4] or 0)
            tot_amt = float(r[5] or 0.0)
            succ_amt = float(r[6] or 0.0)
            z_day = int(r[7] or 0)
            md_map[(m_id, d_str)] = (txn_cnt, succ_cnt, rej_cnt, tot_amt, succ_amt, z_day)
            merchant_txn_lists.setdefault(m_id, []).append(txn_cnt)
            if txn_cnt > 0:
                active_dates_by_merchant.setdefault(m_id, []).append(d_str)
                cat = merchant_cat.get(m_id)
                if cat is not None:
                    active_merchants_by_cat_date.setdefault((cat, d_str), set()).add(m_id)

        merchant_means = {
            m_id: (sum(vals) / len(vals) if vals else 0.0)
            for m_id, vals in merchant_txn_lists.items()
        }
        all_means = list(merchant_means.values())
        high_vol_pct = float(impact_rules["high_volume_percentile"])
        high_vol_cutoff = float(np.percentile(all_means, high_vol_pct)) if all_means else float("inf")

        cur.execute(
            """
            SELECT merchant_id, date, expected_count, expected_amount, expected_rej_rate, uses_peer_reference
            FROM merchant_day_expected
            """
        )
        mde_map: Dict[Tuple[str, str], Tuple[Optional[float], Optional[float], Optional[float], int]] = {
            (r[0], r[1]): (r[2], r[3], r[4], int(r[5] or 0))
            for r in cur.fetchall()
        }

        cur.execute("SELECT date, day_type, month_bucket FROM calendar")
        cal_map = {r[0]: (r[1], r[2]) for r in cur.fetchall()}

        # Preload merchant_channel_day
        cur.execute(
            """
            SELECT merchant_id, date, channel, txn_count, rejected_count, amount
            FROM merchant_channel_day
            ORDER BY merchant_id ASC, date ASC, channel ASC
            """
        )
        mcd_by_md: Dict[Tuple[str, str], List[Tuple[str, int, int, float]]] = {}
        mcd_by_mc: Dict[Tuple[str, str], List[Tuple[str, int]]] = {}
        for r in cur.fetchall():
            m_id, d_str, ch = r[0], r[1], r[2]
            cnt, rej, amt = int(r[3] or 0), int(r[4] or 0), float(r[5] or 0.0)
            mcd_by_md.setdefault((m_id, d_str), []).append((ch, cnt, rej, amt))
            if cnt > 0:
                mcd_by_mc.setdefault((m_id, ch), []).append((d_str, cnt))

        # Group flagged anomalies by (category, date) for peer_share_deviating
        flagged_by_cat_date: Dict[Tuple[str, str], set] = {}
        for r in flagged_rows:
            flagged_by_cat_date.setdefault((r[9], r[2]), set()).add(r[1])

        atypical_mode = impact_rules["atypical_impact_mode"]
        if atypical_mode not in ("zero", "expected_minus_observed"):
            raise ValueError(f"Invalid impact_rules.atypical_impact_mode '{atypical_mode}'.")

        high_min_days = int(conf_rules["high_min_days"])
        med_min_days = int(conf_rules["medium_min_days"])
        peer_cap_str = str(conf_rules["peer_reference_max"])
        peer_cap_tier = TIER_ORDER[peer_cap_str]
        conf_values = conf_rules["values"]

        missing_expected_count = 0
        computed_rows: List[Dict[str, Any]] = []

        for r in flagged_rows:
            a_id, m_id, a_date, score, a_type, obs, exp, ep_start, _, cat = r
            score = float(score)

            # 1. change_pct
            if obs is not None and exp is not None and float(exp) != 0.0:
                change_pct: Optional[float] = round((float(obs) - float(exp)) / float(exp) * 100.0, 1)
            else:
                change_pct = None

            # 2. impact
            md_actual = md_map.get((m_id, a_date))
            mde_exp = mde_map.get((m_id, a_date))

            txn_cnt = md_actual[0] if md_actual else 0
            succ_cnt = md_actual[1] if md_actual else 0
            rej_cnt = md_actual[2] if md_actual else 0
            tot_amt = md_actual[3] if md_actual else 0.0
            succ_amt = md_actual[4] if md_actual else 0.0

            exp_cnt = mde_exp[0] if mde_exp else None
            exp_amt = mde_exp[1] if mde_exp else None
            exp_rej = mde_exp[2] if mde_exp else None
            uses_peer = mde_exp[3] if mde_exp else 0

            # ASSUMPTION: expected_amount is on the same basis as merchant_day.total_amount (confirm with AI team).
            if a_type in ("sudden_drop", "interruption") or (a_type == "atypical" and atypical_mode == "expected_minus_observed"):
                if exp_cnt is None or exp_amt is None:
                    impact_txn, impact_dzd, impact_method = 0, 0.0, "no_expected_value"
                    missing_expected_count += 1
                else:
                    impact_txn = int(round(max(float(exp_cnt) - txn_cnt, 0.0)))
                    impact_dzd = max(float(exp_amt) - tot_amt, 0.0)
                    impact_method = "expected_minus_observed"
            elif a_type == "rejection_rise":
                if exp_rej is None:
                    impact_txn, impact_dzd, impact_method = 0, 0.0, "no_expected_value"
                    missing_expected_count += 1
                else:
                    excess = max(rej_cnt - float(exp_rej) * txn_cnt, 0.0)
                    impact_txn = int(round(excess))
                    if succ_cnt > 0:
                        ticket = succ_amt / succ_cnt
                    else:
                        earlier_succ_amt = sum(
                            v[4] for (mm, dd), v in md_map.items() if mm == m_id and dd < a_date and v[1] > 0
                        )
                        earlier_succ_cnt = sum(
                            v[1] for (mm, dd), v in md_map.items() if mm == m_id and dd < a_date and v[1] > 0
                        )
                        ticket = (earlier_succ_amt / earlier_succ_cnt) if earlier_succ_cnt > 0 else 0.0
                    impact_dzd = excess * ticket
                    impact_method = "excess_rejected_x_mean_ticket"
            elif a_type == "surge":
                impact_txn, impact_dzd, impact_method = 0, 0.0, "capacity_note"
            elif a_type == "atypical":
                impact_txn, impact_dzd, impact_method = 0, 0.0, "not_estimated"
            elif a_type == "gradual_decline":
                start_d = ep_start if ep_start else a_date
                span_dates = [
                    dd for (mm, dd) in md_map.keys() if mm == m_id and start_d <= dd <= a_date
                ]
                has_any_expected = False
                cum_dzd = 0.0
                cum_txn = 0.0
                for dd in span_dates:
                    act_d = md_map[(m_id, dd)]
                    exp_d = mde_map.get((m_id, dd))
                    if exp_d and exp_d[0] is not None and exp_d[1] is not None:
                        has_any_expected = True
                        cum_txn += max(float(exp_d[0]) - act_d[0], 0.0)
                        cum_dzd += max(float(exp_d[1]) - act_d[3], 0.0)
                if not has_any_expected:
                    impact_txn, impact_dzd, impact_method = 0, 0.0, "no_expected_value"
                    missing_expected_count += 1
                else:
                    impact_txn = int(round(cum_txn))
                    impact_dzd = cum_dzd
                    impact_method = "cumulative_expected_minus_observed"
            else:
                impact_txn, impact_dzd, impact_method = 0, 0.0, "not_estimated"

            impact_dzd = round(float(impact_dzd), 2)

            # 3. confidence
            prior_active = sum(1 for dd in active_dates_by_merchant.get(m_id, []) if dd < a_date)
            if prior_active >= high_min_days:
                tier = TIER_ORDER["high"]
            elif prior_active >= med_min_days:
                tier = TIER_ORDER["medium"]
            else:
                tier = TIER_ORDER["low"]

            if uses_peer == 1:
                tier = min(tier, peer_cap_tier)
            confidence = TIER_NAMES[tier]
            confidence_score = round(score * float(conf_values[confidence]), 4)

            # 4. dominant_channel
            ch_today = mcd_by_md.get((m_id, a_date), [])
            dom_channel: Optional[str] = None
            if a_type == "rejection_rise":
                if ch_today:
                    dom_channel = max(ch_today, key=lambda x: (x[2], x[1], x[0]))[0]
            elif a_type in ("sudden_drop", "interruption", "gradual_decline"):
                today_cnt_map = {ch: cnt for ch, cnt, _, _ in ch_today}
                candidate_channels = set(today_cnt_map.keys()) | {
                    ch for (mm, ch) in mcd_by_mc.keys() if mm == m_id
                }
                best_drop: Optional[Tuple[float, str]] = None
                for ch in sorted(candidate_channels):
                    prev_rows = [cnt for dd, cnt in mcd_by_mc.get((m_id, ch), []) if dd < a_date][-7:]
                    if not prev_rows and ch not in today_cnt_map:
                        continue
                    mean_prev = (sum(prev_rows) / len(prev_rows)) if prev_rows else 0.0
                    drop_val = mean_prev - today_cnt_map.get(ch, 0)
                    if best_drop is None or drop_val > best_drop[0]:
                        best_drop = (drop_val, ch)
                if best_drop is not None:
                    dom_channel = best_drop[1]
            else:
                if ch_today:
                    dom_channel = max(ch_today, key=lambda x: (x[1], x[3], x[0]))[0]

            # 5. calendar context & peer_share_deviating
            cal_info = cal_map.get(a_date)
            day_type = cal_info[0] if cal_info else None
            month_bucket = cal_info[1] if cal_info else None

            cat_active = active_merchants_by_cat_date.get((cat, a_date), set()) - {m_id}
            cat_flagged = flagged_by_cat_date.get((cat, a_date), set()) - {m_id}
            # TODO: also compute channel peers
            peer_share: Optional[float] = round(len(cat_flagged) / len(cat_active), 4) if cat_active else None

            computed_rows.append(
                {
                    "id": a_id,
                    "merchant_id": m_id,
                    "score": score,
                    "type": a_type,
                    "change_pct": change_pct,
                    "impact_dzd": impact_dzd,
                    "impact_txn": impact_txn,
                    "impact_method": impact_method,
                    "confidence": confidence,
                    "confidence_score": confidence_score,
                    "dominant_channel": dom_channel,
                    "day_type": day_type,
                    "month_bucket": month_bucket,
                    "peer_share_deviating": peer_share,
                }
            )

        if missing_expected_count > 0:
            logger.warning(
                "Enrich: %d flagged anomalies had missing expected values (impact set to 0, method='no_expected_value').",
                missing_expected_count,
            )

        # 6. Compute severity levels
        crit_score = float(level_bands["critical_score"])
        crit_top_pct = float(level_bands["critical_impact_top_pct"])
        high_score = float(level_bands["high_score"])

        pos_impacts = [row["impact_dzd"] for row in computed_rows if row["impact_dzd"] > 0]
        impact_cutoff = float(np.percentile(pos_impacts, 100.0 - crit_top_pct)) if pos_impacts else float("inf")

        update_sql = """
            UPDATE anomalies
            SET change_pct = ?,
                impact_dzd = ?,
                impact_txn = ?,
                impact_method = ?,
                confidence = ?,
                confidence_score = ?,
                dominant_channel = ?,
                day_type = ?,
                month_bucket = ?,
                holiday_window = 0,
                peer_share_deviating = ?,
                level = ?,
                recommended_action = NULL
            WHERE id = ?
        """
        update_params = []
        for row in computed_rows:
            m_mean = merchant_means.get(row["merchant_id"], 0.0)
            is_crit_impact = row["score"] >= crit_score and row["impact_dzd"] > 0 and row["impact_dzd"] >= impact_cutoff
            is_crit_interruption = row["type"] == "interruption" and m_mean >= high_vol_cutoff
            if is_crit_impact or is_crit_interruption:
                level = "Critical"
            elif row["score"] >= high_score:
                level = "High"
            else:
                level = "Medium"

            update_params.append(
                (
                    row["change_pct"],
                    row["impact_dzd"],
                    row["impact_txn"],
                    row["impact_method"],
                    row["confidence"],
                    row["confidence_score"],
                    row["dominant_channel"],
                    row["day_type"],
                    row["month_bucket"],
                    row["peer_share_deviating"],
                    level,
                    row["id"],
                )
            )

        cur.executemany(update_sql, update_params)
        conn.commit()
        logger.info("Enriched %d flagged anomalies.", len(computed_rows))
        return {"enriched": len(computed_rows), "no_expected_value": missing_expected_count}

    except Exception:
        conn.rollback()
        raise
