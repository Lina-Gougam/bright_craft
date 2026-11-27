"""Loading and cleaning of the official CSV files (shared by notebooks and backend)."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
TX_COLUMNS = ["merchant_id", "masked_pan", "transaction_date", "amount",
              "payment_channel", "transaction_status", "merchant_category"]


def clean_transactions(tx: pd.DataFrame) -> pd.DataFrame:
    """Idempotent cleaning applied identically to train, test and live data.

    * exact duplicate rows are dropped
    * missing channel -> 'Unknown'
    * missing category -> the merchant's own most frequent category, else 'Unknown'
    * negative amounts are kept as transactions but excluded from monetary
      statistics (`amount_clean` = NaN, `negative_amount` = 1); their meaning is
      not documented in the dataset
    """
    missing = set(TX_COLUMNS) - set(tx.columns)
    if missing:
        raise ValueError(f"missing transaction columns: {sorted(missing)}")
    df = tx[TX_COLUMNS].drop_duplicates().copy()
    df["transaction_date"] = pd.to_datetime(df["transaction_date"], format="%Y-%m-%d %H:%M:%S")
    df["payment_channel"] = df["payment_channel"].fillna("Unknown")
    mode = (df.dropna(subset=["merchant_category"]).groupby("merchant_id")["merchant_category"]
              .agg(lambda s: s.mode().iat[0]))
    df["merchant_category"] = (df["merchant_category"].fillna(df["merchant_id"].map(mode))
                               .fillna("Unknown"))
    df["negative_amount"] = (df["amount"] < 0).astype(int)
    df["amount_clean"] = df["amount"].where(df["amount"] >= 0)
    df["date"] = df["transaction_date"].dt.normalize()
    df["hour"] = df["transaction_date"].dt.hour
    return df.sort_values(["transaction_date", "merchant_id"]).reset_index(drop=True)


def load_raw(raw_dir=RAW) -> dict:
    raw_dir = Path(raw_dir)
    return {
        "train": pd.read_csv(raw_dir / "X_train_transactions.csv"),
        "test": pd.read_csv(raw_dir / "X_test_transactions.csv"),
        "labels": pd.read_csv(raw_dir / "y_train_labels.csv", parse_dates=["date"]),
        "template": pd.read_csv(raw_dir / "y_pred_template.csv"),
    }
