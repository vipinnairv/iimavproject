"""The register of projects, their cost centres and budgets, as the user sees it on one screen.

A project on the screen is spread over several config tables. put_project() writes all of them together, and leaves
alone what the screen does not show.
"""
import re
from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Literal

import pandas as pd

from core.config.schema import (Action, Amount, BudgetHead, Category, Config, CostCentreMap, Entity, FundLine, GrantLedger, InterestMap,
                                InterestTreatment, OutOfScope, OverheadMethod, OverheadRule, Project, ReportingPeriod, Row)


class RegisterError(ValueError):
    """Shown to the user as it is."""


class Link(Row):
    cost_centre: str
    accounts: list[str] = []  # empty means every account of the cost centre
    pattern: str | None = None  # an account pattern that is already in the config
    valid_from: date | None = None
    valid_to: date | None = None


class HeadIn(Row):
    code: str | None = None  # None for a new head
    label: str
    budget: Amount
    revised: Amount | None = None
    category: Category | None = None
    group: str | None = None
    carried: Decimal | None = None
    received: Decimal | None = None
    links: list[Link] = []


class ProjectIn(Row):
    name: str
    entity: Entity
    active: bool = True
    start_date: date | None = None
    end_date: date | None = None
    donor: str | None = None
    manager_email: str | None = None
    bank_charges: Literal[Action.GRANT_RECEIVED, Action.CURRENCY_GAIN, Action.MANAGEMENT_FEE] = Action.GRANT_RECEIVED
    overhead: Literal["none", "percent", "ratio"] = "none"
    overhead_rate: Decimal | None = None  # 15 means 15%
    interest: Literal["none", "grant", "income"] = "none"
    grant_account: str | None = None
    opening: Decimal | None = None
    links: list[Link] = []  # the project is known and the head is asked for each entry
    heads: list[HeadIn]


METHODS = {OverheadMethod.PERCENT_OF_DIRECT: "percent", OverheadMethod.BUDGET_RATIO: "ratio"}
TREATMENTS = {InterestTreatment.TO_GRANT_AT_YEAR_END: "grant", InterestTreatment.INCOME_ONLY: "income"}


