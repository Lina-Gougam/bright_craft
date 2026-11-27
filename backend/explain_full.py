"""Full explanation of every flagged day (specification section 6).
Run from backend/ after run_all:
    python explain_full.py                          writes outputs/anomaly_explanations_full.{md,json}
    python explain_full.py MER-3470 2026-10-26      also prints that one
Describes what was unusual, never why it happened.
"""
import json
import sys

import pandas as pd

from pipeline import clean, predict, explain

LOW, HIGH, DECLINED_PEER, AMOUNT_PEER = 0.7, 1.3, 0.20, 1.5
TITLE = {"surge": "Unusually high activity", "drop": "Low activity over 5 days",
         "run": "Low activity several days in a row", "amount": "Unusually high amounts",
         "declined": "Many declined payments"}

raw = clean.load_raw()
bundle = predict.load_bundle()
_, scored = predict.predict(raw["train"], raw["test"], raw["template"], bundle, predict.DEFAULT_MODEL)
tx = clean.clean_transactions(pd.concat([raw["train"], raw["test"]], ignore_index=True))
tx["declined"] = tx.transaction_status.eq("Declined")
train_end = pd.to_datetime(raw["train"].transaction_date).max().normalize()
category = tx.groupby("merchant_id").merchant_category.agg(lambda s: s.mode().iat[0])


def day_text(d):
    return f"{d:%A} {d.day} {d:%B %Y}"


def change(observed, usual):
    if not usual:
        return ""
    pct = 100 * (observed - usual) / usual
    return f" That is {abs(pct):.0f}% {'above' if pct > 0 else 'below'} normal."


def span_of(row, signal):
    """First and last date covered by a signal."""
    d = row.date
    if signal == "drop":
        return d - pd.Timedelta(days=2), d + pd.Timedelta(days=2)
    if signal == "run":
        return d - pd.Timedelta(days=max(int(row.run_days), 1) - 1), d
    return d, d


def headline(row, signal):
    who = f"{row.merchant_id} ({category[row.merchant_id]})"
    when = day_text(row.date)
    if signal == "surge":
        return f"{who} had {row.n:.0f} transactions on {when}, against about {row.expected_n:.0f} expected." + change(row.n, row.expected_n)
    if signal == "drop":
        return (f"{who} had {row.window_n:.0f} transactions in the 5 days around {when}, against about "
                f"{row.window_expected:.0f} expected." + change(row.window_n, row.window_expected))
    if signal == "run":
        n = int(row.run_days)
        period = f"on {when}" if n <= 1 else f"over the {n} days ending {when}"
        return f"{who} had {row.run_n:.0f} transactions {period}, against about {row.run_expected:.0f} expected." + change(row.run_n, row.run_expected)
    if signal == "amount":
        return f"{who} had a typical (median) amount of {row.med:,.0f} DZD on {when}, against {row.usual_amount:,.0f} DZD usually." + change(row.med, row.usual_amount)
    usual = bundle["reference"]["declined_share"]
    return (f"{who} had {row.k:.0f} of {row.n:.0f} payments declined ({row.k / row.n:.0%}) on {when}, against "
            f"about {usual:.0%} across all merchants. That is {100 * (row.k / row.n - usual):.0f} points above normal.")


def usual_transactions(row, first):
    """The merchant's earlier transactions used as 'usual'."""
    own = tx[(tx.merchant_id == row.merchant_id) & (tx.date <= train_end) & (tx.date < first)]
    if own.empty:
        own = tx[(tx.merchant_id == row.merchant_id) & (tx.date < first)]
    return own


def where(row, signal):
    """Which payment channel the change is concentrated on."""
    first, last = span_of(row, signal)
    now = tx[(tx.merchant_id == row.merchant_id) & tx.date.between(first, last)]
    before = usual_transactions(row, first)
    if signal in ("drop", "run", "surge"):
        if before.empty:
            return None
        expected_total = {"surge": row.expected_n, "drop": row.window_expected, "run": row.run_expected}[signal]
        expected = before.payment_channel.value_counts(normalize=True) * expected_total
        actual = now.payment_channel.value_counts()
        diff = actual.sub(expected, fill_value=0)
        diff = diff if signal == "surge" else -diff
        diff = diff[diff > 0]
        if diff.empty:
            return None
        what = "extra" if signal == "surge" else "missing"
        return f"The largest share of the {what} transactions is on {diff.idxmax()} payments (about {diff.max() / diff.sum():.0%})."
    if signal == "declined":
        bad = now[now.declined].payment_channel.value_counts()
        own = before.declined.mean() if len(before) else None
        text = f"{bad.iat[0]} of the {bad.sum()} declined payments were on {bad.index[0]}."
        if own is not None:
            text += f" This merchant's own declined rate before was {own:.0%}."
        return text
    money = now[now.amount_clean > 0].groupby("payment_channel").amount_clean.sum()
    return f"{money.max() / money.sum():.0%} of the money that day was on {money.idxmax()} payments."


