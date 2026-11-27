"""Validation on merchants the model did not see, and the signal-per-anomaly-type report."""
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, f1_score, precision_recall_curve

from . import model as mdl
from .signals import SIGNALS


def held_out(kind, table, groups):
    """For each group: fit and choose the threshold without it, then score it.
    Returns (predictions, scores, mean training F1)."""
    S, y = table[SIGNALS].to_numpy(float), table.is_anomaly.to_numpy()
    merchant = table.merchant_id.to_numpy()
    pred, score, train_f1 = np.zeros(len(y), int), np.zeros(len(y)), []
    for g in np.unique(groups):
        te = groups == g
        m = mdl.fit_with_threshold(kind, S[~te], y[~te], merchant[~te])
        score[te] = mdl.raw_score(m, S[te])
        pred[te] = score[te] >= m["threshold"]
        train_f1.append(f1_score(y[~te], mdl.raw_score(m, S[~te]) >= m["threshold"]))
    return pred, score, float(np.mean(train_f1))


def validate(table, repeats=15):
    """Test 1: leave one merchant out. Test 2: random fifths of the merchants, repeated."""
    y = table.is_anomaly.to_numpy()
    merchants = table.merchant_id.unique()
    rows, preds, curve_rows = [], {}, []
    for kind in mdl.MODELS:
        pred, score, train = held_out(kind, table, pd.factorize(table.merchant_id)[0])
        precision, recall, _ = precision_recall_curve(y, score)
        curve_rows.extend(
            {"model": kind, "recall": float(r), "precision": float(p)}
            for r, p in zip(recall[::-1], precision[::-1])
        )
        test2 = []
        for seed in range(repeats):
            order = np.random.default_rng(seed).permutation(merchants)
            fold = dict(zip(order, np.arange(len(merchants)) % 5))
            p, _, _ = held_out(kind, table, table.merchant_id.map(fold).to_numpy())
            test2.append(f1_score(y, p))
        preds[kind] = pred
        rows.append({"model": kind, "train_F1": train, "test1_F1": f1_score(y, pred),
                     "test2_F1": np.mean(test2), "test2_worst": np.min(test2),
                     "average_precision": average_precision_score(y, score),
                     "found": int((pred & y).sum()), "anomalies": int(y.sum()),
                     "false_alarms": int((pred & (1 - y)).sum()),
                     "normal_days": int((y == 0).sum())})
    return pd.DataFrame(rows), preds, pd.DataFrame(curve_rows)


def signals_by_type(table, preds, limit):
    """How the table 'each anomaly type has its own main signal' is obtained: on every labelled
    anomaly day each signal is divided by its normal limit; the largest is the main signal.
    Detection counts come from the held-out predictions (leave one merchant out)."""
    level = table[SIGNALS].to_numpy(float) / limit
    t = table.assign(main_signal=np.array(SIGNALS)[level.argmax(1)])
    for k, p in preds.items():
        t[k] = p
    a = t[t.is_anomaly == 1]
    main = a.groupby("anomaly_type").main_signal.agg(
        lambda s: ", ".join(f"{k} {v}" for k, v in s.value_counts().items()))
    out = pd.DataFrame({"days": a.groupby("anomaly_type").size(), "main_signal_days": main})
    for k in preds:
        out[f"found_{k}"] = a.groupby("anomaly_type")[k].sum()
    return out.reset_index()
