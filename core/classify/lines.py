"""Decide where every GL line goes, and say so when the rules cannot decide.

status is one of
    clear    the rules decided
    decided  F&A decided
    check    not clear. The line is in no total till F&A picks an option
    outside  the cost centre is not in the Budget Vs Actual
    balance  balance sheet line, used for the recos only
"""
import re

import pandas as pd

from core.config.schema import Action, Config, CostCentreMap, Decision, Treatment, classify

COLUMNS = ["status", "action", "project", "head_code", "why", "hint_action", "hint_project", "hint_head"]


def _row(status, action=None, project=None, head=None, why="", hint=(None, None, None)):
    return (status, action, project, head, why, *hint)


def _mapped(rows: list[CostCentreMap], account: str, day) -> CostCentreMap | None:
    """The row with an account pattern comes first, then the general one."""
    live = [m for m in rows if (not m.valid_from or m.valid_from <= day) and (not m.valid_to or day <= m.valid_to)]
    special = (m for m in live if m.account_pattern and re.search(m.account_pattern, account, re.I))
    return next(special, None) or next((m for m in live if not m.account_pattern), None)


def classify_lines(df: pd.DataFrame, config: Config, decisions: list[Decision] = ()) -> pd.DataFrame:
    projects = {p.code: p for p in config.projects}
    outside = {o.cost_centre: o.reason for o in config.out_of_scope}
    by_cc: dict[str, list[CostCentreMap]] = {}
    for m in config.cost_centre_map:
        by_cc.setdefault(m.cost_centre, []).append(m)
    # Later decisions replace earlier ones, and a reset leaves the line to the rules again.
    chosen = {(d.key, d.cost_centre, d.account): d for d in decisions}
    chosen = {k: d for k, d in chosen.items() if d.action is not Action.RESET}
    grant_vouchers = set(df.loc[df["Account"].str.match("Grant received", case=False), "Voucher No"])

    def place(key, account, voucher_type, voucher, cc, remarks, net, day):
        treatment, rule = classify(config.account_rules, account, voucher_type, remarks)
        d = (chosen.get((key, None, None)) or chosen.get((None, cc, account)) or chosen.get((None, cc, None)))
        balance = treatment not in (Treatment.EXPENSE, Treatment.EXCLUDE, Treatment.BANK_CHARGE)
        # A choice for a whole cost centre must not pull its bank and payable lines into expenses.
        if d and (d.key or not balance):
            return _row("decided", d.action, d.project, d.head_code, d.reason)
        if balance:
            return _row("balance", why=rule)
        if cc in outside:
            return _row("outside", why=outside[cc])
        if treatment is Treatment.EXCLUDE:
            m = _mapped(by_cc.get(cc, []), account, day)
            return _row("clear", Action.RECO_ONLY, m and m.project, why=rule)
        m = _mapped(by_cc.get(cc, []), account, day)
        if m is None:
            if net == 0:
                return _row("clear", Action.LEAVE_OUT, why="Nil amount")
            return _row("check", why="No cost centre on this entry" if not cc else "New cost centre")
        if treatment is Treatment.BANK_CHARGE:
            return _row("clear", projects[m.project].bank_charges, m.project, why=rule)
        if voucher_type == "Journal Entry" and net < 0 and voucher in grant_vouchers:
            return _row("check", why="Looks like a reversal against the grant, but the narration is not in the rules",
                        hint=(Action.RECO_ONLY, m.project, None))
        hints = [h for h in config.review_hints if h.cost_centre == cc and h.account in (None, account)
                 and h.voucher_no in (None, voucher)]
        for h in hints:
            if h.voucher_no is None and m.head_code:
                continue  # a cost centre hint is only for one that has no head
            if h.head_code != m.head_code:
                return _row("check", why=h.note, hint=(Action.COUNT, h.project, h.head_code))
        if not m.head_code:
            if net == 0:
                return _row("clear", Action.LEAVE_OUT, m.project, why="Nil amount")
            return _row("check", why="Budget head not clear for this cost centre", hint=(None, m.project, None))
        return _row("clear", Action.COUNT, m.project, m.head_code, "Cost centre map")

    cols = ("key", "Account", "Voucher Type", "Voucher No", "Cost Center", "Remarks", "net")
    placed = [place(*x) for x in zip(*(df[c] for c in cols), df["Posting Date"].dt.date)]
    out = df.copy()
    out[COLUMNS] = pd.DataFrame(placed, columns=COLUMNS, index=df.index, dtype=object)
    return out


def actuals(lines: pd.DataFrame, by: tuple[str, ...] = ("project", "head_code")) -> pd.DataFrame:
    """Counted expenses. Heads that are computed (overhead) still show the GL amount here."""
    counted = lines[lines["action"] == Action.COUNT]
    return counted.groupby(list(by), as_index=False)["net"].sum().round(2)