def peers(row, signal):
    """Did other merchants of the same category move the same way on that date?"""
    same = scored[(scored.date == row.date) & (scored.merchant_id != row.merchant_id)
                  & (scored.merchant_id.map(category) == category[row.merchant_id])]
    if same.empty:
        return "No other merchant of this category is available for comparison."
    if signal in ("drop", "run"):
        hit, words = (same.n < LOW * same.expected_n), f"were also low that day (under {LOW:.0%} of usual)"
    elif signal == "surge":
        hit, words = (same.n > HIGH * same.expected_n), f"were also high that day (over {HIGH:.0%} of usual)"
    elif signal == "declined":
        hit, words = (same.k / same.n.where(same.n > 0) >= DECLINED_PEER), f"also had {DECLINED_PEER:.0%} or more declined that day"
    else:
        hit, words = (same.med >= AMOUNT_PEER * same.usual_amount), f"also had amounts at least {AMOUNT_PEER} times usual"
    return f"{int(hit.sum())} of {len(same)} other {category[row.merchant_id]} merchants {words}."


def full(row):
    base = explain.explain(row, bundle)
    # reasons above their limit first; among them those that decided the flag, then the strongest
    factors = sorted(base["factors"], key=lambda f: (f["times_normal_limit"] < 1, not f["decision_changes_without_it"],
                                                    -f["times_normal_limit"]))
    strong = [f for f in factors if f["times_normal_limit"] >= 1 or f["decision_changes_without_it"]] or factors[:1]
    main = strong[0]["signal"]
    reasons = []
    for f in strong[:3]:
        level = f["times_normal_limit"]
        strength = f"{level:.1f} times the normal limit" if level >= 1 else "below its limit on its own"
        effect = "without it the day would not be flagged" if f["decision_changes_without_it"] else "supports the flag"
        reasons.append({"signal": f["signal"], "title": TITLE[f["signal"]], "detail": f["text"][0].upper() + f["text"][1:],
                        "strength": strength, "effect": effect})
    needed = [TITLE[f["signal"]].lower() for f in factors if f["decision_changes_without_it"]]
    if needed:
        why = "The day would not be flagged without: " + ", ".join(needed) + "."
    else:
        why = "No single reason is needed on its own: removing any one of them still leaves the day flagged."
    history = (row.date - tx[tx.merchant_id == row.merchant_id].date.min()).days
    confidence = ("High: both models flagged this day." if base["confidence"] == "high"
                  else "To review: only the machine learning model flagged this day.")
    confidence += f" This merchant has {history} days of history."
    if row.new_merchant:
        confidence += " New merchant: compared with its own few days, treat with caution."
    if any(r["signal"] == "drop" for r in reasons):
        confidence += " The 5-day count uses up to 2 days after this date."
    return {"merchant_id": row.merchant_id, "date": str(row.date.date()), "category": category[row.merchant_id],
            "title": TITLE[main], "what_happened": headline(row, main), "where": where(row, main),
            "other_merchants": peers(row, main), "reasons": reasons, "why_flagged": why,
            "confidence": base["confidence"], "confidence_text": confidence}


def as_text(e):
    lines = [f"### {e['merchant_id']}, {e['date']}: {e['title']}", "",
             f"**What happened:** {e['what_happened']}", ""]
    if e["where"]:
        lines += [f"**Where:** {e['where']}", ""]
    lines += [f"**Other merchants:** {e['other_merchants']}", "", "**Reasons:**"]
    lines += [f"{i}. {r['title']}: {r['detail']} ({r['strength']}; {r['effect']})" for i, r in enumerate(e["reasons"], 1)]
    lines += ["", f"**Why flagged:** {e['why_flagged']}", "", f"**Confidence:** {e['confidence_text']}", ""]
    return "\n".join(lines)


flagged = scored[scored.is_anomaly == 1].sort_values(["merchant_id", "date"])
results = [full(r) for _, r in flagged.iterrows()]
out = clean.ROOT / "outputs"
(out / "anomaly_explanations_full.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
intro = (f"# Anomaly explanations ({len(results)} flagged merchant-days)\n\n"
         "These describe what was unusual, not why it happened.\n\n")
(out / "anomaly_explanations_full.md").write_text(intro + "\n".join(map(as_text, results)), encoding="utf-8")
if len(sys.argv) == 3:
    chosen = [e for e in results if (e["merchant_id"], e["date"]) == (sys.argv[1], sys.argv[2])]
    print(as_text(chosen[0]) if chosen else "That merchant-day is not flagged.")
print(f"{len(results)} explanations saved in {out}")
