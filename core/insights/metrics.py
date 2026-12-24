"""Figures and flags behind the insights (ARCHITECTURE.md 12.1). All worked out here, none by the LLM."""
from dataclasses import dataclass
from datetime import date

import pandas as pd

from core.config.schema import Config
from core.engine.actuals import overhead_heads, overhead_rate
from core.engine.run import Result
from core.engine.run_rate import Pace, pace
from core.engine.startup_support import startup_summary

ABOVE, GOING, NEAR, SPIKE, NIL, LOW = "above", "going", "near", "spike", "nil", "low"
FLAGS = {ABOVE: "Above budget", GOING: "Will go above budget at this rate", NEAR: "Close to the budget", SPIKE: "Sudden rise in the month",
         NIL: "No spending in the last three months", LOW: "Low spending near the year end"}
SUMS = ["budget", "actual", "balance", "burn", "expected", "unspent"]


@dataclass
class Insights:
    as_on: date
    pace: Pace
    heads: pd.DataFrame
    projects: pd.DataFrame
    flags: pd.DataFrame  # project, name, head_code, head, kind, amount, detail figures
    startups: pd.DataFrame
    total: dict

    def of(self, code: str) -> pd.Series:
        return self.projects.set_index("project").loc[code]

    def flagged(self, kind: str, project: str | None = None) -> pd.DataFrame:
        f = self.flags[self.flags["kind"] == kind]
        return f if project is None else f[f["project"] == project]


def used(actual, budget):
    return (actual / budget).where(budget != 0, 0.0)


def insights(result: Result, config: Config) -> Insights:
    p, s = pace(result.as_on, list(result.months)), config.settings
    names = {x.code: x.name for x in config.projects if x.active}
    keys = ["project", "head_code"]
    wide = result.monthly.pivot_table(index=keys, columns="month", values="amount", aggfunc="sum", fill_value=0.0)
    wide = wide.reindex(index=pd.MultiIndex.from_frame(result.heads[keys]), columns=list(result.months), fill_value=0.0)
    h = result.heads.copy()
    h["name"], h["head"] = h["project"].map(names), h["head"].str.strip()
    h["used"] = used(h["actual"], h["budget"])
    h["burn"] = (wide[p.used].sum(axis=1) / p.divisor).to_numpy()
    h["expected"] = h["actual"] + h["burn"] * p.left
    h["unspent"] = h["budget"] - h["expected"]
    last, before = p.used[-1], [m for m in result.months if m < p.used[-1]][-3:]
    h["latest"] = wide[last].to_numpy()
    h["earlier"] = wide[before].mean(axis=1).to_numpy() if before else 0.0
    over = overhead_heads(config)
    h["computed"] = [over.get(x) == c and overhead_rate(config, x) is not None for x, c in zip(h["project"], h["head_code"])]

    rows = []
    for x in h.itertuples():
        def flag(kind, amount):
            rows.append(dict(project=x.project, name=x.name, head_code=x.head_code, head=x.head, kind=kind, amount=amount, budget=x.budget,
                             actual=x.actual, used=x.used, burn=x.burn, expected=x.expected, latest=x.latest, earlier=x.earlier))
        if x.actual > x.budget + 1:
            flag(ABOVE, x.actual - x.budget)
        elif x.expected > x.budget + 1 and not x.computed:
            flag(GOING, x.expected - x.budget)
        elif x.used > s.near_budget and p.left and not x.computed:
            flag(NEAR, x.balance)
        if x.computed:  # follows the direct cost, so the direct heads carry the flag
            continue
        if x.earlier > 0 and x.latest > s.spike_times * x.earlier:
            flag(SPIKE, x.latest - x.earlier)
        nil = len(p.used) == 3 and x.balance > 1 and not wide.loc[(x.project, x.head_code), p.used].abs().sum()
        if nil:
            flag(NIL, x.balance)
        elif x.budget and x.used < s.low_use and 0 < p.left < s.low_use_months:
            flag(LOW, x.balance)
    columns = "project name head_code head kind amount budget actual used burn expected latest earlier".split()
    flags = pd.DataFrame(rows, columns=columns)
    order = {k: n for n, k in enumerate(FLAGS)}
    flags = flags.sort_values(["kind", "amount"], key=lambda c: c.map(order) if c.name == "kind" else -c, ignore_index=True)

    earned = result.interest[result.interest["status"] != "outside"].groupby("project")["amount"].sum()
    pr = result.overview.merge(h.groupby("project", as_index=False)[["burn", "expected", "unspent"]].sum(), on="project", how="left").fillna(0.0)
    pr["used"] = used(pr["actual"], pr["budget"])
    pr["interest"] = pr["project"].map(earned).astype(float).fillna(0.0)
    st = startup_summary(config)
    st = st[st["project"].isin(names)].assign(name=lambda t: t["project"].map(names))
    total = {c: float(pr[c].sum()) for c in [*SUMS, "funds", "fund_balance", "interest"]}
    total["used"] = total["actual"] / total["budget"] if total["budget"] else 0.0
    return Insights(result.as_on, p, h, pr, flags, st, total)
