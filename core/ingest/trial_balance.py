"""Read an ERPNext Trial Balance export. Debit is positive."""
import re
from datetime import date, datetime

import pandas as pd

NEEDED = ["Account", "Is Group", "Opening (Dr)", "Opening (Cr)", "Closing (Dr)", "Closing (Cr)"]


class TBFileError(ValueError):
    pass


def read_tb(source) -> pd.DataFrame:
    df = pd.read_excel(source)
    df.columns = [str(c).strip() for c in df.columns]
    if missing := [c for c in NEEDED if c not in df.columns]:
        raise TBFileError(f"These columns are missing in the trial balance: {', '.join(missing)}")
    df = df[df["Is Group"] == 0].copy()
    if df.empty:
        raise TBFileError("The trial balance has no ledger accounts")
    df["Account"] = df["Account"].astype(str).str.strip()
    amounts = df[NEEDED[2:]].fillna(0).astype(float)
    df["opening"] = amounts["Opening (Dr)"] - amounts["Opening (Cr)"]
    df["closing"] = amounts["Closing (Dr)"] - amounts["Closing (Cr)"]
    non_fcra = df["Account"].str.endswith("- NFC").sum() > df["Account"].str.endswith("- FC").sum()
    df["entity"] = "Non FCRA" if non_fcra else "FCRA"
    return df[["entity", "Account", "opening", "closing"]].reset_index(drop=True)


def tb_date(file_name: str) -> date:
    """The export has no date inside, so it is read from the file name, as in ..._31.10.2026.xlsx."""
    if not (m := re.search(r"(\d{2})[.\-_](\d{2})[.\-_](\d{4})", file_name)):
        raise TBFileError(f"Add the date to the file name of the trial balance, like 31.10.2026: {file_name}")
    return datetime.strptime("".join(m.groups()), "%d%m%Y").date()
