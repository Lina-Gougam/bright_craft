"""Step 4 and 5: model inputs, the two detectors and their thresholds.

ocsvm : One-Class SVM that learns normal days from the signals (machine learning, default)
rules : largest signal relative to its normal limit (statistical rules)
"""
import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_curve
from sklearn.preprocessing import StandardScaler
from sklearn.svm import OneClassSVM

from .signals import SIGNALS

MODELS = ["ocsvm", "rules"]
LIMIT_QUANTILE = 0.98    # "normal limit" = 98th percentile of each signal on normal days


def limits(S: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.maximum(np.quantile(S[y == 0], LIMIT_QUANTILE, axis=0), 1e-6)


def inputs(S: np.ndarray, limit: np.ndarray) -> np.ndarray:
    """7 inputs: 5 signals relative to their limit, the strongest, and the two strongest added."""
    z = S / limit
    o = np.sort(z, 1)
    return np.column_stack([np.log1p(z), np.log1p(o[:, -1]), np.log1p(o[:, -1] + o[:, -2])])


def fit(kind: str, S: np.ndarray, y: np.ndarray) -> dict:
    limit = limits(S, y)
    if kind == "rules":
        return {"kind": kind, "limit": limit}
    X = inputs(S, limit)
    scaler = StandardScaler().fit(X)
    svm = OneClassSVM(nu=0.02, gamma="scale").fit(scaler.transform(X)[y == 0])
    return {"kind": kind, "limit": limit, "scaler": scaler, "svm": svm}


def raw_score(m: dict, S: np.ndarray) -> np.ndarray:
    """Higher = more unusual."""
    if m["kind"] == "rules":
        return (S / m["limit"]).max(1)
    return -m["svm"].decision_function(m["scaler"].transform(inputs(S, m["limit"])))


def best_threshold(y, s) -> float:
    """F1-optimal cut, placed halfway to the next lower score."""
    p, r, th = precision_recall_curve(y, s)
    f = 2 * p * r / np.maximum(p + r, 1e-12)
    i = f[:-1].argmax()
    lower = s[s < th[i]]
    return float((th[i] + lower.max()) / 2) if len(lower) else float(th[i])


def fit_with_threshold(kind: str, S, y, merchant) -> dict:
    """Threshold from 5-fold scores where every merchant is scored by a model that did not see it."""
    groups = pd.factorize(merchant)[0] % 5
    oof = np.zeros(len(y))
    for g in range(5):
        held = groups == g
        oof[held] = raw_score(fit(kind, S[~held], y[~held]), S[held])
    m = fit(kind, S, y)
    m["threshold"] = best_threshold(y, oof)
    m["width"] = float(oof[y == 0].std())
    return m


def unit_score(m: dict, s: np.ndarray) -> np.ndarray:
    """0..1 ranking score, 0.5 = threshold. Not a probability."""
    t = m["threshold"]
    if m["kind"] == "rules":
        return s / (s + t)
    return 1 / (1 + np.exp(-np.clip((s - t) / m["width"], -30, 30)))
