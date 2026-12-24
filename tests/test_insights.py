"""Flags, wording, the figure check on every text, the LLM path, the decks and the packs."""
import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from io import BytesIO

import openpyxl
import pandas as pd
import pytest
from pptx import Presentation

from core.config.schema import Category
from core.engine.run import compute
from core.engine.run_rate import pace
from core.insights import style
from core.insights.facts import build_facts, numbers
from core.insights.metrics import insights
from core.insights.narrative import Notes, edited_problems, fixed_notes, llm_notes, management_email, project_email, reply_problems, Reply
from core.insights.words import rs
from core.outputs.excel.validate import find_office, structure_problems
from core.outputs.packs import make_packs, write_plan
from core.outputs.ppt.builder import management_deck, project_deck
from core.outputs.ppt.style import texts
from tests.test_engine import FULL, head, make, work
from tests.test_golden import AS_ON as NOV

needs_office = pytest.mark.skipif(find_office() is None, reason="LibreOffice is not here")


def months(*days):
    return [pd.Timestamp(d) for d in days]


def test_pace_leaves_out_a_running_month_from_the_average():
    m = list(pd.date_range("2026-04-01", "2026-11-01", freq="MS"))
    full, part = pace(date(2026, 11, 30), m), pace(date(2026, 11, 24), m)
    assert (full.used, full.left, round(full.elapsed, 3)) == (m[-3:], 4, round(244 / 365, 3))
    assert part.used == m[-4:-1] and part.left == pytest.approx(4 + 6 / 30)
    first = pace(date(2026, 4, 10), m[:1])
    assert first.used == m[:1] and first.divisor == pytest.approx(1 / 3)
    assert pace(date(2027, 3, 31), m).left == 0


@pytest.mark.parametrize("v, text", [(450000, "Rs 4.5 Lacs"), (20900000, "Rs 2.09 Cr"), (99999.6, "Rs 1 Lacs"), (9999999, "Rs 1 Cr"), (40052, "Rs 40,052"),
                                     (0, "Rs 0"), (-450000, "minus Rs 4.5 Lacs")])
def test_amounts_in_words(v, text):
    assert rs(v) == text


def kinds(*rows, as_on=None, **more):
    lines, config, result = work(*rows, config=make(**more))
    if as_on:
        result = compute(lines, config, as_on)
    return {(f.project, f.head_code, f.kind) for f in insights(result, config).flags.itertuples()}


def test_flags():
    t = lambda amount, day: ("Travel - FC", amount, "P TR", day)  # noqa: E731
    assert ("P", "TR", "above") in kinds(t(1100, "2026-04-02"))
    assert ("P", "TR", "near") in kinds(t(950, "2026-04-02"), as_on=date(2026, 9, 30))
    assert ("P", "TR", "near") not in kinds(t(900, "2026-04-02"), as_on=date(2026, 9, 30))
    assert ("P", "TR", "going") in kinds(t(300, "2026-06-02"))  # 300 and 9 months at 100
    assert ("P", "TR", "nil") in kinds(t(100, "2026-04-02"), as_on=date(2026, 7, 31))
    assert ("P", "TR", "nil") not in kinds(t(100, "2026-05-02"), as_on=date(2026, 7, 31))
    assert ("P", "TR", "spike") in kinds(t(10, "2026-04-02"), t(10, "2026-05-02"), t(21, "2026-06-02"))
    assert ("P", "TR", "spike") not in kinds(t(10, "2026-04-02"), t(10, "2026-05-02"), t(20, "2026-06-02"))
    low = t(200, "2026-12-02")
    assert ("P", "TR", "low") in kinds(low, as_on=date(2026, 12, 31))  # 3 months left
    assert ("P", "TR", "low") not in kinds(low, as_on=date(2026, 11, 30))


def test_a_computed_overhead_head_gets_no_flag_of_its_own_below_budget():
    assert not any(h == "OH" and k != "above" for _, h, k in kinds(("Travel - FC", 100), as_on=date(2026, 12, 31)))


@pytest.mark.parametrize("bad", ["Spending is low \u2014 see BMGF 2", "We leverage the grant", "Use the plan rather than the average",
                                 "It is not a delay, it is a tranche.", "**Travel:** above budget", "The team is quick, sharp and ready.", "Paid. Overall, all is well."])
