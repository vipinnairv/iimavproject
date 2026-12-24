"""Engine rules on small made up data, so they run without the source files."""
from datetime import date

import pandas as pd
import pytest

from core.checks.tieouts import ACCEPTED, FAIL, NOTE, PASS, accept, apply_accepted, run_checks
from core.classify.lines import classify_lines
from core.config.loader import load_account_rules, load_settings
from core.config.schema import Config, Decision
from core.engine.run import compute
from core.ingest.trial_balance import TBFileError, read_tb, tb_date
from core.run_store import last_run, save_run

AS_ON = date(2026, 6, 30)
INTEREST = load_settings().interest_accounts


def head(project, code, budget, category="Travel"):
    return dict(project=project, head_code=code, head_label=code, category=category, fy_budget=budget, source="x")


def make(**more):
    return Config(**dict(
        projects=[dict(code="P", name="P", entity="FCRA", bank_charges="currency_gain"),
                  dict(code="M", name="M", entity="FCRA"), dict(code="S", name="S", entity="Non FCRA", bank_charges="management_fee")],
        budget_heads=[head("P", "TR", 1000), head("P", "OH", 100, "Overhead"), head("M", "TR", 800), head("M", "OH", 200, "Overhead"),
                      head("S", "TR", 500), head("S", "OH", 25, "Overhead")],
        cost_centre_map=[dict(cost_centre=f"{p} {h}", project=p, head_code=h) for p in "PMS" for h in ("TR", "OH")],
        overhead_rules=[dict(project="P", method="percent_of_direct", rate="0.15"), dict(project="M", method="budget_ratio"),
                        dict(project="S", method="percent_of_direct", rate="0.05")],
        interest_map=[dict(account_pattern=INTEREST, cost_centre="P TR", project="P", treatment="receipt_to_grant_at_year_end"),
                      dict(account_pattern=INTEREST, cost_centre="M TR", project="M", treatment="income_only")],
        grant_ledgers=[dict(project="P", grant_received_accounts=["Grant received from P - FC"],
                            capital_fund_accounts=["Non Recurring Expenditure Out of P - FC"], opening_balance=500, source="TB")],
        fund_lines=[dict(project="P", kind="head", head_code="TR", carry_forward=500, receipt=1000, source="x")],
        account_rules=load_account_rules(), settings=load_settings(), startup_list=[], reporting_period=dict(as_on=AS_ON)) | more)


def gl(*rows):
    """(account, net, cost centre, date, voucher, narration)"""
    out = []
    for i, r in enumerate(rows):
        account, net, cc, day, voucher, note = (*r, *("P TR", "2026-04-10", f"V{i}", "")[len(r) - 2:])
        out.append({"key": f"k{i}", "Account": account, "net": float(net), "Cost Center": cc, "Posting Date": pd.Timestamp(day),
                    "Voucher No": voucher, "Remarks": note, "Voucher Type": "Journal Entry", "Party": "",
                    "entity": "Non FCRA" if account.endswith("NFC") else "FCRA"})
    return pd.DataFrame(out)


def work(*rows, config=None, decisions=()):
    config = config or make()
    lines = classify_lines(gl(*rows), config, decisions)
    return lines, config, compute(lines, config, AS_ON)


def amount(result, project, code):
    return result.heads.set_index(["project", "head_code"]).loc[(project, code), "actual"]


def test_overhead_is_on_each_months_direct_cost_and_its_bills_are_not_added_again():
    _, _, r = work(("Travel - FC", 100), ("Travel - FC", 300, "P TR", "2026-06-02"), ("Rent - FC", 40, "P OH"))
    assert amount(r, "P", "OH") == pytest.approx(60)
    assert list(r.trend(["head_code"]).loc["OH"]) == pytest.approx([15, 0, 45, 60])


def test_budget_ratio_overhead():
    _, _, r = work(("Travel - FC", 80, "M TR"))
    assert amount(r, "M", "OH") == pytest.approx(80 * 200 / 800)


def test_management_fee_covers_the_bank_charges():
    _, _, r = work(("Travel - NFC", 200, "S TR"), ("Bank Charges - NFC", 7, "S TR"))
    assert amount(r, "S", "OH") == pytest.approx(10)
    assert r.recos["S"].available == 0


def test_interest_is_net_of_premature_closure_and_never_an_expense():
    _, _, r = work(("Interest on Term Deposit - kotak - FC", -90), ("Interest on Term Deposit - kotak - FC", 30, "P TR", "2026-05-01"),
                   ("Interest on Term Deposit - kotak - FC", -5, "Elsewhere"), ("TDS on Interest - FC", 9))
    assert r.interest.groupby("status")["amount"].sum().to_dict() == {"income": 60, "outside": 5}
    assert r.overview["actual"].sum() == 0 and r.recos["P"].available == 1560


def test_interest_that_is_not_part_of_the_grant_is_a_note_only():
    _, _, r = work(("Interest received on Saving A/C - SBI - FC", -40, "M TR"))
    assert list(r.interest["status"]) == ["note"] and r.recos["M"].available == 0


GRANT, CAPITAL = "Grant received from P - FC", "Non Recurring Expenditure Out of P - FC"
FULL = [("Travel - FC", 100), (GRANT, -1000, "P TR", "2026-04-01", "R1"),
        ("Computer - FC", 60, "P TR", "2026-05-01", "PI1"), (GRANT, 60, "P TR", "2026-05-01", "C1"), (CAPITAL, -60, "P TR", "2026-05-01", "C1"),
        ("Interest on Term Deposit - kotak - FC", -20, "P TR", "2026-05-01"),
        (GRANT, -8, "P TR", "2026-06-30", "J1", "Being Interest for Q1 (Apr-26 to Jun-26) Transferred to Grant ledger"),
        ("Bank Charges - FC", 3, "P TR", "2026-06-01", "B1"),
        ("Travel - FC", -50, "P TR", "2026-06-30", "X1", "Q1 Expense Reversal"), (GRANT, 50, "P TR", "2026-06-30", "X1")]


