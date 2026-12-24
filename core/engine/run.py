"""One full computation: classified lines in, every table of the MIS out."""
from dataclasses import dataclass
from datetime import date

import pandas as pd

from core.config.schema import Category, Config, ReportingPeriod
from core.engine.actuals import monthly_actuals
from core.engine.interest import interest_lines
from core.engine.recos import Reco, build_reco


@dataclass
class Result:
    as_on: date
    months: dict[pd.Timestamp, str]
    monthly: pd.DataFrame  # project, head_code, month, amount
    heads: pd.DataFrame  # project-wise and head-wise budget, actual, balance
    interest: pd.DataFrame
    recos: dict[str, Reco]
    overview: pd.DataFrame
    categories: pd.DataFrame

    def trend(self, keys: list[str]) -> pd.DataFrame:
        """Month columns in FY order, and a Total. keys: project, entity, category or head_code."""
        rows = self.monthly.merge(self.heads[["project", "head_code", "entity", "category"]].drop_duplicates(),
                                  on=["project", "head_code"])
        wide = rows.pivot_table(index=keys, columns="month", values="amount", aggfunc="sum", fill_value=0.0)
        wide = wide.reindex(columns=list(self.months), fill_value=0.0).rename(columns=self.months)
        return wide.assign(Total=wide.sum(axis=1))


def compute(lines: pd.DataFrame, config: Config, as_on: date) -> Result:
    period = ReportingPeriod(as_on=as_on)
    starts = pd.date_range(period.fy_start, as_on, freq="MS")
    projects = [p for p in config.projects if p.active]
    monthly, interest = monthly_actuals(lines, config, as_on), interest_lines(lines, config)

    total = monthly.groupby(["project", "head_code"])["amount"].sum()
    entity = {p.code: p.entity.value for p in projects}
    heads = pd.DataFrame([dict(project=h.project, entity=entity[h.project], head_code=h.head_code, head=h.head_label,
                               group=h.report_group, category=h.category and h.category.value,
                               budget=float(h.fy_budget if h.revised_budget is None else h.revised_budget),
                               actual=float(total.get((h.project, h.head_code), 0.0)))
                          for h in config.budget_heads if h.project in entity])
    heads["balance"] = heads["budget"] - heads["actual"]

    recos, rows = {}, []
    by_project = heads.groupby("project")[["budget", "actual"]].sum()
    for p in projects:
        budget, actual = by_project.loc[p.code] if p.code in by_project.index else (0.0, 0.0)
        r = recos[p.code] = build_reco(lines, interest, config, p.code, float(actual))
        funds = r.books if p.funds_as_per_books else r.available
        rows.append(dict(project=p.code, name=p.name, entity=p.entity.value, budget=budget, actual=actual,
                         balance=budget - actual, funds=funds, fund_balance=funds - actual, books=r.books,
                         unreconciled=r.unreconciled))
    order = {c.value: n for n, c in enumerate(Category)}
    categories = heads.groupby("category", as_index=False, dropna=False)[["budget", "actual", "balance"]].sum()
    categories = categories.sort_values("category", key=lambda c: c.map(order), ignore_index=True)
    return Result(as_on, dict(zip(starts, period.month_labels)), monthly, heads, interest, recos, pd.DataFrame(rows), categories)