def slug(label: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", label.upper()).strip("_")


def _new_code(label: str, taken: Iterable[str]) -> str:
    base = slug(label) or "X"
    code, n = base, 1
    while code in taken:
        n += 1
        code = f"{base}_{n}"
    return code


def pattern_of(accounts: list[str]) -> str:
    return "^(?:" + "|".join(re.escape(a) for a in accounts) + ")$"


def pattern_text(pattern: str) -> str:
    return re.sub(r"\(\?:|\\|[\^$()]", "", pattern).replace("|", ", ")


def get_project(config: Config, code: str) -> ProjectIn:
    p = next(x for x in config.projects if x.code == code)
    rule = next((r for r in config.overhead_rules if r.project == code), None)
    ledger = next((g for g in config.grant_ledgers if g.project == code), None)
    interest = next((i for i in config.interest_map if i.project == code), None)
    fund = {f.head_code: f for f in config.fund_lines if f.project == code and f.kind == "head"}

    def links(head: str | None) -> list[Link]:
        return [Link(cost_centre=m.cost_centre, pattern=m.account_pattern, valid_from=m.valid_from, valid_to=m.valid_to)
                for m in config.cost_centre_map if m.project == code and m.head_code == head]
    return ProjectIn(
        name=p.name, entity=p.entity, active=p.active, start_date=p.start_date, end_date=p.end_date, donor=p.donor, manager_email=p.manager_email,
        bank_charges=p.bank_charges, overhead=METHODS[rule.method] if rule else "none",
        overhead_rate=(rule.rate * 100).normalize() if rule and rule.rate else None, interest=TREATMENTS[interest.treatment] if interest else "none",
        grant_account=ledger.grant_received_accounts[0] if ledger else None, opening=ledger.opening_balance if ledger else None, links=links(None),
        heads=[HeadIn(code=h.head_code, label=h.head_label, budget=h.fy_budget, revised=h.revised_budget, category=h.category, group=h.report_group,
                      carried=fund[h.head_code].carry_forward if h.head_code in fund else None,
                      received=fund[h.head_code].receipt if h.head_code in fund else None, links=links(h.head_code))
               for h in config.budget_heads if h.project == code])


def _swap(rows: list, code: str, new: list) -> list:
    """The rows of one project are replaced where they stood, so the order of the reports stays."""
    at = next((n for n, r in enumerate(rows) if r.project == code), len(rows))
    return [r for r in rows[:at] if r.project != code] + new + [r for r in rows[at:] if r.project != code]


def _same(a, b) -> bool:
    return (a or 0) == (b or 0)


def put_project(config: Config, code: str | None, x: ProjectIn, who: str, today: date, as_on: date | None = None,
                used: set[tuple[str, str]] = frozenset()) -> tuple[Config, str]:
    """Adds or changes a project. used: heads that decisions point to. Returns the new config and the code of the project."""
    name = " ".join(x.name.split())
    if not name:
        raise RegisterError("Give the project a name")
    if any(p.name.casefold() == name.casefold() and p.code != code for p in config.projects):
        raise RegisterError(f"There is already a project named {name}")
    if x.start_date and x.end_date and x.end_date < x.start_date:
        raise RegisterError("The end date is before the start date")
    if not x.heads:
        raise RegisterError("Add at least one budget head with its amount")
    old_project = next((p for p in config.projects if p.code == code), None)
    if code and not old_project:
        raise RegisterError("This project is no longer there. Please refresh")
    code = code or _new_code(name, {p.code for p in config.projects})
    source = f"Entered on {today:%d.%m.%Y} by {who}"
    new = config.model_copy(deep=True)

    # Budget heads, with the code of a head kept when its name changes.
    before = {h.head_code: h for h in config.budget_heads if h.project == code}
    taken, heads, labels = {h.code for h in x.heads if h.code}, [], set()
    if unknown := taken - set(before):
        raise RegisterError(f"The budget head {', '.join(sorted(unknown))} is no longer there. Please refresh")
    for h in x.heads:
        label = h.label if h.code and h.label == before[h.code].head_label else " ".join(h.label.split())
        if not label.strip():
            raise RegisterError("Every budget head needs a name")
        if label.strip().casefold() in labels:
            raise RegisterError(f"The budget head {label} is there twice")
        labels.add(label.strip().casefold())
        head_code = h.code or _new_code(label, taken | set(before))
        taken.add(head_code)
        was = before.get(head_code)
        same = was and was.fy_budget == h.budget and was.revised_budget == h.revised
        heads.append((h, BudgetHead(project=code, head_code=head_code, head_label=label, category=h.category, fy_budget=h.budget, revised_budget=h.revised,
                                    source=was.source if same else source, report_group=h.group)))
    codes = {b.head_code for _, b in heads}
    for gone in set(before) - codes:
        label = before[gone].head_label.strip()
        if (code, gone) in used:
            raise RegisterError(f"Entries are placed under {label} in Entries, so it cannot be removed. Place them elsewhere first")
        if any((m.project, m.head_code) == (code, gone) for m in config.manual_entries):
            raise RegisterError(f"{label} has an expense added by hand, so it cannot be removed")
    new.budget_heads = _swap(config.budget_heads, code, [b for _, b in heads])
    new.review_hints = [r for r in config.review_hints if r.project != code or r.head_code in codes]

    overheads = [b for _, b in heads if b.category is Category.OVERHEAD]
    if (x.overhead != "none" or x.bank_charges is Action.MANAGEMENT_FEE) and not overheads:
        raise RegisterError("Choose the category Overhead for the budget head that takes the overhead or management fees")
    if x.overhead == "percent" and not (x.overhead_rate and 0 < x.overhead_rate < 100):
        raise RegisterError("Give the overhead rate, above 0% and below 100%")
    if x.overhead == "ratio" and sum(b.fy_budget for _, b in heads) <= overheads[-1].fy_budget:
        raise RegisterError("The overhead share needs a budget on the other heads too")
    rate = (x.overhead_rate / 100).normalize() if x.overhead == "percent" else None
    method = {v: k for k, v in METHODS.items()}.get(x.overhead)
    new.overhead_rules = _swap(config.overhead_rules, code, [OverheadRule(project=code, method=method, rate=rate)] if method else [])

    fields = dict(name=name, entity=x.entity, active=x.active, start_date=x.start_date, end_date=x.end_date, donor=x.donor or None,
                  manager_email=x.manager_email or None, bank_charges=x.bank_charges)
    if old_project:
        new.projects = [p.model_copy(update=fields) if p.code == code else p for p in config.projects]
    else:
        new.projects = [*config.projects, Project(code=code, **fields)]

    # Cost centres.
    names = {p.code: p.name for p in new.projects}
    rows, mine = [], {}
    for head, links in [(None, x.links), *((b.head_code, h.links) for h, b in heads)]:
        for k in links:
            cc = k.cost_centre.strip()
            pattern = pattern_of(k.accounts) if k.accounts else k.pattern
            if not cc:
                raise RegisterError("A cost centre has no name")
            key = (cc, pattern, k.valid_from, k.valid_to)
            if key in mine and mine[key] == head:
                continue
            if key in mine:
                raise RegisterError(f"The cost centre {cc} is under two budget heads. Keep it under one, or give each head its own accounts")
            mine[key] = head
            rows.append(CostCentreMap(cost_centre=cc, account_pattern=pattern, project=code, head_code=head, valid_from=k.valid_from, valid_to=k.valid_to))
    others = [m for m in config.cost_centre_map if m.project != code]
    for r in rows:
        if clash := next((o for o in others if o.cost_centre == r.cost_centre and o.account_pattern == r.account_pattern and o.overlaps(r)), None):
            raise RegisterError(f"The cost centre {r.cost_centre} is already with {names[clash.project]}")
    old_rows = [m for m in config.cost_centre_map if m.project == code]
    # The first matching account pattern wins, so rows that were there keep their order.
    place = {_key(m): n for n, m in enumerate(old_rows)}
    rows.sort(key=lambda m: place.get(_key(m), len(place)))
    new.cost_centre_map = _swap(config.cost_centre_map, code, rows)
    linked, was_linked = {r.cost_centre for r in rows}, {m.cost_centre for m in old_rows}
    new.out_of_scope = [o for o in config.out_of_scope if o.cost_centre not in linked]

    # Interest, by cost centre.
    kept = [i for i in config.interest_map if i.project == code]
    treatment = {v: k for k, v in TREATMENTS.items()}.get(x.interest)
    if treatment is None:
        kept = []
    else:
        mapped = {i.cost_centre for i in config.interest_map}
        kept = [i.model_copy(update=dict(treatment=treatment)) for i in kept if i.cost_centre in linked or i.cost_centre not in was_linked]
        add = linked if not mapped & (linked | was_linked) else linked - was_linked
        kept += [InterestMap(account_pattern=config.settings.interest_accounts, cost_centre=c, project=code, treatment=treatment) for c in sorted(add - mapped)]
    new.interest_map = _swap(config.interest_map, code, kept)

    # Grant ledger and funds.
    ledger = next((g for g in config.grant_ledgers if g.project == code), None)
    if not x.grant_account:
        ledger = None
    elif ledger and ledger.grant_received_accounts[0] == x.grant_account and _same(ledger.opening_balance, x.opening):
        pass
    elif ledger and ledger.grant_received_accounts[0] == x.grant_account:
        ledger = ledger.model_copy(update=dict(opening_balance=x.opening or Decimal(0), source=source))
    else:
        ledger = GrantLedger(project=code, grant_received_accounts=[x.grant_account], opening_balance=x.opening or Decimal(0), source=source)
    new.grant_ledgers = _swap(config.grant_ledgers, code, [ledger] if ledger else [])
    old_funds = [f for f in config.fund_lines if f.project == code]
    by_head = {f.head_code: f for f in old_funds if f.kind == "head"}
    funds = []
    for h, b in heads:
        f = by_head.get(b.head_code)
        if f and _same(f.carry_forward, h.carried) and _same(f.receipt, h.received):
            funds.append(f)
        elif f or h.carried or h.received:
            funds.append(FundLine(project=code, kind="head", head_code=b.head_code, carry_forward=h.carried or 0, receipt=h.received or 0, source=source))
    funds += [f for f in old_funds if f.kind != "head"]
    changed = sorted(map(repr, funds)) != sorted(map(repr, old_funds))
    if changed:
        new.fund_lines = _swap(config.fund_lines, code, funds)
    if as_on and changed:
        new.reporting_period = ReportingPeriod(as_on=as_on)
    return _tested(new), code


def _key(m: CostCentreMap) -> tuple:
    return m.cost_centre, m.account_pattern, m.head_code


def _tested(config: Config) -> Config:
    return Config.model_validate(config.model_dump())


def drop_project(config: Config, code: str, used: set[tuple[str, str]] = frozenset()) -> Config:
    """Takes a project out of every table. One that decisions point to can only be stopped."""
    if any(p == code for p, _ in used):
        raise RegisterError("Entries are placed under this project, so it cannot be deleted. Untick In use to keep it out of the reports")
    new = config.model_copy(deep=True)
    new.projects = [p for p in config.projects if p.code != code]
    for t in ("budget_heads", "cost_centre_map", "overhead_rules", "startup_list", "review_hints", "interest_map", "grant_ledgers", "fund_lines",
              "reco_items", "manual_entries"):
        setattr(new, t, [r for r in getattr(config, t) if r.project != code])
    return _tested(new)


def place_cost_centres(config: Config, names: list[str], project: str | None, head: str | None) -> Config:
    """Puts cost centres under a budget head, or leaves them out of the MIS when no project is given."""
    new, names = config.model_copy(deep=True), [n for n in dict.fromkeys(names) if n]
    if not names:
        raise RegisterError("Tick a cost centre first")
    mapped = {m.cost_centre for m in config.cost_centre_map}
    if again := [n for n in names if n in mapped]:
        raise RegisterError(f"{again[0]} is already with a project")
    new.out_of_scope = [o for o in config.out_of_scope if o.cost_centre not in names]
    if project is None:
        new.out_of_scope += [OutOfScope(cost_centre=n, reason="Not in the Budget Vs Actual") for n in names]
    else:
        new.cost_centre_map = [*config.cost_centre_map, *(CostCentreMap(cost_centre=n, project=project, head_code=head) for n in names)]
    return _tested(new)


def bring_back(config: Config, names: list[str]) -> Config:
    new = config.model_copy(deep=True)
    new.out_of_scope = [o for o in config.out_of_scope if o.cost_centre not in names]
    return _tested(new)


def cost_centre_parts(name: str) -> tuple[str, str]:
    """ERPNext names are like "Project :Budget head - FC". Gives the project part and the head part."""
    bare = re.sub(r"\s*-\s*N?FC$", "", name)
    group, _, head = bare.partition(":")
    return group.strip(), head.strip()


def cost_centres(lines: pd.DataFrame | None, config: Config) -> list[dict]:
    """Every cost centre of the GL dumps and of the config, with what is spent on it and where it goes."""
    names = {p.code: p.name for p in config.projects}
    where: dict[str, list[str]] = {}
    for m in config.cost_centre_map:
        if names[m.project] not in where.setdefault(m.cost_centre, []):
            where[m.cost_centre].append(names[m.project])
    outside = {o.cost_centre for o in config.out_of_scope}
    found = {c: dict(name=c, entity="Non FCRA" if c.endswith("NFC") else "FCRA", spent=0.0, lines=0, accounts=[]) for c in [*where, *outside]}
    if lines is not None:
        spent = lines[(lines["status"] != "balance") & (lines["action"] != Action.RECO_ONLY) & (lines["Cost Center"] != "")]
        for c, rows in spent.groupby("Cost Center"):
            by = rows.groupby("Account")["net"].sum().round(2).sort_values(ascending=False)
            found[c] = dict(name=c, entity=rows["entity"].iloc[0], spent=round(float(by.sum()), 2), lines=len(rows),
                            accounts=[dict(name=a, amount=float(v)) for a, v in by.items()])
    out = []
    for c in sorted(found.values(), key=lambda c: c["name"].casefold()):
        group, head = cost_centre_parts(c["name"])
        out.append(c | dict(group=group, head=head, projects=where.get(c["name"], []), left_out=c["name"] in outside))
    return out
