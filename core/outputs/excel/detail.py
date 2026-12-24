"""The GL Detail sheets. Every summary in the workbook is a SUMIFS on them.

The Used as column says what a line does. Change Used as, Project or Budget head there and the summaries follow.
"""
import pandas as pd

from core.config.schema import Action, Config
from core.engine.actuals import overhead_heads, overhead_rate
from core.engine.interest import grant_accounts, interest_lines

EXPENSE, COVERED = "Expense", "Covered by computed overhead"
GRANT, CAPITAL, GRANT_INTEREST = "Grant ledger", "Grant ledger, capital fund", "Grant ledger, interest"
INCOME, NOTE_ONLY, ELSEWHERE = "Interest in income", "Interest, not part of grant", "Interest of other cost centres"
CHARGE, REVERSED, RECO = "Bank charge", "Expense reversed from grant", "Only in the reco"
OUT, OUTSIDE, CHECK = "Left out", "Outside the workbook", "To check"
MANUAL = "Manual entry"
COLUMNS = ["Posting Date", "Month", "Voucher No", "Voucher Type", "Account", "Cost Centre", "Party", "Narration", "Amount",
           "Used as", "Project", "Budget head", "Why"]


def head_names(config: Config) -> dict[tuple[str, str], str]:
    """Head labels as shown in the workbook. SUMIFS matches on them, so they must differ within a project."""
    out = {(h.project, h.head_code): h.head_label.strip() for h in config.budget_heads}
    seen = [(p, label.lower()) for (p, _), label in out.items()]
    if len(set(seen)) != len(seen):
        raise ValueError("two heads of one project have the same name")
    return out


def detail_lines(lines: pd.DataFrame, config: Config, as_on) -> dict[str, pd.DataFrame]:
    """{entity: rows}. Balance sheet lines that no summary uses are not listed."""
    over, heads = overhead_heads(config), head_names(config)
    names = {p.code: p.name for p in config.projects}
    computed = {p.code for p in config.projects if overhead_rate(config, p.code) is not None}
    interest = interest_lines(lines, config)
    kind = {"income": INCOME, "moved": GRANT_INTEREST, "note": NOTE_ONLY, "outside": ELSEWHERE}
    earned = {i: (kind[s], p) for i, s, p in zip(interest.index, interest["status"], interest["project"])}
    ledgers = grant_accounts(config)
    capital = {}
    for g in config.grant_ledgers:
        rows = lines[lines["Account"].isin(g.capital_fund_accounts)]
        capital[g.project] = set(rows["Voucher No"])
    in_grant = {p: set() for p in names}
    for account, voucher in zip(lines["Account"], lines["Voucher No"]):
        if account in ledgers:
            in_grant[ledgers[account]].add(voucher)

    def use(i, status, action, project, head, account, voucher):
        if i in earned:
            return *earned[i], None
        if account in ledgers:
            p = ledgers[account]
            return (CAPITAL if voucher in capital[p] else GRANT), p, None
        if status == "check":
            return CHECK, project, None
        if status == "outside":
            return OUTSIDE, None, None
        if action in (Action.COUNT, Action.MANAGEMENT_FEE):
            head = head if action == Action.COUNT else over.get(project)
            return (COVERED if head == over.get(project) and project in computed else EXPENSE), project, head
        if action in (Action.GRANT_RECEIVED, Action.CURRENCY_GAIN):
            return CHARGE, project, None
        if action == Action.RECO_ONLY:
            return (REVERSED if voucher in in_grant.get(project, ()) else RECO), project, None
        if action == Action.LEAVE_OUT:
            return OUT, project, None
        return None, None, None

    cols = ("status", "action", "project", "head_code", "Account", "Voucher No")
    placed = [use(i, *x) for i, x in zip(lines.index, zip(*(lines[c] for c in cols)))]
    out = pd.DataFrame({
        "Posting Date": lines["Posting Date"], "Month": lines["Posting Date"].dt.to_period("M").dt.to_timestamp(),
        "Voucher No": lines["Voucher No"], "Voucher Type": lines["Voucher Type"], "Account": lines["Account"],
        "Cost Centre": lines["Cost Center"], "Party": lines["Party"], "Narration": lines["Remarks"].str.replace("\n", " ").str[:250],
        "Amount": lines["net"], "Used as": [p[0] for p in placed], "Project": [names.get(p[1], "") for p in placed],
        "Budget head": [heads.get((p[1], p[2]), "") for p in placed], "Why": lines["why"].fillna(""), "entity": lines["entity"]})
    entity = {p.code: p.entity.value for p in config.projects}
    manual = pd.DataFrame([{
        "Posting Date": pd.Timestamp(m.booked_on), "Month": pd.Timestamp(m.booked_on).replace(day=1), "Voucher No": "", "Voucher Type": MANUAL,
        "Account": "", "Cost Centre": "", "Party": "", "Narration": m.source, "Amount": float(m.amount), "Used as": EXPENSE,
        "Project": names[m.project], "Budget head": heads[m.project, m.head_code], "Why": "Not in the GL", "entity": entity[m.project]}
        for m in config.manual_entries if m.booked_on <= as_on], columns=[*COLUMNS, "entity"])
    out = out[out["Used as"].notna()]
    out = pd.concat([out, manual], ignore_index=True) if len(manual) else out
    out = out.sort_values(["Posting Date", "Voucher No"], kind="stable")
    return {e: out.loc[out["entity"] == e, COLUMNS] for e in ("FCRA", "Non FCRA")}
