"""FD and savings interest by project and month, net of interest reversed on premature closure."""
import re

import pandas as pd

from core.config.schema import Config, InterestTreatment


def grant_accounts(config: Config) -> dict[str, str]:
    return {a: g.project for g in config.grant_ledgers for a in g.grant_received_accounts}


def interest_lines(lines: pd.DataFrame, config: Config) -> pd.DataFrame:
    """status: income (in income till year end), moved (already in the grant ledger), note (never part of the
    grant) or outside (no project in the interest map). Interest earned is positive."""
    is_interest = lines["Account"].str.contains(config.settings.interest_accounts, case=False)
    ledger = lines["Account"].map(grant_accounts(config))
    moved = ledger.notna() & lines["Remarks"].str.contains(config.settings.interest_moved_to_grant, case=False)
    found = lines[is_interest | moved]
    placed = []
    for account, cc, project in zip(found["Account"], found["Cost Center"], ledger[found.index]):
        if isinstance(project, str):
            placed.append((project, "moved"))
            continue
        row = next((m for m in config.interest_map
                    if m.cost_centre == cc and re.search(m.account_pattern, account, re.I)), None)
        kind = "outside" if row is None else "income" if row.treatment is InterestTreatment.TO_GRANT_AT_YEAR_END else "note"
        placed.append((row and row.project, kind))
    out = pd.DataFrame(placed, columns=["project", "status"], index=found.index, dtype=object)
    out["month"] = found["Posting Date"].dt.to_period("M").dt.to_timestamp()
    out["cost_centre"], out["entity"], out["amount"] = found["Cost Center"], found["entity"], -found["net"]
    return out
