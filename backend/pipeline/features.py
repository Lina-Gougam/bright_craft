"""Causal feature engineering.

Rule used everywhere: a feature for merchant-day (m, d) uses transactions of day d
and of days strictly before d. Nothing after d is ever read.
"""
import numpy as np
import pandas as pd

CHANNELS = ["E-commerce (CIB / Edahabia)", "TPE / POS Terminal", "Mobile App",
            "Contactless / NFC", "Bank Transfer / Virement", "Unknown"]
CH_KEY = dict(zip(CHANNELS, ["ecom", "pos", "mobile", "nfc", "transfer", "unknown"]))
STATUSES = {"Accepted": "approval", "Declined": "rejection",
            "Cancelled": "cancellation", "Refunded": "refund"}
MIN_HISTORY = 7          # prior days needed before a merchant's own baseline is trusted


def _grid(tx, end=None):
    """Every merchant-day from the merchant's first observed day to `end`.

    Days without transactions become explicit zero rows. A zero is an observation
    ("no transaction recorded"), not proof of a technical outage.
    """
    end = pd.Timestamp(end) if end is not None else tx["date"].max()
    first = tx.groupby("merchant_id")["date"].min()
    rows = [(m, d) for m, s in first.items() for d in pd.date_range(s, end)]
    return pd.DataFrame(rows, columns=["merchant_id", "date"])


def merchant_day(tx: pd.DataFrame, grid: pd.DataFrame = None, end=None) -> pd.DataFrame:
    """Raw daily aggregates. `grid` may force extra merchant-days (e.g. the template)."""
    tx = tx[tx["date"] <= pd.Timestamp(end)] if end is not None else tx
    base = _grid(tx, end)
    if grid is not None:
        base = pd.concat([base, grid[["merchant_id", "date"]]]).drop_duplicates()
    key = ["merchant_id", "date"]
    g = tx.groupby(key)
    agg = g.agg(transaction_count=("amount", "size"),
                total_amount=("amount_clean", "sum"),
                average_amount=("amount_clean", "mean"),
                median_amount=("amount_clean", "median"),
                maximum_amount=("amount_clean", "max"),
                minimum_amount=("amount_clean", "min"),
                amount_std=("amount_clean", "std"),
                negative_amount_count=("negative_amount", "sum"),
                distinct_card_count=("masked_pan", "nunique"),
                active_hours=("hour", "nunique"),
                first_transaction_hour=("hour", "min"),
                last_transaction_hour=("hour", "max"))
    night = tx.assign(night=(tx["hour"] < 6).astype(int)).groupby(key)["night"].sum()
    agg["night_count"] = night
    st = pd.crosstab([tx.merchant_id, tx.date], tx.transaction_status)
    for s, k in STATUSES.items():
        agg[f"{k}_count"] = st.get(s, 0)
    chn = pd.crosstab([tx.merchant_id, tx.date], tx.payment_channel)
    amt = tx.pivot_table(index=key, columns="payment_channel", values="amount_clean", aggfunc="sum")
    for c in CHANNELS:
        agg[f"count_ch_{CH_KEY[c]}"] = chn.get(c, 0)
        agg[f"amount_ch_{CH_KEY[c]}"] = amt.get(c, 0)
    out = base.merge(agg.reset_index(), on=key, how="left").sort_values(key).reset_index(drop=True)
    zero = [c for c in out.columns if "count" in c or c.startswith("amount_ch_")] + ["total_amount", "active_hours"]
    out[zero] = out[zero].fillna(0)
    n = out["transaction_count"].replace(0, np.nan)
    for k in STATUSES.values():
        out[f"{k}_rate"] = out[f"{k}_count"] / n
    for c in CHANNELS:
        out[f"share_ch_{CH_KEY[c]}"] = out[f"count_ch_{CH_KEY[c]}"] / n
    cat = tx.groupby("merchant_id")["merchant_category"].agg(lambda s: s.mode().iat[0])
    out["merchant_category"] = out["merchant_id"].map(cat).fillna("Unknown")
    out["day_of_week"] = out["date"].dt.dayofweek
    # Algerian weekend is Friday-Saturday
    out["weekend_indicator"] = out["day_of_week"].isin([4, 5]).astype(int)
    last_active = out["date"].where(out["transaction_count"] > 0).groupby(out.merchant_id).ffill()
    prev_active = last_active.groupby(out.merchant_id).shift()
    out["days_since_last_active"] = (out["date"] - prev_active).dt.days
    last_ts = tx.groupby(key)["transaction_date"].max().rename("last_ts")
    ts = out.merge(last_ts.reset_index(), on=key, how="left")["last_ts"]
    ts = ts.groupby(out.merchant_id).ffill()
    out["hours_since_last_transaction"] = ((out["date"] + pd.Timedelta(days=1)) - ts).dt.total_seconds() / 3600
    return out


