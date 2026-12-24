"""Read an ERPNext General Ledger export."""
import hashlib

import pandas as pd

TEXT = ["Account", "Voucher Type", "Voucher No", "Cost Center", "Party", "Remarks"]
NEEDED = ["Posting Date", "Debit (INR)", "Credit (INR)", *TEXT]


class GLFileError(ValueError):
    pass


def read_gl(source) -> pd.DataFrame:
    """One row per GL line. `key` identifies the line, so a decision on it holds in later dumps too."""
    df = pd.read_excel(source)
    if missing := [c for c in NEEDED if c not in df.columns]:
        raise GLFileError(f"These columns are missing in the GL dump: {', '.join(missing)}")
    df = df[NEEDED].copy()
    df["Posting Date"] = pd.to_datetime(df["Posting Date"], errors="coerce")
    df = df[df["Posting Date"].notna()].reset_index(drop=True)
    if df.empty:
        raise GLFileError("The GL dump has no dated entries")
    df[TEXT] = df[TEXT].astype(object).where(df[TEXT].notna(), "").astype(str)
    df["net"] = (df["Debit (INR)"].fillna(0) - df["Credit (INR)"].fillna(0)).round(2)
    non_fcra = df["Account"].str.endswith("- NFC").sum() > df["Account"].str.endswith("- FC").sum()
    df["entity"] = "Non FCRA" if non_fcra else "FCRA"

    same = ["entity", "Posting Date", "Voucher No", "Account", "Cost Center", "Party", "net"]
    nth = df.groupby(same).cumcount().astype(str)
    parts = df[same].assign(**{"Posting Date": df["Posting Date"].dt.strftime("%Y-%m-%d")}).astype(str)
    df["key"] = [hashlib.sha1("|".join(p).encode()).hexdigest()[:16] for p in zip(*(parts[c] for c in same), nth)]
    return df
