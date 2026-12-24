"""The web app.  Run:  uv run python -m api

core/ has all the figures and rules. This file only checks who is asking, calls core/ and gives the answer as JSON.
"""
import hashlib
import html
import io
import json
import os
import re
import zipfile
from calendar import monthrange
from datetime import date, datetime
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import Cookie, Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from api.accounts import PREPARER, REVIEWER, ROLES, AccountError, Accounts
from api.work import ROOT, State, Work, WorkError, details, entries, figures
from api.work import _tb as trial_balance
from core.checks.tieouts import FAIL, accept
from core.compare import compare_runs, list_runs
from core.config.decisions import add_decisions
from core.config import plain, store
from core.config.book import read_book, write_book
from core.config.decisions import load_decisions
from core.config.loader import SEED, load_config
from core.config.register import (ProjectIn, RegisterError, bring_back, cost_centres, drop_project, get_project, pattern_text,
                                  place_cost_centres, put_project)
from core.config.schema import Action, Category, Config, Decision, Treatment
from core.distribute import mail, microsoft
from core.insights.narrative import Notes, llm_notes
from core.outputs.excel.make import WorkbookError, file_name, make_workbook
from core.outputs.excel.xml_update import UpdateError, update_workbook
from core.outputs.packs import deck_name, make_packs, packs_name, safe, zipped
from core.outputs.ppt.builder import management_deck
from core.plans import PlanError, read_plan, save_plan
from core.run_store import save_run

COOKIE = "bva"
LARGEST = 60 * 1024 * 1024
WEB = ROOT / "web" / "dist"
KINDS = {".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".zip": "application/zip", ".html": "text/html",
         ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}


class SignIn(BaseModel):
    name: str
    password: str


class NewUser(SignIn):
    role: str


class UserChange(BaseModel):
    role: str | None = None
    active: bool | None = None
    password: str | None = None


class DateIn(BaseModel):
    as_on: date


class DecisionIn(BaseModel):
    entries: list[str]  # keys of the lines on screen
    scope: str = "line"  # line, account or cc
    action: Action
    project: str | None = None
    head_code: str | None = None
    reason: str


class Reason(BaseModel):
    reason: str


class NotesIn(BaseModel):
    management: list[str]
    projects: dict[str, list[str]]
    open_points: list[str]


class SendIn(BaseModel):
    keys: list[str]
    seen: str  # digest of the drafts that were on the screen
    password: str = ""
    trial_to: str | None = None
    again: bool = False


class PlaceIn(BaseModel):
    cost_centres: list[str]
    project: str | None = None  # None leaves them out of the MIS
    head_code: str | None = None
    back: bool = False  # takes back an earlier leave out


class AccountIn(BaseModel):
    account: str
    treatment: Treatment | None = None  # None goes back to the usual treatment


class TableIn(BaseModel):
    text: str


