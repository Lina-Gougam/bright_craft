import logging
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RAW_DIR = PROJECT_ROOT / "data" / "raw"

# Source: docs/PROJECT_DOCUMENTATION.md section 3 (Preprocessing, clean.py)
DOCUMENTED_COUNTS: Dict[str, int] = {
    "duplicates_train": 153,
    "duplicates_test": 58,
    "missing_category_train": 475,
    "missing_category_test": 192,
}

# Both exact-duplicate and missing-category counts are now included in cleaning_log.
NOT_COUNTED_RULES: List[Dict[str, str]] = []


def _count_csv_data_rows(path: Path) -> int:
    """Count data lines (lines minus header) without parsing columns or reading card values."""
    with open(path, "r", encoding="utf-8") as f:
        total_lines = sum(1 for _ in f)
    return max(total_lines - 1, 0)


def compute_cleaning_log(
    conn: sqlite3.Connection,
    raw_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """Populate cleaning_log from database tables and line-count cross-checks (never reads card columns)."""
    rdir = Path(raw_dir) if raw_dir is not None else DEFAULT_RAW_DIR
    cur = conn.cursor()

    tot_tx = int(cur.execute("SELECT COUNT(*) FROM transactions_clean").fetchone()[0])

    # Independent cross-check of exact duplicates via raw line counts minus cleaned rows
    train_csv = rdir / "X_train_transactions.csv"
    test_csv = rdir / "X_test_transactions.csv"
    derived_duplicates: Optional[int] = None
    if train_csv.exists() and test_csv.exists():
        raw_rows = _count_csv_data_rows(train_csv) + _count_csv_data_rows(test_csv)
        derived_duplicates = raw_rows - tot_tx
        expected_dup = DOCUMENTED_COUNTS["duplicates_train"] + DOCUMENTED_COUNTS["duplicates_test"]
        if derived_duplicates != expected_dup:
            raise ValueError(
                f"Duplicate cross-check mismatch: raw_rows ({raw_rows}) - clean_rows ({tot_tx}) = {derived_duplicates}, "
                f"expected {expected_dup} ({DOCUMENTED_COUNTS['duplicates_train']} train + {DOCUMENTED_COUNTS['duplicates_test']} test). "
                "Stopping without inserting cleaning_log rows."
            )

    rows_to_insert: List[tuple] = []

    rows_to_insert.append(("CLN-01", "Total cleaned transactions loaded into transactions_clean", "keep", tot_tx))

    null_amt = int(cur.execute("SELECT COUNT(*) FROM transactions_clean WHERE amount IS NULL").fetchone()[0])
    rows_to_insert.append(("CLN-02", "Transactions with NULL amount excluded from monetary sums", "exclude_from_sums", null_amt))

    neg_amt = int(cur.execute("SELECT COUNT(*) FROM transactions_clean WHERE is_refund = 1").fetchone()[0])
    rows_to_insert.append(("CLN-03", "Negative-amount refund transactions excluded from monetary sums", "exclude_from_sums", neg_amt))

    zero_amt = int(cur.execute("SELECT COUNT(*) FROM transactions_clean WHERE amount = 0").fetchone()[0])
    rows_to_insert.append(("CLN-04", "Zero-amount transactions excluded from typical ticket averages", "exclude_from_average", zero_amt))

    unk_ch = int(cur.execute("SELECT COUNT(*) FROM transactions_clean WHERE channel = 'unknown'").fetchone()[0])
    rows_to_insert.append(("CLN-05", "Transactions with missing or unknown channel normalized to 'unknown'", "normalise", unk_ch))

    status_rows = cur.execute(
        """
        SELECT status_raw, status_group, COUNT(*) AS cnt
        FROM transactions_clean
        GROUP BY status_raw, status_group
        ORDER BY cnt DESC, status_raw ASC
        """
    ).fetchall()
    for idx, sr in enumerate(status_rows, start=1):
        rows_to_insert.append(
            (
                f"CLN-06-{idx}",
                f"Transaction status normalized: '{sr[0]}' -> '{sr[1]}'",
                "normalise",
                int(sr[2]),
            )
        )

    zero_days = int(cur.execute("SELECT COUNT(*) FROM merchant_day WHERE zero_day = 1").fetchone()[0])
    rows_to_insert.append(("CLN-07", "Zero-transaction merchant-days kept explicitly in merchant_day", "keep", zero_days))

    new_merch = int(cur.execute("SELECT COUNT(*) FROM merchants WHERE active_days < 14").fetchone()[0])
    rows_to_insert.append(("CLN-08", "Merchants with fewer than 14 active days flagged under new-merchant rules", "keep", new_merch))

    if derived_duplicates is not None:
        rows_to_insert.append(
            (
                "CLN-09",
                f"Rows identical in every field were removed ({DOCUMENTED_COUNTS['duplicates_train']} in the training file, "
                f"{DOCUMENTED_COUNTS['duplicates_test']} in the test file). Count = raw file rows minus cleaned rows; "
                "source: docs/PROJECT_DOCUMENTATION.md section 3, confirmed by the row-count difference.",
                "drop",
                derived_duplicates,
            )
        )
        missing_cat_total = DOCUMENTED_COUNTS["missing_category_train"] + DOCUMENTED_COUNTS["missing_category_test"]
        rows_to_insert.append(
            (
                "CLN-10",
                f"Missing categories were filled with the merchant's most frequent category "
                f"({DOCUMENTED_COUNTS['missing_category_train']} in training, {DOCUMENTED_COUNTS['missing_category_test']} in test). "
                "Source: docs/PROJECT_DOCUMENTATION.md section 3, reported by the AI team (measured after duplicate removal), "
                "not recomputed by the backend.",
                "normalise",
                missing_cat_total,
            )
        )

    cur.execute("DELETE FROM cleaning_log")
    cur.executemany(
        "INSERT INTO cleaning_log (rule_id, description, action, rows_affected) VALUES (?, ?, ?, ?)",
        rows_to_insert,
    )
    conn.commit()
    logger.info("Populated %d cleaning_log entries (derived_duplicates=%s).", len(rows_to_insert), derived_duplicates)
    return {"cleaning_log_rows": len(rows_to_insert), "derived_duplicates": derived_duplicates}