def merchant_hour(tx):
    g = tx.groupby(["merchant_id", "date", "hour"])
    h = g.agg(hourly_transaction_count=("amount", "size"),
              hourly_total_amount=("amount_clean", "sum"),
              hourly_average_amount=("amount_clean", "mean"))
    h["hourly_rejection_rate"] = g["transaction_status"].agg(lambda s: (s == "Declined").mean())
    h["hourly_approval_rate"] = g["transaction_status"].agg(lambda s: (s == "Accepted").mean())
    sh = pd.crosstab([tx.merchant_id, tx.date, tx.hour], tx.payment_channel, normalize="index")
    h = h.join(sh.rename(columns=lambda c: f"hourly_share_{CH_KEY.get(c, c)}")).reset_index()
    stamp = h["date"] + pd.to_timedelta(h["hour"], unit="h")
    h["hourly_activity_gap"] = stamp.groupby(h.merchant_id).diff().dt.total_seconds() / 3600
    return h


def network_day(tx, md):
    d = md.groupby("date").agg(network_transaction_count=("transaction_count", "sum"),
                               network_total_amount=("total_amount", "sum"),
                               network_rejections=("rejection_count", "sum"),
                               active_merchant_count=("transaction_count", lambda s: int((s > 0).sum())),
                               observed_merchants=("merchant_id", "size"))
    d["inactive_merchant_count"] = d["observed_merchants"] - d["active_merchant_count"]
    d["network_rejection_rate"] = d["network_rejections"] / d["network_transaction_count"]
    return d.reset_index()


def segment_day(tx, column):
    """Daily count and rejection rate per channel or category."""
    g = tx.assign(rej=(tx.transaction_status == "Declined").astype(int)).groupby(["date", column])
    return g.agg(transaction_count=("rej", "size"), rejection_rate=("rej", "mean")).reset_index()


def add_history(md: pd.DataFrame, min_history: int = MIN_HISTORY) -> pd.DataFrame:
    """Merchant baselines (expanding, shifted by one day) and relative features.

    An expanding median is used because it tolerates a minority of abnormal days in
    the history; a short rolling window would absorb a week-long episode into
    "normal". Merchants with < `min_history` prior days fall back to their category
    (then network) median of the other merchants on earlier-or-same days.
    """
    df = md.sort_values(["merchant_id", "date"]).reset_index(drop=True).copy()
    g = df.groupby("merchant_id", sort=False)
    df["history_days"] = g.cumcount()

    def past(col, func="median", window=None):
        def f(s):
            s = s.shift()
            r = s.rolling(window, min_periods=3) if window else s.expanding(min_periods=1)
            return getattr(r, func)()
        return g[col].transform(f)

    for col, name in [("transaction_count", "count"), ("total_amount", "amount"),
                      ("median_amount", "ticket"), ("maximum_amount", "maxamt"),
                      ("active_hours", "hours"), ("night_count", "night"),
                      ("distinct_card_count", "cards")]:
        df[f"base_{name}"] = past(col)
    # smoothed historical rates: pooled counts, not a mean of noisy daily ratios
    for k in ["rejection", "cancellation", "refund"]:
        num, den = past(f"{k}_count", "sum"), past("transaction_count", "sum")
        prior_num = df.groupby("date")[f"{k}_count"].sum().cumsum().shift()
        prior_den = df.groupby("date")["transaction_count"].sum().cumsum().shift()
        prior = df["date"].map(prior_num / prior_den).fillna(0.03)
        df[f"base_{k}_rate"] = (num.fillna(0) + 20 * prior) / (den.fillna(0) + 20)
    for c in CHANNELS:
        k = CH_KEY[c]
        df[f"base_share_{k}"] = past(f"count_ch_{k}", "sum") / past("transaction_count", "sum")
    dev = (df["transaction_count"] - df["base_count"]).abs()
    df["_dev"] = dev
    g = df.groupby("merchant_id", sort=False)
    df["base_count_mad"] = g["_dev"].transform(lambda s: s.shift().expanding(1).median())
    df["rolling7_count_mean"] = past("transaction_count", "mean", 7)
    df["rolling7_count_median"] = past("transaction_count", "median", 7)
    df["rolling7_count_std"] = past("transaction_count", "std", 7)
    df["history_count_std"] = past("transaction_count", "std")
    wk = df.groupby(["merchant_id", "day_of_week"], sort=False)["transaction_count"]
    df["same_weekday_median"] = wk.transform(lambda s: s.shift().expanding(1).median())
    df = df.drop(columns="_dev")

    # fallback for short histories: peers' daily values up to and including d-1
    short = df["history_days"] < min_history
    df["used_fallback"] = short.astype(int)
    cols = {"base_count": "transaction_count", "base_amount": "total_amount",
            "base_ticket": "median_amount", "base_maxamt": "maximum_amount",
            "base_hours": "active_hours", "base_night": "night_count",
            "base_cards": "distinct_card_count"}
    for i in df.index[short]:
        r = df.loc[i]
        peers = df[(df.date < r.date) & (df.merchant_id != r.merchant_id)]
        same = peers[peers.merchant_category == r.merchant_category]
        ref = same if len(same) >= min_history else peers
        if len(ref) == 0:
            continue
        for b, c in cols.items():
            df.at[i, b] = ref[c].median()
        mad = (ref.transaction_count - ref.transaction_count.median()).abs().median()
        df.at[i, "base_count_mad"] = mad
        for c in CHANNELS:
            k = CH_KEY[c]
            df.at[i, f"base_share_{k}"] = ref[f"count_ch_{k}"].sum() / ref.transaction_count.sum()
    return df


