"""Startup register by project: companies paid in the FY, paid and pending amounts."""
import pandas as pd

from core.config.schema import Config


def startup_summary(config: Config) -> pd.DataFrame:
    rows = [dict(project=s.project, startups=int(s.paid_in_fy > 0), sanctioned=float(s.sanctioned), paid=float(s.paid),
                 paid_in_fy=float(s.paid_in_fy), pending=float(s.pending)) for s in config.startup_list]
    cols = ["project", "startups", "sanctioned", "paid", "paid_in_fy", "pending"]
    return pd.DataFrame(rows, columns=cols).groupby("project", as_index=False).sum()
