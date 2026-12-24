"""Pydantic models for every config table (ARCHITECTURE.md section 7.2)."""
import re
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Text = Annotated[str, Field(min_length=1)]
Amount = Annotated[Decimal, Field(ge=0)]


class Row(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Entity(StrEnum):
    FCRA = "FCRA"
    NON_FCRA = "Non FCRA"


class Category(StrEnum):
    MANPOWER = "Manpower"
    TRAVEL = "Travel"
    EVENTS = "Events and Programmes"
    EXPERTS = "Experts and Consultants"
    MARKETING = "Marketing and Content"
    IT = "IT and Infrastructure"
    RESEARCH = "Impact Measurement and Research"
    STARTUP_SUPPORT = "Startup Support"
    OVERHEAD = "Overhead"


class Treatment(StrEnum):
    EXPENSE = "expense"
    BALANCE_SHEET = "balance_sheet"
    INTEREST = "interest"
    GRANT_RECEIPT = "grant_receipt"
    EXCLUDE = "exclude"
    BANK_CHARGE = "bank_charge"  # never an expense, see Project.bank_charges


class Action(StrEnum):
    """What happens to a GL line in the Budget Vs Actual. These are the options shown beside an entry."""

    COUNT = "count"
    GRANT_RECEIVED = "grant_received"
    CURRENCY_GAIN = "currency_gain"
    MANAGEMENT_FEE = "management_fee"
    RECO_ONLY = "reco_only"
    LEAVE_OUT = "leave_out"
    RESET = "reset"  # takes back an earlier decision


ACTION_LABELS = {
    Action.COUNT: "Count as expense under a budget head",
    Action.GRANT_RECEIVED: "Reduce from Grant received",
    Action.CURRENCY_GAIN: "Reduce from Currency Gain",
    Action.MANAGEMENT_FEE: "Part of Overhead or Management Fees",
    Action.RECO_ONLY: "Show only in the grant reco",
    Action.LEAVE_OUT: "Leave out of all reports",
}


class OverheadMethod(StrEnum):
    PERCENT_OF_DIRECT = "percent_of_direct"
    BUDGET_RATIO = "budget_ratio"
    COST_CENTRE = "computed_from_cost_centre"


class InterestTreatment(StrEnum):
    TO_GRANT_AT_YEAR_END = "receipt_to_grant_at_year_end"
    INCOME_ONLY = "income_only"


def _check_order(start: date | None, end: date | None) -> None:
    if start and end and end < start:
        raise ValueError("end date is before start date")


class Project(Row):
    code: Text
    name: Text
    entity: Entity
    sheet_name: Text | None = None  # None when the workbook has no budget sheet
    start_date: date | None = None
    end_date: date | None = None
    sanction_amount: Amount | None = None
    donor: str | None = None
    manager_email: str | None = None
    active: bool = True
    bank_charges: Literal[Action.GRANT_RECEIVED, Action.CURRENCY_GAIN, Action.MANAGEMENT_FEE] = Action.GRANT_RECEIVED
    funds_as_per_books: bool = False  # the Overview shows the grant ledger balance as funds available
    one_line: bool = False  # report the project as one line, with the split by head and account below it

    @model_validator(mode="after")
    def _dates(self) -> Self:
        _check_order(self.start_date, self.end_date)
        return self


class BudgetHead(Row):
    project: Text
    head_code: Text
    head_label: str  # kept exactly as in the workbook, spaces included
    category: Category | None = None  # None means F&A has not confirmed it yet
    fy_budget: Amount  # total for the year, carry forward included, as in the Overview
    revised_budget: Amount | None = None
    source: Text  # workbook sheet and cell, since budgets are hardcoded inputs
    report_group: str | None = None


class CostCentreMap(Row):
    """A row with an account pattern is used before the general row of the same cost centre.
    No head means the project is known and the head is not, so F&A is asked."""

    cost_centre: Text
    account_pattern: str | None = None
    project: Text
    head_code: str | None = None
    valid_from: date | None = None
    valid_to: date | None = None

    @model_validator(mode="after")
    def _dates(self) -> Self:
        _check_order(self.valid_from, self.valid_to)
        return self

    def overlaps(self, other: "CostCentreMap") -> bool:
        return (self.valid_from or date.min) <= (other.valid_to or date.max) and (
            other.valid_from or date.min
        ) <= (self.valid_to or date.max)


class OutOfScope(Row):
    cost_centre: Text
    reason: Text


class ReviewHint(Row):
    """A suggestion shown to F&A. With a voucher number, that voucher is also sent for checking."""

    cost_centre: Text
    voucher_no: str | None = None
    account: str | None = None
    project: Text
    head_code: Text
    note: Text


class Decision(Row):
    """What F&A chose for one line (key), or for every line of a cost centre and account."""

    key: str | None = None
    cost_centre: str | None = None
    account: str | None = None
    action: Action
    project: str | None = None
    head_code: str | None = None
    reason: Text
    decided_by: Text
    decided_at: datetime

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if (self.key is None) == (self.cost_centre is None):
            raise ValueError("a decision is for one line or for a cost centre")
        if self.action not in (Action.LEAVE_OUT, Action.RESET) and not self.project:
            raise ValueError("choose a project")
        if (self.action is Action.COUNT) != bool(self.head_code):
            raise ValueError("a budget head is needed to count an expense, and for nothing else")
        return self


class AccountRule(Row):
    """One rule. Every pattern given must match, ignoring case."""

    name: Text
    treatment: Treatment
    account_pattern: str | None = None
    voucher_type_pattern: str | None = None
    remarks_pattern: str | None = None
    note: Text

    @field_validator("account_pattern", "voucher_type_pattern", "remarks_pattern")
    @classmethod
    def _regex(cls, v: str | None) -> str | None:
        if v is not None:
            if not v:
                raise ValueError("empty pattern matches every line")
            try:
                re.compile(v)
            except re.error as e:
                raise ValueError(f"bad pattern: {e}") from e
        return v

    @model_validator(mode="after")
    def _patterns(self) -> Self:
        by_voucher = self.voucher_type_pattern or self.remarks_pattern
        if self.treatment is Treatment.EXCLUDE:
            if not by_voucher:
                raise ValueError("an exclude rule needs a voucher type or remarks pattern")
        elif not self.account_pattern or by_voucher:
            raise ValueError("this treatment is set by account pattern only")
        return self

    def matches(self, account: str, voucher_type: str, remarks: str) -> bool:
        pairs = (
            (self.account_pattern, account),
            (self.voucher_type_pattern, voucher_type),
            (self.remarks_pattern, remarks),
        )
        return all(p is None or re.search(p, v or "", re.I) for p, v in pairs)


def classify(
    rules: list[AccountRule], account: str, voucher_type: str = "", remarks: str = ""
) -> tuple[Treatment, str | None]:
    """Return the treatment and the name of the rule that decided it.

    The account rules run first, in file order, and the first match wins. An account
    with no match is an expense. Exclude rules then drop expense lines only, so the
    grant ledger side of the same JV is still there for the reco.
    """
    result: tuple[Treatment, str | None] = (Treatment.EXPENSE, None)
    for r in rules:
        if r.treatment is not Treatment.EXCLUDE and r.matches(account, voucher_type, remarks):
            result = (r.treatment, r.name)
            break
    if result[0] is Treatment.EXPENSE:
        for r in rules:
            if r.treatment is Treatment.EXCLUDE and r.matches(account, voucher_type, remarks):
                return r.treatment, r.name
    return result


class OverheadRule(Row):
    project: Text
    method: OverheadMethod
    rate: Annotated[Decimal, Field(gt=0, lt=1)] | None = None  # 0.125 means 12.5%

    @model_validator(mode="after")
    def _rate(self) -> Self:
        if (self.method is OverheadMethod.PERCENT_OF_DIRECT) != (self.rate is not None):
            raise ValueError("a rate is needed for percent_of_direct and for no other method")
        return self


class InterestMap(Row):
    account_pattern: Text
    cost_centre: Text
    project: Text
    treatment: InterestTreatment


class GrantLedger(Row):
    project: Text
    grant_received_accounts: Annotated[list[Text], Field(min_length=1)]
    capital_fund_accounts: list[Text] = []
    opening_balance: Decimal  # at the start of the FY, credit is positive
    source: Text


class FundLine(Row):
    """Carry forward and receipts of the year, as in Receipt Vs Actual. Interest of the year comes from the GL."""

    project: Text
    kind: Literal["head", "currency_gain", "interest"]
    head_code: str | None = None
    carry_forward: Decimal
    receipt: Decimal
    bank_charges_taken: Amount = Decimal(0)  # bank charges the receipt figure is already net of
    source: Text

    @model_validator(mode="after")
    def _kind(self) -> Self:
        if (self.kind == "head") != bool(self.head_code):
            raise ValueError("a head line needs a head code, other lines have none")
        if self.kind == "interest" and self.receipt:
            raise ValueError("interest of the year is taken from the GL")
        return self


class RecoItem(Row):
    """A reconciling item that the GL cannot give. It is added to the difference, so it is signed."""

    project: Text
    label: Text
    amount: Decimal
    source: Text


class ManualEntry(Row):
    """An expense that is in the MIS but not in the GL."""

    project: Text
    head_code: Text
    booked_on: date
    amount: Decimal
    source: Text


class Settings(Row):
    interest_accounts: Text
    interest_moved_to_grant: Text  # narration of the JV that moves interest to the grant ledger
    reco_tolerance: Amount
    near_budget: float = 0.9  # flag a head above this use while months are left
    low_use: float = 0.3  # flag a head below this use when fewer than low_use_months are left
    low_use_months: float = 4
    spike_times: float = 2  # flag a month above this many times the average of the three months before it
    llm_model: str | None = None  # the LLM can be switched on for a run only when this is filled

    @field_validator("interest_accounts", "interest_moved_to_grant")
    @classmethod
    def _regex(cls, v: str) -> str:
        re.compile(v)
        return v


class Startup(Row):
    project: Text
    startup: Text
    nature: Text
    support_type: Text
    sanctioned: Amount
    tranche_1: Amount | None = None  # None when the split is not known
    tranche_2: Amount | None = None
    paid: Amount
    paid_in_fy: Amount
    pending: Amount
    voucher_refs: list[Text] = []
    remarks: str | None = None

    @model_validator(mode="after")
    def _ties(self) -> Self:
        if self.paid + self.pending != self.sanctioned:
            raise ValueError("paid and pending do not add up to sanctioned")
        if self.tranche_1 is not None and self.tranche_1 + (self.tranche_2 or 0) != self.paid:
            raise ValueError("tranches do not add up to paid")
        if self.paid_in_fy > self.paid:
            raise ValueError("paid in the year is more than total paid")
        return self


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


class ReportingPeriod(Row):
    as_on: date  # given by the user, never taken from the latest posting date

    @property
    def fy_start(self) -> date:
        return date(self.as_on.year - (self.as_on.month < 4), 4, 1)

    @property
    def fy(self) -> str:
        return f"{self.fy_start.year}-{(self.fy_start.year + 1) % 100:02d}"

    @property
    def month_labels(self) -> list[str]:
        names = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
        labels = []
        y, m = self.fy_start.year, 4
        while (y, m) <= (self.as_on.year, self.as_on.month):
            labels.append(f"{names[m - 1]}-{y % 100:02d}")
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        if (self.as_on + timedelta(days=1)).month == self.as_on.month:
            labels[-1] += f" (till {_ordinal(self.as_on.day)})"
        return labels


class Config(Row):
    projects: list[Project]
    budget_heads: list[BudgetHead]
    cost_centre_map: list[CostCentreMap]
    account_rules: list[AccountRule]
    overhead_rules: list[OverheadRule]
    startup_list: list[Startup]
    reporting_period: ReportingPeriod
    out_of_scope: list[OutOfScope] = []
    review_hints: list[ReviewHint] = []
    interest_map: list[InterestMap] = []
    grant_ledgers: list[GrantLedger] = []
    fund_lines: list[FundLine] = []
    reco_items: list[RecoItem] = []
    manual_entries: list[ManualEntry] = []
    settings: Settings

    @model_validator(mode="after")
    def _links(self) -> Self:
        errors = []

        def unique(what: str, keys: list) -> None:
            errors.extend(f"duplicate {what}: {k}" for k, n in Counter(keys).items() if n > 1)

        unique("project", [p.code for p in self.projects])
        unique("budget head", [(h.project, h.head_code) for h in self.budget_heads])
        unique("account rule", [r.name for r in self.account_rules])
        unique("overhead rule", [r.project for r in self.overhead_rules])
        unique("grant ledger", [g.project for g in self.grant_ledgers])
        unique("fund line", [(f.project, f.kind, f.head_code) for f in self.fund_lines])
        unique("interest cost centre", [(i.account_pattern, i.cost_centre) for i in self.interest_map])

        codes = {p.code for p in self.projects}
        for table in ("budget_heads", "cost_centre_map", "overhead_rules", "interest_map",
                      "grant_ledgers", "startup_list", "review_hints", "fund_lines", "reco_items",
                      "manual_entries"):
            errors.extend(f"{table}: unknown project {row.project}"
                          for row in getattr(self, table) if row.project not in codes)

        heads = {(h.project, h.head_code) for h in self.budget_heads}
        seen: dict[str, list[CostCentreMap]] = {}
        for m in self.cost_centre_map:
            if m.head_code and (m.project, m.head_code) not in heads:
                errors.append(f"cost_centre_map: unknown head {m.project} / {m.head_code}")
            if any(m.account_pattern == o.account_pattern and m.overlaps(o) for o in seen.get(m.cost_centre, [])):
                errors.append(f"cost centre mapped twice for the same dates: {m.cost_centre}")
            seen.setdefault(m.cost_centre, []).append(m)
        for table in ("review_hints", "fund_lines", "manual_entries"):
            errors.extend(f"{table}: unknown head {h.project} / {h.head_code}"
                          for h in getattr(self, table) if h.head_code and (h.project, h.head_code) not in heads)
        errors.extend(f"cost centre is mapped and out of scope: {o.cost_centre}"
                      for o in self.out_of_scope if o.cost_centre in seen)
        if errors:
            raise ValueError("; ".join(errors))
        return self
