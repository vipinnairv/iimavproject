"""Projects, cost centres and budgets, from an empty start."""
import io
from datetime import date

import openpyxl
import pytest

from api.main import create_app
from core.config import store
from core.config.book import read_book, write_book
from core.config.loader import load_config
from core.config.register import RegisterError, get_project, put_project
from tests.test_api import KEY, dump, person
from tests.test_engine import make

TODAY = date(2026, 12, 24)


def head(label, budget, *ccs, **more):
    return dict(label=label, budget=budget, links=[dict(cost_centre=c) if isinstance(c, str) else c for c in ccs], **more)


@pytest.fixture
def boss(tmp_path):
    c = person(create_app(tmp_path / "runs", tmp_path / "config", hosts=["localhost"]))
    assert c.post("/api/first", json=dict(name="Boss", password=KEY)).status_code == 200
    return c


GL = dump(("Salary", 1000, "New :Pay - FC", "2026-04-10", "V1"), ("Travelling Expense", 200, "New :Travel - FC", "2026-06-05", "V2"),
          ("Travelling Expense", 70, "Other - FC", "2026-06-07", "V3"), ("Hotel", 30, "New :Travel - FC", "2026-05-07", "V4"))


def add_gl(c, data=GL):
    r = c.post("/api/work/files", files=[("files", ("gl.xlsx", data))])
    assert r.status_code == 200, r.text
    return r.json()


def test_new_project_and_gl_dump_from_an_empty_start(boss):
    w = boss.get("/api/work").json()
    assert (w["projects"], w["ready"], w["error"]) == (0, False, "")
    w = add_gl(boss)
    assert w["as_on"] is None and w["suggest"] == "2026-06-30" and not w["ready"]  # the date is the user's to give
    r = boss.get("/api/projects").json()
    assert [(c["name"], c["group"], c["head"], c["spent"]) for c in r["cost_centres"]] == [
        ("New :Pay - FC", "New", "Pay", 1000), ("New :Travel - FC", "New", "Travel", 230), ("Other - FC", "Other", "", 70)]
    r = boss.post("/api/projects", json=dict(name="New", entity="FCRA", overhead="percent", overhead_rate=10, heads=[
        head("Pay", 5000, "New :Pay - FC"), head("Travel", 900.5, "New :Travel - FC"), head("Admin", 590, category="Overhead")]))
    assert r.status_code == 200, r.text
    w = boss.put("/api/work/date", json=dict(as_on="2026-06-30")).json()
    assert w["ready"] and w["projects"] == 1 and w["new_cost_centres"] == 1
    assert {h["head"]: (h["budget"], h["actual"]) for h in w["figures"]["heads"]} == {"Pay": (5000, 1000), "Travel": (900.5, 230), "Admin": (590, 123)}
    boss.post("/api/cost-centres", json=dict(cost_centres=["Other - FC"]))
    w = boss.get("/api/work").json()
    assert w["new_cost_centres"] == 0 and w["waiting"] == 0
    assert not [c for c in w["checks"] if c["status"] == "fail"]
    assert boss.post("/api/make/workbook").status_code == 200


def test_one_cost_centre_split_by_account(boss):
    add_gl(boss)
    cc = "New :Travel - FC"
    r = boss.post("/api/projects", json=dict(name="New", entity="FCRA", heads=[
        head("Stay", 100, dict(cost_centre=cc, accounts=["Hotel - FC"])), head("Rest", 500, cc)]))
    assert r.status_code == 200, r.text
    p = r.json()["projects"][0]
    assert {h["label"]: h["spent"] for h in p["heads"]} == {"Stay": 30, "Rest": 200} and p["heads"][0]["links"][0]["say"] == "Hotel - FC"


def test_project_in_use_cannot_lose_what_is_placed(boss):
    add_gl(boss)
    boss.put("/api/work/date", json=dict(as_on="2026-06-30"))
    p = boss.post("/api/projects", json=dict(name="New", entity="FCRA", heads=[head("Pay", 1, "New :Pay - FC"), head("Trips", 1)])).json()["projects"][0]
    line = next(r for r in boss.get("/api/entries?status=check").json()["rows"] if r["voucher"] == "V3")
    boss.post("/api/decisions", json=dict(entries=[line["key"]], action="count", project=p["code"], head_code=p["heads"][1]["code"], reason="x"))
    body = {k: v for k, v in p.items() if k != "code"}
    body["heads"] = [{k: v for k, v in body["heads"][0].items() if k != "spent"} | dict(links=[])]
    assert "cannot be removed" in boss.put(f"/api/projects/{p['code']}", json=body).json()["detail"]
    assert "cannot be deleted" in boss.delete(f"/api/projects/{p['code']}").json()["detail"]


