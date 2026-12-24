import ast
from pathlib import Path

import pytest

from core.config.loader import load_account_rules
from core.config.schema import classify

ROOT = Path(__file__).resolve().parents[1]
RULES = load_account_rules()


@pytest.mark.parametrize("account, treatment, rule", [
    ("Provident Fund - NFC", "expense", "provident_fund_nfc"),
    ("Provident Fund Payable - NFC", "balance_sheet", "balance_sheet_pattern"),
    ("Corpus Fund - NFC", "balance_sheet", "balance_sheet_pattern"),
    ("NPS Employer Contribution - NFC", "balance_sheet", "nps_employer_contribution"),
    ("Grant received from BMGF 2 - FC", "balance_sheet", "balance_sheet_pattern"),
    ("Programme Expense - NFC", "expense", None),
    ("Bank Charges - FC", "bank_charge", "bank_charges"),
    ("Bank Service Charges - NFC", "bank_charge", "bank_charges"),
    ("Prepaid expenses - FC", "balance_sheet", "prepaid_expenses"),
    ("Computer & Printer - 1 - FC", "expense", None),
    ("Furniture and Fixtures - 1 - NFC", "expense", None),
])
def test_accounts(account, treatment, rule):
    assert classify(RULES, account, "Journal Entry") == (treatment, rule)


@pytest.mark.parametrize("voucher, remarks, rule", [
    ("Period Closing Voucher", "", "period_closing"),
    ("Journal Entry", "Being expense transfer to grant", "expense_transfer_or_reversal"),
    ("Journal Entry", "Expense Reversal FY 2026-27", "expense_transfer_or_reversal"),
    ("Journal Entry", "Capitalisation of laptop", "capitalisation"),
])
def test_excluded_expense_lines(voucher, remarks, rule):
    assert classify(RULES, "Programme Expense - NFC", voucher, remarks) == ("exclude", rule)


def test_grant_side_of_reversal_jv_is_kept_for_the_reco():
    got = classify(RULES, "Grant received from BMGF 2 - FC", "Journal Entry", "Expense Reversal")
    assert got[0] == "balance_sheet"


def test_rectification_jv_is_kept():
    assert classify(RULES, "Programme Expense - NFC", "Journal Entry", "Rectification")[0] == "expense"


def test_core_does_not_import_scripts():
    names = {p.stem for p in (ROOT / "scripts").glob("*.py")} | {"scripts"}
    for f in (ROOT / "core").rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            mods = [a.name for a in n.names] if isinstance(n, ast.Import) else (
                [n.module or ""] if isinstance(n, ast.ImportFrom) else [])
            assert not {m.split(".")[0] for m in mods} & names, f