def test_style_finds_what_the_house_rules_bar(bad):
    assert style.problems(bad)


def test_style_cleans_dashes_and_words():
    assert style.clean("Robust use \u2014 27% \u2013 but Apr 2\u20135") == "Strong use, 27%, but Apr 2 to 5"


@pytest.fixture
def small():
    names = [dict(code="P", name="Project 7", entity="FCRA", bank_charges="currency_gain"), dict(code="M", name="M", entity="FCRA"),
             dict(code="S", name="S", entity="Non FCRA", bank_charges="management_fee")]
    heads = [head("P", "TR", 1000) | dict(head_label="Dr. Rao's Lab"), head("P", "OH", 100, "Overhead"), head("M", "TR", 800), head("M", "OH", 200, "Overhead"),
             head("S", "TR", 500), head("S", "OH", 25, "Overhead")]
    lines, config, result = work(*FULL, ("Travel - FC", 900, "M TR", "2026-05-05"), config=make(projects=names, budget_heads=heads))
    return insights(result, config), config, result


def test_facts_hold_no_name(small):
    text = json.dumps(build_facts(small[0]).data)
    assert "Rao" not in text and "Project 7" not in text and "[P1]" in text


def test_fixed_notes_pass_their_own_checks(small):
    i, config, _ = small
    n = fixed_notes(i, config)
    assert edited_problems(i, n) == []
    for text in [*n.management, *(x for v in n.projects.values() for x in v), management_email(i, n), *(project_email(i, n, p) for p in n.projects)]:
        assert style.problems(text) == [], text


def test_a_figure_that_is_not_there_or_is_of_another_project_is_caught(small):
    f = build_facts(small[0])
    p, m = f.projects["P"], f.projects["M"]
    ok = f.data["projects"][m]["actual"]
    assert f.problems(f"{m} has spent {ok}.") == []
    assert f.problems(f"{p} has spent {ok}.") and f.problems(f"{m} has spent Rs 77.") and f.problems(f"{m} has spent {ok}, up by eleven times.")
    assert f.problems(f"{m} has spent {ok}.", p)  # a project note may not speak of another project
    assert f.problems("[H99] is high.")
    assert numbers("Rs 2.09 Cr, 27%, 30.11.2026 and 2026-27") == {("rscr", "2.09"), ("pct", "27"), ("date", "30.11.2026"), ("fy", "2026-27")}


def good(i):
    f = build_facts(i)
    n = [f"The budget is {f.data['organisation']['budget']}."]
    return dict(management=n, projects=[dict(project=c, notes=[f"{c} has a budget of {f.data['projects'][c]['budget']}."]) for c in f.projects.values()])


def serve(replies):
    """A stand in for the LLM on this computer. Returns the client, the requests it got, and how to stop it."""
    anthropic = pytest.importorskip("anthropic")
    got = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            reply = replies[min(len(got), len(replies)) - 1]
            code, body = (reply, dict(type="error", error=dict(type="api_error", message="x"))) if isinstance(reply, int) else (200, dict(
                id="m", type="message", role="assistant", model="x", stop_reason=reply.pop("stop", "end_turn"), stop_sequence=None,
                usage=dict(input_tokens=1, output_tokens=1), content=[dict(type="text", text=json.dumps(reply))]))
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return anthropic.Anthropic(api_key="k", base_url=f"http://127.0.0.1:{server.server_port}", max_retries=0), got, server.shutdown


def test_llm_reply_with_a_wrong_figure_goes_back_and_the_right_one_is_used(small):
    i, config, _ = small
    bad = good(i) | dict(management=["The budget is Rs 99 Cr."])
    client, got, stop = serve([bad, good(i)])
    n = llm_notes(i, fixed_notes(i, config), "some-model", client)
    stop()
    assert n.by_llm and len(got) == 2 and "Rs 99" not in " ".join(n.management) and "Rs 99 Cr" in got[1]["messages"][0]["content"]
    assert n.projects["P"][0].startswith("Project 7 has a budget")  # names are back
    assert "Rao" not in json.dumps(got) and "Project 7" not in json.dumps(got)
    assert [bool(x["problems"]) for x in n.log] == [True, False]


