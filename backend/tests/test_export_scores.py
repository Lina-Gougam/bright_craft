import hashlib
from pathlib import Path
import pandas as pd
import pytest

from pipeline.export_scores import OUTPUT_COLUMNS, export_test_scores


def _make_stub_scorer(rows):
    def _fn(raw_dir: Path) -> pd.DataFrame:
        return pd.DataFrame(rows)
    return _fn


def test_export_scores_success_and_determinism(sample_csv_dir: dict):
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    # Make anomalies.csv only have test flagged anomaly (M_03 on 2026-03-29, score=0.91)
    an_file = export_dir / "anomalies.csv"
    df_an = pd.read_csv(an_file)
    df_an[df_an["date"] == "2026-03-29"].to_csv(an_file, index=False)

    stub_rows = [
        {"merchant_id": "M_01", "date": "2026-03-29", "anomaly_score": 0.12, "is_anomaly": 0, "raw_score": -1.5},
        {"merchant_id": "M_02", "date": "2026-03-29", "anomaly_score": 0.30, "is_anomaly": 0, "raw_score": -0.6},
        {"merchant_id": "M_03", "date": "2026-03-29", "anomaly_score": 0.91, "is_anomaly": 1, "raw_score": 2.4},
    ]
    fn = _make_stub_scorer(stub_rows)

    res1 = export_test_scores(raw_dir, export_dir, score_fn=fn)
    res2 = export_test_scores(raw_dir, export_dir, score_fn=fn)
    assert res1["rows"] == 3
    assert res1["flagged"] == 1
    assert res1["sha256"] == res2["sha256"]

    out_df = pd.read_csv(export_dir / "merchant_day_scores.csv")
    assert list(out_df.columns) == OUTPUT_COLUMNS
    assert len(out_df) == 3
    assert set(out_df["split"]) == {"test"}


def test_export_scores_consistency_failures(sample_csv_dir: dict):
    export_dir = sample_csv_dir["export"]
    raw_dir = sample_csv_dir["raw"]

    an_file = export_dir / "anomalies.csv"
    df_an = pd.read_csv(an_file)
    df_an[df_an["date"] == "2026-03-29"].to_csv(an_file, index=False)

    # 1. Extra flagged pair not in anomalies.csv
    fn_extra = _make_stub_scorer([
        {"merchant_id": "M_01", "date": "2026-03-29", "anomaly_score": 0.80, "is_anomaly": 1},
        {"merchant_id": "M_02", "date": "2026-03-29", "anomaly_score": 0.30, "is_anomaly": 0},
        {"merchant_id": "M_03", "date": "2026-03-29", "anomaly_score": 0.91, "is_anomaly": 1},
    ])
    with pytest.raises(ValueError, match="Flagged pair mismatch"):
        export_test_scores(raw_dir, export_dir, score_fn=fn_extra)

    # 2. Missing template pair
    fn_miss = _make_stub_scorer([
        {"merchant_id": "M_01", "date": "2026-03-29", "anomaly_score": 0.12, "is_anomaly": 0},
        {"merchant_id": "M_03", "date": "2026-03-29", "anomaly_score": 0.91, "is_anomaly": 1},
    ])
    with pytest.raises(ValueError, match="Missing 1 template pairs"):
        export_test_scores(raw_dir, export_dir, score_fn=fn_miss)

    # 3. Score out of range
    fn_oob = _make_stub_scorer([
        {"merchant_id": "M_01", "date": "2026-03-29", "anomaly_score": 1.2, "is_anomaly": 0},
        {"merchant_id": "M_02", "date": "2026-03-29", "anomaly_score": 0.30, "is_anomaly": 0},
        {"merchant_id": "M_03", "date": "2026-03-29", "anomaly_score": 0.91, "is_anomaly": 1},
    ])
    with pytest.raises(ValueError, match="outside \\[0, 1\\]"):
        export_test_scores(raw_dir, export_dir, score_fn=fn_oob)

    # 4. Duplicate row
    fn_dup = _make_stub_scorer([
        {"merchant_id": "M_01", "date": "2026-03-29", "anomaly_score": 0.12, "is_anomaly": 0},
        {"merchant_id": "M_01", "date": "2026-03-29", "anomaly_score": 0.12, "is_anomaly": 0},
        {"merchant_id": "M_02", "date": "2026-03-29", "anomaly_score": 0.30, "is_anomaly": 0},
        {"merchant_id": "M_03", "date": "2026-03-29", "anomaly_score": 0.91, "is_anomaly": 1},
    ])
    with pytest.raises(ValueError, match="Duplicate scored row"):
        export_test_scores(raw_dir, export_dir, score_fn=fn_dup)
