import pandas as pd
import pytest
from pydantic import ValidationError

from core.classify.lines import actuals, classify_lines
from core.config.decisions import add_decisions, load_decisions
from core.config.loader import load_account_rules, load_settings
from core.config.schema import Action, Config, Decision
from core.ingest.erpnext_gl import GLFileError, read_gl

CONFIG = Config(
    projects=[dict(code="P", name="P", entity="FCRA", bank_charges="currency_gain"),
              dict(code="Q", name="Q", entity="FCRA")],
    budget_heads=[dict(project="P", head_code=h, head_label=h, fy_budget=1, source="x") for h in ("SUP", "ADMIN", "OH")],
    cost_centre_map=[
        dict(cost_centre="CC", account_pattern="^Financial Assistance", project="P", head_code="SUP"),
        dict(cost_centre="CC", account_pattern="^Overheads Expense", project="P", head_code="OH"),
        dict(cost_centre="CC", project="P", head_code="ADMIN"),
        dict(cost_centre="Parent", project="P"), dict(cost_centre="Q main", project="Q")],
    out_of_scope=[dict(cost_centre="Other", reason="Project not in the workbook")],
    review_hints=[dict(cost_centre="CC", voucher_no="V9", project="P", head_code="SUP", note="Listed elsewhere")],
    account_rules=load_account_rules(), settings=load_settings(), overhead_rules=[], startup_list=[], reporting_period=dict(as_on="2026-11-30"))


def line(account="Manpower Expense - FC", net=100, cc="CC", voucher="V1", kind="Purchase Invoice", remarks="", key="k1"):
    return {"key": key, "Account": account, "Voucher Type": kind, "Voucher No": voucher, "Cost Center": cc,
            "Remarks": remarks, "net": net, "Posting Date": pd.Timestamp("2026-06-30")}


def run(*lines, decisions=()):
    return classify_lines(pd.DataFrame(lines), CONFIG, decisions)


def choice(action="count", project="P", head="SUP", **who):
    return Decision(action=action, project=project, head_code=head, reason="r", decided_by="VN",
                    decided_at="2026-12-24T10:00:00", **(who or {"key": "k1"}))


@pytest.mark.parametrize("change, status, action, head", [
    (dict(account="Financial Assistance - FC"), "clear", "count", "SUP"),
    (dict(account="Overheads Expense - FC"), "clear", "count", "OH"),
    (dict(), "clear", "count", "ADMIN"),
    (dict(account="Computer & Printer - 1 - FC"), "clear", "count", "ADMIN"),
    (dict(account="Bank Charges - FC"), "clear", "currency_gain", None),
    (dict(account="Bank Charges - FC", cc="Q main"), "clear", "grant_received", None),
    (dict(account="Prepaid expenses - FC"), "balance", None, None),
    (dict(cc="Other"), "outside", None, None),
    (dict(cc="Never seen"), "check", None, None),
    (dict(cc=""), "check", None, None),
    (dict(cc="Parent"), "check", None, None),
    (dict(cc="Parent", net=0), "clear", "leave_out", None),
    (dict(voucher="V9"), "check", None, None),
])
def test_where_a_line_goes(change, status, action, head):
    r = run(line(**change)).iloc[0]
    assert (r["status"], r["action"], r["head_code"]) == (status, action, head)


def test_reversal_against_the_grant_is_asked_and_not_counted():
    out = run(line(net=-100, kind="Journal Entry", remarks="Q1 Expense Reverse"),
              line(account="Grant received from P - FC", kind="Journal Entry", key="k2"))
    assert list(out["status"]) == ["check", "balance"]
    assert out.iloc[0]["hint_action"] == Action.RECO_ONLY and actuals(out).empty


def test_ordinary_refund_is_not_asked():
    assert run(line(net=-100)).iloc[0]["status"] == "clear"


def test_decision_for_one_line_wins_over_one_for_the_cost_centre():
    both = [choice(cost_centre="Never seen"), choice("leave_out", None, None)]
    out = run(line(cc="Never seen"), line(cc="Never seen", key="k2"), decisions=both)
    assert list(out["action"]) == ["leave_out", "count"]


def test_cost_centre_decision_brings_in_an_outside_project_but_not_its_payables():
    out = run(line(cc="Other"), line(account="TDS Payable - FC", cc="Other", key="k2"),
              decisions=[choice(cost_centre="Other")])
    assert list(out["status"]) == ["decided", "balance"]


def test_later_decision_replaces_and_reset_takes_back():
    assert run(line(), decisions=[choice(), choice("reco_only", "P", None)]).iloc[0]["action"] == "reco_only"
    assert run(line(), decisions=[choice(), choice("reset", None, None)]).iloc[0]["status"] == "clear"


@pytest.mark.parametrize("bad", [dict(head=None), dict(action="grant_received"), dict(project=None),
                                 dict(key="k", cost_centre="c")])
def test_incomplete_decision_is_refused(bad):
    with pytest.raises(ValidationError):
        choice(**bad)


def test_decisions_are_kept_in_a_file(tmp_path):
    f = tmp_path / "runs" / "decisions.csv"
    assert load_decisions(f) == []
    add_decisions(f, [choice()])
    add_decisions(f, [choice(cost_centre="CC", account="A")])
    assert load_decisions(f) == [choice(), choice(cost_centre="CC", account="A")]


def test_read_gl(tmp_path):
    row = {"Posting Date": "2026-04-01", "Account": "Travel - NFC", "Debit (INR)": 5, "Credit (INR)": None,
           "Voucher Type": "JV", "Voucher No": "1", "Cost Center": "C", "Party": None, "Remarks": None}
    rows = [row, row, row | {"Posting Date": None, "Account": "Total"}]
    pd.DataFrame(rows).to_excel(tmp_path / "gl.xlsx", index=False)
    df = read_gl(tmp_path / "gl.xlsx")
    assert len(df) == 2 and df["key"].is_unique and set(df["entity"]) == {"Non FCRA"}
    assert list(df["key"]) == list(read_gl(tmp_path / "gl.xlsx")["key"])
    pd.DataFrame([{"A": 1}]).to_excel(tmp_path / "bad.xlsx", index=False)
    with pytest.raises(GLFileError, match="missing"):
        read_gl(tmp_path / "bad.xlsx")
