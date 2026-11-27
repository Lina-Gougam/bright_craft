"""Backend entry points: train the detector bundle, load it, predict."""
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
import sklearn

from . import clean as data, signals as sig, model as mdl

MODEL_PATH = data.ROOT / "backend" / "pipeline" / "models" / "anomaly_bundle.joblib"
DEFAULT_MODEL = "ocsvm"


def training_table(train_tx, labels):
    """Raw training transactions + labels -> (merchant-day signals with labels, reference)."""
    tx = data.clean_transactions(train_tx)
    days = sig.daily(tx, labels)
    ref = sig.fit_reference(days)
    table = sig.add_signals(days, ref).merge(labels, on=["merchant_id", "date"], validate="one_to_one")
    return table, ref


def train_bundle(train_tx, labels) -> dict:
    table, ref = training_table(train_tx, labels)
    S, y = table[sig.SIGNALS].to_numpy(float), table.is_anomaly.to_numpy()
    return {"reference": ref,
            "models": {k: mdl.fit_with_threshold(k, S, y, table.merchant_id) for k in mdl.MODELS},
            "trained_through": str(table.date.max().date()), "sklearn_version": sklearn.__version__}


def save_bundle(bundle, path=MODEL_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, path)


def load_bundle(path=MODEL_PATH):
    """Only load bundles produced by this project (joblib files can execute code)."""
    return joblib.load(path)


def score_days(train_tx, new_tx, keys, bundle=None, model=DEFAULT_MODEL) -> pd.DataFrame:
    """Signals, score and decision for the merchant-days in `keys`.

    Training days are placed in front so the multi-day signals have context at the boundary.
    `drop` reads up to 2 days after the scored day, when they are available.
    """
    bundle = bundle or load_bundle()
    keys = keys[["merchant_id"]].assign(date=pd.to_datetime(keys["date"]))
    if keys.duplicated().any():
        raise ValueError("duplicate merchant-day rows requested")
    train = data.clean_transactions(train_tx)
    new = data.clean_transactions(new_tx)
    past = sig.daily(train, sig.full_grid(train))
    days = pd.concat([past, sig.daily(new, keys)], ignore_index=True)
    days = days.sort_values(["merchant_id", "date"]).reset_index(drop=True)
    if days.duplicated(["merchant_id", "date"]).any():
        raise ValueError("requested days overlap the training period")
    table = keys.merge(sig.add_signals(days, bundle["reference"]), on=["merchant_id", "date"],
                       how="left", validate="one_to_one")
    m = bundle["models"][model]
    table["raw_score"] = mdl.raw_score(m, table[sig.SIGNALS].to_numpy(float))
    table["anomaly_score"] = mdl.unit_score(m, table.raw_score.to_numpy())
    table["is_anomaly"] = (table.raw_score >= m["threshold"]).astype(int)
    table["model"] = model
    # second opinion: do both detectors agree?
    flags = [mdl.raw_score(v, table[sig.SIGNALS].to_numpy(float)) >= v["threshold"]
             for v in bundle["models"].values()]
    table["both_models_flag"] = np.logical_and.reduce(flags)
    return table


def predict(train_tx, new_tx, template, bundle=None, model=DEFAULT_MODEL):
    """Raw transactions + required merchant-days -> (submission, scored rows)."""
    scored = score_days(train_tx, new_tx, template, bundle, model)
    sub = template[["merchant_id", "date"]].copy()
    sub["is_anomaly"] = scored.is_anomaly.to_numpy()
    sub["anomaly_score"] = scored.anomaly_score.round(6).to_numpy()
    validate_submission(sub, template)
    return sub, scored


def validate_submission(sub, template):
    assert list(sub.columns) == ["merchant_id", "date", "is_anomaly", "anomaly_score"]
    assert len(sub) == len(template)
    assert (sub[["merchant_id", "date"]].to_numpy() == template[["merchant_id", "date"]].to_numpy()).all()
    assert not sub.duplicated(["merchant_id", "date"]).any() and not sub.isna().any().any()
    assert sub.is_anomaly.isin([0, 1]).all() and sub.anomaly_score.between(0, 1).all()
