"""Look Ahead (extension E1): next 7 days per merchant and network, uncertainty interval,
historical backtest and early alerts for unusually quiet or unusually busy days.

It forecasts ACTIVITY. It does not predict technical failures or any anomaly label.
Run from backend/:  python -m pipeline.look_ahead
"""
import json
import numpy as np
import pandas as pd

from . import clean as data, forecast as FC

TARGETS = ("transaction_count", "total_amount")
UNIT = {"transaction_count": "transactions", "total_amount": "DZD"}
NORMAL_DAYS = 28        # "normal range" = 10th to 90th percentile of the previous 28 days
ORIGINS = 6             # weekly backtest origins
WARMUP = 2              # first origins only provide past errors
ALERT_PROBABILITY = 0.25    # fixed in advance: 2.5 times the 10% expected on an ordinary day


def normal_range(history: pd.Series):
    recent = history.dropna().iloc[-NORMAL_DAYS:]
    return float(recent.quantile(0.1)), float(recent.quantile(0.9))


def point_forecasts(history: pd.DataFrame, target: str, config: dict) -> pd.DataFrame:
    """Same methods as forecast.forecast: one for merchants, one for the network."""
    history = history.dropna(axis=1, how="all")     # merchants not yet seen
    parts = {}
    for level in ("merchant", "network"):
        cols = [c for c in history.columns if (c == "NETWORK") == (level == "network")]
        method = config[target][level]["method"]
        wide = history if method == "gbm_global" else history[cols]
        parts[level] = FC.forecast_panel(wide, method, target)[cols]
    out = pd.concat(parts.values(), axis=1)
    for c in history.columns:                       # short history: plain average
        if len(FC._prep(history[c])) < FC.MIN_HISTORY:
            out[c] = FC.mean_all(FC._prep(history[c]), FC.HORIZON)
    return out


def rolling_forecasts(wide: pd.DataFrame, target: str, config: dict) -> pd.DataFrame:
    """Forecast from each weekly origin using only data up to that origin."""
    rows = []
    for i in range(ORIGINS, 0, -1):
        cut = len(wide) - 1 - FC.HORIZON * i
        history, actual = wide.iloc[:cut + 1], wide.iloc[cut + 1:cut + 1 + FC.HORIZON]
        pred = point_forecasts(history, target, config)
        for c in wide.columns:
            if history[c].notna().sum() < FC.MIN_HISTORY:
                continue
            low, high = normal_range(history[c])
            scale = float(history[c].mean()) or 1.0
            for h, day in enumerate(actual.index, 1):
                rows.append({"fold": ORIGINS - i, "origin": history.index[-1], "date": day, "horizon": h,
                             "series": c, "level": "network" if c == "NETWORK" else "merchant",
                             "actual": actual.at[day, c], "forecast": pred.at[day, c], "scale": scale,
                             "normal_low": low, "normal_high": high})
    r = pd.DataFrame(rows).dropna(subset=["actual"])
    r["error"] = (r.actual - r.forecast) / r.scale
    return r


def error_pool(errors: pd.DataFrame, level: str, horizon: int) -> np.ndarray:
    e = errors[errors.level == level]
    if level == "merchant":                         # the network has too few points to split by horizon
        e = e[e.horizon == horizon]
    return e.error.to_numpy()


def chances(forecast, scale, low, high, errors):
    """Share of past forecast errors that would put the day outside the normal range."""
    possible = np.clip(forecast + errors * scale, 0, None)
    return float((possible < low).mean()), float((possible > high).mean())


def backtest(rolled: pd.DataFrame) -> pd.DataFrame:
    """Interval and alerts at each later origin use errors from earlier origins only."""
    out = []
    for fold in range(WARMUP, ORIGINS):
        past, now = rolled[rolled.fold < fold], rolled[rolled.fold == fold].copy()
        for i, r in now.iterrows():
            e = error_pool(past, r.level, r.horizon)
            now.loc[i, "p_low"], now.loc[i, "p_high"] = chances(r.forecast, r.scale, r.normal_low, r.normal_high, e)
            q = np.quantile(e, [0.1, 0.9])
            now.loc[i, "lower"], now.loc[i, "upper"] = np.clip(r.forecast + q * r.scale, 0, None)
            before = past[past.level == r.level]
            now.loc[i, "base_low"] = (before.actual < before.normal_low).mean()
            now.loc[i, "base_high"] = (before.actual > before.normal_high).mean()
        out.append(now)
    return pd.concat(out, ignore_index=True)


