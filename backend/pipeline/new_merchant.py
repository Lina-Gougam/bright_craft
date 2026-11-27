"""Task A: new-merchant cold-start baseline.

A merchant with no training history is "new" (see merchants.is_new, already computed by
pipeline/features.py from active_days < new_merchant_baseline_rules.full_history_days). Using
only its own data up to the scored day, this estimates its USUAL daily payment count and USUAL
typical amount by borrowing from similar existing (training) merchants, then blends that peer
estimate with the merchant's own short history. This is informational only: it is shown in the
explanation and the API, and never changes merchant_day_scores, anomalies or is_anomaly for the
merchant it estimates -- the existing, unchanged detector is not touched.

All numbers used here come from the `new_merchant_baseline_rules` config key.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.spatial.distance import cdist

from . import clean as data

CH_KEY = {
    "e-commerce (cib / edahabia)": "ecom",
    "tpe / pos terminal": "pos",
    "mobile app": "mobile",
    "contactless / nfc": "nfc",
    "bank transfer / virement": "transfer",
    "unknown": "unknown",
}
FEATURE_COLS = ["log_count", "log_amount"] + [f"share_{k}" for k in CH_KEY.values()] + ["declined_rate"]
FULL_HISTORY_DAYS = 14


def _merchant_stats(tx: pd.DataFrame) -> pd.Series:
    """One row of plain (non-standardised) stats from a slice of a single merchant's cleaned
    transactions: usual daily count/amount, channel shares and declined rate."""
    if len(tx) == 0:
        return pd.Series({**{c: np.nan for c in FEATURE_COLS}, "category": "Unknown", "active_days": 0})
    by_day = tx.groupby("date").agg(n=("transaction_status", "size"),
                                    k=("transaction_status", lambda s: (s == "Declined").sum()))
    med_amount = tx.loc[tx.transaction_status == "Accepted", "amount_clean"]
    med_amount = med_amount[med_amount > 0]
    out = {"log_count": np.log1p(by_day.n.median()),
           "log_amount": np.log1p(med_amount.median()) if len(med_amount) else np.log1p(tx.amount_clean.median()),
           "declined_rate": float(by_day.k.sum() / by_day.n.sum()) if by_day.n.sum() else 0.0,
           "category": tx.merchant_category.mode().iat[0] if len(tx.merchant_category.mode()) else "Unknown",
           "active_days": int(len(by_day))}
    n_total = len(tx)
    channel_lower = tx.payment_channel.str.lower()
    for ch, key in CH_KEY.items():
        out[f"share_{key}"] = float((channel_lower == ch).sum() / n_total) if n_total else 0.0
    return pd.Series(out)


def reference_population(train_tx: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """One row per training merchant: its usual values, computed on normal (non-anomalous) days
    only, over its full training history. This is the pool similar-merchant methods borrow from."""
    tx = data.clean_transactions(train_tx)
    anomalous = set(map(tuple, labels.loc[labels.is_anomaly == 1, ["merchant_id", "date"]]
                        .assign(date=lambda d: pd.to_datetime(d.date)).itertuples(index=False)))
    tx = tx[~tx[["merchant_id", "date"]].apply(tuple, axis=1).isin(anomalous)]
    rows = {m: _merchant_stats(g) for m, g in tx.groupby("merchant_id")}
    out = pd.DataFrame(rows).T
    out.index.name = "merchant_id"
    out = out.reset_index()
    for c in FEATURE_COLS + ["active_days"]:
        out[c] = pd.to_numeric(out[c])
    return out


def partial_history(all_tx: pd.DataFrame, merchant_id: str, n_active_days: int) -> pd.Series:
    """Stats computed from only a merchant's first `n_active_days` of activity (what a new
    merchant looks like after that many active days)."""
    tx = data.clean_transactions(all_tx) if "amount_clean" not in all_tx.columns else all_tx
    g = tx[tx.merchant_id == merchant_id].sort_values("date")
    active_dates = sorted(g.date.unique())[:n_active_days]
    g = g[g.date.isin(active_dates)]
    return _merchant_stats(g)


def _standardise(pool: pd.DataFrame, point: pd.Series):
    mu, sd = pool[FEATURE_COLS].mean(), pool[FEATURE_COLS].std(ddof=0).replace(0, 1.0)
    X = ((pool[FEATURE_COLS] - mu) / sd).to_numpy(float)
    x = ((point[FEATURE_COLS].astype(float) - mu) / sd).to_numpy(float)
    return X, x


def _weighted_log_mean(values: pd.DataFrame, weights: np.ndarray) -> tuple:
    w = np.asarray(weights, float)
    w = w / w.sum() if w.sum() > 0 else np.ones(len(w)) / len(w)
    count = np.expm1((values["log_count"].to_numpy() * w).sum())
    amount = np.expm1((values["log_amount"].to_numpy() * w).sum())
    return max(count, 0.0), max(amount, 0.0)


def method_knn(pool, point, category, k=5, metric="euclidean"):
    X, x = _standardise(pool, point)
    d = cdist(x.reshape(1, -1), X, metric=metric)[0]
    k = min(k, len(pool))
    idx = np.argsort(d)[:k]
    count, amount = _weighted_log_mean(pool.iloc[idx], np.ones(k))
    neigh = pool.iloc[idx].merchant_id.tolist()
    return count, amount, f"knn_k{k}_{metric}", neigh


def method_category_median(pool, point, category):
    same = pool[pool.category == category] if category else pool.iloc[0:0]
    ref = same if len(same) else pool
    count, amount = _weighted_log_mean(ref, np.ones(len(ref)))
    tag = "category_median" if len(same) else "category_median_fallback_global"
    return count, amount, tag, ref.merchant_id.tolist()


def method_global_median(pool, point, category):
    count, amount = _weighted_log_mean(pool, np.ones(len(pool)))
    return count, amount, "global_median", pool.merchant_id.tolist()


METHODS = {
    "knn_k5_euclidean": lambda p, x, c: method_knn(p, x, c, k=5),
    "category_median": method_category_median,
    "global_median": method_global_median,
}


def method_hybrid(pool, point, category, count_method_name):
    cat_count, cat_amount, _, cat_n = method_category_median(pool, point, category)
    fn = METHODS[count_method_name]
    cnt_count, _, cnt_tag, cnt_n = fn(pool, point, category)
    return cnt_count, cat_amount, f"hybrid(count={cnt_tag}, amount=category_median)", sorted(set(cat_n) | set(cnt_n))


def usual_estimate(train_tx, labels, merchant_id, n_active_days, config=None) -> dict:
    """Full estimate for one merchant, as a new merchant with `n_active_days` of its own data:
    peer-baseline part blended with its own partial history."""
    cfg = config or {}
    pop = reference_population(train_tx, labels)
    pool = pop[pop.merchant_id != merchant_id].reset_index(drop=True)
    own = partial_history(data.clean_transactions(train_tx), merchant_id, n_active_days)
    category = own["category"] if own["category"] != "Unknown" else None
    full_history_days = cfg.get("full_history_days", FULL_HISTORY_DAYS)
    count_method = cfg.get("count_method", "knn_k5_euclidean")
    peer_count, peer_amount, tag, neigh = method_hybrid(pool, own, category, count_method)
    own_weight = min(1.0, n_active_days / full_history_days) if full_history_days else 1.0
    own_count = own["log_count"]
    own_amount = own["log_amount"]
    own_count = np.expm1(own_count) if not np.isnan(own_count) else peer_count
    own_amount = np.expm1(own_amount) if not np.isnan(own_amount) else peer_amount
    usual_count = own_weight * own_count + (1 - own_weight) * peer_count
    usual_amount = own_weight * own_amount + (1 - own_weight) * peer_amount
    low_confidence = n_active_days < full_history_days
    explanation = (
        f"New merchant: {n_active_days} active day(s) seen so far. Usual values are based "
        f"{round((1 - own_weight) * 100)}% on {len(neigh)} similar merchant(s) in category "
        f"'{own['category']}' ({tag}) and {round(own_weight * 100)}% on its own history. "
        f"{'Confidence is low until ' + str(full_history_days) + ' active days are reached.' if low_confidence else ''}"
    ).strip()
    return {"merchant_id": merchant_id, "active_days": n_active_days, "own_weight": round(float(own_weight), 3),
            "method": tag, "category": own["category"], "neighbours": neigh[:10],
            "usual_count": round(float(usual_count), 2), "usual_amount": round(float(usual_amount), 2),
            "low_confidence": bool(low_confidence), "explanation": explanation}


def estimate_table(train_tx: pd.DataFrame, test_tx: pd.DataFrame, labels: pd.DataFrame,
                    rows: pd.DataFrame, config: dict) -> pd.DataFrame:
    """One row per (merchant_id, date) in `rows` (the days belonging to merchants flagged
    is_new in `merchants`): the baseline estimate using only active days strictly before that
    date, for storage in new_merchant_estimates. Informational -- does not change any score."""
    cols = ["merchant_id", "date", "active_days", "own_weight", "method", "category",
            "neighbours_json", "usual_count", "usual_amount", "low_confidence", "explanation"]
    if len(rows) == 0:
        return pd.DataFrame(columns=cols)
    tx_all = data.clean_transactions(pd.concat([train_tx, test_tx], ignore_index=True))
    out = []
    for merchant_id, g in rows.groupby("merchant_id"):
        own_tx = tx_all[tx_all.merchant_id == merchant_id]
        for d in sorted(pd.to_datetime(g.date).unique()):
            before = own_tx[own_tx.date < d]
            n_active = len(set(before.date))
            est = usual_estimate(train_tx, labels, merchant_id, n_active, config=config)
            out.append({"merchant_id": merchant_id, "date": str(pd.Timestamp(d).date()),
                       "active_days": n_active, "own_weight": est["own_weight"], "method": est["method"],
                       "category": est["category"], "neighbours_json": json.dumps(est["neighbours"]),
                       "usual_count": est["usual_count"], "usual_amount": est["usual_amount"],
                       "low_confidence": int(est["low_confidence"]), "explanation": est["explanation"]})
    return pd.DataFrame(out, columns=cols)