def relative_features(df: pd.DataFrame) -> pd.DataFrame:
    """Scale-free indicators: comparable across large, small and new merchants."""
    df = df.copy()
    lr = lambda a, b: np.log((a + 1) / (b + 1))
    n = df["transaction_count"]
    df["f_count_ratio"] = lr(n, df.base_count)
    # robust scale with a Poisson floor so quiet merchants do not explode
    scale = np.maximum(1.4826 * df.base_count_mad, np.sqrt(df.base_count.clip(lower=1)))
    df["f_count_z"] = (n - df.base_count) / scale
    df["f_weekday_ratio"] = lr(n, df.same_weekday_median.fillna(df.base_count))
    df["f_amount_ratio"] = lr(df.total_amount, df.base_amount)
    df["f_ticket_ratio"] = lr(df.median_amount, df.base_ticket).fillna(0)
    df["f_max_ratio"] = lr(df.maximum_amount, df.base_maxamt).fillna(0)
    df["f_hours_ratio"] = lr(df.active_hours, df.base_hours)
    df["f_night_excess"] = (df.night_count - df.base_night) / np.sqrt(df.base_night + 1)
    df["f_card_ratio"] = lr(df.distinct_card_count, df.base_cards)
    for k in ["rejection", "cancellation", "refund"]:
        p = df[f"base_{k}_rate"].clip(0.005, 0.995)
        df[f"f_{k}_dev"] = (df[f"{k}_rate"] - p).fillna(0)
        df[f"f_{k}_z"] = (df[f"{k}_count"] - n * p) / np.sqrt((n * p * (1 - p)).clip(lower=0.25))
    tv = sum((df[f"share_ch_{CH_KEY[c]}"] - df[f"base_share_{CH_KEY[c]}"]).abs() for c in CHANNELS) / 2
    df["f_channel_shift"] = tv.where(n > 0, 0).fillna(0)
    df["f_zero_day"] = (n == 0).astype(int)
    df["f_days_since_active"] = df.days_since_last_active.fillna(1).clip(upper=30)
    df["f_base_count"] = df.base_count
    df["f_volatility"] = (df.history_count_std / (df.base_count + 1)).fillna(0)
    g = df.groupby("merchant_id", sort=False)
    for c in ["f_count_ratio", "f_amount_ratio", "f_ticket_ratio", "f_rejection_z"]:
        df[f"{c}_lag1"] = g[c].shift().fillna(0)
        df[f"{c}_roll3"] = g[c].transform(lambda s: s.rolling(3, min_periods=1).mean())
    # network context of the same day
    df["f_network_count_ratio"] = df.groupby("date")["f_count_ratio"].transform("median")
    df["f_network_rejection_z"] = df.groupby("date")["f_rejection_z"].transform("median")
    # peer comparison inside the category, same day
    cat = df.groupby(["date", "merchant_category"])
    for c in ["transaction_count", "median_amount", "rejection_rate"]:
        df[f"category_median_{c}"] = cat[c].transform("median")
    df["f_vs_category_count"] = df.f_count_ratio - cat["f_count_ratio"].transform("median")
    df["f_vs_category_rejection"] = (df.rejection_rate - df["category_median_rejection_rate"]).fillna(0)
    df["category_count_percentile"] = cat["transaction_count"].rank(pct=True)
    return df


