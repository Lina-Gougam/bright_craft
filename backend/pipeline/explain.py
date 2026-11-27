"""Explainability: which signal is unusual, observed against usual, and its effect on the model.

Describes what deviated, never why it happened.
"""
import numpy as np

from . import model as mdl
from .signals import SIGNALS

LABEL = {"surge": "unusually high activity", "drop": "low activity over 5 days",
         "amount": "unusually high amounts", "declined": "many declined payments",
         "run": "low activity several days in a row"}


def _facts(row, signal, ref):
    """(observed, expected, unit, sentence) behind one signal."""
    if signal == "surge":
        o, e = row.n, row.expected_n
        return o, e, "transactions", f"{o:.0f} transactions, about {e:.0f} expected."
    if signal == "drop":
        o, e = row.window_n, row.window_expected
        return o, e, "transactions in 5 days", (f"{o:.0f} transactions over the 5 days around this date, "
                                                f"about {e:.0f} expected.")
    if signal == "amount":
        o, e = row.med, row.usual_amount
        return o, e, "DZD (median amount)", f"typical amount {o:,.0f} DZD, usually {e:,.0f} DZD."
    if signal == "declined":
        o, e = row.k / row.n if row.n else 0.0, ref["declined_share"]
        return o, e, "declined share", (f"{row.k:.0f} of {row.n:.0f} payments declined ({o:.0%}), "
                                        f"overall rate {e:.0%}.")
    o, e = row.run_n, row.run_expected
    days = "day" if row.run_days == 1 else f"{row.run_days:.0f} days in a row"
    span = "on this day" if row.run_days == 1 else f"over {days}"
    return o, e, "transactions in the low run", f"{o:.0f} transactions {span}, about {e:.0f} expected."


def explain(row, bundle) -> dict:
    """`row` is one row of predict.score_days. Returns a JSON-ready explanation."""
    m = bundle["models"][row.model]
    ref = bundle["reference"]
    S = row[SIGNALS].to_numpy(float)[None]
    level = S[0] / m["limit"]
    score = mdl.raw_score(m, S)[0]
    factors = []
    for j, name in enumerate(SIGNALS):
        if level[j] <= 0.5:
            continue
        without = S.copy(); without[0, j] = 0
        s0 = mdl.raw_score(m, without)[0]
        o, e, unit, text = _facts(row, name, ref)
        factors.append({"signal": name, "label": LABEL[name], "times_normal_limit": round(float(level[j]), 2),
                        "observed": None if o != o else round(float(o), 4), "expected": round(float(e), 4),
                        "unit": unit, "text": text,
                        "model_effect": round(float(score - s0), 4),
                        "decision_changes_without_it": bool((score >= m["threshold"]) != (s0 >= m["threshold"]))})
    factors.sort(key=lambda f: -f["times_normal_limit"])
    main = factors[0] if factors and factors[0]["times_normal_limit"] >= 1 else None
    head = f"{row.merchant_id} on {row.date.date()}: "
    if not row.is_anomaly:
        text = head + "not flagged."
    elif main:
        text = head + f"{main['label']}. " + main["text"][0].upper() + main["text"][1:]
        others = [f["label"] for f in factors[1:] if f["times_normal_limit"] >= 1]
        if others:
            text += " Also: " + ", ".join(others) + "."
    else:
        text = head + "unusual combination of signals; none is above its normal limit on its own."
    if row.new_merchant:
        text += " New merchant: compared with its own few days, treat with caution."
    confidence = None
    if row.is_anomaly:
        confidence = "high" if row.both_models_flag else "review"
    return {"confidence": confidence, "merchant_id": row.merchant_id, "date": str(row.date.date()), "model": row.model,
            "is_anomaly": int(row.is_anomaly), "anomaly_score": round(float(row.anomaly_score), 6),
            "main_signal": main["signal"] if main else None, "factors": factors, "text": text}
