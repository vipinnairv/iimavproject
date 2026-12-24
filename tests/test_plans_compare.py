"""Spend plans that come back, and what changed between two saved runs. Made up data."""
from datetime import date
from io import BytesIO

import openpyxl
import pytest
from pptx import Presentation

from core.compare import compare_runs, list_runs
from core.config.schema import Decision
from core.insights.metrics import insights
from core.insights.narrative import fixed_notes
from core.outputs.packs import write_plan
from core.outputs.ppt.builder import management_deck
from core.plans import PlanError, load_plans, plan_gaps, read_plan, save_plan
from core.run_store import save_run
from tests.test_engine import make, work

ROWS = [("Travel - FC", 100, "P TR", "2026-04-10", "V1", ""), ("Travel - FC", 300, "P TR", "2026-06-10", "V2", ""), ("Travel - FC", 80, "M TR", "2026-05-10", "V3", "")]


@pytest.fixture
def filled(tmp_path):
    """The plan file of P with an amount in the first two months of its direct head."""
    _, config, result = work(*ROWS)
    i = insights(result, config)
    write_plan(tmp_path / "p.xlsx", i, config, "P")

    def fill(*amounts, change=None):
        wb = openpyxl.load_workbook(tmp_path / "p.xlsx")
        ws = wb["Spend Plan"]
        for n, v in enumerate([*amounts, *[0] * 9][:9]):  # the cells come filled at the present rate
            ws.cell(7, 5 + n).value = v
        if change:
            change(ws)
        out = BytesIO()
        wb.save(out)
        return out.getvalue()
    return i, config, fill


def test_plan_is_read_and_overhead_is_worked_out_again(filled):
    i, config, fill = filled
    p = read_plan(fill(100, 200), i, config)
    assert (p["project"], p["as_on"]) == ("P", "2026-06-30")
    assert p["plan"]["TR"][:3] == [100, 200, 0] and p["plan"]["OH"][:3] == [15, 30, 0]


def test_gap_is_plan_less_run_rate(filled, tmp_path):
    i, config, fill = filled
    data = fill(100, 200)
    save_plan(tmp_path, read_plan(data, i, config), data, "Tester")
    gaps = {g["project"]: g for g in plan_gaps(load_plans(tmp_path, i.as_on), i)}
    p = i.projects.set_index("project").loc["P"]
    assert gaps["P"]["planned"] == 345 and gaps["P"]["gap"] == pytest.approx(345 - (p["expected"] - p["actual"]))
    assert gaps["P"]["unspent"] == pytest.approx(p["balance"] - 345) and gaps["M"]["planned"] is None
    assert len(list((tmp_path / "plans" / "2026-06-30").glob("P *.xlsx"))) == 1


@pytest.mark.parametrize("amounts, change, say", [
    ((-5,), None, "nil or more"),
    (("soon",), None, "nil or more"),
    ((), lambda ws: ws.__setitem__("A1", "Other"), "not in the app"),
    ((), lambda ws: ws.__setitem__("A2", "Spend plan from 31.05.2026 to 31.03.2027. Amounts in INR"), "31.05.2026"),
    ((), lambda ws: ws.delete_cols(5), "columns of the plan"),
    ((), lambda ws: ws.delete_rows(7), "is missing"),
])
def test_wrong_plan_is_refused_with_the_reason(filled, amounts, change, say):
    i, config, fill = filled
    with pytest.raises(PlanError, match=say):
        read_plan(fill(*amounts, change=change), i, config)


def test_other_files_are_refused(filled):
    i, config, _ = filled
    with pytest.raises(PlanError, match="not a spend plan"):
        read_plan(b"hello", i, config)


def _save(root, rows, as_on=None, **kw):
    lines, config, result = work(*rows, **kw)
    result.as_on = as_on or result.as_on
    return save_run(root, result.as_on, "Tester", lines, result, [], config, {"a.xlsx": b"1"}, {}), config


def test_compare_gives_the_reason_of_every_change(tmp_path):
    a, config = _save(tmp_path, ROWS, date(2026, 5, 31))
    b, _ = _save(tmp_path, [ROWS[0], ("Travel - FC", 330, "P TR", "2026-06-10", "V2", ""), ROWS[2], ("Travel - FC", 50, "M TR", "2026-04-20", "V9", "")],
                 decisions=[Decision(key="k2", action="count", project="P", head_code="TR", reason="x", decided_by="t", decided_at="2026-12-24T00:00:00")])
    d = compare_runs(a, b, config)
    rows = {(r["project"], r["head"]): r for r in d["rows"]}
    assert rows["M", "TR"]["backdated"] == 50 and rows["M", "TR"]["moved"] == -80
    assert rows["P", "TR"]["moved"] == 110  # 30 more on the same key and 80 that came from M
    for r in d["rows"]:
        assert r["change"] == pytest.approx(sum(r[k] for k in d["reasons"]), abs=1)
    assert d["total"]["after"] - d["total"]["before"] == pytest.approx(sum(r["change"] for r in d["rows"]))
    assert rows["P", "OH"]["computed"] == pytest.approx(rows["P", "OH"]["change"])


def test_later_entries_are_told_apart_from_backdated_ones(tmp_path):
    a, config = _save(tmp_path, ROWS[:1], date(2026, 5, 31))
    b, _ = _save(tmp_path, ROWS)
    r = {(r["project"], r["head"]): r for r in compare_runs(a, b, config)["rows"]}
    assert r["P", "TR"]["later"] == 300 and r["M", "TR"]["backdated"] == 80
    assert [x["as_on"] for x in list_runs(tmp_path)] == ["2026-06-30", "2026-05-31"]


def test_deck_shows_plans_only_when_there_are_some(filled, tmp_path):
    i, config, fill = filled
    result = work(*ROWS)[2]
    data = fill(100, 200)
    save_plan(tmp_path, read_plan(data, i, config), data, "Tester")

    def words(gaps):
        deck = Presentation(BytesIO(management_deck(i, result, fixed_notes(i, config, []), gaps)))
        return " ".join(c.text for s in deck.slides for x in s.shapes if x.has_table for row in x.table.rows for c in row.cells)
    assert "Plan till 31 March" not in words(None)
    assert "Plan till 31 March" in words(plan_gaps(load_plans(tmp_path, i.as_on), i)) and "Not received" in words(plan_gaps(load_plans(tmp_path, i.as_on), i))
