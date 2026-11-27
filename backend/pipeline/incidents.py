import json
import logging
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.services.incident_rules import (
    anomaly_direction,
    auto_status_as_of,
    compute_impact_percentiles,
    lookup_playbook,
    rank_incidents,
)
from pipeline.enrich import TIER_NAMES, TIER_ORDER, _load_required_config

logger = logging.getLogger(__name__)

LEVEL_RANK = {"Low": 0, "Medium": 1, "High": 2, "Critical": 3}


def capture_status_events(conn: sqlite3.Connection) -> List[Dict[str, Any]]:
    """Capture operator events with a stable incident identity before engine rebuilds."""
    has_events = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'status_events'"
    ).fetchone()
    if not has_events:
        return []
    cur = conn.execute(
        """
        SELECT e.id, e.event_type, e.status, e.actor, e.note, e.payload_json, e.ts,
               i.start_date, i.end_date, i.type, i.scope, i.merchants_json
        FROM status_events AS e
        JOIN incidents AS i ON i.id = e.incident_id
        ORDER BY e.id
        """
    )
    rows = cur.fetchall()
    columns = [item[0] for item in cur.description]
    return [
        dict(row)
        if isinstance(row, sqlite3.Row)
        else dict(zip(columns, row))
        for row in rows
    ]


def capture_status_events_from_path(db_path: Path) -> List[Dict[str, Any]]:
    """Read operator events before run_all recreates the SQLite database."""
    if not db_path.exists():
        return []
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        return capture_status_events(conn)
    finally:
        conn.close()


def _incident_identity(
    start_date: str, scope: str, merchants_json: str
) -> Tuple[str, str, Tuple[str, ...]]:
    merchants = tuple(sorted(json.loads(merchants_json)))
    return start_date, scope, merchants


