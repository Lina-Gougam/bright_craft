"""Seven-day activity forecasting with rolling-origin backtesting (numpy / scikit-learn only)."""
import json
from itertools import product
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge

from . import clean as data
from .features import merchant_day

HORIZON = 7
MIN_HISTORY = 14
TARGETS = ("transaction_count", "total_amount", "rejection_rate")
CONFIG_PATH = data.ROOT / "backend" / "pipeline" / "models" / "forecast_config.json"


def panel(tx, target, merchants=None, end=None) -> pd.DataFrame:
    """date x merchant matrix plus a 'NETWORK' column. NaN = before first observation.

    Days with no transaction are 0 for counts/amounts. A rejection rate on such a day
    is undefined (NaN).
    """
    md = merchant_day(tx, end=end)
    if merchants is not None:
        md = md[md.merchant_id.isin(merchants)]
    col = "rejection_count" if target == "rejection_rate" else target
    wide = md.pivot(index="date", columns="merchant_id", values=col)
    net = wide.sum(axis=1)
    if target == "rejection_rate":
        n = md.pivot(index="date", columns="merchant_id", values="transaction_count")
        net = net / n.sum(axis=1)
        wide = wide / n.replace(0, np.nan)
    wide["NETWORK"] = net
    return wide


def _prep(y):
    y = np.asarray(y, float)
    ok = np.flatnonzero(~np.isnan(y))
    if len(ok) == 0:
        raise ValueError("series has no observations")
    y = y[ok[0]:]
    s = pd.Series(y)
    return s.fillna(s.expanding().mean()).to_numpy()


def naive(y, h): return np.repeat(y[-1], h)
def seasonal_naive(y, h): return np.resize(y[-7:], h)
def mean_all(y, h): return np.repeat(y.mean(), h)
def median_28(y, h): return np.repeat(np.median(y[-28:]), h)


def _smooth(y, a, b, g, phi=0.9, m=7):
    """Additive damped-trend (optionally weekly seasonal) exponential smoothing."""
    seasonal = g is not None
    level = y[:m].mean(); trend = 0.0
    season = list(y[:m] - level) if seasonal else [0.0] * m
    sse = 0.0
    for t, obs in enumerate(y):
        s = season[t % m]
        err = obs - (level + phi * trend + s)
        if t >= m:
            sse += err * err
        prev = level
        level = a * (obs - s) + (1 - a) * (prev + phi * trend)
        trend = b * (level - prev) + (1 - b) * phi * trend if b else 0.0
        if seasonal:
            season[t % m] = g * (obs - level) + (1 - g) * s
    return sse, level, trend, season


def _ets(y, h, trend, seasonal, phi=0.9, m=7):
    if len(y) < 2 * m:
        return mean_all(y, h)
    A = (0.02, 0.05, 0.1, 0.2, 0.4, 0.7)
    B = (0.02, 0.1, 0.3) if trend else (0,)
    G = (0.0, 0.05, 0.2) if seasonal else (None,)
    best = min(((_smooth(y, a, b, g, phi, m), a) for a, b, g in product(A, B, G)), key=lambda r: r[0][0])
    _, level, tr, season = best[0]
    damp = np.cumsum(phi ** np.arange(1, h + 1)) if trend else np.zeros(h)
    return np.array([level + damp[i] * tr + season[(len(y) + i) % m] for i in range(h)])


def ses(y, h): return _ets(y, h, False, False)
def holt_damped(y, h): return _ets(y, h, True, False)
def holt_winters(y, h): return _ets(y, h, False, True)


def ar_ridge(y, h, p=7):
    """Recursive ridge autoregression: 7 lags + day-of-week position."""
    if len(y) < p + 10:
        return mean_all(y, h)
    mu, sd = y.mean(), y.std() or 1.0
    z = list((y - mu) / sd)
    row = lambda hist, t: np.r_[hist[t - p:t], np.eye(7)[t % 7]]
    X = np.array([row(z, t) for t in range(p, len(z))])
    model = Ridge(alpha=10.0).fit(X, z[p:])
    for _ in range(h):
        z.append(float(model.predict(row(z, len(z))[None])[0]))
    return np.array(z[-h:]) * sd + mu


LOCAL_METHODS = {"naive": naive, "seasonal_naive": seasonal_naive, "mean_all": mean_all,
                 "median_28": median_28, "ses": ses, "holt_damped": holt_damped,
                 "holt_winters": holt_winters, "ar_ridge": ar_ridge}


