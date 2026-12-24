"""The workbook: its formulas give the app's figures, and the validator catches a broken file."""
import re
import zipfile

import openpyxl
import pytest

from core.checks.tieouts import FAIL, Check, run_checks
from core.engine.run import compute
from core.outputs.excel.make import WorkbookError, make_workbook
from core.outputs.excel import make
from core.outputs.excel.formulas import own_values
from core.outputs.excel.validate import find_office, formula_errors, structure_problems, worked_out
from core.outputs.excel.writer import write_workbook
from tests.test_engine import FULL, work
from tests.test_golden import AS_ON as NOV

needs_office = pytest.mark.skipif(find_office() is None, reason="LibreOffice is not here")
BANNED = re.compile(r"[\u2013\u2014]|\b(leverage|delve|robust|seamless|elevate|crucial|streamline|landscape)\b", re.I)


@pytest.fixture
def small(tmp_path):
    lines, config, result = work(*FULL)
    path = tmp_path / "a.xlsx"
    expected = write_workbook(path, lines, config, result)
    return path, expected, (lines, config, result)


def test_file_structure_is_right(small):
    assert structure_problems(small[0]) == []


@needs_office
def test_formulas_give_the_figures_of_the_app(small):
    path, expected, _ = small
    values = worked_out(path)
    assert formula_errors(values) == []
    assert {k: values[k] for k in expected} == pytest.approx(expected, abs=0.01)
    assert any(v for v in expected.values())


@needs_office
def test_a_line_moved_in_gl_detail_moves_the_summary(small, tmp_path):
    book = openpyxl.load_workbook(small[0])
    ws = book["GL Detail FCRA"]
    row = next(r for r in range(5, ws.max_row + 1) if ws.cell(r, 5).value == "Travel - FC" and ws.cell(r, 10).value == "Expense")
    amount, ws.cell(row, 11).value = ws.cell(row, 9).value, "M"
    book.save(tmp_path / "b.xlsx")
    before, after = worked_out(small[0]), worked_out(tmp_path / "b.xlsx")
    total = next(c for (s, c) in before if s == "Overview" and before[s, c] == pytest.approx(184) and c.startswith("C"))
    assert before["Overview", total] - after["Overview", total] == pytest.approx(amount * 1.15)


def rewrite(path, name, change):
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    new = change(parts[name].decode())
    assert new != parts[name].decode()
    parts[name] = new.encode()
    with zipfile.ZipFile(path, "w") as z:
        for n, data in parts.items():
            z.writestr(n, data)


SHEET = "xl/worksheets/sheet1.xml"


@pytest.mark.parametrize("part, change, says", [
    (SHEET, lambda x: re.sub(r'(<c r="A4" )s="\d+"', r'\1s="9999"', x), "style that does not exist"),
    (SHEET, lambda x: x.replace('<row r="4"', '<row r="99"', 1), "out of order"),
    (SHEET, lambda x: re.sub(r'(<row r="4" )spans="[^"]+"', r'\1spans="1:1"', x), "row span"),
    (SHEET, lambda x: x.replace("<f>", '<f t="shared" si="7">', 1), "no range that covers it"),
    (SHEET, lambda x: x.replace("</sheetData>", '</sheetData><mergeCells><mergeCell ref="A1:C2"/><mergeCell ref="B2:D3"/></mergeCells>'), "overlap"),
    ("xl/sharedStrings.xml", lambda x: re.sub(r' count="\d+"', ' count="1"', x), "sharedStrings count"),
])
def test_validator_catches_a_broken_file(small, part, change, says):
    rewrite(small[0], part, change)
    assert any(says in p for p in structure_problems(small[0]))


def test_no_workbook_while_a_check_fails(small):
    with pytest.raises(WorkbookError, match="Reco"):
        make_workbook(*small[2], [Check("r", "Reco", FAIL, "x")])


@needs_office
def test_november_workbook(golden, tmp_path):
    config, _, lines = golden
    result = compute(lines, config, NOV)
    checks = run_checks(lines, config, result)
    data, notes = make_workbook(lines, config, result, checks)  # compares every head and month with the app
    assert notes == []
    (tmp_path / "n.xlsx").write_bytes(data)
    book = openpyxl.load_workbook(tmp_path / "n.xlsx", read_only=True, data_only=True)
    live = [r for r in book["Checks"].iter_rows(min_row=6, max_row=25, max_col=4, values_only=True)]
    assert len(live) == 20 and {r[3] for r in live} == {"Ties"}
    own = [c for ws in book.worksheets if not ws.title.startswith(("GL Detail", "Startup")) for r in ws.iter_rows(values_only=True)
           for c in r if isinstance(c, str)]
    assert [t for t in own if BANNED.search(t)] == []


@needs_office
def test_own_working_agrees_with_libreoffice_in_every_cell(small):
    want, got = worked_out(small[0]), own_values(small[0])
    assert want.keys() == got.keys() and len(want) > 50
    for k, v in want.items():
        assert (got[k] or 0) == (pytest.approx(v, abs=1e-6) if isinstance(v, (int, float)) else v or 0), k


def test_file_is_saved_with_its_figures_without_libreoffice(small, tmp_path, monkeypatch):
    _, expected, (lines, config, result) = small
    monkeypatch.setattr("core.outputs.excel.validate.find_office", lambda: None)
    data, say = make.make_workbook(lines, config, result, [])
    (tmp_path / "a.xlsx").write_bytes(data)
    saved = openpyxl.load_workbook(tmp_path / "a.xlsx", data_only=True)
    assert {k: saved[k[0]][k[1]].value for k in expected} == pytest.approx(expected, abs=0.01)
    assert "itself" in say[0]


@pytest.mark.parametrize("formula", ["=VLOOKUP(A1,A1:B2,2)", "=1/0", "=A1", '="x"+1'])
def test_own_working_stops_at_what_it_does_not_know(tmp_path, formula):
    book = openpyxl.Workbook()
    book.active["A1"] = formula
    book.save(tmp_path / "x.xlsx")
    assert own_values(tmp_path / "x.xlsx") is None