def test_fixed_sentences_stay_when_the_llm_fails(small):
    i, config, _ = small
    fixed = fixed_notes(i, config)
    for replies, tries in (([good(i) | dict(management=["The budget is Rs 99 Cr."]) for _ in range(3)], 3), ([500], 1), ([good(i) | dict(stop="refusal")], 1)):
        client, got, stop = serve(replies)
        n = llm_notes(i, fixed, "some-model", client)
        stop()
        assert not n.by_llm and n.management == fixed.management and n.message and len(got) == tries


def test_a_missing_project_in_the_reply_is_caught(small):
    f = build_facts(small[0])
    r = good(small[0])
    assert reply_problems(Reply(**r), f) == []
    assert reply_problems(Reply(**r | dict(projects=r["projects"][1:])), f)


def test_edited_text_with_an_unknown_figure_gives_a_warning(small):
    i, config, _ = small
    n = fixed_notes(i, config)
    assert edited_problems(i, Notes(["The budget is Rs 5 Cr."], n.projects, []))


def deck_figures(data):
    prs = Presentation(BytesIO(data))
    charts = {s.name: {x.name: list(x.values) for x in s.chart.plots[0].series} for sl in prs.slides for s in sl.shapes if s.has_chart}
    inside = all(0 <= s.left and 0 <= s.top and s.left + s.width <= prs.slide_width and s.top + s.height <= prs.slide_height for sl in prs.slides for s in sl.shapes)
    return prs, charts, inside


def test_decks_carry_the_figures_of_the_app(small):
    i, config, result = small
    n = fixed_notes(i, config)
    prs, charts, inside = deck_figures(management_deck(i, result, n))
    assert len(prs.slides) == 10 and inside
    assert sum(sum(v) for k, v in charts["Monthly expenses, Rs Cr"].items()) * 1e7 == pytest.approx(i.total["actual"])
    assert not [t for t in texts(prs) if style.problems(t)]
    prs, charts, inside = deck_figures(project_deck(i, result, n, "P"))
    assert len(prs.slides) == 4 and inside and not [t for t in texts(prs) if t.startswith("M ")]


def test_plan_file_has_overhead_as_a_formula(small, tmp_path):
    i, config, _ = small
    write_plan(tmp_path / "p.xlsx", i, config, "P")
    assert structure_problems(tmp_path / "p.xlsx") == []
    ws = openpyxl.load_workbook(tmp_path / "p.xlsx").active
    assert ws["B4"].value == 0.15 and ws["E8"].value == "=SUM(E7:E7)*$B$4" and ws["E7"].value == round(i.heads.set_index(["project", "head_code"]).loc[("P", "TR"), "burn"])


@needs_office
def test_november_insights_deck_and_packs(golden):
    config, _, lines = golden
    result = compute(lines, config, NOV)
    i = insights(result, config)
    n = fixed_notes(i, config)
    assert i.pace.left == 4 and i.total["actual"] == pytest.approx(result.overview["actual"].sum())
    assert len(i.flagged("above")) == 6
    assert edited_problems(i, n) == []
    sent = json.dumps(build_facts(i).data)
    assert not [x for x in [*(p.name for p in config.projects), *(h.head_label.strip() for h in config.budget_heads if len(h.head_label) > 12 and h.head_label.strip() not in " ".join(Category)),
                            *(s.startup for s in config.startup_list)] if x in sent]
    prs, charts, inside = deck_figures(management_deck(i, result, n))
    assert inside and sum(sum(v) for v in charts["Monthly expenses, Rs Cr"].values()) * 1e7 == pytest.approx(i.total["actual"])
    packs, say = make_packs(i, result, config, n)  # recalculates every plan and compares it with the app
    assert len(packs) == 12 and say == []
    every = {p.name for p in config.projects if p.active}
    for name, files in packs.items():
        slides, _, inside = deck_figures(next(v for k, v in files.items() if k.endswith(".pptx")))
        said = " ".join([*texts(slides), files["Draft email.txt"].decode()])
        assert inside and not style.problems(said) and not [x for x in every - {name} if x in said]
