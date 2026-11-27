"""Task D: slow degradation warning.

Extends the existing volume-only "slow bleed" (pipeline.detect.bleed_signals/slow_bleed, which
stays as it is and keeps writing its own "gradual_decline" anomaly rows) with the SAME kind of
one-sided CUSUM, plus rolling slopes and a trailing-vs-own-baseline comparison, for DECLINES and
AMOUNT as well as volume. This produces a separate warning table -- it never sets is_anomaly and
is never counted in the daily flag.

All three signals are expressed as a ratio around 1.0 (observed / expected), computed the same
way the live pipeline already computes `ratio_count` / `ratio_amount` / the declined rate vs its
expectation, so "expected" already plays the role of "the merchant's own baseline" wherever the
merchant has training history, and the new-merchant fallback otherwise -- no second baseline is
invented here.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SIGNALS = ["volume", "declines", "amount"]
SLOPE_WINDOWS = [7, 14, 21]


def _series_for(g: pd.DataFrame, signal: str) -> pd.Series:
    """The ratio-around-1.0 series for one signal, one merchant's unbroken run of days
    (> 1 = healthier than expected, < 1 = worse, for volume/amount; for declines it is inverted
    so that > 1 always means "better than expected" too, to reuse the same CUSUM code)."""
    if signal == "volume":
        return g.ratio_count.fillna(1.0)
    if signal == "amount":
        return g.ratio_amount.fillna(1.0)
    # declines: expected_rej_rate is the baseline; a HIGHER rejection_rate than expected is bad,
    # so invert around 1 the same way surge/drop do, floored to avoid blow-ups near zero baseline
    expected = g.expected_rej_rate.fillna(0).clip(lower=0.01)
    return (1 + expected - g.rejection_rate.fillna(expected)).clip(lower=0.05, upper=2.0)


def _cusum(r: np.ndarray, sd: float, allowance: float = 0.5) -> np.ndarray:
    total, s = [], 0.0
    for x in r:
        s = max(0.0, s + (1 - x) / sd - allowance)
        total.append(s)
    return np.array(total)


def _slope(values: pd.Series, window: int) -> pd.Series:
    """Per-day linear-regression slope of `values` over the trailing `window` days (NaN until the
    window is full)."""
    x = np.arange(window)
    xm = x - x.mean()
    denom = (xm ** 2).sum()

    def fit(y):
        if np.isnan(y).any():
            return np.nan
        return float(((y - y.mean()) * xm).sum() / denom)

    return values.rolling(window, min_periods=window).apply(fit, raw=True)


def compute(md: pd.DataFrame, config: dict) -> pd.DataFrame:
    """One row per merchant-day with every signal's ratio, CUSUM, slopes and a combined
    `warning` flag. `md` must have the columns the live pipeline already produces."""
    md = md.sort_values(["merchant_id", "date"]).reset_index(drop=True)
    gap = md.date.diff().dt.days.ne(1) | md.merchant_id.ne(md.merchant_id.shift())
    pieces = []
    for (m, _), g in md.groupby(["merchant_id", gap.cumsum()]):
        g = g.reset_index(drop=True)
        known = md[(md.merchant_id == m) & (md.split == "train")]
        row = {"merchant_id": g.merchant_id, "date": g.date}
        warning_parts = []
        for signal in SIGNALS:
            r = _series_for(g, signal)
            base = _series_for(known, signal) if len(known) else r
            sd = max(float(base.std()) if len(base) > 5 else 0.5, config.get("sd_floor", 0.15))
            cusum = _cusum(r.to_numpy(), sd, config.get("cusum_allowance", 0.5))
            row[f"{signal}_ratio"] = r.to_numpy()
            row[f"{signal}_cusum"] = cusum
            for w in SLOPE_WINDOWS:
                row[f"{signal}_slope_{w}"] = _slope(r, w).to_numpy()
            bad_slope = row[f"{signal}_slope_7"] < -config.get("slope_threshold", 0.02)
            persistent = cusum > config.get("cusum_threshold", 4.0)
            warning_parts.append(persistent & bad_slope)
        row["warning"] = np.logical_or.reduce(warning_parts)
        row["worst_signal"] = [SIGNALS[int(np.argmax([row[f"{s}_cusum"][i] for s in SIGNALS]))]
                               for i in range(len(g))]
        pieces.append(pd.DataFrame(row))
    return pd.concat(pieces, ignore_index=True)


def episodes(flagged: pd.DataFrame) -> list:
    """Consecutive-day runs of `warning` into one episode per merchant, like slow_bleed does."""
    out = []
    for m, g in flagged.groupby("merchant_id"):
        g = g.sort_values("date").reset_index(drop=True)
        i = 0
        while i < len(g):
            if not g.warning[i]:
                i += 1
                continue
            j = i
            while j + 1 < len(g) and g.warning[j + 1]:
                j += 1
            out.append((m, g.loc[i:j]))
            i = j + 1
    return out


def explanation(merchant_id: str, part: pd.DataFrame, config: dict) -> dict:
    """which signal drifted, by how much, since when, and what to expect if nothing changes."""
    last = part.iloc[-1]
    signal = last.worst_signal
    start = part.date.iloc[0]
    slope = last[f"{signal}_slope_7"]
    ratio_now = last[f"{signal}_ratio"]
    horizon = config.get("projection_days", 7)
    projected = max(0.0, ratio_now + slope * horizon)
    names = {"volume": "payment volume", "declines": "decline rate", "amount": "payment amounts"}
    direction = "worsening" if signal == "declines" else "falling"
    pct_now = round((1 - ratio_now) * 100, 1)
    pct_projected = round((1 - projected) * 100, 1)
    text = (f"Slow degradation in {names[signal]}, {direction} since {start.date()}: now "
           f"{pct_now:+.1f}% away from what was expected, trending at "
           f"{slope:+.3f}/day over the last 7 days. If this continues, expect about "
           f"{pct_projected:+.1f}% away from expected in {horizon} more days.")
    return {"merchant_id": merchant_id, "start_date": str(start.date()), "end_date": str(last.date.date()),
           "worst_signal": signal, "ratio_now": round(float(ratio_now), 3),
           "slope_7": round(float(slope), 4), "projected_ratio_in_7_days": round(float(projected), 3),
           "explanation": text}


def build_warnings(md: pd.DataFrame, config: dict) -> pd.DataFrame:
    """Full Task D pass: compute(), group into episodes, explain each -- one row per episode.

    Episodes shorter than min_episode_days are dropped: a short run over the CUSUM threshold is
    usually a sudden shock the daily detector already covers, not the slow, cumulative drift this
    is meant to add ("large and persistent, not for one odd day")."""
    min_days = config.get("min_episode_days", 7)
    d = compute(md, config)
    rows = []
    for m, part in episodes(d):
        if len(part) < min_days:
            continue
        rows.append(explanation(m, part, config))
    return pd.DataFrame(rows)


def _simulate_merchant(merchant_id, n_days=60, onset=25, daily_drift=0.03, seed=0, flat=False):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2026-01-01", periods=n_days)
    ratio = np.ones(n_days)
    if not flat:
        ratio[onset:] = np.clip(1 - daily_drift * np.arange(n_days - onset), 0.1, 1.5)
    ratio = np.clip(ratio + rng.normal(0, 0.05, n_days), 0.05, None)
    return pd.DataFrame({"merchant_id": merchant_id, "date": dates, "ratio_count": ratio, "ratio_amount": 1.0,
                        "rejection_rate": 0.03, "expected_rej_rate": 0.03,
                        "split": np.where(dates < dates[15], "train", "test")})


def simulated_evaluation(config: dict, n_normal: int = 10, n_drifting: int = 5) -> dict:
    """No real labelled slow-degradation example exists in this data (confirmed: build_warnings
    finds none at min_episode_days=7 on the real training+test period). This is a SIMULATED,
    limited evaluation only -- detection delay and false-warning rate on synthetic merchants, not
    a measurement on real data."""
    normal = pd.concat([_simulate_merchant(f"SIM-NORMAL-{i}", seed=i, flat=True) for i in range(n_normal)],
                       ignore_index=True)
    drifting = pd.concat([_simulate_merchant(f"SIM-DRIFT-{i}", seed=100 + i, onset=25) for i in range(n_drifting)],
                         ignore_index=True)
    w_normal = build_warnings(normal, config)
    w_drift = build_warnings(drifting, config)
    delays = []
    for i in range(n_drifting):
        hits = w_drift[w_drift.merchant_id == f"SIM-DRIFT-{i}"]
        if len(hits):
            onset_date = pd.Timestamp("2026-01-01") + pd.Timedelta(days=25)
            delays.append((pd.Timestamp(hits.start_date.iloc[0]) - onset_date).days)
    return {"simulated": True, "note": "Simulated, limited evaluation: no real labelled slow-degradation example "
                                       "exists in this data, so detection delay below is measured on synthetic "
                                       "merchants with a built-in drift, not on real days.",
           "n_normal_merchants": n_normal, "n_drifting_merchants": n_drifting,
           "false_warnings_on_normal_merchants": int(w_normal.merchant_id.nunique()) if len(w_normal) else 0,
           "drifting_merchants_detected": len(delays), "detection_delay_days": delays,
           "mean_detection_delay_days": round(float(np.mean(delays)), 1) if delays else None}
