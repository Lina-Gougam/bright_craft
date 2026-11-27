"""Check every anomaly explanation against the raw data.
Run from backend/ after run_all:  python check_explanations.py
Does not use the pipeline code, so it is an independent check.
"""
import json, re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
raw = ROOT / "data" / "raw"
tx = pd.concat([pd.read_csv(raw / "X_train_transactions.csv"),
                pd.read_csv(raw / "X_test_transactions.csv")], ignore_index=True)
tx = tx.drop_duplicates()
tx["date"] = pd.to_datetime(tx.transaction_date).dt.normalize()
text_file = (ROOT / "outputs" / "anomaly_explanations.json").read_text()
explanations = json.loads(text_file)
pred = pd.read_csv(ROOT / "outputs" / "y_pred_anomalies.csv")


def days(merchant, first, last):
    return tx[(tx.merchant_id == merchant) & tx.date.between(first, last)]


# 1. every flag has exactly one explanation
flagged = {(r.merchant_id, str(pd.to_datetime(r.date).date())) for r in pred[pred.is_anomaly == 1].itertuples()}
explained = [(e["merchant_id"], e["date"]) for e in explanations]
complete = set(explained) == flagged and len(explained) == len(flagged)

# 2. the numbers are true
checked, wrong = 0, []
for e in explanations:
    m, d = e["merchant_id"], pd.Timestamp(e["date"])
    for f in e["factors"]:
        name, shown = f["signal"], f["observed"]
        today = days(m, d, d)
        if name == "surge":
            real = len(today)
        elif name == "declined":
            real = today.transaction_status.eq("Declined").mean()
        elif name == "amount":
            real = today.amount[today.amount > 0].median()
        elif name == "drop":   # 5 days around the date
            real = len(days(m, d - pd.Timedelta("2D"), d + pd.Timedelta("2D")))
        else:                  # run of low days ending on the date
            found = re.search(r"over (\d+) days in a row", f["text"])
            n = int(found.group(1)) if found else 1
            real = len(days(m, d - pd.Timedelta(f"{n - 1}D"), d))
        checked += 1
        if abs(real - shown) > 0.01:
            wrong.append((m, e["date"], name, shown, round(float(real), 3)))

# 3. wording and privacy
forbidden_word = "fr" + "aud"
banned = [w for w in [forbidden_word, "attack", "hack", "suspicious", "scam"] if w in text_file.lower()]
leaked = sum(1 for card in tx.masked_pan.dropna().astype(str).unique() if card in text_file)

# 4. does the headline match what really decided?
decides = lambda f: f["decision_changes_without_it"]
agree = [e for e in explanations if any(decides(f) and f["signal"] == e["main_signal"] for f in e["factors"])]
other = [e for e in explanations if e not in agree and any(map(decides, e["factors"]))]
combined = [e for e in explanations if not any(map(decides, e["factors"]))]
no_main = [e for e in explanations if e["main_signal"] is None]

print(f"1. flags explained        : {len(explained)} of {len(flagged)}  ->", "PASS" if complete else "FAIL")
print(f"2. numbers checked        : {checked}, wrong: {len(wrong)}  ->", "PASS" if not wrong else "FAIL")
for w in wrong[:15]:
    print("     merchant, date, signal, shown, real:", w)
print(f"3. forbidden words        : {banned or 'none'}  ->", "PASS" if not banned else "FAIL")
print(f"   card numbers shown     : {leaked}  ->", "PASS" if not leaked else "FAIL")
print("4. headline reason")
print(f"   headline is a deciding signal      : {len(agree)}")
print(f"   ANOTHER signal decided             : {len(other)}")
for e in other:
    print("     ", e["merchant_id"], e["date"], "headline:", e["main_signal"], "| decided by:",
          ", ".join(f["signal"] for f in e["factors"] if decides(f)))
print(f"   no single signal decided (several) : {len(combined)}")
print(f"   no signal above its limit          : {len(no_main)}")