def _lag_row(y, t, k, dow):
    """Predictors known at origin t (uses y[:t]) for target position t+k-1, scale-free."""
    past = y[:t]; scale = past.mean() + 1e-9
    return [past[-1] / scale, past[-2] / scale, past[-3:].mean() / scale, past[-7:].mean() / scale,
            past[-14:].mean() / scale, past[-7:].std() / scale, past[-7 * ((k - 1) // 7 + 1) + k - 1] / scale,
            k, dow, np.log1p(scale), len(past)]


def gbm_global(wide: pd.DataFrame, h=HORIZON) -> pd.DataFrame:
    """One boosting model pooled over all series, direct multi-horizon.

    Every training target lies inside `wide`, which ends at the forecast origin.
    """
    series = {c: _prep(wide[c]) for c in wide.columns}
    X, Y = [], []
    for c, y in series.items():
        if c == "NETWORK":
            continue
        offset = len(wide) - len(y)
        for t in range(MIN_HISTORY, len(y)):
            for k in range(1, h + 1):
                if t + k - 1 >= len(y):
                    break
                dow = wide.index[offset + t + k - 1].dayofweek
                X.append(_lag_row(y, t, k, dow)); Y.append(y[t + k - 1] / (y[:t].mean() + 1e-9))
    model = HistGradientBoostingRegressor(loss="absolute_error", max_iter=80, learning_rate=0.05,
                                          max_depth=3, min_samples_leaf=50, random_state=42,
                                          early_stopping=False).fit(np.array(X), np.array(Y))
    future = pd.date_range(wide.index[-1] + pd.Timedelta(days=1), periods=h)
    out = {}
    for c, y in series.items():
        if len(y) < MIN_HISTORY:
            out[c] = mean_all(y, h); continue
        P = np.array([_lag_row(y, len(y), k, future[k - 1].dayofweek) for k in range(1, h + 1)])
        out[c] = model.predict(P) * (y.mean() + 1e-9)
    return pd.DataFrame(out, index=future)


def forecast_panel(wide, method, target, h=HORIZON) -> pd.DataFrame:
    future = pd.date_range(wide.index[-1] + pd.Timedelta(days=1), periods=h)
    if method == "gbm_global":
        out = gbm_global(wide, h)
    else:
        out = pd.DataFrame({c: LOCAL_METHODS[method](_prep(wide[c]), h) for c in wide.columns}, index=future)
    return out.clip(lower=0, upper=1 if target == "rejection_rate" else None)


def backtest(wide, target, methods, origins, h=HORIZON) -> pd.DataFrame:
    """For each origin date, fit on data <= origin and score the next h days."""
    rows = []
    for o in origins:
        hist, actual = wide.loc[:o], wide.loc[o + pd.Timedelta(days=1):].iloc[:h]
        for m in methods:
            pred = forecast_panel(hist, m, target, h).loc[actual.index]
            for c in wide.columns:
                n = len(_prep(hist[c])) if hist[c].notna().any() else 0
                if n < MIN_HISTORY:
                    continue
                scale = float(np.nanmean(hist[c]))
                for k, d in enumerate(actual.index, 1):
                    rows.append((o, d, k, c, m, actual.at[d, c], pred.at[d, c], scale))
    r = pd.DataFrame(rows, columns=["origin", "date", "horizon", "series", "method", "actual", "forecast", "scale"])
    r["level"] = np.where(r.series == "NETWORK", "network", "merchant")
    return r.dropna(subset=["actual"])


def metrics(bt: pd.DataFrame, by=("level", "method")) -> pd.DataFrame:
    def f(g):
        e = g.actual - g.forecast; nz = g.actual > 0
        return pd.Series({"MAE": e.abs().mean(), "RMSE": np.sqrt((e**2).mean()),
                          "MAPE_%": 100 * (e[nz].abs() / g.actual[nz]).mean(),
                          "WAPE_%": 100 * e.abs().sum() / g.actual.abs().sum(),
                          "bias": -e.mean(), "n": len(g)})
    return bt.groupby(list(by))[["actual", "forecast"]].apply(f)


def interval_quantiles(bt, lo=0.1, hi=0.9) -> dict:
    """Empirical quantiles of scaled backtest errors, per horizon (nominal 80% band)."""
    e = (bt.actual - bt.forecast) / bt.scale.replace(0, np.nan)
    q = e.groupby(bt.horizon).quantile([lo, hi]).unstack()
    return {str(int(h)): [float(r[lo]), float(r[hi])] for h, r in q.iterrows()}


def add_intervals(pred, scale, quantiles, target):
    lo = np.array([quantiles[str(k)][0] for k in range(1, len(pred) + 1)])
    hi = np.array([quantiles[str(k)][1] for k in range(1, len(pred) + 1)])
    top = 1 if target == "rejection_rate" else None
    return (pd.Series(pred + lo * scale).clip(0, top).to_numpy(),
            pd.Series(pred + hi * scale).clip(0, top).to_numpy())


def forecast(tx, merchant_id=None, target="transaction_count", config=None, as_of=None) -> dict:
    """Backend entry point. `tx` = cleaned transactions; merchant_id None = whole network."""
    config = config or json.loads(Path(CONFIG_PATH).read_text())
    series = merchant_id or "NETWORK"
    level = "merchant" if merchant_id else "network"
    wide = panel(tx, target, end=as_of)
    if series not in wide.columns:
        raise KeyError(f"unknown merchant: {series}")
    cfg = config[target][level]
    y = _prep(wide[series])
    low = len(y) < MIN_HISTORY
    method = "mean_all" if low else cfg["method"]
    if method == "gbm_global":
        pred = gbm_global(wide)[series].clip(lower=0).to_numpy()
    else:
        pred = np.clip(LOCAL_METHODS[method](y, HORIZON), 0, 1 if target == "rejection_rate" else None)
    lo, hi = add_intervals(pred, y.mean(), cfg["interval_quantiles"], target)
    dates = pd.date_range(wide.index[-1] + pd.Timedelta(days=1), periods=HORIZON)
    return {"series": series, "target": target, "method": method, "history_days": len(y),
            "low_history": bool(low),
            "interval": "unreliable (short history)" if low else "empirical 80% from backtest",
            "forecast": [{"date": str(d.date()), "value": float(p), "lower": float(a), "upper": float(b)}
                         for d, p, a, b in zip(dates, pred, lo, hi)]}
