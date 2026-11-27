"""Retrain, save the bundle and write the validation reports.  From backend/:  python -m pipeline.train"""
from . import clean as data, predict, evaluate


def main():
    raw = data.load_raw()
    bundle = predict.train_bundle(raw["train"], raw["labels"])
    predict.save_bundle(bundle)
    table, _ = predict.training_table(raw["train"], raw["labels"])
    report, preds, pr_curve = evaluate.validate(table)
    out = data.ROOT / "docs" / "reports"
    out.mkdir(parents=True, exist_ok=True)
    report.to_csv(out / "model_validation.csv", index=False)
    pr_curve.to_csv(out / "pr_curve.csv", index=False)
    by_type = evaluate.signals_by_type(table, preds, bundle["models"]["rules"]["limit"])
    by_type.to_csv(out / "signals_by_anomaly_type.csv", index=False)
    print(report.round(3).to_string(index=False))
    print(by_type.to_string(index=False))


if __name__ == "__main__":
    main()
