import argparse
import hashlib
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import pandas as pd

from app.config import get_settings

logger = logging.getLogger(__name__)

PROHIBITED_CARD_COLUMNS = {"masked_pan", "pan", "card", "card_number"}

OUTPUT_COLUMNS = [
    "merchant_id",
    "date",
    "split",
    "anomaly_score",
    "is_anomaly",
    "model_prob",
    "rule_score",
    "lower_count",
    "upper_count",
    "features_json",
]


def _default_score_fn(raw_dir: Path) -> pd.DataFrame:
    """Read-only call to AI predict.score_days using the saved joblib bundle (no training)."""
    from pipeline import clean as ai_clean
    from pipeline import predict as ai_predict

    raw = ai_clean.load_raw(raw_dir=raw_dir)
    bundle = ai_predict.load_bundle()
    return ai_predict.score_days(raw["train"], raw["test"], raw["template"], bundle=bundle)


def export_test_scores(
    raw_dir: Path,
    export_dir: Path,
    score_fn: Optional[Callable[[Path], pd.DataFrame]] = None,
) -> Dict[str, Any]:
    """Export AI test-day scores to data/processed/db/merchant_day_scores.csv with strict consistency checks."""
    t0 = time.perf_counter()

    template_path = raw_dir / "y_pred_template.csv"
    if not template_path.exists():
        raise FileNotFoundError(f"Required template not found: {template_path}")

    df_tpl = pd.read_csv(template_path)
    for col in df_tpl.columns:
        if str(col).strip().lower() in PROHIBITED_CARD_COLUMNS:
            raise ValueError(f"Prohibited card column '{col}' in {template_path.name}")

    tpl_pairs = [
        (str(r["merchant_id"]).strip(), str(r["date"]).strip()[:10])
        for _, r in df_tpl.iterrows()
    ]
    if len(tpl_pairs) != len(set(tpl_pairs)):
        raise ValueError(f"Duplicate (merchant_id, date) pairs found in {template_path.name}")
    tpl_set = set(tpl_pairs)

    anomalies_path = export_dir / "anomalies.csv"
    if not anomalies_path.exists():
        raise FileNotFoundError(f"Required AI anomalies.csv not found for consistency check: {anomalies_path}")
    df_an = pd.read_csv(anomalies_path)
    an_map: Dict[tuple, float] = {}
    for _, r in df_an.iterrows():
        if int(r["is_flagged"]) == 1:
            pair = (str(r["merchant_id"]).strip(), str(r["date"]).strip()[:10])
            an_map[pair] = float(r["score"])

    fn = score_fn or _default_score_fn
    scored = fn(raw_dir)

    # Build output rows aligned with template
    by_pair: Dict[tuple, Dict[str, Any]] = {}
    for _, r in scored.iterrows():
        pair = (str(r["merchant_id"]).strip(), str(r["date"])[:10])
        if pair in by_pair:
            raise ValueError(f"Duplicate scored row for {pair}")

        sc = r["anomaly_score"]
        if pd.isna(sc):
            raise ValueError(f"NaN anomaly_score for {pair}")
        sc_f = round(float(sc), 6)
        if sc_f < 0.0 or sc_f > 1.0:
            raise ValueError(f"anomaly_score outside [0, 1] for {pair}: {sc_f}")

        ia_raw = r["is_anomaly"]
        if pd.isna(ia_raw) or int(ia_raw) not in (0, 1):
            raise ValueError(f"Invalid is_anomaly for {pair}: {ia_raw}")
        ia = int(ia_raw)

        raw_val = r.get("raw_score")
        feat_payload: Dict[str, Any] = {"source": "predict.score_days"}
        if raw_val is not None and not pd.isna(raw_val):
            feat_payload["raw_score"] = round(float(raw_val), 8)

        by_pair[pair] = {
            "merchant_id": pair[0],
            "date": pair[1],
            "split": "test",
            "anomaly_score": sc_f,
            "is_anomaly": ia,
            "model_prob": "",
            "rule_score": "",
            "lower_count": "",
            "upper_count": "",
            "features_json": json.dumps(feat_payload, separators=(",", ":")),
        }

    # Check 3b: exact template coverage
    missing_tpl = [p for p in tpl_pairs if p not in by_pair]
    if missing_tpl:
        raise ValueError(f"Missing {len(missing_tpl)} template pairs in scored output: {missing_tpl[:5]}")
    extra_pairs = [p for p in by_pair if p not in tpl_set]
    if extra_pairs:
        raise ValueError(f"Unexpected {len(extra_pairs)} extra pairs not in template: {extra_pairs[:5]}")

    # Check 3a: flagged set == anomalies.csv flagged set and scores match within 1e-6
    flagged_pairs = {p for p, row in by_pair.items() if row["is_anomaly"] == 1}
    if flagged_pairs != set(an_map.keys()):
        only_scores = sorted(flagged_pairs - set(an_map.keys()))
        only_an = sorted(set(an_map.keys()) - flagged_pairs)
        raise ValueError(
            f"Flagged pair mismatch vs anomalies.csv: only_in_scores={only_scores[:5]}, only_in_anomalies={only_an[:5]}"
        )

    score_diffs = []
    for pair, expected_sc in an_map.items():
        got_sc = by_pair[pair]["anomaly_score"]
        if abs(got_sc - expected_sc) > 1e-6:
            score_diffs.append((pair, got_sc, expected_sc))
    if score_diffs:
        raise ValueError(f"Score mismatch > 1e-6 vs anomalies.csv: {score_diffs[:5]}")

    ordered_rows = [by_pair[p] for p in tpl_pairs]
    if len(ordered_rows) != len(tpl_pairs):
        raise ValueError(f"Row count mismatch: {len(ordered_rows)} != {len(tpl_pairs)}")

    out_path = export_dir / "merchant_day_scores.csv"
    export_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(ordered_rows, columns=OUTPUT_COLUMNS).to_csv(out_path, index=False)

    sha256 = hashlib.sha256(out_path.read_bytes()).hexdigest()
    elapsed = round(time.perf_counter() - t0, 3)

    logger.info(
        "Exported %d test rows (%d flagged) to %s in %.2fs (sha256=%s, trained=False, lower/upper=empty).",
        len(ordered_rows),
        len(flagged_pairs),
        out_path,
        elapsed,
        sha256,
    )
    return {
        "path": str(out_path),
        "rows": len(ordered_rows),
        "flagged": len(flagged_pairs),
        "sha256": sha256,
        "runtime_sec": elapsed,
        "trained": False,
    }


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Export AI test-day scores to data/processed/db/merchant_day_scores.csv")
    parser.add_argument("--raw-dir", type=Path, default=settings.raw_dir)
    parser.add_argument("--export-dir", type=Path, default=settings.ai_export_dir)
    args = parser.parse_args()

    try:
        res = export_test_scores(args.raw_dir, args.export_dir)
        print(
            f"OK: wrote {res['rows']} rows ({res['flagged']} flagged) -> {res['path']} "
            f"[sha256={res['sha256']}, runtime={res['runtime_sec']}s, trained=False]"
        )
    except Exception as exc:
        logger.error("export_scores failed: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