def test_reco_has_every_item_and_ties():
    _, _, r = work(*FULL)
    p = r.recos["P"]
    assert p.actual == pytest.approx(184)  # 160 and 15%
    assert p.available == pytest.approx(1500 + 28 - 3)
    assert p.books == pytest.approx(500 + 1000 - 60 + 8 - 50)
    assert [round(a) for _, a, _ in p.items] == [184, -60, -50, -20, 3]
    assert p.unreconciled == 0


def test_bank_charges_already_taken_in_the_receipt_are_not_taken_twice():
    fund = dict(project="P", kind="currency_gain", carry_forward=0, receipt=0, bank_charges_taken=3, source="x")
    base = dict(project="P", kind="head", head_code="TR", carry_forward=500, receipt=997, source="x")
    _, _, r = work(*FULL, config=make(fund_lines=[base, fund]))
    assert r.recos["P"].available == pytest.approx(1525) and r.recos["P"].unreconciled == 0


def test_manual_entry_counts_from_its_date():
    entry = dict(project="P", head_code="TR", amount=11, source="x")
    for day, want in (("2026-06-30", 11), ("2026-07-01", 0)):
        _, _, r = work(("Cash - FC Payable", 0), config=make(manual_entries=[entry | dict(booked_on=day)]))
        assert amount(r, "P", "TR") == want


def state(lines, config, result, **more):
    return {c.id: c for c in run_checks(lines, config, result, **more)}


def test_checks_catch_a_broken_reco_and_accepting_holds_for_that_amount_only(tmp_path):
    f = tmp_path / "a.csv"
    bad = state(*work(*FULL, (GRANT, -100)))["reco_P"]
    assert bad.status == FAIL and bad.value == "-100.0"
    with pytest.raises(ValueError):
        accept(f, bad, AS_ON, " ", "VN")
    accept(f, bad, AS_ON, "Receipt of June", "VN")
    assert apply_accepted([bad], f, AS_ON)[0].status == ACCEPTED
    worse = state(*work(*FULL, (GRANT, -200)))["reco_P"]
    assert apply_accepted([worse], f, AS_ON)[0].status == FAIL
    assert apply_accepted([bad], f, date(2026, 7, 31))[0].status == FAIL


def test_checks_catch_an_expense_that_reaches_no_head():
    lines, config, r = work(("Travel - FC", 100))
    r.heads["actual"] = 0.0
    assert state(lines, config, r)["gl_total"].status == FAIL
    assert state(lines, config, r)["views"].status == FAIL


def test_unclear_entry_and_missing_dump_stop_the_run():
    s = state(*work(("Travel - FC", 100, "Never seen")))
    assert s["unclear"].status == s["files"].status == s["balanced"].status == FAIL


def test_head_above_budget_is_flagged():
    c = state(*work(("Travel - FC", 1200)))["over_budget"]
    assert c.status == NOTE and list(c.table["head"]) == ["TR", "OH"]


def tb_file(path, closing):
    pd.DataFrame([{"Account": "Travel - FC", "Is Group": 0, "Opening (Dr)": 5, "Opening (Cr)": 0, "Closing (Dr)": closing,
                   "Closing (Cr)": 0}, {"Account": "All", "Is Group": 1}]).to_excel(path, index=False)
    return read_tb(path)


@pytest.mark.parametrize("closing, status", [(105, PASS), (106.5, FAIL)])
def test_gl_must_tie_to_the_trial_balance(tmp_path, closing, status):
    lines, config, r = work(("Travel - FC", 100), ("Travel - FC", 40, "P TR", "2026-06-20"))
    tb = tb_file(tmp_path / "tb.xlsx", closing)
    assert state(lines, config, r, tbs=[(tb, date(2026, 5, 31))])["tb_FCRA"].status == status


def test_trial_balance_date_is_in_the_file_name():
    assert tb_date("FCRA_Trial_Balance_As_on_31.10.2026.xlsx") == date(2026, 10, 31)
    with pytest.raises(TBFileError):
        tb_date("trial.xlsx")


def test_saved_run_shows_backdated_entries(tmp_path):
    lines, config, r = work(("Travel - FC", 100), ("Travel - FC", 40, "P TR", "2026-05-20"))
    with pytest.raises(ValueError, match="still to be fixed"):
        save_run(tmp_path, AS_ON, "VN", lines, r, run_checks(lines, config, r), config, {})
    assert last_run(tmp_path, AS_ON) is None
    folder = save_run(tmp_path, date(2026, 5, 31), "VN", lines, r, [], config, {"../gl.xlsx": b"x"})
    assert (folder / "inputs" / "gl.xlsx").read_bytes() == b"x"
    old, day = last_run(tmp_path, AS_ON)
    assert day == date(2026, 5, 31)
    now = pd.concat([lines.iloc[1:], lines.iloc[[1]].assign(key="late"),
                     lines.iloc[[1]].assign(key="june", **{"Posting Date": pd.Timestamp("2026-06-05")})])
    c = state(now, config, r, previous=old, previous_as_on=day)["backdated"]
    assert c.status == NOTE and c.detail == "1 new or edited, 1 no longer there"