MODEL_FEATURES = [
    "f_count_ratio", "f_count_z", "f_weekday_ratio", "f_amount_ratio", "f_ticket_ratio",
    "f_max_ratio", "f_hours_ratio", "f_night_excess", "f_card_ratio",
    "f_rejection_dev", "f_rejection_z", "f_cancellation_dev", "f_cancellation_z",
    "f_refund_dev", "f_refund_z", "f_channel_shift", "f_zero_day", "f_days_since_active",
    "f_base_count", "f_volatility",
    "f_count_ratio_lag1", "f_count_ratio_roll3", "f_amount_ratio_lag1", "f_amount_ratio_roll3",
    "f_ticket_ratio_lag1", "f_ticket_ratio_roll3", "f_rejection_z_lag1", "f_rejection_z_roll3",
    "f_network_count_ratio", "f_network_rejection_z", "f_vs_category_count",
    "f_vs_category_rejection"]


def build_features(tx: pd.DataFrame, grid=None, end=None) -> pd.DataFrame:
    """Cleaned transactions -> merchant-day table with history and model features."""
    return relative_features(add_history(merchant_day(tx, grid, end)))


def feature_dictionary(columns) -> pd.DataFrame:
    exact = {
        "f_count_ratio": ("Volume vs own history", "log((count+1)/(base_count+1))"),
        "f_count_z": ("Robust volume z-score", "(count-base)/max(1.4826*MAD, sqrt(base))"),
        "f_weekday_ratio": ("Volume vs same weekday", "log ratio to prior same-weekday median"),
        "f_amount_ratio": ("Value vs history", "log ratio of daily total to prior median"),
        "f_ticket_ratio": ("Typical ticket shift", "log ratio of median amount to prior median"),
        "f_max_ratio": ("Largest ticket shift", "log ratio of max amount to prior median max"),
        "f_hours_ratio": ("Active-hour coverage", "log ratio of active hours"),
        "f_night_excess": ("Unusual night activity", "(night-base)/sqrt(base+1), hours 0-5"),
        "f_card_ratio": ("Distinct-card shift (count only)", "log ratio of distinct card count"),
        "f_channel_shift": ("Channel mix change", "total variation distance to prior mix"),
        "f_zero_day": ("No transaction recorded", "count == 0"),
        "f_days_since_active": ("Recency", "days since previous active day, capped 30"),
        "f_base_count": ("Merchant size", "prior median daily count"),
        "f_volatility": ("Historical volatility", "prior std / (base_count+1)"),
        "f_vs_category_count": ("Peer deviation", "count ratio minus category median same day"),
        "f_vs_category_rejection": ("Peer rejection gap", "rate minus category median same day"),
        "f_network_count_ratio": ("Network volume context", "median count ratio of all merchants"),
        "f_network_rejection_z": ("Network rejection context", "median rejection z of all merchants")}
    rows = []
    for c in columns:
        if c in exact:
            desc, calc = exact[c]
        elif c.endswith("_lag1"):
            desc, calc = f"Previous day of {c[:-5]}", "shift 1 day"
        elif c.endswith("_roll3"):
            desc, calc = f"3-day mean of {c[:-6]}", "days d-2..d"
        elif c.startswith("f_") and c.endswith("_dev"):
            desc, calc = f"{c[2:-4]} rate deviation", "day rate - smoothed prior rate"
        elif c.startswith("f_") and c.endswith("_z"):
            desc, calc = f"{c[2:-2]} excess z-score", "(k-np)/sqrt(np(1-p))"
        elif c.startswith("base_") or c.startswith("rolling7") or c in ("same_weekday_median", "history_count_std"):
            desc, calc = f"Historical reference: {c}", "statistic of days strictly before d"
        else:
            desc, calc = c.replace("_", " "), "daily aggregate of day d"
        module = "anomaly detection" if c in MODEL_FEATURES else "baselines / forecasting / dashboard"
        rows.append((c, desc, calc, "official transaction files", module, "yes (end of day d)"))
    return pd.DataFrame(rows, columns=["feature_name", "description", "calculation", "data_source",
                                       "intended_module", "available_at_prediction_time"])