def restore_status_events(
    conn: sqlite3.Connection, events: List[Dict[str, Any]]
) -> Dict[str, int]:
    """Reattach captured audit events to matching incidents after a clean rebuild."""
    if not events:
        return {"restored": 0, "unmatched": 0}
    rows = conn.execute(
        "SELECT id, start_date, scope, merchants_json FROM incidents"
    ).fetchall()
    columns = ("id", "start_date", "scope", "merchants_json")
    current_incidents = [
        dict(row)
        if isinstance(row, sqlite3.Row)
        else dict(zip(columns, row))
        for row in rows
    ]
    incident_ids = {
        _incident_identity(
            str(row["start_date"]), str(row["scope"]), str(row["merchants_json"])
        ): int(row["id"])
        for row in current_incidents
    }

    pending = []
    unmatched = 0
    for event in events:
        identity = _incident_identity(
            str(event["start_date"]),
            str(event["scope"]),
            str(event["merchants_json"]),
        )
        new_incident_id = incident_ids.get(identity)
        if new_incident_id is None:
            unmatched += 1
            continue
        pending.append(
            (
                int(event["id"]),
                new_incident_id,
                event["event_type"],
                event["status"],
                event["actor"],
                event["note"],
                event["payload_json"],
                event["ts"],
            )
        )

    if pending:
        conn.executemany(
            """
            INSERT INTO status_events
                (id, incident_id, event_type, status, actor, note, payload_json, ts)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            pending,
        )
        latest_statuses = conn.execute(
            """
            SELECT incident_id, status
            FROM status_events
            WHERE event_type = 'status_change' AND status IS NOT NULL
            ORDER BY ts DESC, id DESC
            """
        ).fetchall()
        seen_incidents = set()
        for row in latest_statuses:
            incident_id, status = int(row[0]), str(row[1])
            if incident_id not in seen_incidents:
                conn.execute(
                    "UPDATE incidents SET status = ? WHERE id = ?",
                    (status, incident_id),
                )
                seen_incidents.add(incident_id)
        conn.commit()
    if unmatched:
        logger.warning(
            "Could not reattach %d status_events because their incidents no longer exist after rebuild.",
            unmatched,
        )
    return {"restored": len(pending), "unmatched": unmatched}


class _UnionFind:
    def __init__(self, n: int) -> None:
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def build_incidents(conn: sqlite3.Connection, as_of: Optional[str] = None) -> Dict[str, Any]:
    """
    Groups flagged anomalies into incidents (Union-Find), computes systemic scope,
    confidence bumps, playbook assignments, as-of status, and priority ranks.
    """
    try:
        cfg = _load_required_config(
            conn,
            [
                "incident_grouping",
                "priority_weights",
                "cluster_actionability",
                "status_rules",
                "playbook",
                "confidence_rules",
            ],
        )
        grouping_cfg = cfg["incident_grouping"]
        weights_cfg = dict(cfg["priority_weights"])
        weights_cfg["cluster_actionability"] = cfg["cluster_actionability"]
        status_cfg = cfg["status_rules"]
        playbook_cfg = cfg["playbook"]
        conf_cfg = cfg["confidence_rules"]

        max_gap_days = int(grouping_cfg["max_gap_days"])
        sys_min_merchants = int(grouping_cfg["systemic_min_merchants"])
        warn_span_days = int(grouping_cfg["warn_span_days"])
        conf_values = conf_cfg["values"]

        cur = conn.cursor()

        # Determine as_of date
        if as_of is None:
            cur.execute("SELECT MAX(date) FROM network_day")
            row = cur.fetchone()
            as_of = str(row[0]) if row and row[0] is not None else None

        status_event_snapshot = capture_status_events(conn)

        # Clear existing incidents for clean rebuild
        cur.execute("UPDATE anomalies SET incident_id = NULL, duration_days = NULL")
        cur.execute("DELETE FROM incidents")

        cur.execute(
            """
            SELECT a.id, a.merchant_id, a.date, a.score, a.level, a.type,
                   a.change_pct, a.impact_dzd, a.confidence, a.confidence_score,
                   a.dominant_channel, m.category, a.holiday_related, a.level_before_adjust,
                   a.cluster_id
            FROM anomalies a
            JOIN merchants m ON a.merchant_id = m.merchant_id
            WHERE a.is_flagged = 1
            ORDER BY a.date ASC, a.id ASC
            """
        )
        an_rows = cur.fetchall()
        if not an_rows:
            conn.commit()
            logger.info("No flagged anomalies to group into incidents.")
            return {"incidents": 0, "by_scope": {}, "fallback_count": 0}

        anomalies: List[Dict[str, Any]] = []
        for r in an_rows:
            d_str = str(r[2])
            anomalies.append(
                {
                    "id": int(r[0]),
                    "merchant_id": str(r[1]),
                    "date": d_str,
                    "date_ord": date.fromisoformat(d_str).toordinal(),
                    "score": float(r[3]),
                    "level": str(r[4]),
                    "type": str(r[5]),
                    "change_pct": float(r[6]) if r[6] is not None else None,
                    "impact_dzd": float(r[7] or 0.0),
                    "confidence": str(r[8]),
                    "confidence_score": float(r[9]) if r[9] is not None else 0.0,
                    "dominant_channel": str(r[10]) if r[10] is not None else None,
                    "category": str(r[11]),
                    "holiday_related": int(r[12] or 0),
                    "orig_level": str(r[13]) if r[13] is not None else str(r[4]),
                    "cluster_id": int(r[14]) if r[14] is not None else None,
                    "direction": anomaly_direction(str(r[5]), float(r[6]) if r[6] is not None else None),
                }
            )

        cluster_recurrence_weeks: Dict[int, int] = {}
        for cluster_row in cur.execute(
            "SELECT id, stats_json FROM anomaly_clusters"
        ).fetchall():
            cluster_stats = json.loads(cluster_row[1]) if cluster_row[1] else {}
            cluster_recurrence_weeks[int(cluster_row[0])] = int(
                cluster_stats.get("recurrence_weeks", 0)
            )

        if as_of is None:
            as_of = max(a["date"] for a in anomalies)

        # Union-Find over sorted anomalies
        n = len(anomalies)
        uf = _UnionFind(n)
        for i in range(n):
            a = anomalies[i]
            for j in range(i + 1, n):
                b = anomalies[j]
                if b["date_ord"] - a["date_ord"] > max_gap_days:
                    break
                if a["direction"] != b["direction"]:
                    continue
                same_merchant = a["merchant_id"] == b["merchant_id"]
                same_channel = (
                    a["dominant_channel"] is not None
                    and a["dominant_channel"] == b["dominant_channel"]
                )
                same_category = a["category"] == b["category"]
                if same_merchant or same_channel or same_category:
                    uf.union(i, j)

        clusters: Dict[int, List[Dict[str, Any]]] = {}
        for idx, a in enumerate(anomalies):
            clusters.setdefault(uf.find(idx), []).append(a)

        # Preload daily_rows for status evaluation
        cur.execute(
            """
            SELECT md.merchant_id, md.date, md.txn_count, md.rejection_rate,
                   mde.expected_count, mde.expected_rej_rate
            FROM merchant_day md
            LEFT JOIN merchant_day_expected mde
              ON md.merchant_id = mde.merchant_id AND md.date = mde.date
            """
        )
        daily_rows: Dict[str, Dict[str, Dict[str, Any]]] = {}
        for r in cur.fetchall():
            daily_rows.setdefault(str(r[1]), {})[str(r[0])] = {
                "txn_count": int(r[2] or 0),
                "rejection_rate": float(r[3]) if r[3] is not None else None,
                "expected_count": float(r[4]) if r[4] is not None else None,
                "expected_rej_rate": float(r[5]) if r[5] is not None else None,
            }

        incident_drafts: List[Dict[str, Any]] = []
        confidence_updates: List[Tuple[str, float, int]] = []
        fallback_combos: set = set()
        fallback_count = 0

        for members in clusters.values():
            start_date = min(m["date"] for m in members)
            end_date = max(m["date"] for m in members)
            span_days = (date.fromisoformat(end_date) - date.fromisoformat(start_date)).days + 1
            if span_days > warn_span_days:
                logger.warning(
                    "Incident spanning %d days (%s..%s, %d members) exceeds warn_span_days=%d (possible chained grouping).",
                    span_days,
                    start_date,
                    end_date,
                    len(members),
                    warn_span_days,
                )

            merchant_ids = sorted({m["merchant_id"] for m in members})
            merchant_count = len(merchant_ids)
            total_impact = round(sum(m["impact_dzd"] for m in members), 2)

            # Dominant canonical type: most frequent, tie-break by higher impact, then name
            type_counts: Dict[str, int] = {}
            type_impacts: Dict[str, float] = {}
            for m in members:
                t = m["type"]
                type_counts[t] = type_counts.get(t, 0) + 1
                type_impacts[t] = type_impacts.get(t, 0.0) + m["impact_dzd"]
            dom_type = max(type_counts.keys(), key=lambda t: (type_counts[t], type_impacts[t], t))

            # Highest level among adjusted members; store level_before_adjust only if it differs
            dom_level = max(members, key=lambda m: LEVEL_RANK.get(m["level"], 0))["level"]
            orig_dom_level = max(members, key=lambda m: LEVEL_RANK.get(m["orig_level"], 0))["orig_level"]
            level_before_adjust = orig_dom_level if dom_level != orig_dom_level else None

            # Majority rule: holiday_related = 1 when more than half of member anomalies are holiday_related
            hol_related = 1 if sum(1 for m in members if m["holiday_related"] == 1) > (len(members) / 2.0) else 0

            # Systemic scope determination
            chan_merchants: Dict[str, set] = {}
            cat_merchants: Dict[str, set] = {}
            for m in members:
                if m["dominant_channel"]:
                    chan_merchants.setdefault(m["dominant_channel"], set()).add(m["merchant_id"])
                cat_merchants.setdefault(m["category"], set()).add(m["merchant_id"])

            qual_channels = {c: ms for c, ms in chan_merchants.items() if len(ms) >= sys_min_merchants}
            qual_cats = {c: ms for c, ms in cat_merchants.items() if len(ms) >= sys_min_merchants}

            if qual_channels:
                scope = "channel_wide"
                shared_factor: Optional[str] = max(qual_channels.keys(), key=lambda c: (len(qual_channels[c]), c))
            elif qual_cats:
                scope = "category_wide"
                shared_factor = max(qual_cats.keys(), key=lambda c: (len(qual_cats[c]), c))
            else:
                scope = "single"
                shared_factor = None

            # Systemic bump (spec 4.7)
            if scope in ("channel_wide", "category_wide"):
                for m in members:
                    cur_tier = TIER_ORDER.get(m["confidence"], 0)
                    new_tier = min(cur_tier + 1, 2)
                    if new_tier != cur_tier:
                        new_conf = TIER_NAMES[new_tier]
                        new_cscore = round(m["score"] * float(conf_values[new_conf]), 4)
                        m["confidence"] = new_conf
                        m["confidence_score"] = new_cscore
                        confidence_updates.append((new_conf, new_cscore, m["id"]))

            mean_conf_score = round(sum(m["confidence_score"] for m in members) / len(members), 4)
            direction = members[0]["direction"]

            auto_status, recovered_on = auto_status_as_of(
                {"end_date": end_date, "direction": direction, "merchants": merchant_ids},
                daily_rows,
                as_of,
                status_cfg,
            )

            who_acts, first_actions, used_fb = lookup_playbook(scope, dom_type, bool(hol_related), playbook_cfg)
            if used_fb:
                fallback_count += 1
                fallback_combos.add((scope, dom_type))

            cluster_counts: Dict[int, int] = {}
            for member in members:
                member_cluster_id = member["cluster_id"]
                if member_cluster_id is not None:
                    cluster_counts[member_cluster_id] = (
                        cluster_counts.get(member_cluster_id, 0) + 1
                    )
            incident_cluster_id = (
                min(
                    cluster_counts,
                    key=lambda cluster_id: (-cluster_counts[cluster_id], cluster_id),
                )
                if cluster_counts
                else None
            )

            incident_drafts.append(
                {
                    "start_date": start_date,
                    "end_date": end_date,
                    "span_days": span_days,
                    "type": dom_type,
                    "scope": scope,
                    "shared_factor": shared_factor,
                    "merchants_json": json.dumps(merchant_ids),
                    "merchant_count": merchant_count,
                    "level": dom_level,
                    "level_before_adjust": level_before_adjust,
                    "holiday_related": hol_related,
                    "impact_dzd": total_impact,
                    "confidence_score": mean_conf_score,
                    "who_acts": who_acts,
                    "first_actions_json": json.dumps(first_actions),
                    "auto_status": auto_status,
                    "status": auto_status,
                    "recovered_on": recovered_on,
                    "cluster_id": incident_cluster_id,
                    "cluster_recurrence_weeks": cluster_recurrence_weeks.get(
                        incident_cluster_id, 0
                    )
                    if incident_cluster_id is not None
                    else 0,
                    "members": members,
                }
            )

        # Compute impact percentiles and assign temporary IDs before ranking
        pct_map = compute_impact_percentiles(incident_drafts)
        for idx, inc in enumerate(incident_drafts):
            inc["impact_pct"] = pct_map[idx]
            inc["id"] = idx + 1

        ranked = rank_incidents(incident_drafts, as_of, weights_cfg)

        # Insert incidents and capture real AUTOINCREMENT id
        insert_inc_sql = """
            INSERT INTO incidents (
                start_date, end_date, type, scope, shared_factor, merchants_json, merchant_count,
                level, impact_dzd, impact_pct, confidence_score, actionability, priority_score,
                rank, who_acts, first_actions_json, auto_status, status, recovered_on,
                cluster_id, holiday_related, level_before_adjust
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        anomaly_link_updates: List[Tuple[int, int, int]] = []
        by_scope: Dict[str, int] = {}

        for inc in ranked:
            cur.execute(
                insert_inc_sql,
                (
                    inc["start_date"],
                    inc["end_date"],
                    inc["type"],
                    inc["scope"],
                    inc["shared_factor"],
                    inc["merchants_json"],
                    inc["merchant_count"],
                    inc["level"],
                    inc["impact_dzd"],
                    inc["impact_pct"],
                    inc["confidence_score"],
                    inc["actionability"],
                    inc["priority_score"],
                    inc["rank"],
                    inc["who_acts"],
                    inc["first_actions_json"],
                    inc["auto_status"],
                    inc["status"],
                    inc["recovered_on"],
                    inc["cluster_id"],
                    inc["holiday_related"],
                    inc["level_before_adjust"],
                ),
            )
            real_inc_id = cur.lastrowid
            by_scope[inc["scope"]] = by_scope.get(inc["scope"], 0) + 1
            for m in inc["members"]:
                anomaly_link_updates.append((real_inc_id, inc["span_days"], m["id"]))

        if confidence_updates:
            cur.executemany(
                "UPDATE anomalies SET confidence = ?, confidence_score = ? WHERE id = ?",
                confidence_updates,
            )

        cur.executemany(
            "UPDATE anomalies SET incident_id = ?, duration_days = ? WHERE id = ?",
            anomaly_link_updates,
        )

        restore_status_events(conn, status_event_snapshot)
        conn.commit()
        logger.info("Built %d incidents. By scope: %s", len(ranked), by_scope)
        if fallback_count > 0:
            logger.info(
                "Playbook fallback used by %d incidents for (scope, type) combos: %s",
                fallback_count,
                sorted(fallback_combos),
            )
        return {
            "incidents": len(ranked),
            "by_scope": by_scope,
            "fallback_count": fallback_count,
            "fallback_combos": sorted(fallback_combos),
        }

    except Exception:
        conn.rollback()
        raise
