"""Tie-out checks (ARCHITECTURE.md section 10). A failed check blocks the run till F&A accepts it with a reason."""
import csv
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from core.classify.lines import actuals
from core.config.schema import Action, Config, Treatment, classify
from core.engine.actuals import overhead_heads, overhead_rate
from core.engine.run import Result

PASS, FAIL, ACCEPTED, NOTE = "pass", "fail", "accepted", "note"
NEAR = 1.0  # rupee


@dataclass(frozen=True)
class Check:
    id: str
    title: str
    status: str
    detail: str
    value: str = ""  # an accepted check holds only while this stays the same
    table: pd.DataFrame | None = field(default=None, compare=False)


def _check(id, title, ok, good, bad, value="", table=None) -> Check:
    return Check(id, title, PASS if ok else FAIL, good if ok else bad, "" if ok else str(value), None if ok else table)


def expense_split(lines: pd.DataFrame, config: Config) -> pd.DataFrame:
    """Where every rupee of the expense accounts in the GL has gone, by entity."""
    treatment = [classify(config.account_rules, *x)[0] for x in zip(lines["Account"], lines["Voucher Type"], lines["Remarks"])]
    balance = pd.Series([t not in (Treatment.EXPENSE, Treatment.EXCLUDE, Treatment.BANK_CHARGE) for t in treatment],
                        index=lines.index)
    names = {Action.COUNT: "Counted under a head", Action.MANAGEMENT_FEE: "Part of Overhead or Management Fees",
             Action.GRANT_RECEIVED: "Reduced from receipts", Action.CURRENCY_GAIN: "Reduced from receipts",
             Action.RECO_ONLY: "Only in the reco", Action.LEAVE_OUT: "Left out"}
    place = lines["action"].map(names).where(lines["action"].notna(), lines["status"].map(
        {"check": "To check", "outside": "Outside the workbook"}))
    out = lines[~balance].assign(place=place).pivot_table(
        index="place", columns="entity", values="net", aggfunc="sum", fill_value=0.0)
    out.loc["Expense as per GL"] = lines[~balance].groupby("entity")["net"].sum()
    return out


def tb_differences(lines: pd.DataFrame, tb: pd.DataFrame, tb_as_on: date) -> pd.DataFrame:
    """Accounts where opening + GL movement is not the closing balance of the trial balance."""
    entity = tb["entity"].iloc[0]
    till = lines[(lines["entity"] == entity) & (lines["Posting Date"].dt.date <= tb_as_on)]
    moved = till.assign(Account=till["Account"].str.strip()).groupby("Account")["net"].sum().rename("GL movement")
    both = tb.groupby("Account")[["opening", "closing"]].sum().join(moved, how="outer").fillna(0.0)
    both["Difference"] = (both["opening"] + both["GL movement"] - both["closing"]).round(2)
    return both[both["Difference"].abs() > NEAR].reset_index()