def test_wrong_input_is_explained_and_changes_nothing(boss):
    ok = dict(name="A", entity="FCRA", heads=[head("Pay", 10, "A - FC")])
    assert boss.post("/api/projects", json=ok).status_code == 200
    for change, say in ((dict(), "already a project"), (dict(name="B"), "already with A"), (dict(name="B", heads=[]), "Add at least one"),
                        (dict(name="B", heads=[head("X", 1), head("x ", 2)]), "there twice"), (dict(name="B", heads=[head("X", 1, "C"), head("Y", 1, "C")]), "under two"),
                        (dict(name="B", heads=[head("X", 1)], overhead="ratio"), "category Overhead"), (dict(name="B", heads=[head("X", -1)]), "greater than")):
        r = boss.post("/api/projects", json=ok | change)
        assert r.status_code in (400, 422) and say in r.json()["detail"], r.text
    assert len(boss.get("/api/projects").json()["projects"]) == 1


def test_only_a_reviewer_changes_projects(boss):
    boss.post("/api/users", json=dict(name="Prep", password=KEY, role="Preparer"))
    prep = person(boss.app, "Prep")
    assert prep.get("/api/projects").status_code == 200
    assert prep.post("/api/projects", json=dict(name="A", entity="FCRA", heads=[head("Pay", 10)])).status_code == 403


def same(a, b):
    return a.model_dump(exclude={"reporting_period"}) == b.model_dump(exclude={"reporting_period"})


def test_saving_a_project_as_it_is_changes_nothing():
    c = make()
    for p in c.projects:
        x = get_project(c, p.code)
        if x.heads:
            assert same(put_project(c, p.code, x, "T", TODAY)[0], c)


def test_excel_goes_out_and_comes_back_whole(tmp_path):
    store.start(tmp_path)
    c, empty = make(), load_config(tmp_path)
    back, names = read_book(write_book(c), empty, "T", TODAY)
    for t in ("projects", "budget_heads", "overhead_rules", "grant_ledgers", "interest_map"):
        assert getattr(back, t) == getattr(c, t), t
    key = lambda m: (m.cost_centre, m.account_pattern or "")  # noqa: E731
    assert sorted(back.cost_centre_map, key=key) == sorted(c.cost_centre_map, key=key)


def test_filled_format_makes_projects(boss):
    book = openpyxl.load_workbook(io.BytesIO(boss.get("/api/projects-excel?empty=true").content))
    s = book["Budgets"]
    s.append(["Fund A", None, "Pay", 250000, "Fund A :Pay - NFC ; Fund A - NFC", "Manpower"])
    s.append(["Fund A", None, "Travel", "1,50,000", None, None])

    def load():
        f = io.BytesIO()
        book.save(f)
        return boss.post("/api/projects-excel", files=dict(file=("p.xlsx", f.getvalue())))
    r = load()
    assert r.status_code == 200 and r.json()["read"] == ["Fund A"], r.text
    p = r.json()["projects"][0]
    assert p["entity"] == "Non FCRA" and [h["budget"] for h in p["heads"]] == ["250000", "150000"] and len(p["heads"][0]["links"]) == 2
    s["D3"] = 175000  # the same file again changes the amount of the same head
    q = load().json()["projects"]
    assert len(q) == 1 and q[0]["heads"][1]["budget"] == "175000" and q[0]["heads"][1]["code"] == p["heads"][1]["code"]
    s["D3"] = "many"
    assert "Row 3" in load().json()["detail"]


def test_unknown_code_is_refused():
    with pytest.raises(RegisterError, match="no longer there"):
        put_project(make(), "NOPE", get_project(make(), make().projects[0].code).model_copy(update=dict(name="Z")), "T", TODAY)


def test_settings_in_plain_terms(boss):
    add_gl(boss)
    s = boss.get("/api/settings").json()
    assert s["limits"] == dict(near_budget=90, low_use=30, low_use_months=4, spike_times=2, reco_tolerance=5)
    assert {a["name"]: a["treatment"] for a in s["accounts"]}["Hotel - FC"] == "expense"
    put = lambda t: {a["name"]: a for a in boss.put("/api/settings/account", json=dict(account="Hotel - FC", treatment=t)).json()["accounts"]}  # noqa: E731
    assert put("balance_sheet")["Hotel - FC"]["mine"]
    travel = lambda: next(c["spent"] for c in boss.get("/api/projects").json()["cost_centres"] if c["name"] == "New :Travel - FC")  # noqa: E731
    assert travel() == 200
    a = put(None)["Hotel - FC"]
    assert a["treatment"] == "expense" and not a["mine"] and travel() == 230
    assert "cannot be changed" in boss.put("/api/settings/account", json=dict(account="Grant received from X - FC", treatment="expense")).json()["detail"]
    new = s["limits"] | dict(near_budget=85.5)
    assert boss.put("/api/settings/limits", json=new).json()["limits"] == new
    assert boss.put("/api/settings/limits", json=new | dict(spike_times=0)).status_code == 422
    rules = load_config(boss.app.state.work.seed).account_rules
    assert [r.model_dump() for r in rules] == [r.model_dump() for r in load_config_rules()]


def load_config_rules():
    from core.config.loader import load_account_rules
    return load_account_rules()
