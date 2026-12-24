"""Rebuilds Nov 2026 and compares it with the signed off workbook, to the rupee.

Known differences are written here one by one, so nothing is hidden in a tolerance:
  IIMAvericks       bank charges now reduce the grant received
  WEE travel        some paise rounded off by a journal entry
  MUFG IIMA         a receipt is typed as books balance in the workbook, but it is in no GL dump
"""
from datetime import date

import openpyxl
import pytest

from core.checks.tieouts import FAIL, run_checks
from core.engine.actuals import overhead_rate
from core.engine.run import compute
from core.ingest.trial_balance import read_tb, tb_date
from tests.conftest import GOLDEN, HERE

pytestmark = pytest.mark.skipif(not HERE, reason="source files or built config not here")
AS_ON = date(2026, 11, 30)
# The amount stays off git with the other source figures.
BANK_IIMA = float((GOLDEN / "bank_iima.txt").read_text()) if (GOLDEN / "bank_iima.txt").exists() else 0


@pytest.fixture(scope="module")
def result(golden):
    config, _, lines = golden
    return compute(lines, config, AS_ON)


@pytest.fixture(scope="module")
def sheets():
    from scripts.seed_from_workbook import golden_files
    wb = openpyxl.load_workbook(golden_files(GOLDEN)[0], read_only=True, data_only=True)
    return {n: [[c.value for c in r] for r in wb[n].iter_rows(max_row=170, max_col=14)]
            for n in ("Combined Overview", "FCRA Monthly Trend", "Monthly Trend")}


def test_overview(sheets, result):
    rows = {r[1]: r for r in sheets["Combined Overview"][5:23] if isinstance(r[0], int)}
    assert len(rows) == len(result.overview) == 12
    for r in result.overview.itertuples():
        _, _, _, budget, actual, balance, _, funds, fund_balance, books, _ = rows[r.name][:11]
        less = BANK_IIMA if r.project == "IIMAVERICKS" else 0
        assert r.budget == pytest.approx(budget, abs=0.01)
        assert r.actual == pytest.approx(actual, abs=1), r.name
        assert r.balance == pytest.approx(balance, abs=1), r.name
        assert r.funds == pytest.approx(funds - less, abs=0.01), r.name
        assert r.fund_balance == pytest.approx(fund_balance - less, abs=1), r.name
        assert r.books == pytest.approx(0 if r.project == "MUFG_IIMAV" else books, abs=0.01), r.name


def test_head_wise(sheets, result):
    rows = {("Overhead" if r[1].startswith("Overhead") else r[1]): r for r in sheets["Combined Overview"][32:41]}
    got = result.categories.set_index("category")
    assert set(rows) == set(got.index)
    for name, r in rows.items():
        assert got.loc[name, "budget"] == pytest.approx(r[3], abs=0.01)
        assert got.loc[name, "actual"] == pytest.approx(r[4], abs=1), name


def test_every_head_and_month(sheets, golden, result):
    config = golden[0]
    codes = {p.name: p.code for p in config.projects if p.active}
    heads = {(h.project, h.head_label.strip()): h.head_code for h in config.budget_heads}
    trend, seen = result.trend(["project", "head_code"]), set()
    for sheet in ("FCRA Monthly Trend", "Monthly Trend"):
        project = None
        for i, r in enumerate(sheets[sheet]):
            if r[0] in codes and sheets[sheet][i + 1][0] == "Budget Head":
                project = codes[r[0]]
            elif r[0] == "Total":
                project = None
            elif project and r[0] not in ("Budget Head", "Total Direct Cost"):
                key = (project, heads[project, r[0].strip()])
                seen.add(key)
                want = [float(v or 0) for v in r[2:10]]
                got = list(trend.loc[key])[:8] if key in trend.index else [0.0] * 8
                # JV 438 takes some paise off WEE travel in Sep 26. The workbook does not have it.
                # JV 294 of Jul 26 is a bank charge, which the workbook counts in the month's expense.
                gap = BANK_IIMA if key == ("IIMAVERICKS", "IIMAVERICKS_MISCELLANEOUS_EXPENSES") else 0.6
                assert got == pytest.approx(want, abs=gap), key
                assert sum(got) == pytest.approx(sum(want), abs=1), key
    assert len(seen) == len(config.budget_heads)


def test_interest(sheets, golden, result):
    names = {p.name: p.code for p in golden[0].projects}
    got = result.interest[result.interest["status"] != "outside"].groupby("project")["amount"].sum()
    rows = {names[r[1]]: r[3] for r in sheets["Combined Overview"][47:53]}
    assert dict(got) == pytest.approx(rows, abs=1)
    fd = result.interest.groupby(["project", "month"])["amount"].sum()
    for r in sheets["FCRA Monthly Trend"][17:20]:
        want = [float(v or 0) for v in r[2:10]]
        assert [fd.get((names[r[0]], m), 0.0) for m in result.months] == pytest.approx(want, abs=1)


def test_every_reco_ties(result):
    assert {p: r.unreconciled for p, r in result.recos.items()} == pytest.approx(
        dict(MSDF2=2.39, BMGF2=1, WEE=0.04, AI4FI=0, FINTECH=0, MUFG_GIFT=0, MUFG_IIMAV=0, SISFS=0, IDEX22=0,
             IIMAVERICKS=1, SNM=0, SONA=0), abs=0.01)


def test_checks_pass_with_the_trial_balances(golden, result):
    config, _, lines = golden
    files = [*GOLDEN.glob("FCRA_Trial*.xlsx"), *GOLDEN.glob("Non_FCRA_Trial*.xlsx")]
    checks = run_checks(lines, config, result, [(read_tb(f), tb_date(f.name)) for f in files])
    assert len(files) == 2 and [c for c in checks if c.status == FAIL] == []


def test_unclear_entries_stop_the_run(golden):
    config, before, _ = golden
    failed = {c.id for c in run_checks(before, config, compute(before, config, AS_ON)) if c.status == FAIL}
    assert failed == {"unclear", "reco_MUFG_GIFT"}


def test_msdf2_overhead_rate(golden):
    assert overhead_rate(golden[0], "MSDF2") == pytest.approx(0.124992, abs=1e-6)