def create_app(runs: Path | None = None, seed: Path = SEED, hosts: list[str] | None = None) -> FastAPI:
    runs = runs or Path(os.environ.get("BVA_RUNS", ROOT / "runs"))
    seed = Path(os.environ.get("BVA_CONFIG", seed))
    store.start(seed)
    work, accounts, signed_in = Work(runs, seed), Accounts(runs / "app.db"), microsoft.SignIns()

    app = FastAPI(title="Budget Vs Actual", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.work, app.state.accounts = work, accounts
    names = hosts or ["localhost", "127.0.0.1", *filter(None, os.environ.get("BVA_HOSTS", "").split(","))]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=names)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # A page of another site can make a browser post here, but it cannot add this header.
        if request.method not in ("GET", "HEAD") and request.headers.get("x-bva") != "1":
            return JSONResponse(dict(detail="This request did not come from the app"), 403)
        size = request.headers.get("content-length", "0")
        if not size.isdigit() or int(size) > LARGEST * 3:
            return JSONResponse(dict(detail="The files are too large"), 413)
        r = await call_next(request)
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "no-referrer"
        r.headers["Content-Security-Policy"] = ("default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                                                "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if request.url.path.startswith("/api/"):
            r.headers["Cache-Control"] = "no-store"
        return r

    for kind in (AccountError, WorkError, RegisterError, plain.SettingError, WorkbookError, UpdateError, PlanError, mail.MailError):
        app.add_exception_handler(kind, lambda _, e: JSONResponse(dict(detail=str(e)), 400))

    @app.exception_handler(ValidationError)
    async def not_whole(_, e: ValidationError):
        return JSONResponse(dict(detail=f"This does not hold together: {e.errors()[0]['msg'].removeprefix('Value error, ')[:300]}"), 400)

    @app.exception_handler(RequestValidationError)
    async def wrong(_, e: RequestValidationError):
        x = e.errors()[0]  # never the input itself, which can be a password
        return JSONResponse(dict(detail=f"{x['loc'][-1]}: {x['msg']}"), 422)

    def user(bva: Annotated[str | None, Cookie()] = None) -> dict:
        u = accounts.who(bva)
        if not u:
            raise HTTPException(401, "Please sign in")
        return u

    def needs(*roles):
        def check(u: Annotated[dict, Depends(user)]) -> dict:
            if u["role"] not in roles:
                raise HTTPException(403, f"Only a {' or '.join(roles)} can do this")
            return u
        return check
    Anyone = Annotated[dict, Depends(user)]
    Editor = Annotated[dict, Depends(needs(PREPARER, REVIEWER))]
    Reviewer = Annotated[dict, Depends(needs(REVIEWER))]

    async def data_of(f: UploadFile, ending: str = ".xlsx") -> bytes:
        if not (f.filename or "").lower().endswith(ending):
            raise WorkError(f"{f.filename} is not an {ending} file")
        data = await f.read(LARGEST + 1)
        if len(data) > LARGEST:
            raise WorkError(f"{f.filename} is above 60 MB")
        return data

    # ---------------------------------------------------------------- sign in
    @app.get("/api/me")
    def me(bva: Annotated[str | None, Cookie()] = None):
        return dict(user=accounts.who(bva), first=not accounts.users())

    def signed(response: Response, request: Request, token: str):
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=12 * 3600, secure=request.url.scheme == "https")

    @app.post("/api/first")
    def first(x: SignIn, response: Response, request: Request):
        accounts.add(x.name, x.password, REVIEWER, first=True)
        accounts.note(x.name, "First user added", REVIEWER)
        signed(response, request, accounts.sign_in(x.name, x.password))
        return dict(ok=True)

    @app.post("/api/sign-in")
    def sign_in(x: SignIn, response: Response, request: Request):
        try:
            token = accounts.sign_in(x.name, x.password)
        except AccountError as e:
            accounts.note(x.name[:60], "Sign in refused")
            raise HTTPException(401, str(e)) from None
        accounts.note(x.name[:60], "Signed in")
        signed(response, request, token)
        return dict(ok=True)

    @app.post("/api/sign-out")
    def sign_out(response: Response, bva: Annotated[str | None, Cookie()] = None):
        if u := accounts.who(bva):
            signed_in.forget(u["name"])
        accounts.sign_out(bva)
        response.delete_cookie(COOKIE)
        return dict(ok=True)

    @app.get("/api/users")
    def users(_: Reviewer):
        return dict(users=accounts.users(), roles=ROLES)

    @app.post("/api/users")
    def add_user(x: NewUser, u: Reviewer):
        accounts.add(x.name, x.password, x.role)
        accounts.note(u["name"], "User added", f"{x.name}, {x.role}")
        return users(u)

    @app.put("/api/users/{name}")
    def change_user(name: str, x: UserChange, u: Reviewer):
        accounts.change(name, x.role, x.active, x.password)
        what = [x.role or "", "" if x.active is None else "active" if x.active else "stopped", "new password" if x.password else ""]
        accounts.note(u["name"], "User changed", f"{name}: {', '.join(filter(None, what))}")
        return users(u)

    @app.get("/api/audit")
    def audit(_: Reviewer):
        return accounts.audit()

    # ---------------------------------------------------------------- the working month
    def screen(u: dict) -> dict:
        info = work.info()
        out = dict(user=u, files=info["files"], as_on=info["as_on"], ready=False, error="", projects=0, new_cost_centres=0, suggest=None)
        last = max((f["last"] for f in info["files"] if f["kind"] == "gl"), default=None)
        if last and not info["as_on"]:  # offered on the screen, and used only when the user says so
            d = date.fromisoformat(last)
            out["suggest"] = str(date(d.year, d.month, monthrange(d.year, d.month)[1]))
        try:
            got = work.lines()
            config = got[0] if got else load_config(work.seed)
            out["projects"] = len({h.project for h in config.budget_heads} & {p.code for p in config.projects if p.active})
            if got:
                new = got[1][got[1]["why"] == "New cost centre"]
                out["new_cost_centres"] = int(new["Cost Center"].nunique())
            s = work.state()
        except (WorkError, ValueError) as e:
            return out | dict(error=str(e))
        if s is None:
            return out
        made = [dict(kind=k, files=[dict(name=n, size=len(d)) for n, d in m["files"].items()], say=m["say"]) for k, m in work.ready_files(s).items()]
        return out | dict(ready=True, stamp=s.stamp, figures=figures(s), made=made, saved=bool(work.saved and work.saved[0] == s.stamp), **details(s))

    @app.get("/api/work")
    def get_work(u: Anyone):
        return screen(u)

    @app.post("/api/work/files")
    async def add_files(u: Editor, files: Annotated[list[UploadFile], File()], more: bool = False):
        for f in files:
            new = work.add_file(f.filename or "", await data_of(f))
            accounts.note(u["name"], "File added", f"{new['name']}, {new['entity']}, {new['rows']} rows")
        return {} if more else screen(u)  # the month is worked out after the last file

    @app.delete("/api/work/files/{sha}")
    def drop_file(sha: str, u: Editor):
        work.drop_file(sha)
        accounts.note(u["name"], "File removed", sha[:12])
        return screen(u)

    @app.put("/api/work/date")
    def set_date(x: DateIn, u: Editor):
        work.set_date(x.as_on)
        accounts.note(u["name"], "As on date changed", f"{x.as_on:%d.%m.%Y}")
        return screen(u)

    @app.get("/api/entries")
    def get_entries(_: Anyone, status: str = "", project: str = "", head: str = "", month: str = "", entity: str = "", q: str = "", page: int = 0,
                    counted: bool = False):
        return entries(work.need(), status, project, head, month, entity, q, max(0, page), counted=counted)

    @app.post("/api/decisions")
    def decide(x: DecisionIn, u: Editor):
        with work.lock:
            s = work.need()
            if not x.reason.strip():
                raise WorkError("Give a reason")
            rows = s.lines[s.lines["key"].isin(x.entries)]
            if rows.empty or len(rows) != len(set(x.entries)):
                raise WorkError("These entries are no longer in the GL dump. Please refresh")
            heads = {(h.project, h.head_code) for h in s.config.budget_heads}
            if x.action not in (Action.LEAVE_OUT, Action.RESET) and x.project not in s.names:
                raise WorkError("Choose a project")
            if x.action == Action.COUNT and (x.project, x.head_code) not in heads:
                raise WorkError("Choose a budget head of this project")
            place = dict(action=x.action, project=x.project if x.action not in (Action.LEAVE_OUT, Action.RESET) else None,
                         head_code=x.head_code if x.action == Action.COUNT else None)
            target = {}
            for r in rows.to_dict("records"):
                if x.scope == "line":
                    target[r["key"]] = dict(key=r["key"])
                elif not r["Cost Center"]:
                    raise WorkError("An entry without a cost centre can only be placed by itself")
                else:
                    account = r["Account"] if x.scope == "account" else None
                    target[r["Cost Center"], account] = dict(cost_centre=r["Cost Center"], account=account)
            now = datetime.now().replace(microsecond=0)
            add_decisions(work.decisions, [Decision(**t, **place, reason=x.reason.strip(), decided_by=u["name"], decided_at=now) for t in target.values()])
        accounts.note(u["name"], "Entries placed", f"{len(target)} choices, {x.action.value} {x.project or ''} {x.head_code or ''}: {x.reason.strip()}")
        return screen(u)

    @app.post("/api/checks/{check_id}/accept")
    def accept_check(check_id: str, x: Reason, u: Reviewer):
        with work.lock:
            s = work.need()
            c = next((c for c in s.checks if c.id == check_id and c.status == FAIL), None)
            if c is None:
                raise WorkError("This check is no longer failing")
            if not x.reason.strip():
                raise WorkError("Give a reason")
            accept(work.accepts, c, s.result.as_on, x.reason, u["name"])
        accounts.note(u["name"], "Check accepted", f"{c.title}: {x.reason.strip()}")
        return screen(u)

    @app.put("/api/notes")
    def put_notes(x: NotesIn, u: Editor):
        s = work.need()
        clean = lambda rows: [" ".join(t.split()) for t in rows if t.strip()][:40]  # noqa: E731
        work.set_notes(s, Notes(clean(x.management), {p: clean(x.projects.get(p, [])) for p in s.names}, clean(x.open_points)))
        accounts.note(u["name"], "Notes edited")
        return screen(u)

    @app.delete("/api/notes")
    def reset_notes(u: Editor):
        s = work.need()
        work.set_notes(s, s.fixed)
        accounts.note(u["name"], "Notes set back to the fixed sentences")
        return screen(u)

    @app.post("/api/notes/llm")
    def ask_llm(u: Editor):
        s = work.need()
        if not s.config.settings.llm_model:
            raise WorkError("The LLM is off. Fill llm_model in the settings first")
        new = llm_notes(s.found, s.fixed, s.config.settings.llm_model)
        folder = work.runs / "llm_log"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{datetime.now():%Y%m%d_%H%M%S_%f}.json").write_text(
            json.dumps(dict(as_on=str(s.result.as_on), asked_by=u["name"], log=new.log), indent=1), encoding="utf-8")
        accounts.note(u["name"], "Notes asked from the LLM", new.message or "Used")
        work.set_notes(s, new)
        return screen(u)

    # ---------------------------------------------------------------- files
    def free(s: State) -> None:
        if s.failed:
            raise WorkError(f"{len(s.failed)} checks do not tie. Fix them, or accept them with a reason, before making files")

    def make(kind: str, s: State) -> None:
        with work.making:
            if kind in work.ready_files(s):
                return
            packs = None
            if kind == "workbook":
                data, say = make_workbook(s.lines, s.config, s.result, s.checks, s.notes)
                files = {file_name(s.result.as_on): data}
            elif kind == "slides":
                packs, say = make_packs(s.found, s.result, s.config, s.notes)
                files = {deck_name(s.result.as_on): management_deck(s.found, s.result, s.notes, s.gaps), packs_name(s.result.as_on): zipped(packs)}
            elif kind == "dashboard":
                files, say = {f"Dashboard {s.result.as_on:%d.%m.%Y}.html": single_file(figures(s))}, []
            else:
                raise WorkError("There is no such file")
            work.made[kind] = dict(stamp=s.stamp, files=files, packs=packs, say=say)

    @app.post("/api/make/{kind}")
    def make_files(kind: str, u: Editor):
        s = work.need()
        free(s)
        make(kind, s)
        accounts.note(u["name"], "Files made", ", ".join(work.made[kind]["files"]))
        return screen(u)

    def attachment(name: str, data: bytes) -> Response:
        plain = re.sub(r"[^A-Za-z0-9 ._()-]", "_", name)
        return Response(data, media_type=KINDS.get(Path(name).suffix, "application/octet-stream"),
                        headers={"Content-Disposition": f'attachment; filename="{plain}"'})

    @app.get("/api/files/{name}")
    def get_file(name: str, _: Anyone):
        data = work.outputs(work.need()).get(name)
        if data is None:
            raise HTTPException(404, "Make this file again, since the figures or notes have changed")
        return attachment(name, data)

    def save(s: State, who: str) -> Path:
        free(s)
        if work.saved and work.saved[0] == s.stamp and work.saved[1].is_dir():
            folder = work.saved[1]
            (folder / "outputs").mkdir(exist_ok=True)
            for n, d in work.outputs(s).items():
                (folder / "outputs" / n).write_bytes(d)
            return folder
        info = work.info()
        folder = save_run(work.runs, s.result.as_on, who, s.lines, s.result, s.checks, s.config,
                          {f["name"]: work.path(f).read_bytes() for f in info["files"]}, work.outputs(s))
        work.saved = (s.stamp, folder)
        return folder

    @app.post("/api/save")
    def save_now(u: Editor):
        with work.lock:
            folder = save(work.need(), u["name"])
        accounts.note(u["name"], "Run saved", f"{folder.parent.name}/{folder.name}")
        return screen(u)

    # ---------------------------------------------------------------- saved runs
    def run_folder(day: str, run: str) -> Path:
        if not re.fullmatch(r"\d{4}-\d\d-\d\d", day) or not re.fullmatch(r"[0-9_]+", run) or not (work.runs / day / run / "run.json").is_file():
            raise HTTPException(404, "There is no such run")
        return work.runs / day / run

    @app.get("/api/runs")
    def runs_list(_: Anyone):
        return list_runs(work.runs)

    @app.get("/api/runs/{day}/{run}/{kind}/{name}")
    def run_file(day: str, run: str, kind: str, name: str, _: Anyone):
        folder = run_folder(day, run) / {"outputs": "outputs", "inputs": "inputs"}.get(kind, "none")
        path = next((p for p in folder.glob("*") if p.name == name), None) if folder.is_dir() else None
        if path is None:
            raise HTTPException(404, "There is no such file")
        return attachment(name, path.read_bytes())

    @app.post("/api/runs/{day}/{run}/sign")
    def sign(day: str, run: str, u: Reviewer):
        path = run_folder(day, run) / "run.json"
        with work.lock:
            r = json.loads(path.read_text(encoding="utf-8"))
            if r.get("signed"):
                raise WorkError(f"This run is already signed off by {r['signed']['by']}")
            r["signed"] = dict(by=u["name"], at=datetime.now().isoformat(timespec="seconds"))
            new = path.with_suffix(".new")
            new.write_text(json.dumps(r, indent=1), encoding="utf-8")
            os.replace(new, path)
        accounts.note(u["name"], "Run signed off", f"{day}/{run}")
        return list_runs(work.runs)

    @app.get("/api/compare")
    def compare(first: str, second: str, _: Anyone):
        a, b = (run_folder(*x.split("/", 1)) if "/" in x else run_folder(x, "") for x in (first, second))
        return compare_runs(a, b, load_config(work.seed))

    # ---------------------------------------------------------------- plans and F&A's own workbook
    @app.post("/api/plans")
    async def add_plans(u: Editor, files: Annotated[list[UploadFile], File()]):
        s, say = work.need(), []
        for f in files:
            data = await data_of(f)
            try:
                plan = read_plan(data, s.found, s.config)
                save_plan(work.runs, plan, data, u["name"])
                accounts.note(u["name"], "Spend plan taken", s.names[plan["project"]])
                say.append(dict(file=f.filename, ok=True, text=f"Plan of {s.names[plan['project']]} is taken"))
            except PlanError as e:
                say.append(dict(file=f.filename, ok=False, text=str(e)))
        return dict(results=say, work=screen(u))

    @app.post("/api/update-workbook")
    async def update_own(u: Editor, files: Annotated[list[UploadFile], File()]):
        from starlette.concurrency import run_in_threadpool
        data = await data_of(files[0])
        s = work.need()
        free(s)

        def run():
            with work.making:
                return update_workbook(data, s.result, s.config)
        new, report = await run_in_threadpool(run)
        name = f"{Path(files[0].filename.replace(chr(92), '/')).stem} updated {s.result.as_on:%d.%m.%Y}.xlsx"
        work.made["own"] = dict(stamp=s.stamp, files={name: new}, packs=None, say=[])
        accounts.note(u["name"], "Own workbook updated", f"{name}, {len(report.changes)} cells")
        return dict(name=name, report=report.__dict__, work=screen(u))

    # ---------------------------------------------------------------- email
    def drafts(s: State) -> tuple[mail.MailSettings, list[mail.Draft]]:
        ready = work.ready_files(s)
        if "workbook" not in ready or "slides" not in ready:
            raise WorkError("Make the workbook, and the deck and packs, before the emails")
        deck = {n: d for n, d in ready["slides"]["files"].items() if n.endswith(".pptx")}
        settings = mail.load_settings(work.mail, s.config)
        return settings, mail.make_drafts(s.found, s.notes, settings, ready["workbook"]["files"], deck, ready["slides"]["packs"])

    def seen(settings: mail.MailSettings, ds: list[mail.Draft]) -> str:
        """What the user saw. A change after that asks for a fresh look."""
        x = [settings.sender, *((d.key, d.to, d.cc, d.subject, d.body, [(n, hashlib.sha256(b).hexdigest()) for n, b in d.files.items()]) for d in ds)]
        return hashlib.sha256(json.dumps(x).encode()).hexdigest()

    def back_to(request: Request) -> str:
        """Where Microsoft sends the person back. IT enters the same address, and for localhost the port does not matter."""
        base = os.environ.get("BVA_URL", "").rstrip("/") or f"http://localhost:{request.url.port or 80}"
        return f"{base}/api/mail/microsoft/back"

    @app.get("/api/mail/microsoft/start")
    def microsoft_start(request: Request, u: Reviewer):
        s = mail.load_settings(work.mail, load_config(work.seed))
        if not s.tenant or not s.client:
            raise WorkError("Fill the two IDs from IT first")
        return RedirectResponse(signed_in.start(u["name"], s.tenant, s.client, back_to(request)), 302)

    @app.get("/api/mail/microsoft/back")
    def microsoft_back(state: str = "", code: str = "", error: str = "", error_description: str = ""):
        # The browser sends no cookie here, since it comes from Microsoft. The one time state says who began.
        try:
            who, a = signed_in.finish(state, code, error_description or error)
            accounts.note(who, "Signed in to Microsoft", a.mail)
            say = f"You are signed in as {a.mail}. Close this tab and go back to the app."
        except microsoft.MicrosoftError as e:
            say = str(e)
        return HTMLResponse(f"<!doctype html><title>Budget Vs Actual</title><body style='font:16px Verdana,sans-serif;padding:60px'><p>{html.escape(say)}</p>")

    @app.get("/api/mail/settings")
    def mail_settings(request: Request, _: Editor):
        s = mail.load_settings(work.mail, load_config(work.seed))
        return dict(settings=s.model_dump(mode="json"), password_ready=bool(os.environ.get("BVA_MAIL_PASSWORD")), back=back_to(request))

    @app.put("/api/mail/settings")
    def put_mail_settings(x: dict, request: Request, u: Reviewer):
        try:
            s = mail.MailSettings(**x)
        except ValidationError as e:
            raise WorkError(e.errors()[0]["msg"].removeprefix("Value error, ")) from None
        mail.save_settings(work.mail, s)
        accounts.note(u["name"], "Email settings changed", "Microsoft 365" if s.way == "microsoft" else s.host)
        return mail_settings(request, u)

    @app.get("/api/mail/preview")
    def preview(u: Editor):
        s = work.need()
        settings, ds = drafts(s)
        sent = mail.read_log(work.runs, s.result.as_on)
        a = signed_in.of(u["name"])
        return dict(seen=seen(settings, ds), log=sent, way=settings.way, account=a and a.mail, drafts=[dict(
            key=d.key, name=d.name, to=d.to, cc=d.cc, subject=d.subject, body=d.body, problems=d.problems(), outside=mail.outsiders(d, settings),
            files=[dict(name=n, size=len(b)) for n, b in d.files.items()],
            sent=[r for r in sent if r["key"] == d.key and not r["trial"] and r["status"] in (mail.SENT, mail.TRIED)]) for d in ds])

    @app.get("/api/mail/drafts")
    def draft_files(u: Editor):
        settings, ds = drafts(work.need())
        f = io.BytesIO()
        with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
            for d in ds:
                z.writestr(f"{safe(d.name)}.eml", mail.eml(d, settings.sender))
        accounts.note(u["name"], "Email drafts downloaded")
        return attachment("Email drafts.zip", f.getvalue())

    @app.post("/api/mail/send")
    def send_mail(x: SendIn, u: Reviewer):
        with work.making:  # one sending at a time, so a double click cannot send twice
            s = work.need()
            settings, ds = drafts(s)
            if x.seen != seen(settings, ds):
                raise WorkError("The figures, notes or addresses have changed since the preview. Please look at the emails again")
            pick = [d for d in ds if d.key in x.keys]
            if not pick or len(pick) != len(set(x.keys)):
                raise WorkError("Choose the emails to send")
            gone = {r["key"] for r in mail.read_log(work.runs, s.result.as_on) if not r["trial"] and r["status"] in (mail.SENT, mail.TRIED)}
            if not x.trial_to and not x.again and (twice := [d.name for d in pick if d.key in gone]):
                raise WorkError(f"Already sent for this date: {', '.join(twice)}. Tick Send again if you want that")
            folder = save(s, u["name"])
            done = mail.send(settings, x.password or os.environ.get("BVA_MAIL_PASSWORD", ""), pick, mail.logger(folder, u["name"]), x.trial_to,
                             signed_in.of(u["name"]))
        for r in done:
            accounts.note(u["name"], "Trial email" if r["trial"] else "Email", f"{r['name']} to {', '.join(r['to'])}: {r['status']} {r['detail']}")
        return dict(results=done, preview=preview(u))

    # ---------------------------------------------------------------- projects, cost centres and budgets
    def taken() -> set[tuple[str, str]]:
        """Project and head of the choices made in Entries that still hold."""
        last = {(d.key, d.cost_centre, d.account): d for d in load_decisions(work.decisions)}
        return {(d.project, d.head_code) for d in last.values() if d.project}

    def register(u: dict) -> dict:
        got, problem = None, ""
        try:
            got = work.lines()
        except WorkError as e:
            problem = str(e)
        config = got[0] if got else load_config(work.seed)
        lines = got and got[1]
        found = cost_centres(lines, config)
        spent = {}
        if lines is not None:
            counted = lines[lines["action"].isin([Action.COUNT, Action.MANAGEMENT_FEE])]
            spent = {k: round(float(v), 2) for k, v in counted.groupby(["project", "head_code"])["net"].sum().items()}
        projects = []
        for p in config.projects:
            x = get_project(config, p.code)
            d = x.model_dump(mode="json") | dict(code=p.code)
            for k in [*d["links"], *(k for h in d["heads"] for k in h["links"])]:
                k["say"] = pattern_text(k["pattern"]) if k["pattern"] else ""
            for h in d["heads"]:
                h["spent"] = spent.get((p.code, h["code"]), 0.0)
            projects.append(d)
        grants = []
        if lines is not None:
            opening = {}
            for f in work.info()["files"]:
                if f["kind"] == "tb":
                    opening |= read_opening(f)
            grants = [dict(name=a, opening=opening.get(a)) for a in sorted(set(lines["Account"][lines["Account"].str.contains("^grant received", case=False)]))]
        return dict(projects=projects, cost_centres=found, categories=[c.value for c in Category], grant_accounts=grants, gl=lines is not None, problem=problem)

    def read_opening(f: dict) -> dict:
        t = trial_balance(f["sha"], work.path(f))
        return {a: round(-float(o), 2) for a, o in zip(t["Account"], t["opening"])}

    def change(f) -> Config:
        with work.lock:
            old = load_config(work.seed)
            return store.save(work.seed, work.runs / "config_history", old, f(old))

    @app.get("/api/projects")
    def get_projects(u: Anyone):
        return register(u)

    def as_on() -> date | None:
        d = work.info()["as_on"]
        return date.fromisoformat(d) if d else None

    @app.post("/api/projects")
    def new_project(x: ProjectIn, u: Reviewer):
        change(lambda c: put_project(c, None, x, u["name"], date.today(), as_on())[0])
        accounts.note(u["name"], "Project added", x.name)
        return register(u)

    @app.put("/api/projects/{code}")
    def set_project(code: str, x: ProjectIn, u: Reviewer):
        change(lambda c: put_project(c, code, x, u["name"], date.today(), as_on(), taken())[0])
        accounts.note(u["name"], "Project changed", x.name)
        return register(u)

    @app.delete("/api/projects/{code}")
    def delete_project(code: str, u: Reviewer):
        change(lambda c: drop_project(c, code, taken()))
        accounts.note(u["name"], "Project deleted", code)
        return register(u)

    @app.post("/api/cost-centres")
    def place(x: PlaceIn, u: Reviewer):
        if x.back:
            change(lambda c: bring_back(c, x.cost_centres))
        else:
            if x.project and not x.head_code:
                raise WorkError("Choose the budget head")
            change(lambda c: place_cost_centres(c, x.cost_centres, x.project, x.head_code))
        what = "Cost centres brought back" if x.back else "Cost centres placed" if x.project else "Cost centres left out"
        accounts.note(u["name"], what, f"{len(x.cost_centres)}: {', '.join(x.cost_centres[:5])}")
        return register(u)

    @app.get("/api/projects-excel")
    def projects_excel(_: Anyone, empty: bool = False):
        name = "Projects and budgets format.xlsx" if empty else "Projects and budgets.xlsx"
        return Response(write_book(None if empty else load_config(work.seed)), media_type=KINDS[".xlsx"],
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/api/projects-excel")
    async def load_projects(u: Reviewer, file: Annotated[UploadFile, File()]):
        data, names = await data_of(file), []

        def put(c: Config) -> Config:
            new, found = read_book(data, c, u["name"], date.today(), taken())
            names.extend(found)
            return new
        change(put)
        accounts.note(u["name"], "Projects read from Excel", f"{len(names)}: {', '.join(names[:12])}")
        return register(u) | dict(read=names)

    # ---------------------------------------------------------------- settings
    @app.get("/api/settings")
    def get_settings(_: Reviewer):
        try:
            got = work.lines()
        except WorkError:
            got = None
        config = got[0] if got else load_config(work.seed)
        return dict(limits=plain.limits(config), accounts=plain.accounts(got and got[1], config), gl=bool(got),
                    choices=[dict(code=k, label=v) for k, v in plain.CHOICES.items()])

    @app.put("/api/settings/limits")
    def set_limits(x: plain.Limits, u: Reviewer):
        with work.lock:
            store.save_text(work.seed, work.runs / "config_history", plain.with_limits(work.seed, x))
        accounts.note(u["name"], "Alert limits changed")
        return get_settings(u)

    @app.put("/api/settings/account")
    def set_account(x: AccountIn, u: Reviewer):
        with work.lock:
            note = f"Set on the screen by {u['name']} on {date.today():%d.%m.%Y}"
            store.save_text(work.seed, work.runs / "config_history", plain.with_account(work.seed, load_config(work.seed), x.account, x.treatment, note))
        accounts.note(u["name"], "Account treatment changed", f"{x.account}: {plain.CHOICES[x.treatment] if x.treatment else 'as usual'}")
        return get_settings(u)

    # ---------------------------------------------------------------- config
    def tables() -> dict[str, Path]:
        return store.files(work.seed)

    @app.get("/api/config")
    def config_list(_: Reviewer):
        return {n: p.read_text(encoding="utf-8") for n, p in tables().items()}

    @app.put("/api/config/{name}")
    def put_config(name: str, x: TableIn, u: Reviewer):
        with work.lock:
            if name not in tables():
                raise HTTPException(404, "There is no such table")
            try:
                store.save_text(work.seed, work.runs / "config_history", {name: x.text})
            except ValidationError as e:
                first = e.errors()[0]
                raise WorkError(f"{' '.join(map(str, first['loc']))}: {first['msg']}") from None
            except (yaml.YAMLError, ValueError, TypeError, KeyError) as e:
                raise WorkError(f"This table cannot be read: {str(e)[:300]}") from None
        accounts.note(u["name"], "Config changed", name)
        return config_list(u)

    # ---------------------------------------------------------------- the screen
    @app.get("/api/{rest:path}")
    def nothing(rest: str):
        raise HTTPException(404, "There is no such address")

    @app.get("/{path:path}")
    def page(path: str):
        if not (WEB / "index.html").exists():
            return JSONResponse(dict(detail="The screen is not built. Run npm ci and npm run build in the web folder"), 503)
        asset = (WEB / path).resolve()
        if path and asset.is_file() and asset.is_relative_to(WEB.resolve()):
            return FileResponse(asset)
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    return app


def single_file(data: dict) -> bytes:
    """The dashboard as one HTML file that opens without the app. It holds totals only."""
    page = (WEB / "index.html").read_text(encoding="utf-8") if (WEB / "index.html").exists() else ""
    if not page:
        raise WorkError("The screen is not built, so the dashboard file cannot be made")

    def inline(m):
        body = (WEB / m[2].lstrip("./")).read_text(encoding="utf-8")
        return f"<style>{body}</style>" if m[1] == "link" else f'<script type="module">{body.replace("</script", "<" + chr(92) + "/script")}</script>'
    page = re.sub(r'<(link) rel="stylesheet"[^>]*href="([^"]+)"[^>]*>', inline, page)
    scripts = []
    page = re.sub(r'<(script)[^>]*src="([^"]+)"[^>]*></script>', lambda m: scripts.append(inline(m)) or "", page)
    page = re.sub(r'<link rel="(?:modulepreload|icon)"[^>]*>', "", page)
    text = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    tail = f'<script type="application/json" id="figures">{text}</script>{"".join(scripts)}</body>'
    before, _, after = page.rpartition("</body>")
    return (before + tail + after).encode("utf-8")
