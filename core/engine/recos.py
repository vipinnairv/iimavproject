"""Funds available and the grant balance reco of each project (ARCHITECTURE.md 8.5)."""
from dataclasses import dataclass, field

import pandas as pd

from core.config.schema import Action, Config

RECEIPT_CHARGES = [Action.GRANT_RECEIVED, Action.CURRENCY_GAIN]


@dataclass
class Reco:
    project: str
    funds: list[tuple[str, float, float]]  # label, carry forward, receipt of the year
    actual: float
    books: float
    items: list[tuple[str, float, str]] = field(default_factory=list)  # label, amount, source

    @property
    def available(self) -> float:
        return sum(c + r for _, c, r in self.funds)

    @property
    def balance(self) -> float:
        return self.available - self.actual

    @property
    def difference(self) -> float:
        return self.balance - self.books

    @property
    def unreconciled(self) -> float:
        return round(self.difference + sum(a for _, a, _ in self.items), 2)


def books_balance(lines: pd.DataFrame, config: Config, project: str) -> float:
    """Opening balance and the movement of the year in the grant received ledger."""
    ledger = next((g for g in config.grant_ledgers if g.project == project), None)
    if ledger is None:
        return 0.0
    return float(ledger.opening_balance) - lines.loc[lines["Account"].isin(ledger.grant_received_accounts), "net"].sum()


def build_reco(lines: pd.DataFrame, interest: pd.DataFrame, config: Config, project: str, actual: float) -> Reco:
    labels = {h.head_code: h.head_label for h in config.budget_heads if h.project == project}
    names = {"currency_gain": "Currency Gain", "interest": "Interest"}
    fund_lines = [f for f in config.fund_lines if f.project == project]
    funds = [(labels.get(f.head_code) or names[f.kind], float(f.carry_forward), float(f.receipt)) for f in fund_lines]

    earned = interest[(interest["project"] == project) & interest["status"].isin(["income", "moved"])]
    if len(earned):
        funds.append(("Interest of the year as per GL", 0.0, earned["amount"].sum()))
    mine = lines[lines["project"] == project]
    charges = mine.loc[mine["action"].isin(RECEIPT_CHARGES), "net"].sum()
    if left := round(charges - sum(float(f.bank_charges_taken) for f in fund_lines), 2):
        funds.append(("Bank charges reduced from receipts", 0.0, -left))

    items = [("Expenses of the year, reversed against the grant at year end", actual, "Budget Vs Actual")]

    def add(label, amount, source):
        if round(amount, 2):
            items.append((label, float(amount), source))
    if ledger := next((g for g in config.grant_ledgers if g.project == project), None):
        grant = lines[lines["Account"].isin(ledger.grant_received_accounts)]
        capital_jv = lines.loc[lines["Account"].isin(ledger.capital_fund_accounts), "Voucher No"]
        capital = grant[grant["Voucher No"].isin(capital_jv)]
        add("Capital fund entry already booked in the grant ledger", -capital["net"].sum(), _vouchers(capital))
        back = mine[(mine["action"] == Action.RECO_ONLY) & mine["Voucher No"].isin(set(grant["Voucher No"]))]
        add("Expenses already reversed from the grant", back["net"].sum(), _vouchers(back))
    income = earned.loc[earned["status"] == "income", "amount"].sum()
    add("Interest still in income, goes to the grant at year end", -income, "GL interest accounts")
    add("Bank charges booked as expense, reduced from receipts above", charges, "GL bank charges")
    for i in config.reco_items:
        if i.project == project:
            add(i.label, i.amount, i.source)
    return Reco(project, funds, actual, round(books_balance(lines, config, project), 2), items)


def _vouchers(rows: pd.DataFrame) -> str:
    return ", ".join(dict.fromkeys(rows["Voucher No"]))