def backtest_report(bt: pd.DataFrame, target: str):
    accuracy, alerts = [], []
    for level, g in bt.groupby("level"):
        err, nz = (g.actual - g.forecast).abs(), g.actual > 0
        accuracy.append({"target": target, "level": level, "days_scored": len(g),
                         "MAPE_%": 100 * (err[nz] / g.actual[nz]).mean(),
                         "WAPE_%": 100 * err.sum() / g.actual.sum(),
                         "interval_coverage_%": 100 * g.actual.between(g.lower, g.upper).mean()})
        for kind, happened, p, base in [("expected_drop", g.actual < g.normal_low, g.p_low, g.base_low),
                                        ("capacity_peak", g.actual > g.normal_high, g.p_high, g.base_high)]:
            raised = p >= ALERT_PROBABILITY
            hit = int((raised & happened).sum())
            alerts.append({"target": target, "level": level, "alert": kind, "days_scored": len(g),
                           "events": int(happened.sum()), "event_rate_%": 100 * happened.mean(),
                           "alerts": int(raised.sum()), "correct": hit,
                           "precision_%": 100 * hit / raised.sum() if raised.sum() else np.nan,
                           "recall_%": 100 * hit / happened.sum() if happened.sum() else np.nan,
                           "brier": float(((p - happened) ** 2).mean()),
                           "brier_no_skill": float(((base - happened) ** 2).mean())})
    return accuracy, alerts


def run(tx: pd.DataFrame, config: dict = None):
    """Backend entry point. Returns (next 7 days table, accuracy backtest, alert backtest)."""
    config = config or json.loads(FC.CONFIG_PATH.read_text())
    table, accuracy, alerts = [], [], []
    for target in TARGETS:
        wide = FC.panel(tx, target)
        rolled = rolling_forecasts(wide, target, config)
        a, b = backtest_report(backtest(rolled), target)
        accuracy += a; alerts += b
        pred = point_forecasts(wide, target, config)
        for c in wide.columns:
            level = "network" if c == "NETWORK" else "merchant"
            history = FC._prep(wide[c])
            short = len(history) < FC.MIN_HISTORY
            low, high = normal_range(wide[c])
            scale = float(history.mean()) or 1.0
            lo, hi = FC.add_intervals(pred[c].to_numpy(), history.mean(),
                                      config[target][level]["interval_quantiles"], target)
            for h, day in enumerate(pred.index, 1):
                value = float(pred.at[day, c])
                p_low = p_high = np.nan
                if not short:
                    p_low, p_high = chances(value, scale, low, high, error_pool(rolled, level, h))
                kind, p = "none", np.nan
                if not short and max(p_low, p_high) >= ALERT_PROBABILITY:
                    kind, p = ("expected_drop", p_low) if p_low >= p_high else ("capacity_peak", p_high)
                name = "Network" if c == "NETWORK" else c
                if short:
                    text = f"{name}: history too short for alerts."
                elif kind == "none":
                    text = f"{name}: nothing unusual expected."
                else:
                    word, bound = ("quiet", f"below {low:,.0f}") if kind == "expected_drop" else ("busy", f"above {high:,.0f}")
                    text = (f"{name}: possible {word} day on {day.date()}, about {p:.0%} chance of "
                            f"{bound} {UNIT[target]}.")
                table.append({"scope": level, "merchant_id": None if c == "NETWORK" else c, "target": target,
                              "date": str(day.date()), "expected": value, "lower": lo[h - 1], "upper": hi[h - 1],
                              "normal_low": low, "normal_high": high, "p_below_normal": p_low,
                              "p_above_normal": p_high, "alert": kind,
                              "alert_level": None if kind == "none" else ("likely" if p >= 0.5 else "watch"),
                              "low_history": int(short),
                              "message": text, "generated_from": str(wide.index[-1].date())})
    return pd.DataFrame(table), pd.DataFrame(accuracy), pd.DataFrame(alerts)


def save(table, accuracy, alerts):
    reports, out = data.ROOT / "docs" / "reports", data.ROOT / "outputs"
    reports.mkdir(parents=True, exist_ok=True); out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / "look_ahead.csv", index=False)
    accuracy.to_csv(reports / "look_ahead_accuracy.csv", index=False)
    alerts.to_csv(reports / "look_ahead_alert_backtest.csv", index=False)


def main():
    raw = data.load_raw()
    tx = data.clean_transactions(pd.concat([raw["train"], raw["test"]], ignore_index=True))
    table, accuracy, alerts = run(tx)
    save(table, accuracy, alerts)
    print(accuracy.round(1).to_string(index=False))
    print(alerts.round(3).to_string(index=False))
    flagged = table[table.alert != "none"]
    print(f"look_ahead.csv: {len(table)} rows, {len(flagged)} alerts")
    print(flagged.groupby(["target", "scope", "alert"]).size().to_string())
    print("\n".join(flagged.message.head(8)))


if __name__ == "__main__":
    main()
