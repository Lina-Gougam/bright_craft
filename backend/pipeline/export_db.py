"""Build the database tables of the team specification as CSV files.

Run from the backend folder:  python -m pipeline.export_db
Output: data/processed/db/*.csv  (no card numbers)
"""
import json
import numpy as np
import pandas as pd

from . import clean as data, predict as pipeline, explain as XP, forecast as FC, look_ahead as LA
from .features import CHANNELS, CH_KEY, build_features
from .signals import SIGNALS

OUT = data.ROOT / "data" / "processed" / "db"
STATUS = {"Accepted": "success", "Declined": "rejected", "Cancelled": "cancelled"}


def build() -> dict:
    raw = data.load_raw()
    tx = data.clean_transactions(pd.concat([raw["train"], raw["test"]], ignore_index=True))
    bundle = pipeline.load_bundle()
    sub, scored = pipeline.predict(raw["train"], raw["test"], raw["template"], bundle)
    last_train = pd.to_datetime(raw["train"].transaction_date).max().normalize()
    tx["status_group"] = tx.transaction_status.map(STATUS).fillna("other")

    t = pd.DataFrame({"merchant_id": tx.merchant_id, "ts": tx.transaction_date, "date": tx.date,
                      "amount": tx.amount, "channel": tx.payment_channel, "status_group": tx.status_group,
                      "status_raw": tx.transaction_status, "category": tx.merchant_category,
                      "is_refund": tx.negative_amount})

    # all merchant-days (train history + test)
    keys = raw["template"][["merchant_id"]].assign(date=pd.to_datetime(raw["template"].date))
    f = build_features(tx, grid=keys, end=keys.date.max()).set_index(["merchant_id", "date"])
    g = tx.groupby(["merchant_id", "date"])
    success = tx[tx.status_group == "success"].groupby(["merchant_id", "date"]).amount_clean.sum()
    gap = g.transaction_date.apply(lambda s: s.sort_values().diff().max().total_seconds() / 3600)
    first = tx.groupby("merchant_id").date.min()
    md = pd.DataFrame(index=f.index)
    md["split"] = np.where(f.index.get_level_values("date") <= last_train, "train", "test")
    md["category"] = f.merchant_category
    for new, old in [("txn_count", "transaction_count"), ("success_count", "approval_count"),
                     ("rejected_count", "rejection_count"), ("cancelled_count", "cancellation_count"),
                     ("refunded_count", "refund_count")]:
        md[new] = f[old].astype(int)
    md["rejection_rate"] = f.rejection_rate
    md["total_amount"] = f.total_amount.round(2)
    md["success_amount"] = success.reindex(md.index).fillna(0).round(2)
    md["mean_amount"] = f.average_amount.round(2)
    for c in CHANNELS:
        md[f"share_{CH_KEY[c]}"] = f[f"share_ch_{CH_KEY[c]}"]
    md["n_channels"] = g.payment_channel.nunique().reindex(md.index).fillna(0).astype(int)
    md["zero_day"] = (md.txn_count == 0).astype(int)
    md["longest_gap_hours"] = gap.reindex(md.index).round(2)
    md["weekday"] = f.day_of_week
    md["is_weekend"] = f.weekend_indicator
    d = md.index.get_level_values("date")
    md["days_since_first_seen"] = (d - md.index.get_level_values("merchant_id").map(first)).days
    md["expected_txn_count"] = f.base_count
    md["expected_amount"] = f.base_amount.round(2)
    md["expected_rejection_rate"] = f.base_rejection_rate
    md["uses_peer_reference"] = f.used_fallback
    md = md.reset_index()

    ch = (tx.assign(rej=(tx.status_group == "rejected").astype(int))
            .groupby(["merchant_id", "date", "payment_channel"])
            .agg(txn_count=("rej", "size"), rejected_count=("rej", "sum"), amount=("amount_clean", "sum"))
            .reset_index().rename(columns={"payment_channel": "channel"}))

    net = md.groupby("date").agg(txn_count=("txn_count", "sum"), amount=("total_amount", "sum"),
                                 rejected=("rejected_count", "sum"),
                                 merchants_active=("zero_day", lambda s: int((s == 0).sum()))).reset_index()
    net["rejection_rate"] = net.pop("rejected") / net.txn_count

    rows = []
    for _, r in scored[scored.is_anomaly == 1].iterrows():
        e = XP.explain(r, bundle)
        main = e["factors"][0] if e["main_signal"] else None
        rows.append({"id": f"a_{len(rows) + 1:04d}", "merchant_id": e["merchant_id"], "date": e["date"],
                     "score": e["anomaly_score"], "type": e["main_signal"] or "combined",
                     "indicator": main["unit"] if main else None,
                     "observed": main["observed"] if main else None,
                     "expected": main["expected"] if main else None,
                     "ratio": main["observed"] / main["expected"] if main and main["observed"] is not None
                              and main["expected"] else None,
                     "factors_json": json.dumps(e["factors"]), "explanation": e["text"], "is_flagged": 1, "confidence": e["confidence"]})
    an = pd.DataFrame(rows)

    fc = []
    for target in FC.TARGETS:
        for m in [None] + sorted(tx.merchant_id.unique()):
            r = FC.forecast(tx, m, target)
            fc += [{"scope": "merchant" if m else "network", "merchant_id": m, "target": target,
                    "date": x["date"], "yhat": x["value"], "lower": x["lower"], "upper": x["upper"],
                    "method": r["method"], "low_history": int(r["low_history"]),
                    "generated_at": str(tx.date.max().date())} for x in r["forecast"]]

    m = bundle["models"][pipeline.DEFAULT_MODEL]
    cfg = pd.DataFrame([("detector", pipeline.DEFAULT_MODEL), ("flag_threshold", 0.5),
                        ("signal_limits", json.dumps(dict(zip(SIGNALS, np.round(m["limit"], 4).tolist())))),
                        ("trained_through", bundle["trained_through"])], columns=["key", "value"])
    return {"transactions_clean": t, "merchant_day": md, "merchant_channel_day": ch,
            "network_day": net, "anomalies": an, "look_ahead": LA.run(tx)[0], "forecasts": pd.DataFrame(fc), "config": cfg}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, df in build().items():
        df.to_csv(OUT / f"{name}.csv", index=False, date_format=None)
        print(f"{name:22s} {len(df):6d} rows  {len(df.columns):2d} columns")


if __name__ == "__main__":
    main()
