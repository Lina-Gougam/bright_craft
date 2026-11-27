import json
import numpy as np, pandas as pd, pytest
from pipeline import clean as data, forecast as FC, predict as pipeline, explain as XP, signals as sig, look_ahead as LA

raw = data.load_raw()
tx = data.clean_transactions(pd.concat([raw["train"], raw["test"]]))


@pytest.fixture(scope="module")
def results():
    return {m: pipeline.predict(raw["train"], raw["test"], raw["template"], model=m) for m in ("ocsvm", "rules")}


@pytest.mark.parametrize("model,name,flags", [("ocsvm", "y_pred_anomalies.csv", 44), ("rules", "y_pred_rules.csv", 30)])
def test_submission_matches_template_and_saved_file(results, model, name, flags):
    sub = results[model][0]
    pipeline.validate_submission(sub, raw["template"])
    assert sub.is_anomaly.sum() == flags
    saved = pd.read_csv(data.ROOT / "outputs" / name)
    pd.testing.assert_frame_equal(saved, sub.reset_index(drop=True), check_dtype=False)


def test_look_ahead_is_at_most_two_days(results):
    cut = pd.Timestamp("2026-11-05")
    t = raw["template"][pd.to_datetime(raw["template"].date) <= cut + pd.Timedelta(days=2)].reset_index(drop=True)
    test = raw["test"][pd.to_datetime(raw["test"].transaction_date) < cut + pd.Timedelta(days=3)]
    part = pipeline.score_days(raw["train"], test, t)
    m = results["ocsvm"][1].merge(part, on=["merchant_id", "date"], suffixes=("", "_cut"))
    m = m[m.date <= cut]
    for c in sig.SIGNALS:
        np.testing.assert_allclose(m[c], m[c + "_cut"], atol=1e-9, err_msg=c)


def test_new_merchant_is_scored(results):
    s = results["ocsvm"][1]
    new = s[s.merchant_id == "MER-6060"]
    assert len(new) == 11 and new.new_merchant.all() and new.anomaly_score.notna().all()


def test_day_without_transactions_is_visible(results):
    s = results["ocsvm"][1]
    z = s[(s.merchant_id == "MER-7175") & (s.date == "2026-10-27")].iloc[0]
    assert z.n == 0 and z.run_days >= 3 and z.is_anomaly == 1


def test_every_rule_flag_is_also_an_ml_flag(results):
    ml, rules = results["ocsvm"][1], results["rules"][1]
    assert (ml.is_anomaly >= rules.is_anomaly).all()
    assert (ml.is_anomaly.astype(bool) & ml.both_models_flag).sum() == rules.is_anomaly.sum()


@pytest.mark.parametrize("model", ["ocsvm", "rules"])
def test_explanations(results, model):
    bundle = pipeline.load_bundle()
    s = results[model][1]
    for _, row in s[s.is_anomaly == 1].iterrows():
        e = XP.explain(row, bundle)
        json.dumps(e, allow_nan=False)
        forbidden_word = "fr" + "aud"
        assert e["text"] and e["factors"] and forbidden_word not in e["text"].lower()
        if e["main_signal"]:
            assert e["factors"][0]["times_normal_limit"] >= 1


@pytest.mark.parametrize("target", FC.TARGETS)
@pytest.mark.parametrize("merchant", [None, "MER-1000", "MER-6060"])
def test_forecast(target, merchant):
    r = FC.forecast(tx, merchant, target)
    assert len(r["forecast"]) == 7
    assert all(0 <= f["lower"] <= f["upper"] and f["value"] >= 0 for f in r["forecast"])
    assert r["low_history"] == (merchant == "MER-6060")


@pytest.fixture(scope="module")
def ahead():
    return LA.run(tx)


def test_look_ahead_table(ahead):
    t = ahead[0]
    assert len(t) == 2 * 7 * (tx.merchant_id.nunique() + 1)
    assert pd.to_datetime(t.date).min() == tx.date.max() + pd.Timedelta(days=1)
    assert ((t.lower <= t.upper) & (t.expected >= 0)).all()
    p = t[["p_below_normal", "p_above_normal"]].stack().dropna()
    assert p.between(0, 1).all()
    assert (t[t.low_history == 1].alert == "none").all()
    forbidden_word = "fr" + "aud"
    assert not t.message.str.contains(f"{forbidden_word}|outage", case=False).any()


def test_look_ahead_backtest_does_not_see_the_future():
    config = json.loads(FC.CONFIG_PATH.read_text())
    wide = FC.panel(tx, "transaction_count")
    changed = wide.copy()
    changed.iloc[-7:] = changed.iloc[-7:] * 10          # alter only the last backtest week
    a = LA.rolling_forecasts(wide, "transaction_count", config)
    b = LA.rolling_forecasts(changed, "transaction_count", config)
    np.testing.assert_allclose(a.forecast, b.forecast)


def test_look_ahead_backtest_report(ahead):
    _, accuracy, alerts = ahead
    assert len(accuracy) == 4 and len(alerts) == 8
    assert accuracy["interval_coverage_%"].between(0, 100).all()
    assert (alerts.correct <= alerts.alerts).all()


def test_bad_input():
    with pytest.raises(ValueError):
        data.clean_transactions(raw["train"].drop(columns="amount"))
    with pytest.raises(ValueError):
        pipeline.score_days(raw["train"], raw["test"], pd.concat([raw["template"].head(1)] * 2))
    with pytest.raises(KeyError):
        FC.forecast(tx, "MER-0000")
