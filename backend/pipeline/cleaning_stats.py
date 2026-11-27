import logging
import sqlite3
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

NOT_COUNTED_RULES: List[Dict[str, str]] = [
    {
        "rule": "exact_duplicates_dropped",
        "description": "Exact duplicate transaction rows dropped during AI cleaning",
        "reason": "requires the raw card column, which is never stored",
    },
    {
        "rule": "missing_category_imputed",
        "description": "Missing merchant_category values imputed from merchant mode before export",
        "reason": "not logged by the AI cleaning step",
    },
]


def compute_cleaning_log(conn: sqlite3.Connection) -> Dict[str, int]:
    """Populate cleaning_log from database tables without touching any card column."""
    cur = conn.cursor()
    cur.execute("DELETE FROM cleaning_log")

    rows_to_insert: List[tuple] = []

    tot_tx = int(cur.execute("SELECT COUNT(*) FROM transactions_clean").fetchone()[0])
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

    cur.executemany(
        "INSERT INTO cleaning_log (rule_id, description, action, rows_affected) VALUES (?, ?, ?, ?)",
        rows_to_insert,
    )
    conn.commit()
    logger.info("Populated %d cleaning_log entries from database.", len(rows_to_insert))
    return {"cleaning_log_rows": len(rows_to_insert)}
