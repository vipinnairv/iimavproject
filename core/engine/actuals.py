"""Monthly actuals by project and head: direct cost from the GL, manual entries and computed overhead."""
import pandas as pd

from core.config.schema import Action, Category, Config, OverheadMethod

COLUMNS = ["project", "head_code", "month", "amount"]


def overhead_heads(config: Config) -> dict[str, str]:
    """Head that takes the computed overhead of each project. Bills booked there are not added again."""
    return {h.project: h.head_code for h in config.budget_heads if h.category is Category.OVERHEAD}


def overhead_rate(config: Config, project: str) -> float | None:
    rule = next((r for r in config.overhead_rules if r.project == project), None)
    if rule is None:
        return None
    if rule.method is OverheadMethod.PERCENT_OF_DIRECT:
        return float(rule.rate)
    if rule.method is OverheadMethod.BUDGET_RATIO:
        head = overhead_heads(config)[project]
        budget = {h.head_code: h.fy_budget for h in config.budget_heads if h.project == project}
        return float(budget.pop(head) / sum(budget.values()))
    raise NotImplementedError(f"overhead method of {project} is not built: {rule.method}")


def monthly_actuals(lines: pd.DataFrame, config: Config, as_on) -> pd.DataFrame:
    """One row per project, head and month (first day of the month). Overhead is kept unrounded."""
    over, rates = overhead_heads(config), {p.code: overhead_rate(config, p.code) for p in config.projects}
    used = lines[lines["action"].isin([Action.COUNT, Action.MANAGEMENT_FEE])]
    active = {p.code for p in config.projects if p.active}
    used = used[used["project"].isin(active)]
    head = used["head_code"].where(used["action"] == Action.COUNT, used["project"].map(over))
    gl = pd.DataFrame({"project": used["project"], "head_code": head, "amount": used["net"],
                       "month": used["Posting Date"].dt.to_period("M").dt.to_timestamp()})
    manual = pd.DataFrame([(m.project, m.head_code, pd.Timestamp(m.booked_on).replace(day=1), float(m.amount))
                           for m in config.manual_entries if m.booked_on <= as_on], columns=COLUMNS)
    rows = pd.concat([gl[COLUMNS], manual], ignore_index=True) if len(manual) else gl[COLUMNS]
    computed = rows["project"].map(lambda p: rates.get(p) is not None).astype(bool)
    rows = rows[~(computed & (rows["head_code"] == rows["project"].map(over)))]

    direct = rows.groupby(["project", "month"], as_index=False)["amount"].sum()
    direct["rate"] = direct["project"].map(rates).astype(float)
    direct = direct[direct["rate"].notna()]
    overhead = pd.DataFrame({"project": direct["project"], "head_code": direct["project"].map(over),
                             "month": direct["month"], "amount": direct["amount"] * direct["rate"]})
    out = pd.concat([rows, overhead], ignore_index=True)
    return out.groupby(["project", "head_code", "month"], as_index=False)["amount"].sum()
