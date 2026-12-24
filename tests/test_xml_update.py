"""Bringing F&A's own workbook to a new date."""
import zipfile
from datetime import date
from io import BytesIO

import openpyxl
import pandas as pd
import pytest
import xlsxwriter

from core.engine.run import compute
from core.outputs.excel.validate import find_office
from core.outputs.excel.xml_update import UpdateError, copy_right, letters, move_columns, number, update_workbook, widen
from tests.conftest import GOLDEN
from tests.test_engine import make, work

ROWS = [("Travel - FC", 100, "P TR", "2026-04-10", "V1", ""), ("Travel - FC", 300, "P TR", "2026-06-10", "V2", "")]


def test_references_move_only_in_this_sheet():
    assert move_columns("SUM(C4:J4)+K4+$L$2+'MSDF 2.0'!K4+Trend!K4+LOG10(K1)", 11) == "SUM(C4:J4)+L4+$M$2+'MSDF 2.0'!K4+Trend!K4+LOG10(L1)"
    assert copy_right("J4*$A$1+Other!J4") == "K4*$A$1+Other!J4"
    assert widen("SUM(C4:J4)+SUM(C4:J5)", 3, 10) == "SUM(C4:K4)+SUM(C4:J5)"
    assert all(number(letters(n)) == n for n in (1, 26, 27, 702, 703))


def book(months=("Apr-26", "May-26"), projects="PMS", till="31.05.2026"):
    """A small workbook in the layout of the Catalyst one."""
    out = BytesIO()
    wb = xlsxwriter.Workbook(out, {"in_memory": True})
    t = wb.add_worksheet("Monthly Trend")
    r, last = 0, 1 + len(months)
    for p in projects:
        s = wb.add_worksheet(f"Sheet {p}")
        t.write(r, 0, p)
        t.write_row(r + 1, 0, ["Budget Head", "Total Budget FY", *months, f"Total Actual till {till}", "As per Project Sheet"])
        s.write(0, 0, f"Actual till {till}")
        for n, h in enumerate(("TR", "OH")):
            row = r + 2 + n
            s.write_row(n + 1, 0, [h, 1000])
            s.write_formula(n + 1, 2, "=5+6" if h == "TR" else "=ROUND(C2*15%,0)", None, 11 if h == "TR" else 2)
            t.write_formula(row, 0, f"='Sheet {p}'!A{n + 2}", None, h)
            t.write_formula(row, 1, f"='Sheet {p}'!B{n + 2}", None, 1000)
            for m in range(len(months)):
                if h == "TR":
                    t.write_number(row, 2 + m, 5)
                else:
                    t.write_formula(row, 2 + m, f"=ROUND({letters(3 + m)}{row}*15%,0)", None, 1)
            t.write_formula(row, last + 1, f"=SUM(C{row + 1}:{letters(last + 1)}{row + 1})", None, 5 * len(months))
            t.write_formula(row, last + 2, f"=N('Sheet {p}'!C{n + 2})", None, 11)
        r += 6
    wb.close()
    return out.getvalue()


needs_office = pytest.mark.skipif(not find_office(), reason="LibreOffice is not here")


@needs_office
def test_new_month_is_added_and_filled():
    _, config, result = work(*ROWS)
    new, report = update_workbook(book(), result, config)
    f = openpyxl.load_workbook(BytesIO(new))
    v = openpyxl.load_workbook(BytesIO(new), data_only=True)
    t, tv = f["Monthly Trend"], v["Monthly Trend"]
    assert report.months_added == ["Jun-26"] and report.before == "31.05.2026"
    assert [c.value for c in t[2]] == ["Budget Head", "Total Budget FY", "Apr-26", "May-26", "Jun-26", "Total Actual till 30.06.2026", "As per Project Sheet"]
    assert [t.cell(3, c).value for c in (3, 4, 5)] == [100, 0, 300] and t["F3"].value == "=SUM(C3:E3)" and tv["F3"].value == 400
    assert t["E4"].value == "=ROUND(E3*15%,0)" and tv["E4"].value == 45  # the formula stays a formula
    assert f["Sheet P"]["C2"].value == "=100+300" and v["Sheet P"]["C2"].value == 400 and f["Sheet P"]["A1"].value == "Actual till 30.06.2026"
    assert "xl/calcChain.xml" not in zipfile.ZipFile(BytesIO(new)).namelist()


@needs_office
def test_formula_that_does_not_agree_is_listed():
    config = make(overhead_rules=[dict(project="P", method="percent_of_direct", rate="0.5"), dict(project="M", method="budget_ratio"), dict(project="S", method="percent_of_direct", rate="0.05")])
    _, config, result = work(*ROWS, config=config)
    _, report = update_workbook(book(), result, config)
    assert [(x["sheet"], x["cell"], x["workbook"], x["app"]) for x in report.left] == [("Sheet P", "C3", 60, 200)]


@pytest.mark.parametrize("data, say", [(b"hello", "not an Excel"), (book(projects="PM"), "no table for S"), (book(months=("May-26",)), "has the months"),
                                       (book(months=("Apr-26", "May-26", "Jun-26", "Jul-26")), "has the months")])
def test_other_workbooks_are_refused(data, say):
    _, config, result = work(*ROWS)
    with pytest.raises(UpdateError, match=say):
        update_workbook(data, result, config)


def _catalyst():
    return next(p for p in GOLDEN.glob("Catalyst*.xlsx")).read_bytes()


@needs_office
def test_golden_same_month_changes_nothing_but_a_known_rounding(golden):
    config, _, lines = golden
    _, report = update_workbook(_catalyst(), compute(lines, config, date(2026, 11, 30)), config)
    assert not report.left and not report.months_added
    assert {(x["cell"], x["new"] - x["old"]) for x in report.changes} == {("F110", 5), ("H110", -5)}


@needs_office
def test_golden_next_month_goes_in(golden):
    config, _, lines = golden
    more = lines[(lines["Posting Date"].dt.month == 10) & (lines["action"] == "count")].copy()
    more["Posting Date"] += pd.Timedelta(days=61)
    more["key"] = "d" + more["key"]
    result = compute(pd.concat([lines, more], ignore_index=True), config, date(2026, 12, 31))
    new, report = update_workbook(_catalyst(), result, config)
    assert report.months_added == ["Dec-26"] and {x["sheet"] for x in report.left} <= {"IDEX - 2022"}
    old_names, names = (sorted(zipfile.ZipFile(BytesIO(x)).namelist()) for x in (_catalyst(), new))
    assert set(old_names) - set(names) <= {"xl/calcChain.xml"} and len([n for n in names if "pivot" in n]) == len([n for n in old_names if "pivot" in n])
