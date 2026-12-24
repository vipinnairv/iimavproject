"""The web app from sign in to sending, on made up GL dumps."""
import csv
import json
import shutil
import zipfile
from io import BytesIO

import pandas as pd
import pytest
import yaml
from fastapi.testclient import TestClient

from api.main import WEB, create_app
from core.config.loader import CSV_TABLES, SEED
from core.outputs.excel.validate import find_office
from tests.smtp_server import Server
from tests.test_engine import make

KEY = "a long password"


def config_folder(folder):
    folder.mkdir()
    shutil.copy(SEED / "rules.yaml", folder)
    data = make().model_dump(mode="json", exclude={"account_rules", "settings"})
    for t, rows in data.items():
        if t in CSV_TABLES:
            cols = {"cost_centre_map": ["cost_centre", "project", "head_code"], "out_of_scope": ["pattern", "reason"], "review_hints": ["pattern", "project", "head_code"]}[t]
            with open(folder / f"{t}.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, list(rows[0]) if rows else cols)
                w.writeheader()
                w.writerows(rows)
        else:
            (folder / f"{t}.yaml").write_text(yaml.safe_dump(rows))
    return folder


def dump(*rows, tail="FC"):
    """(account, amount, cost centre, date, voucher). The other side goes to the bank."""
    out = []
    for account, net, cc, day, v in rows:
        for a, x, c in ((f"{account} - {tail}", net, cc), (f"Accounts Payable (Creditors) - {tail}", -net, "")):
            out.append({"Posting Date": day, "Account": a, "Debit (INR)": max(x, 0), "Credit (INR)": max(-x, 0), "Voucher Type": "Journal Entry",
                        "Voucher No": v, "Cost Center": c, "Party": "", "Remarks": "<script>alert(1)</script>"})
    f = BytesIO()
    pd.DataFrame(out).to_excel(f, index=False)
    return f.getvalue()


@pytest.fixture
def app(tmp_path):
    return create_app(tmp_path / "runs", config_folder(tmp_path / "config"), hosts=["localhost"])


def person(app, name=None):
    c = TestClient(app, base_url="http://localhost", headers={"x-bva": "1"})
    if name:
        assert c.post("/api/sign-in", json=dict(name=name, password=KEY)).status_code == 200
    return c


@pytest.fixture
def people(app):
    boss = person(app)
    assert boss.post("/api/first", json=dict(name="Boss", password=KEY)).status_code == 200
    for n, r in (("Prep", "Preparer"), ("View", "Viewer")):
        assert boss.post("/api/users", json=dict(name=n, password=KEY, role=r)).status_code == 200
    return boss, person(app, "Prep"), person(app, "View")


ROWS = [("Travelling Expense", 100, "P TR", "2026-04-10", "V1"), ("Travelling Expense", 200, "M TR", "2026-06-05", "V2")]


def add(c, *extra, name="gl.xlsx"):
    """Both dumps, with no grant ledger check in the way."""
    r = c.post("/api/work/files", files=[("files", (name, dump(*ROWS, *extra))), ("files", ("nfc.xlsx", dump(("Travelling Expense", 40, "S TR", "2026-06-06", "N1"), tail="NFC")))])
    assert r.status_code == 200, r.text
    return r.json()


def settle(boss):
    """Accept the checks that made up data cannot tie."""
    for c in boss.get("/api/work").json()["checks"]:
        if c["status"] == "fail":
            assert boss.post(f"/api/checks/{c['id']}/accept", json=dict(reason="Made up data")).status_code == 200


def test_nobody_gets_in_without_signing_in(app, people):
    c = person(app)
    for path in ("work", "entries", "runs", "files/x", "mail/preview", "config", "users", "audit", "compare?first=a&second=b"):
        assert c.get(f"/api/{path}").status_code == 401, path
    assert c.post("/api/first", json=dict(name="Thief", password=KEY)).status_code == 400
    assert c.post("/api/sign-in", json=dict(name="Boss", password="wrong password")).status_code == 401


def test_repeated_wrong_passwords_have_to_wait(app, people):
    c = person(app)
    for _ in range(5):
        c.post("/api/sign-in", json=dict(name="Prep", password="wrong password"))
    assert "wait" in c.post("/api/sign-in", json=dict(name="Prep", password=KEY)).json()["detail"]


def test_other_sites_cannot_post_here(app, people):
    boss = people[0]
    assert boss.post("/api/save", headers={"x-bva": ""}).status_code == 403
    assert boss.get("/api/work", headers={"host": "evil.com"}).status_code == 400


def test_roles(people):
    boss, prep, view = people
    for method, path, body in (("post", "work/files", None), ("put", "work/date", dict(as_on="2026-06-30")), ("post", "save", None), ("post", "make/workbook", None), ("post", "decisions", {}),
                               ("put", "notes", {}), ("post", "plans", None), ("get", "mail/preview", None)):
        assert getattr(view, method)(f"/api/{path}", **({"json": body} if body is not None else {})).status_code == 403, path
    for method, path, body in (("post", "checks/x/accept", dict(reason="x")), ("post", "mail/send", dict(keys=[], seen="")), ("get", "config", None), ("get", "users", None), ("put", "mail/settings", {}),
                               ("post", "runs/2026-06-30/1/sign", None)):
        assert getattr(prep, method)(f"/api/{path}", **({"json": body} if body is not None else {})).status_code == 403, path
    assert view.get("/api/work").status_code == 200


def test_stopped_user_is_out_at_once_and_one_reviewer_stays(people):
    boss, prep, _ = people
    assert boss.put("/api/users/Prep", json=dict(active=False)).status_code == 200
    assert prep.get("/api/work").status_code == 401
    assert "Reviewer must stay" in boss.put("/api/users/Boss", json=dict(role="Viewer")).json()["detail"]


def test_passwords_are_not_readable(people, app):
    raw = app.state.accounts.path.read_bytes()
    assert KEY.encode() not in raw
    r = people[0].post("/api/users", json=dict(name="A", password=["my own secret"], role="Viewer"))
    assert r.status_code == 422 and "my own secret" not in r.text


def test_figures_of_the_month(people):
    _, prep, view = people
    w = add(prep)
    assert w["ready"] and w["waiting"] == 0 and {f["entity"] for f in w["files"]} == {"FCRA", "Non FCRA"}
    p = {x["project"]: x for x in view.get("/api/work").json()["figures"]["projects"]}
    assert p["P"]["actual"] == 115 and p["M"]["actual"] == 250 and p["S"]["actual"] == 42


def test_dashboard_data_has_no_entry_in_it(people):
    w = add(people[1])
    text = json.dumps(w["figures"])
    assert "script" not in text and "V1" not in text and "Travelling Expense" not in text


def test_entry_is_placed_with_the_name_of_the_user(app, people):
    _, prep, _ = people
    assert add(prep, ("Odd Expense", 70, "New CC", "2026-06-07", "V9"))["waiting"] == 1
    e = prep.get("/api/entries", params=dict(status="check")).json()["rows"][0]
    body = dict(entries=[e["key"]], action="count", project="P", head_code="TR", reason="As per bill")
    assert prep.post("/api/decisions", json=body | dict(project="M", head_code="XX")).status_code == 400
    assert prep.post("/api/decisions", json=body | dict(reason=" ")).status_code == 400
    w = prep.post("/api/decisions", json=body).json()
    assert w["waiting"] == 0 and {x["project"]: x["actual"] for x in w["figures"]["projects"]}["P"] == pytest.approx(170 * 1.15)
    assert "Prep" in app.state.work.decisions.read_text()
    w = prep.post("/api/decisions", json=dict(entries=[e["key"]], action="reset", reason="Undo")).json()
    assert w["waiting"] == 1


def test_wrong_file_keeps_the_earlier_one(people):
    _, prep, _ = people
    add(prep)
    r = prep.post("/api/work/files", files=[("files", ("x.xlsx", b"hello"))])
    assert r.status_code == 400 and "x.xlsx" in r.json()["detail"]
    assert prep.get("/api/work").json()["ready"]


def test_date_cuts_the_month_and_filters_work(people):
    _, prep, _ = people
    add(prep)
    w = prep.put("/api/work/date", json=dict(as_on="2026-05-31")).json()
    assert {x["project"]: x["actual"] for x in w["figures"]["projects"]}["M"] == 0
    prep.put("/api/work/date", json=dict(as_on="2026-06-30"))
    assert prep.get("/api/entries", params=dict(project="M", month="Jun-26", counted=True)).json()["total"] == 200
    assert prep.get("/api/entries", params=dict(q="V2")).json()["count"] == 2
    assert prep.get("/api/entries", params=dict(month="Dec-26")).status_code == 400


def test_edited_notes_go_when_the_figures_change(people):
    _, prep, _ = people
    w = add(prep)
    n = w["figures"]["notes"]
    w = prep.put("/api/notes", json=dict(management=["Rs 99 Cr was spent"], projects=n["projects"], open_points=[])).json()
    assert w["figures"]["notes"]["management"] == ["Rs 99 Cr was spent"] and w["doubts"]
    w = add(prep, ("Travelling Expense", 10, "P TR", "2026-06-20", "V5"))
    assert "Rs 99 Cr was spent" not in w["figures"]["notes"]["management"]


def test_no_files_while_a_check_fails(people):
    _, prep, _ = people
    add(prep, ("Odd Expense", 70, "New CC", "2026-06-07", "V9"))
    for path in ("make/workbook", "save"):
        assert "checks do not tie" in prep.post(f"/api/{path}").json()["detail"]


def test_config_change_is_tested_first(people):
    boss, prep, _ = people
    add(prep)
    old = boss.get("/api/config").json()["budget_heads.yaml"]
    assert boss.put("/api/config/budget_heads.yaml", json=dict(text="- nonsense")).status_code == 400
    assert boss.put("/api/config/..%2Fx.yaml", json=dict(text="")).status_code in (404, 405)
    assert boss.get("/api/config").json()["budget_heads.yaml"] == old
    rows = yaml.safe_load(old)
    rows[0]["fy_budget"] = 2000
    assert boss.put("/api/config/budget_heads.yaml", json=dict(text=yaml.safe_dump(rows))).status_code == 200
    assert {x["project"]: x["budget"] for x in prep.get("/api/work").json()["figures"]["projects"]}["P"] == 2100


@pytest.mark.skipif(not (WEB / "index.html").exists(), reason="the screen is not built")
def test_single_file_dashboard_is_whole(people):
    boss, prep, _ = people
    add(prep)
    settle(boss)
    w = prep.post("/api/make/dashboard").json()
    name = w["made"][0]["files"][0]["name"]
    page = prep.get(f"/api/files/{name}").text
    data = page.split('id="figures">')[1].split("</script>")[0]
    assert "<" not in data and json.loads(data)["total"]["actual"] == pytest.approx(407)
    assert 'src="' not in page.split("<script")[0] and "./assets" not in page and page.count("<script") - page.count('"<script') >= 2


@pytest.mark.skipif(not find_office(), reason="LibreOffice is not here")
def test_from_files_to_sent_emails(app, people, tmp_path):
    boss, prep, view = people
    add(prep)
    settle(boss)
    assert boss.get("/api/mail/preview").status_code == 400
    assert prep.post("/api/make/workbook").status_code == 200
    w = prep.post("/api/make/slides").json()
    for f in (f["name"] for m in w["made"] for f in m["files"]):
        assert zipfile.is_zipfile(BytesIO(view.get(f"/api/files/{f}").content))

    s = Server()
    try:
        contact = dict(to=["pm@ciie.co"], cc=[])
        settings = dict(host="127.0.0.1", port=s.port, security="none", sender="fa@ciie.co", user="", management=dict(to=["head@ciie.co"], cc=[]), projects=dict(P=contact))
        before = boss.get("/api/mail/preview").json()
        assert boss.put("/api/mail/settings", json=settings).status_code == 200
        body = dict(keys=["management", "P"], seen=before["seen"], password="mail secret")
        assert "changed since the preview" in boss.post("/api/mail/send", json=body).json()["detail"] and not s.mails
        body["seen"] = boss.get("/api/mail/preview").json()["seen"]
        done = boss.post("/api/mail/send", json=body)
        assert [r["status"] for r in done.json()["results"]] == ["sent", "sent"] and len(s.mails) == 2
        assert "Already sent" in boss.post("/api/mail/send", json=body).json()["detail"] and len(s.mails) == 2
        boss.post("/api/mail/send", json=body | dict(keys=["P"], again=True))
        assert len(s.mails) == 3
    finally:
        s.shutdown()
        s.server_close()
    assert not [p for p in (tmp_path / "runs").rglob("*") if p.is_file() and b"mail secret" in p.read_bytes()]

    runs = view.get("/api/runs").json()
    assert len(runs) == 1 and runs[0]["files"]
    assert view.get(f"/api/runs/{runs[0]['id']}/outputs/{runs[0]['files'][0]}").status_code == 200
    assert view.get(f"/api/runs/{runs[0]['id']}/outputs/..%2Frun.json").status_code == 404
    signed = boss.post(f"/api/runs/{runs[0]['id']}/sign").json()
    assert signed[0]["signed"]["by"] == "Boss" and boss.post(f"/api/runs/{runs[0]['id']}/sign").status_code == 400
    add(prep, ("Travelling Expense", 10, "P TR", "2026-06-20", "V5"))
    settle(boss)
    prep.post("/api/save")
    a, b = (r["id"] for r in reversed(view.get("/api/runs").json()))
    d = view.get("/api/compare", params=dict(first=a, second=b)).json()
    assert d["total"]["after"] - d["total"]["before"] == pytest.approx(11.5)
    assert {"Email", "Run signed off", "Check accepted"} <= {x["what"] for x in boss.get("/api/audit").json()}