def run_checks(lines: pd.DataFrame, config: Config, result: Result, tbs: list[tuple[pd.DataFrame, date]] = (),
               previous: pd.DataFrame | None = None, previous_as_on: date | None = None) -> list[Check]:
    names = {p.code: p.name for p in config.projects}
    out = []

    entities = {p.entity.value for p in config.projects if p.active}
    absent = sorted(entities - set(lines["entity"]))
    out.append(_check("files", "Both GL dumps are added", not absent, "FCRA and Non FCRA", f"Not added: {', '.join(absent)}", absent))
    last = lines.groupby("entity")["Posting Date"].max()
    short = [f"{e} stops at {d:%d.%m.%Y}" for e, d in last.items() if (d.year, d.month) != (result.as_on.year, result.as_on.month)]
    out.append(_check("period", "GL dumps reach the as on month", not short, "Entries are there till the as on month",
                      "; ".join(short), short))
    odd = lines.groupby("entity")["net"].sum().round(2)
    odd = odd[odd.abs() > NEAR]
    out.append(_check("balanced", "Debit and credit are equal in the GL", odd.empty, "Both dumps balance",
                      ", ".join(f"{e} differs by {v:,.2f}" for e, v in odd.items()), odd.to_dict()))

    waiting = lines[lines["status"] == "check"]
    out.append(_check("unclear", "Every entry has a place", waiting.empty, "Nothing is waiting",
                      f"{len(waiting)} entries are waiting in Entries to check", len(waiting)))

    # 1. Expense per GL, and the part under the heads worked out again from the result.
    split = expense_split(lines, config)
    gap = split.drop(index="Expense as per GL").sum() - split.loc["Expense as per GL"]
    over = overhead_heads(config)
    booked = actuals(lines).set_index(["project", "head_code"])["net"]
    shown = result.heads.set_index(["project", "head_code"])["actual"]
    lost = []
    for (p, h), amount in booked.items():
        if h == over.get(p) and overhead_rate(config, p) is not None:
            continue  # computed overhead covers these bills
        manual = sum(float(m.amount) for m in config.manual_entries
                     if (m.project, m.head_code) == (p, h) and m.booked_on <= result.as_on)
        if abs(shown.get((p, h), 0.0) - manual - amount) > NEAR:
            lost.append(f"{names.get(p, p)} / {h}")
    out.append(_check("gl_total", "Expense in the GL is fully placed", gap.abs().max() < NEAR and not lost,
                      "Every rupee is under a head or listed outside", f"Not placed: {gap.round(2).to_dict()} {', '.join(lost)}",
                      f"{gap.round(2).to_dict()} {lost}", split.reset_index()))

    # 3 and 4. Views of the same total.
    totals = {"project-wise": result.overview["actual"].sum(), "head-wise": result.heads["actual"].sum(),
              "category-wise": result.categories["actual"].sum(), "monthly": result.trend(["project"])["Total"].sum()}
    out.append(_check("views", "Project, head and monthly totals agree", max(totals.values()) - min(totals.values()) < NEAR,
                      f"All give {totals['project-wise']:,.0f}", ", ".join(f"{k} {v:,.0f}" for k, v in totals.items()), totals))

    # 5. Recos.
    limit = float(config.settings.reco_tolerance)
    for r in result.recos.values():
        left = f"Unreconciled {round(r.unreconciled, 2) + 0.0:,.2f}"  # + 0.0 turns -0.00 into 0.00
        out.append(_check(f"reco_{r.project}", f"Grant reco of {names[r.project]}", abs(r.unreconciled) <= limit,
                          left, left, r.unreconciled))

    # 6. Interest.
    i = result.interest
    gl = -lines.loc[lines["Account"].str.contains(config.settings.interest_accounts, case=False), "net"].sum()
    gap = gl + i.loc[i["status"] == "moved", "amount"].sum() - i["amount"].sum()
    outside = i[i["status"] == "outside"].groupby("cost_centre")["amount"].sum()
    out.append(_check("interest", "Interest in the GL is fully listed", abs(gap) < NEAR,
                      f"{i.loc[i['status'] != 'outside', 'amount'].sum():,.0f} is in the workbook projects and "
                      f"{outside.sum():,.0f} is in other cost centres", f"Differs by {gap:,.2f}", round(gap, 2)))

    # Trial balance.
    for tb, day in tbs:
        entity = tb["entity"].iloc[0]
        if day > result.as_on:
            out.append(Check(f"tb_{entity}", f"{entity} GL ties to the trial balance", FAIL,
                             f"The trial balance is of {day:%d.%m.%Y}, after the as on date", str(day)))
            continue
        bad = tb_differences(lines, tb, day)
        out.append(_check(f"tb_{entity}", f"{entity} GL ties to the trial balance of {day:%d.%m.%Y}", bad.empty,
                          f"All {len(tb)} accounts agree", f"{len(bad)} accounts differ", bad["Difference"].tolist(), bad))
        openings = tb.set_index("Account")["opening"]
        wrong = [names[g.project] for g in config.grant_ledgers if set(g.grant_received_accounts) <= set(openings.index)
                 and abs(openings[g.grant_received_accounts].sum() + float(g.opening_balance)) > NEAR]
        out.append(_check(f"opening_{entity}", f"{entity} grant opening balances are as per the trial balance", not wrong,
                          "Same as in Projects and budgets", f"Differs for {', '.join(wrong)}", wrong))
    if not tbs:
        out.append(Check("tb", "GL ties to the trial balance", NOTE, "Add a trial balance to check this"))

    # 7. Entries changed since the last run.
    if previous is not None:
        old = previous[previous["Posting Date"].dt.date <= result.as_on]
        till = lines[lines["Posting Date"].dt.date <= previous_as_on]
        added, gone = till[~till["key"].isin(old["key"])], old[~old["key"].isin(lines["key"])]
        cols = ["Posting Date", "Voucher No", "Account", "Cost Center", "net"]
        changed = pd.concat([added[cols].assign(Change="New or edited"), gone[cols].assign(Change="No longer there")])
        n = len(changed)
        out.append(Check("backdated", f"Entries changed since the last run of {previous_as_on:%d.%m.%Y}", NOTE if n else PASS,
                         f"{len(added)} new or edited, {len(gone)} no longer there" if n else "None", table=changed if n else None))

    # 8. Heads above budget.
    h = result.heads
    above = h[h["actual"] > h["budget"] + NEAR]
    out.append(Check("over_budget", "Heads above budget", NOTE if len(above) else PASS,
                     f"{len(above)} heads" if len(above) else "None",
                     table=above.assign(project=above["project"].map(names))[["project", "head", "budget", "actual", "balance"]]
                     if len(above) else None))
    inputs = config.reporting_period.as_on
    if inputs != result.as_on and (config.fund_lines or config.reco_items):
        out.append(Check("inputs", "Receipts and reco inputs are for the as on date", NOTE,
                         f"They were last set as on {inputs:%d.%m.%Y}. A new receipt shows as a reco difference till it is added"))
    return out


# Accepted exceptions. Rows are only added, so the file is also the audit log.
FIELDS = ["check_id", "as_on", "value", "reason", "accepted_by", "accepted_at"]


def accept(path: Path, check: Check, as_on: date, reason: str, who: str) -> None:
    if not reason.strip() or not who.strip():
        raise ValueError("a reason and a name are needed")
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(FIELDS)
        w.writerow([check.id, as_on, check.value, reason.strip(), who.strip(), datetime.now().isoformat(timespec="seconds")])


def apply_accepted(checks: list[Check], path: Path, as_on: date) -> list[Check]:
    if not path.exists():
        return checks
    with open(path, encoding="utf-8", newline="") as f:
        rows = {(r["check_id"], r["as_on"], r["value"]): r for r in csv.DictReader(f)}
    out = []
    for c in checks:
        r = rows.get((c.id, str(as_on), c.value)) if c.status == FAIL else None
        out.append(replace(c, status=ACCEPTED, detail=f"{c.detail}. Accepted by {r['accepted_by']}: {r['reason']}") if r else c)
    return out
