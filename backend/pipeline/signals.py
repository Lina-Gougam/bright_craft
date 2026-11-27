"""Step 2 and 3: merchant-day aggregation and the five anomaly signals.

A signal is 0 when nothing is unusual in its direction and grows as the day gets stranger.
"""
import numpy as np
import pandas as pd
from scipy.stats import binom

SIGNALS = ["surge", "drop", "amount", "declined", "run"]
RUN_ALLOWANCE = 1.0      # daily shortfall ignored by `run`, in Poisson standard deviations
DROP_WINDOW = 5          # centred: 2 days before, the day, 2 days after


def daily(tx: pd.DataFrame, grid: pd.DataFrame) -> pd.DataFrame:
    """One row per merchant-day of `grid` from cleaned transactions.

    n = transactions, k = declined, med = median positive amount (empty if none).
    """
    key = ["merchant_id", "date"]
    counts = tx.assign(declined_flag=tx.transaction_status.eq("Declined")).groupby(key).agg(
        n=("transaction_status", "size"), k=("declined_flag", "sum"))
    med = tx[tx.amount_clean > 0].groupby(key).amount_clean.median().rename("med")
    stats = pd.concat([counts, med], axis=1).reset_index()
    out = grid[key].merge(stats, on=key, how="left").fillna({"n": 0, "k": 0})
    return out.sort_values(key).reset_index(drop=True)


def full_grid(tx: pd.DataFrame) -> pd.DataFrame:
    """Every merchant x every date of the period: days without transactions stay visible."""
    days = pd.date_range(tx.date.min(), tx.date.max())
    return pd.MultiIndex.from_product([sorted(tx.merchant_id.unique()), days],
                                      names=["merchant_id", "date"]).to_frame(index=False)


def fit_reference(train_days: pd.DataFrame) -> dict:
    """Usual level of each merchant (medians of the training period), plus the overall declined
    share and the spread of amounts. No labels are used."""
    base = train_days.groupby("merchant_id")[["n", "med"]].median()
    p = float(train_days.k.sum() / train_days.n.sum())
    ratio = np.log(train_days.med / train_days.merchant_id.map(base.med))
    sigma = float(1.4826 * (ratio * np.sqrt(train_days.n)).abs().median())
    return {"base": base, "declined_share": p, "amount_spread": sigma}


def add_signals(days: pd.DataFrame, ref: dict) -> pd.DataFrame:
    """`days` must be sorted by merchant and date. Adds the signals and the values behind them."""
    d = days.copy()
    g = d.groupby("merchant_id")
    usual_n = d.merchant_id.map(ref["base"].n)
    usual_amount = d.merchant_id.map(ref["base"]["med"])
    d["new_merchant"] = usual_n.isna()
    # merchant unseen in training: median of its own days up to the scored day
    usual_n = usual_n.fillna(g.n.transform(lambda s: s.expanding().median()))
    usual_amount = usual_amount.fillna(g["med"].transform(lambda s: s.expanding().median()))
    # weekends and network-wide effects, estimated from merchants with a training history only
    ratio = (d.n / usual_n).where(~d.new_merchant)
    day_factor = ratio.groupby(d.date).transform("median").fillna(1.0)
    expected = (usual_n * day_factor).clip(lower=0.5)
    d["usual_n"], d["usual_amount"], d["expected_n"] = usual_n, usual_amount, expected

    d["surge"] = ((d.n - expected) / np.sqrt(expected)).clip(lower=0)

    def window_sum(s):
        return s.groupby(d.merchant_id).transform(
            lambda x: x.rolling(DROP_WINDOW, center=True, min_periods=1).sum())

    d["window_n"], d["window_expected"] = window_sum(d.n), window_sum(expected)
    d["drop"] = ((d.window_expected - d.window_n) / np.sqrt(d.window_expected)).clip(lower=0)

    d["amount"] = (np.log(d.med / usual_amount) * np.sqrt(d.n) / ref["amount_spread"]).clip(lower=0).fillna(0)

    d["declined"] = -np.log10(np.clip(binom.sf(d.k - 1, d.n, ref["declined_share"]), 1e-12, 1)) + 0.0

    # run: accumulated shortfall over consecutive low days, cleared by one day at the expected level
    z = ((expected - d.n) / np.sqrt(expected)).to_numpy()
    merchant, n = d.merchant_id.to_numpy(), d.n.to_numpy()
    run, length, total, exp_total = (np.zeros(len(d)) for _ in range(4))
    for i in range(len(d)):
        same = i > 0 and merchant[i] == merchant[i - 1]
        previous = run[i - 1] if same else 0.0
        run[i] = max(0.0, previous + z[i] - RUN_ALLOWANCE) if z[i] > 0 else 0.0
        if run[i] > 0:
            keep = previous > 0
            length[i] = 1 + (length[i - 1] if keep else 0)
            total[i] = n[i] + (total[i - 1] if keep else 0)
            exp_total[i] = expected.iat[i] + (exp_total[i - 1] if keep else 0)
    d["run"], d["run_days"], d["run_n"], d["run_expected"] = run, length.astype(int), total, exp_total
    return d
