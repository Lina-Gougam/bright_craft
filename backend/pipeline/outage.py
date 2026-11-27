"""Task B: multi-merchant outage detector (E4).

Looks at every (date, channel) and (date, category) slice across ALL merchants -- not only
those the per-merchant detector already flagged -- and raises a SHARED incident when a channel
or category shows a declined rate far above its own usual (training-only) level, affecting a
large share of the merchants that used it that day. This can catch a network-wide failure (such
as one payment channel failing) even on days when no single merchant's own day crosses the
per-merchant detector's threshold.

This never changes any per-merchant flag; `linked_anomaly_ids` just reports which existing
flagged merchant-days fall inside the shared incident's window, so the operator can decide
whether to keep, mark or zero them.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import clean as data


def _slice_daily(tx: pd.DataFrame, column: str) -> pd.DataFrame:
    """One row per (date, value of `column`): transactions, declines, distinct merchants, and the
    per-merchant declined rate needed to count "affected" merchants."""
    g = tx.groupby(["date", column])
    base = g.agg(n=("transaction_status", "size"),
                k=("transaction_status", lambda s: (s == "Declined").sum()),
                merchants=("merchant_id", "nunique"))
    base["rate"] = base.k / base.n
    return base.reset_index().rename(columns={column: "value"})


def _elevated_merchant_counts(tx: pd.DataFrame, column: str, elevated_rate: float) -> pd.Series:
    """Per (date, value): how many distinct merchants had a declined rate >= elevated_rate on
    that slice that day (their OWN declined rate on that channel/category, that day)."""
    m = tx.groupby(["date", column, "merchant_id"]).agg(
        n=("transaction_status", "size"), k=("transaction_status", lambda s: (s == "Declined").sum()))
    m["rate"] = m.k / m.n
    elevated = m[m.rate >= elevated_rate].reset_index()
    return elevated.groupby(["date", column]).merchant_id.apply(list)


def usual_levels(train_tx: pd.DataFrame, column: str) -> pd.DataFrame:
    """Training-only reference: median declined rate and median active-merchant count per
    channel/category value, used as the "usual" level for that slice."""
    daily = _slice_daily(train_tx, column)
    return daily.groupby("value").agg(usual_rate=("rate", "median"), usual_merchants=("merchants", "median"),
                                      n_days=("rate", "size")).reset_index()


def detect(tx: pd.DataFrame, train_tx: pd.DataFrame, column: str, rules: dict) -> pd.DataFrame:
    """One row per (date, value) that meets the outage test, for ALL dates in `tx` (train+test)."""
    daily = _slice_daily(tx, column)
    elevated_lists = _elevated_merchant_counts(tx, column, rules["elevated_merchant_rate"])
    usual = usual_levels(train_tx, column)
    out = daily.merge(usual, on="value", how="left")
    out["usual_rate"] = out["usual_rate"].fillna(out["rate"].median())
    out["n_affected"] = [len(elevated_lists.get((d, v), [])) for d, v in zip(out.date, out.value)]
    out["affected_merchants"] = [elevated_lists.get((d, v), []) for d, v in zip(out.date, out.value)]
    out["affected_share"] = out["n_affected"] / out["merchants"].replace(0, np.nan)
    out["low_evidence"] = out["n"] < rules["min_transactions"]
    out["flagged"] = (
        ~out["low_evidence"]
        & (out["n_affected"] >= rules["min_affected_merchants"])
        & (out["affected_share"] >= rules["min_affected_share"])
        & (out["rate"] >= out["usual_rate"] * rules["rate_multiplier"])
    )
    out["scope"] = "channel" if column == "payment_channel" else "category"
    return out


def false_alarm_rate(flagged: pd.DataFrame, labels: pd.DataFrame, last_train) -> dict:
    """Share of flagged shared incidents on TRAINING days where none of the affected merchants
    were actually labelled anomalous that day -- the false-alarm rate asked for in Task B."""
    train_flags = flagged[(flagged.flagged) & (pd.to_datetime(flagged.date) <= last_train)]
    if len(train_flags) == 0:
        return {"n_flagged_on_training_days": 0, "false_alarm_rate": None,
               "note": "No shared incident fired on any training day; the false-alarm rate cannot be computed "
                       "from zero cases."}
    truth = set(map(tuple, labels.loc[labels.is_anomaly == 1, ["merchant_id", "date"]]
                    .assign(date=lambda d: d.date.astype(str))[["merchant_id", "date"]].itertuples(index=False)))
    false_alarms = 0
    for r in train_flags.itertuples():
        hit = any((m, r.date) in truth for m in r.affected_merchants)
        false_alarms += int(not hit)
    return {"n_flagged_on_training_days": len(train_flags), "false_alarms": false_alarms,
           "false_alarm_rate": round(false_alarms / len(train_flags), 3)}


def build_shared_incidents(raw_all: pd.DataFrame, raw_train: pd.DataFrame, rules: dict, labels: pd.DataFrame,
                           last_train) -> tuple:
    """Full Task B pass: channel + category, flagged rows only, with explanations and the
    false-alarm check. Returns (flagged_rows_df, false_alarm_report: {channel: ..., category: ...})."""
    tx = data.clean_transactions(raw_all)
    train_tx = data.clean_transactions(raw_train)
    reports = {}
    flagged_all = []
    for column in ["payment_channel", "merchant_category"]:
        scope = "channel" if column == "payment_channel" else "category"
        all_rows = detect(tx, train_tx, column, rules)
        reports[scope] = false_alarm_rate(all_rows, labels, last_train)
        flagged = all_rows[all_rows.flagged].copy()
        flagged["explanation"] = flagged.apply(
            lambda r: (f"Shared {scope} incident on {r.date}: {r.value} shows a {r.rate:.1%} declined rate "
                      f"(usual {r.usual_rate:.1%}) across {r.n_affected} of {r.merchants} merchants "
                      f"({r.affected_share:.0%}) that used it that day."), axis=1)
        flagged_all.append(flagged)
    out = pd.concat(flagged_all, ignore_index=True) if flagged_all else pd.DataFrame()
    return out, reports


def merge_same_date(shared: pd.DataFrame) -> pd.DataFrame:
    """So the operator sees ONE incident, not several: when more than one (date, scope, value) row
    is flagged for the same date and their affected-merchant sets overlap heavily, keep only the
    one with the largest affected share (channel usually dominates category, since one failing
    channel can push several categories over the category-level threshold at once) and note the
    rest as "included in" it."""
    out, notes = [], []
    for day, g in shared.groupby("date"):
        g = g.sort_values("affected_share", ascending=False).reset_index(drop=True)
        kept = []
        for i, r in g.iterrows():
            merged_into = None
            for k in kept:
                overlap = len(set(r.affected_merchants) & set(k["affected_merchants"]))
                if overlap >= 0.6 * min(len(r.affected_merchants), len(k["affected_merchants"])):
                    merged_into = k
                    break
            if merged_into is not None:
                notes.append({"date": day, "scope": r.scope, "value": r.value,
                             "included_in_scope": merged_into["scope"], "included_in_value": merged_into["value"]})
            else:
                kept.append(r.to_dict())
        out.extend(kept)
    return pd.DataFrame(out), pd.DataFrame(notes)


def linked_anomaly_flags(shared: pd.DataFrame, anomalies: pd.DataFrame) -> pd.DataFrame:
    """For each shared incident row, which existing per-merchant flagged anomalies (is_flagged=1)
    fall on the same date and involve one of the affected merchants. Reporting only -- flags are
    never changed here."""
    rows = []
    for r in shared.itertuples():
        match = anomalies[(anomalies.is_flagged == 1) & (anomalies.date == pd.Timestamp(r.date))
                          & (anomalies.merchant_id.isin(r.affected_merchants))]
        rows.append({"date": r.date, "scope": r.scope, "value": r.value,
                    "linked_anomaly_ids": match.id.tolist() if "id" in match.columns else [],
                    "n_linked_flags": len(match)})
    return pd.DataFrame(rows)


def link_to_existing_incident(row, inc: pd.DataFrame):
    """The existing per-merchant-flag incident (E3, scope channel_wide/category_wide) this shared
    row overlaps, if any -- so the operator sees one incident, not a separate duplicate."""
    if inc is None or len(inc) == 0:
        return None
    want_scope = "channel_wide" if row["scope"] == "channel" else "category_wide"
    day = pd.Timestamp(row["date"])
    hit = inc[(inc.scope == want_scope) & (inc.shared_factor == row["value"])
             & (inc.start_date <= day) & (inc.end_date >= day)]
    return int(hit.iloc[0].id) if len(hit) else None
