"""Task F: alert threshold simulator. Read-only -- it never changes the saved detector's
threshold, never retrains the saved bundle (anomaly_bundle.joblib is never written here), and
never changes is_anomaly or anomaly_score anywhere in the database.

For a range of candidate cut points around the saved threshold, it shows what the out-of-fold
scores on the REAL LABELLED TRAINING DAYS would have produced: how many alerts, how many true
anomalies found, how many missed, how many false alarms, precision, recall, an episode-level
precision/recall (a run of consecutive flagged days per merchant counts as one alert), and an
estimated review cost in minutes. The out-of-fold scores are recomputed here with the exact same
deterministic 5-fold procedure pipeline.model.fit_with_threshold used to pick the saved
threshold in the first place -- nothing about the saved bundle is touched, this just re-derives
the same numbers to show alternative cut points.

A separate, clearly marked synthetic view illustrates the same trade-off shape at alert volumes
the real labelled data does not reach. It is built from an invented score distribution, not from
real transactions, and is never mixed into the real numbers above.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_fscore_support

from . import clean as data, model as mdl, predict, signals as sig

SAVED_UNIT = 0.5  # the saved detector's own operating point, in unit-score terms (never changed)


def _episode_metrics(table: pd.DataFrame, flags: np.ndarray, y: np.ndarray) -> dict:
    d = table[["merchant_id", "date"]].assign(flag=flags, truth=y == 1).sort_values(["merchant_id", "date"])
    out = {}
    for name, own, other in [("episode_precision", "flag", "truth"), ("episode_recall", "truth", "flag")]:
        part = d[d[own]]
        if not len(part):
            out[name] = None
            continue
        run = (part.groupby("merchant_id").date.diff().dt.days != 1).cumsum()
        hit = part.groupby(run)[other].any()
        out[name] = round(float(hit.mean()), 3) if len(hit) else None
    return out


def _unit_to_raw(unit: np.ndarray, threshold: float, width: float) -> np.ndarray:
    unit = np.clip(unit, 1e-6, 1 - 1e-6)
    return threshold - width * np.log(1.0 / unit - 1.0)


def candidates(rules: dict) -> np.ndarray:
    n = int(rules.get("n_candidates", 15))
    span = float(rules.get("unit_span", 0.4))
    lo, hi = max(0.01, SAVED_UNIT - span), min(0.99, SAVED_UNIT + span)
    pts = np.linspace(lo, hi, n)
    if not np.any(np.isclose(pts, SAVED_UNIT, atol=1e-9)):
        pts = np.sort(np.append(pts, SAVED_UNIT))
    return pts


def simulate(table: pd.DataFrame, raw_scores: np.ndarray, y: np.ndarray, chosen: dict, rules: dict) -> pd.DataFrame:
    minutes = float(rules.get("review_minutes_per_alert", 4))
    unit_pts = candidates(rules)
    raw_pts = _unit_to_raw(unit_pts, chosen["threshold"], chosen["width"])
    rows = []
    for u, s_t in zip(unit_pts, raw_pts):
        flags = raw_scores >= s_t
        p, r, f, _ = precision_recall_fscore_support(y, flags, average="binary", zero_division=0)
        tp = int((flags & (y == 1)).sum())
        fp = int((flags & (y == 0)).sum())
        fn = int((~flags & (y == 1)).sum())
        ep = _episode_metrics(table, flags, y)
        rows.append({"unit_threshold": round(float(u), 3), "raw_threshold": round(float(s_t), 4),
                      "is_saved_threshold": bool(np.isclose(u, SAVED_UNIT, atol=1e-6)),
                      "alerts": int(flags.sum()), "true_found": tp, "missed": fn, "false_alarms": fp,
                      "precision": round(float(p), 3), "recall": round(float(r), 3),
                      "episode_precision": ep["episode_precision"], "episode_recall": ep["episode_recall"],
                      "review_minutes": round(float(flags.sum()) * minutes, 1), "synthetic": False})
    return pd.DataFrame(rows)


def synthetic_view(rules: dict, seed: int = 0, n_normal: int = 1500, n_anomaly: int = 60) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    normal = rng.normal(-1.5, 1.0, n_normal)
    anomaly = rng.normal(1.5, 1.0, n_anomaly)
    raw = np.concatenate([normal, anomaly])
    y = np.concatenate([np.zeros(n_normal), np.ones(n_anomaly)])
    order = rng.permutation(len(raw))
    raw, y = raw[order], y[order]
    table = pd.DataFrame({"merchant_id": [f"SYN-{i}" for i in range(len(raw))],
                          "date": pd.Timestamp("2026-01-01") + pd.to_timedelta(np.arange(len(raw)) % 60, unit="D")})
    chosen = {"threshold": 0.0, "width": 1.0}
    df = simulate(table, raw, y, chosen, rules)
    df["synthetic"] = True
    return df


def _recompute_oof(S: np.ndarray, y: np.ndarray, merchant_id: pd.Series) -> np.ndarray:
    """Exactly the fold loop in pipeline.model.fit_with_threshold, duplicated read-only here so
    the per-fold out-of-fold scores can be inspected without changing that function's saved-model
    code path. Deterministic (pd.factorize + mod 5, same as the saved bundle used)."""
    groups = pd.factorize(merchant_id)[0] % 5
    oof = np.zeros(len(y))
    for g in range(5):
        held = groups == g
        oof[held] = mdl.raw_score(mdl.fit("ocsvm", S[~held], y[~held]), S[held])
    return oof


def build(rules: dict) -> dict:
    """Entry point used by the pipeline merge step and the API. Loads the saved bundle (never
    refit) and the real training table, recomputes out-of-fold scores for display only."""
    raw = data.load_raw()
    bundle = predict.load_bundle()
    table, _ref = predict.training_table(raw["train"], raw["labels"])
    S, y = table[sig.SIGNALS].to_numpy(float), table.is_anomaly.to_numpy()
    oof = _recompute_oof(S, y, table.merchant_id)
    chosen = bundle["models"]["ocsvm"]
    real = simulate(table[["merchant_id", "date"]], oof, y, chosen, rules)
    synthetic = synthetic_view(rules)
    return {"real": real, "synthetic": synthetic,
            "note": "Real-data numbers use only the labelled training merchant-days; the synthetic "
                    "view is an invented score distribution shown separately to illustrate the "
                    "trade-off shape at higher alert volumes, and is marked synthetic. Nothing here "
                    "changes the saved threshold, is_anomaly or anomaly_score."}
