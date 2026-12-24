"""Checks config_seed/ against the workbook and the GL dumps.

The source files stay off git. Set BVA_GOLDEN_DIR to their folder, or keep them in
tests/golden/, and run scripts/seed_from_workbook.py first.
"""
import csv
import os
import zipfile
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import openpyxl
import pandas as pd
import pytest

from core.classify.lines import actuals, classify_lines
from core.config.loader import SEED, load_config
from core.config.schema import Decision
from scripts.seed_from_workbook import (PROJECTS, Book, Head, golden_files, load_gl, map_cost_centres, read_heads,
                                        strip_calculated_items)

GOLDEN = Path(os.environ.get("BVA_GOLDEN_DIR", Path(__file__).parent / "golden"))
needs_files = pytest.mark.skipif(
    not any(GOLDEN.glob("*.xlsx")) or not (SEED / "projects.yaml").exists(),
    reason="source files or built config not here")


def exact(v) -> Decimal:
    return round(Decimal(str(v)), 6)  # past this Excel holds float noise only


@pytest.fixture(scope="module")
def config():
    return load_config()


@pytest.fixture(scope="module")
def sheets():
    wb = openpyxl.load_workbook(golden_files(GOLDEN)[0], read_only=True, data_only=True)

    def rows(name, last):
        return [[c.value for c in r] for r in wb[name].iter_rows(max_row=last, max_col=12)]
    return {n: rows(n, 170) for n in ("Combined Overview", "FCRA Monthly Trend", "Monthly Trend", "Start up Support")}


@pytest.fixture(scope="module")
def dumps():
    return {e: load_gl(p) for e, p in golden_files(GOLDEN)[1].items()}


def heads_in(rows) -> dict:
    """{project: {head label: budget}} read from the saved values of a trend sheet."""
    out = {}
    for i, row in enumerate(rows[:-1]):
        if rows[i + 1][0] == "Budget Head" and row[0] in PROJECTS:
            block = out[row[0]] = {}
            for r in rows[i + 2:]:
                if r[0] == "Total":
                    break
                if r[0] != "Total Direct Cost":
                    block[r[0]] = exact(r[1])
    return out


@needs_files
def test_budget_of_every_project_and_head_matches_the_workbook(config, sheets):
    want = heads_in(sheets["Monthly Trend"]) | heads_in(sheets["FCRA Monthly Trend"])
    names = {p.code: p.name for p in config.projects}
    got = defaultdict(dict)
    for h in config.budget_heads:
        got[names[h.project]][h.head_label] = h.fy_budget
    assert set(want) == set(PROJECTS)
    assert dict(got) == want


@needs_files
def test_project_totals_match_the_overview(config, sheets):
    want = {r[1]: r[3] for r in sheets["Combined Overview"][6:22] if r[1] in PROJECTS}
    for p in config.projects:
        if p.name in want:
            total = sum(h.fy_budget for h in config.budget_heads if h.project == p.code)
            assert total == pytest.approx(exact(want[p.name]), abs=Decimal("0.00001")), p.name


@needs_files
def test_category_totals_match_the_overview(config, sheets):
    want = {r[1].removesuffix(" and Management Fees"): r[3] for r in sheets["Combined Overview"][32:41]}
    got = defaultdict(Decimal)
    for h in config.budget_heads:
        got[h.category.value] += h.fy_budget
    assert set(got) == set(want)
    for k, v in want.items():
        assert got[k] == pytest.approx(exact(v), abs=Decimal("0.00001")), k


@needs_files
def test_startups_match_the_startup_sheet(config, sheets):
    total = next(r for r in sheets["Start up Support"][17:] if r[1] == "Total")
    rows = config.startup_list
    assert [sum(getattr(s, k) for s in rows) for k in ("sanctioned", "paid", "pending", "paid_in_fy")] == [
        total[5], total[8], total[9], total[10]]


@needs_files
def test_every_cost_centre_is_mapped_or_listed(config, dumps):
    in_gl = {cc for d in dumps.values() for cc in set(d["Cost Center"]) - {""}}
    with open(SEED / "unmapped_cost_centres.csv", encoding="utf-8", newline="") as f:
        listed = {r["cost_centre"] for r in csv.DictReader(f)}
    with_head = {m.cost_centre for m in config.cost_centre_map if m.head_code}
    assert listed | with_head == in_gl
    assert not listed & with_head


@needs_files
def test_actuals_match_the_workbook_once_the_suggestions_are_accepted(config, dumps):
    """Every head that is not computed, to the rupee. Overhead heads are computed in Phase 1."""
    df = pd.concat(dumps.values(), ignore_index=True)
    assert df["key"].is_unique
    first = classify_lines(df, config)
    asked = first[first["status"] == "check"]
    assert len(asked) and asked["hint_action"].notna().all()
    yes = [Decision(key=r.key, action=r.hint_action, project=r.hint_project, head_code=r.hint_head,
                    reason="test", decided_by="test", decided_at="2026-12-24T10:00:00") for r in asked.itertuples()]
    done = classify_lines(df, config, yes)
    assert not (done["status"] == "check").any()
    got = {(r.project, r.head_code): r.net for r in actuals(done).itertuples()}
    book = Book(golden_files(GOLDEN)[0])
    computed = {(h.project, h.head_code) for h in config.budget_heads if h.category.value == "Overhead"}
    for p in config.projects:
        if p.active:
            categories = {}
            for h in read_heads(book, p.model_dump(), categories):
                if (p.code, h.code) not in computed:
                    assert got.get((p.code, h.code), 0) == pytest.approx(h.actual, abs=1), (p.code, h.code)


@needs_files
def test_expense_lines_without_a_cost_centre(dumps):
    assert not any(((d["Cost Center"] == "") & d["expense"]).any() for d in dumps.values())


def test_mapping_does_not_guess():
    heads = {"MSDF2": [Head("A", "Travel", Decimal(1), 100, "", "x", None),
                       Head("B", "Events", Decimal(1), 200, "", "x", None),
                       Head("C", "Other", Decimal(1), 200, "", "x", None)]}
    projects = [dict(code="MSDF2", name="MSDF 2")]

    def result(cc, total):
        gl = pd.DataFrame([{"Cost Center": cc, "net": total, "expense": True, "bank_charge": False}])
        m, u = map_cost_centres(gl, "FCRA", projects, heads)
        return u[0]["reason"] if u else m[0]["head_code"]
    assert result("MSDF 2: Travel - FC", 55) == "A"                 # same name
    assert result("MSDF 2: Trips - FC", 100) == "A"                 # total ties
    assert result("MSDF 2: Trips - FC", 55) == "Head not clear"     # looks alike only
    assert result("MSDF 2: Trips - FC", 200) == "Head not clear"    # ties to two heads
    assert result("MSDF 2: Events - FC", 100) == "Head not clear"   # name and total disagree
    assert result("MSDF 25: Travel - FC", 100) == "Project not in the workbook"


def test_strip_calculated_items_leaves_the_original_alone(tmp_path):
    src, dst, name = tmp_path / "a.xlsx", tmp_path / "b.xlsx", "xl/pivotCache/pivotCacheDefinition1.xml"
    with zipfile.ZipFile(src, "w") as z:
        z.writestr(name, "<p><calculatedItems count='1'><i/></calculatedItems></p>")
    before = src.read_bytes()
    strip_calculated_items(src, dst)
    assert zipfile.ZipFile(dst).read(name) == b"<p></p>" and src.read_bytes() == before
