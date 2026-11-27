import argparse
import csv
import logging
import sqlite3
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.config import get_settings
from app.db import get_raw_connection

logger = logging.getLogger(__name__)

ALLOWED_TEMPLATE_COLUMNS = {"merchant_id", "date", "is_anomaly", "anomaly_score"}


def _read_template(template_path: Path) -> Tuple[List[str], List[Tuple[str, str]]]:
    if not template_path.exists():
        raise FileNotFoundError(f"Template file not found: {template_path}")

    with open(template_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        try:
            header = [h.strip() for h in next(reader)]
        except StopIteration:
            raise ValueError(f"Template file is empty: {template_path}")

        extra_cols = [c for c in header if c not in ALLOWED_TEMPLATE_COLUMNS]
        if extra_cols:
            raise ValueError(
                f"Template {template_path.name} contains unsupported columns: {extra_cols}. "
                f"Allowed: {sorted(ALLOWED_TEMPLATE_COLUMNS)}"
            )
        if "merchant_id" not in header or "date" not in header:
            raise ValueError(f"Template {template_path.name} missing required 'merchant_id' or 'date' column.")

        idx_m = header.index("merchant_id")
        idx_d = header.index("date")
        pairs: List[Tuple[str, str]] = []
        seen = set()
        for row in reader:
            if not row:
                continue
            m_id = row[idx_m].strip()
            d_str = row[idx_d].strip()[:10]
            pair = (m_id, d_str)
            if pair in seen:
                raise ValueError(f"Duplicate (merchant_id, date) in template: {pair}")
            seen.add(pair)
            pairs.append(pair)

    return header, pairs


def generate_predictions(
    conn: sqlite3.Connection,
    template_path: Path,
    output_path: Path,
) -> Dict[str, object]:
    """Write outputs/y_pred_anomalies.csv from merchant_day_scores (split='test') matching y_pred_template.csv."""
    header, template_pairs = _read_template(template_path)

    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM merchant_day_scores")
    total_scores = cur.fetchone()[0]
    if total_scores == 0:
        msg = "y_pred_anomalies.csv NOT WRITTEN: waiting for merchant_day_scores.csv (see docs/AI_REQUESTS.md)"
        logger.warning(msg)
        print(msg)
        return {"written": False, "reason": msg, "rows": 0}

    cur.execute(
        """
        SELECT merchant_id, date, is_anomaly, anomaly_score
        FROM merchant_day_scores
        WHERE split = 'test'
        """
    )
    scores_map: Dict[Tuple[str, str], Tuple[int, float]] = {}
    for m_id, d_str, is_anom, score in cur.fetchall():
        pair = (str(m_id).strip(), str(d_str).strip()[:10])
        if pair in scores_map:
            raise ValueError(f"Duplicate test score row in merchant_day_scores: {pair}")
        sc = float(score)
        if sc < 0.0 or sc > 1.0:
            raise ValueError(f"anomaly_score outside [0, 1] for {pair}: {sc}")
        ia = int(is_anom)
        if ia not in (0, 1):
            raise ValueError(f"is_anomaly not 0/1 for {pair}: {ia}")
        scores_map[pair] = (ia, sc)

    missing_pairs = [p for p in template_pairs if p not in scores_map]
    if missing_pairs:
        raise ValueError(
            f"Missing {len(missing_pairs)} template pairs from merchant_day_scores (split='test'): {missing_pairs[:5]}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    written_rows = 0
    with open(output_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for m_id, d_str in template_pairs:
            ia, sc = scores_map[(m_id, d_str)]
            score_str = f"{round(sc, 6):.6f}".rstrip("0").rstrip(".") if "." in f"{round(sc, 6):.6f}" else f"{round(sc, 6):.6f}"
            if "." not in score_str:
                score_str = f"{sc:.1f}"
            row_vals = {
                "merchant_id": m_id,
                "date": d_str,
                "is_anomaly": str(ia),
                "anomaly_score": score_str,
            }
            writer.writerow([row_vals[col] for col in header])
            written_rows += 1

    if written_rows != len(template_pairs):
        raise ValueError(f"Row count mismatch: wrote {written_rows} vs template {len(template_pairs)}")

    msg = f"y_pred_anomalies.csv WRITTEN: {written_rows} rows -> {output_path}"
    logger.info(msg)
    print(msg)
    return {"written": True, "path": str(output_path), "rows": written_rows}


def check_predictions(template_path: Path, output_path: Path) -> None:
    """Validate outputs/y_pred_anomalies.csv against y_pred_template.csv; raise on any error."""
    tpl_header, tpl_pairs = _read_template(template_path)
    if not output_path.exists():
        raise FileNotFoundError(f"Prediction file does not exist: {output_path}")

    with open(output_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        try:
            out_header = [h.strip() for h in next(reader)]
        except StopIteration:
            raise ValueError(f"Prediction file is empty: {output_path}")

        if out_header != tpl_header:
            raise ValueError(f"Header mismatch: got {out_header}, expected {tpl_header}")

        idx_m = out_header.index("merchant_id")
        idx_d = out_header.index("date")
        idx_ia = out_header.index("is_anomaly") if "is_anomaly" in out_header else None
        idx_sc = out_header.index("anomaly_score") if "anomaly_score" in out_header else None

        out_pairs: List[Tuple[str, str]] = []
        for row_num, row in enumerate(reader, start=2):
            if len(row) != len(out_header):
                raise ValueError(f"Row {row_num} column count mismatch: {len(row)} != {len(out_header)}")
            pair = (row[idx_m].strip(), row[idx_d].strip()[:10])
            out_pairs.append(pair)
            if idx_ia is not None:
                try:
                    ia = int(row[idx_ia])
                except ValueError:
                    raise ValueError(f"Row {row_num} invalid is_anomaly '{row[idx_ia]}'")
                if ia not in (0, 1):
                    raise ValueError(f"Row {row_num} is_anomaly out of range: {ia}")
            if idx_sc is not None:
                try:
                    sc = float(row[idx_sc])
                except ValueError:
                    raise ValueError(f"Row {row_num} invalid anomaly_score '{row[idx_sc]}'")
                if sc < 0.0 or sc > 1.0:
                    raise ValueError(f"Row {row_num} anomaly_score out of [0, 1]: {sc}")

        if out_pairs != tpl_pairs:
            raise ValueError(
                f"Pair/order mismatch: output has {len(out_pairs)} rows vs template {len(tpl_pairs)} rows."
            )

    print(f"OK: {output_path} valid ({len(out_pairs)} rows match {template_path.name}).")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )
    settings = get_settings()
    project_root = Path(__file__).resolve().parents[2]
    default_out = project_root / "outputs" / "y_pred_anomalies.csv"
    default_tpl = settings.raw_dir / "y_pred_template.csv"

    parser = argparse.ArgumentParser(description="Generate or validate outputs/y_pred_anomalies.csv")
    parser.add_argument("--db", type=Path, default=settings.db_path, help="SQLite DB path")
    parser.add_argument("--template", type=Path, default=default_tpl, help="Path to y_pred_template.csv")
    parser.add_argument("--output", type=Path, default=default_out, help="Output CSV path")
    parser.add_argument("--check", action="store_true", help="Validate output file against template")
    args = parser.parse_args()

    try:
        if args.check:
            check_predictions(args.template, args.output)
        else:
            conn = get_raw_connection(args.db)
            try:
                generate_predictions(conn, args.template, args.output)
            finally:
                conn.close()
    except Exception as exc:
        logger.error("Predictions failed: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
