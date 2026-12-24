"""The month the team is working on: its files, what was worked out from them, and the files made. Shared by all users."""
import hashlib
import json
import os
import threading
from dataclasses import asdict, dataclass
from datetime import date
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import pandas as pd

from core.checks.tieouts import FAIL, Check, apply_accepted, run_checks
from core.classify.lines import classify_lines
from core.config.decisions import load_decisions
from core.config.loader import SEED, load_config
from core.config.schema import ACTION_LABELS, Action, Config
from core.config.store import save_text
from core.engine.run import Result, compute
from core.ingest.erpnext_gl import read_gl
from core.ingest.trial_balance import read_tb, tb_date
from core.insights.metrics import FLAGS, Insights, insights
from core.insights.narrative import Notes, edited_problems, fixed_notes
from core.insights.style import problems as wording
from core.plans import load_plans, plan_gaps
from core.run_store import last_run

ROOT = Path(__file__).resolve().parents[1]
GL, TB = "gl", "tb"


class WorkError(ValueError):
    """Shown to the user as it is."""


@lru_cache(maxsize=8)
def _gl(digest: str, path: Path) -> pd.DataFrame:
    return read_gl(BytesIO(path.read_bytes()))


@lru_cache(maxsize=8)
def _tb(digest: str, path: Path) -> pd.DataFrame:
    return read_tb(BytesIO(path.read_bytes()))


@dataclass
class State:
    stamp: str  # changes with any figure, check or note
    figures: str
    config: Config
    lines: pd.DataFrame
    result: Result
    checks: list[Check]
    found: Insights
    notes: Notes
    fixed: Notes
    gaps: list[dict]
    before: date | None

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if c.status == FAIL]

    @property
    def names(self) -> dict[str, str]:
        return {p.code: p.name for p in self.config.projects if p.active}


class Work:
    def __init__(self, runs: Path, seed: Path = SEED):
        self.runs, self.seed = runs, seed
        self.folder = runs / "current"
        self.decisions, self.accepts, self.mail = runs / "decisions.csv", runs / "accepted_checks.csv", runs / "mail.yaml"
        self.lock = threading.RLock()  # one change or calculation at a time
        self.making = threading.Lock()
        self._state: tuple[str, State] | None = None
        self._lines: tuple[str, tuple[Config, pd.DataFrame]] | None = None
        self.made: dict[str, dict] = {}  # kind: stamp, files, packs, say
        self.saved: tuple[str, Path] | None = None

    # The list of files and the as on date, kept on disk so that a restart loses nothing.
    def info(self) -> dict:
        path = self.folder / "work.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else dict(files=[], as_on=None, notes=None)

    def _write(self, info: dict) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        new = self.folder / "work.new"
        new.write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(new, self.folder / "work.json")

    def path(self, f: dict) -> Path:
        return self.folder / f"{f['sha']}.xlsx"

    def add_file(self, name: str, data: bytes) -> dict:
        """Says by itself whether a file is a GL dump or a trial balance, and replaces the earlier one of that kind."""
        name = Path(name.replace("\\", "/")).name[:150]
        sha = hashlib.sha256(data).hexdigest()
        with self.lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            path = self.folder / f"{sha}.xlsx"
            path.write_bytes(data)
            info = self.info()
            keep = {f["sha"] for f in info["files"]}
            try:
                try:
                    df = _gl(sha, path)
                    new = dict(kind=GL, rows=len(df), first=str(df["Posting Date"].min().date()), last=str(df["Posting Date"].max().date()))
                except Exception as gl_error:
                    try:
                        df = _tb(sha, path)
                        new = dict(kind=TB, rows=len(df), first=None, last=str(tb_date(name)))
                    except Exception as tb_error:
                        trial = "trial" in name.lower()
                        why = tb_error if trial else gl_error
                        raise WorkError(f"{name}: {why}" if isinstance(why, ValueError) else f"{name} could not be read as an ERPNext export") from why
            except WorkError:
                if sha not in keep:
                    path.unlink(missing_ok=True)
                raise
            new |= dict(name=name, sha=sha, entity=str(df["entity"].iloc[0]))
            info["files"] = [f for f in info["files"] if (f["kind"], f["entity"]) != (new["kind"], new["entity"])] + [new]
            if not info["as_on"] and new["kind"] == GL:
                if (self.seed / "reporting_period.yaml").exists():
                    info["as_on"] = str(load_config(self.seed).reporting_period.as_on)
            self._write(info)
            self._tidy(info)
        return new

    def drop_file(self, sha: str) -> None:
        with self.lock:
            info = self.info()
            info["files"] = [f for f in info["files"] if f["sha"] != sha]
            self._write(info)
            self._tidy(info)

    def _tidy(self, info: dict) -> None:
        """Removes the working copies that are no longer used. Saved runs have their own copies."""
        used = {f["sha"] for f in info["files"]}
        for p in self.folder.glob("*.xlsx"):
            if p.stem not in used:
                p.unlink(missing_ok=True)

    def set_date(self, as_on: date) -> None:
        with self.lock:
            if not (self.seed / "reporting_period.yaml").exists():
                save_text(self.seed, self.runs / "config_history", {"reporting_period.yaml": f"as_on: {as_on}\n"})
            self._write(self.info() | dict(as_on=str(as_on)))

    def set_notes(self, state: State, notes: Notes) -> None:
        with self.lock:
            self._write(self.info() | dict(notes=dict(figures=state.figures, text=asdict(notes) | dict(log=[]))))

    def _key(self, info: dict) -> str:
        def seen(p: Path):
            return (p.name, p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else (p.name,)
        plans = self.runs / "plans" / str(info["as_on"])
        saved = sorted(str(p) for p in self.runs.glob("*/*/run.json"))
        return repr((info, *map(seen, [self.decisions, self.accepts, *sorted(self.seed.glob("*.*")), *sorted(plans.glob("*.json"))]), saved))

    def lines(self) -> tuple[Config, pd.DataFrame] | None:
        """Every GL entry up to the as on date with its place. None when there is no GL dump yet."""
        with self.lock:
            info = self.info()
            key = self._key(info | dict(notes=None))
            if self._lines and self._lines[0] == key:
                return self._lines[1]
            dumps = [f for f in info["files"] if f["kind"] == GL]
            if not dumps:
                return None
            config = load_config(self.seed)
            gl = pd.concat([_gl(f["sha"], self.path(f)) for f in dumps], ignore_index=True)
            if info["as_on"]:
                as_on = date.fromisoformat(info["as_on"])
                gl = gl[gl["Posting Date"].dt.date <= as_on]
                start = pd.Timestamp(as_on.year - (as_on.month < 4), 4, 1)
                if (gl["Posting Date"] < start).any():
                    raise WorkError(f"The GL dump has entries before {start:%d.%m.%Y}. Use the dump of one financial year, or change the as on date")
                if gl.empty:
                    raise WorkError("There is no entry up to this as on date")
            got = config, classify_lines(gl, config, load_decisions(self.decisions))
            self._lines = (key, got)
            return got

    def state(self) -> State | None:
        """None till there is a GL dump, an as on date and a project with a budget."""
        with self.lock:
            info = self.info()
            key = self._key(info)
            if self._state and self._state[0] == key:
                return self._state[1]
            if not info["as_on"] or not (got := self.lines()):
                return None
            (config, lines), as_on = got, date.fromisoformat(info["as_on"])
            if not {h.project for h in config.budget_heads} & {p.code for p in config.projects if p.active}:
                return None
            result = compute(lines, config, as_on)
            tbs = [(_tb(f["sha"], self.path(f)), tb_date(f["name"])) for f in info["files"] if f["kind"] == TB]
            before = last_run(self.runs, as_on)
            checks = apply_accepted(run_checks(lines, config, result, tbs, *(before or (None, None))), self.accepts, as_on)
            found = insights(result, config)
            fixed = fixed_notes(found, config, checks)
            gaps = plan_gaps(load_plans(self.runs, as_on), found)
            figures = _digest([str(as_on), [(c.id, c.status, c.detail) for c in checks if c.id != "backdated"], result.heads["actual"].round(2).tolist(),
                               result.heads["budget"].tolist(), result.overview[["funds", "books"]].round(2).values.tolist()])
            kept = info.get("notes")
            # Edited words belong to one set of figures. When the figures change, the fixed sentences come back.
            notes = Notes(**kept["text"]) if kept and kept["figures"] == figures else fixed
            stamp = _digest([figures, notes.management, notes.open_points, notes.projects, [(g["project"], g["planned"]) for g in gaps]])
            state = State(stamp, figures, config, lines, result, checks, found, notes, fixed, gaps, before and before[1])
            self._state = (key, state)
            return state

    def need(self) -> State:
        s = self.state()
        if s is None:
            info = self.info()
            missing = "the GL dump" if not any(f["kind"] == GL for f in info["files"]) else "a project with its budget" if info["as_on"] else "the as on date"
            raise WorkError(f"Add {missing} first")
        return s

    def ready_files(self, state: State) -> dict[str, dict]:
        return {k: m for k, m in self.made.items() if m["stamp"] == state.stamp}

    def outputs(self, state: State) -> dict[str, bytes]:
        return {n: d for m in self.ready_files(state).values() for n, d in m["files"].items()}


def _digest(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()[:20]


def records(df: pd.DataFrame, cols: list[str]) -> list[dict]:
    return [{c: _plain(v) for c, v in zip(cols, row)} for row in df[cols].itertuples(index=False)]


def _plain(v):
    if v is None or (isinstance(v, float) and v != v) or v is pd.NaT:
        return None
    if isinstance(v, pd.Timestamp):
        return f"{v:%Y-%m-%d}"
    if hasattr(v, "item"):
        v = v.item()
    return round(v, 4) if isinstance(v, float) else v


def figures(s: State) -> dict:
    """Totals only, for the dashboard. No GL entry is in here, so it can also go into the single file dashboard."""
    r, i = s.result, s.found
    order = {m: n for n, m in enumerate(r.months)}
    earned = r.interest[r.interest["status"] != "outside"].groupby(["project", "month"], as_index=False)["amount"].sum()
    end = i.as_on.year + (i.as_on.month >= 4)
    return dict(
        as_on=str(i.as_on), fy=f"{end - 1}-{end % 100:02d}", months=list(r.months.values()), total=i.total,
        pace=dict(elapsed=i.pace.elapsed, left=i.pace.left, used=[f"{m:%b-%y}" for m in i.pace.used], ahead=[f"{m:%b-%y}" for m, _ in i.pace.ahead]),
        projects=records(i.projects, ["project", "name", "entity", "budget", "actual", "balance", "used", "funds", "fund_balance", "books", "unreconciled",
                                      "burn", "expected", "unspent", "interest"]),
        heads=records(i.heads, ["project", "head_code", "head", "entity", "category", "budget", "actual", "balance", "used", "burn", "expected", "unspent",
                                "computed"]),
        monthly=[[p, h, order[m], round(float(v), 2)] for p, h, m, v in r.monthly.itertuples(index=False) if m in order and round(float(v), 2)],
        interest=[[p, order[m], round(float(v), 2)] for p, m, v in earned.itertuples(index=False) if m in order],
        flags=records(i.flags, ["project", "name", "head_code", "head", "kind", "amount", "budget", "actual", "used", "burn", "expected", "latest", "earlier"]),
        flag_labels=FLAGS, startups=records(i.startups, ["project", "name", "startups", "sanctioned", "paid", "paid_in_fy", "pending"]),
        gaps=s.gaps, notes=dict(management=s.notes.management, projects=s.notes.projects, open_points=s.notes.open_points, by_llm=s.notes.by_llm,
                                message=s.notes.message))


def details(s: State) -> dict:
    """The rest of the screen, for signed in users only."""
    def table(c: Check):
        if c.table is None:
            return None
        t = c.table.head(200)
        return dict(columns=[str(x) for x in t.columns], rows=[[_plain(v) for v in row] for row in t.itertuples(index=False)], count=len(c.table))
    every = [*s.notes.management, *s.notes.open_points, *(x for v in s.notes.projects.values() for x in v)]
    doubts = [*edited_problems(s.found, s.notes), *dict.fromkeys(f"{w}: {x[:80]}" for x in every for w in wording(x))]
    return dict(
        checks=[dict(id=c.id, title=c.title, status=c.status, detail=c.detail, table=table(c)) for c in s.checks],
        waiting=int((s.lines["status"] == "check").sum()), doubts=doubts, previous=s.before and str(s.before),
        recos=[dict(project=p, funds=r.funds, actual=r.actual, books=r.books, items=r.items, available=r.available, balance=r.balance,
                    difference=r.difference, unreconciled=r.unreconciled + 0.0) for p, r in s.result.recos.items()],
        actions=[dict(code=a.value, label=ACTION_LABELS[a], project=a != Action.LEAVE_OUT, head=a == Action.COUNT) for a in ACTION_LABELS],
        llm=bool(s.config.settings.llm_model))


def entries(s: State, status: str = "", project: str = "", head: str = "", month: str = "", entity: str = "", q: str = "", page: int = 0, size: int = 100,
            counted: bool = False) -> dict:
    x = s.lines
    if status:
        x = x[x["status"] == status]
    if counted:
        x = x[x["action"].isin([Action.COUNT, Action.MANAGEMENT_FEE])]
    if entity:
        x = x[x["entity"] == entity]
    if project:
        x = x[x["project"] == project]
    if head:
        x = x[x["head_code"] == head]
    if month:
        starts = {label: m for m, label in s.result.months.items()}
        if month not in starts:
            raise WorkError(f"There is no month {month}")
        x = x[x["Posting Date"].dt.to_period("M") == starts[month].to_period("M")]
    if q := q.strip().lower():
        hit = pd.Series(False, index=x.index)
        for c in ("Account", "Voucher No", "Cost Center", "Party", "Remarks"):
            hit |= x[c].str.lower().str.contains(q, regex=False)
        amount = q.replace(",", "")
        if amount.replace(".", "", 1).isdigit():
            hit |= x["net"].abs().round(2) == float(amount)
        x = x[hit]
    shown = x.sort_values(["Posting Date", "Voucher No"], ascending=False).iloc[page * size:(page + 1) * size]
    labels = {(h.project, h.head_code): h.head_label.strip() for h in s.config.budget_heads}
    names = {p.code: p.name for p in s.config.projects}
    rows = [dict(key=r["key"], date=f"{r['Posting Date']:%Y-%m-%d}", voucher=r["Voucher No"], type=r["Voucher Type"], account=r["Account"],
                 cost_centre=r["Cost Center"], party=r["Party"], remarks=r["Remarks"][:600], net=float(r["net"]), entity=r["entity"], status=r["status"],
                 action=_plain(r["action"]), project=_plain(r["project"]), project_name=names.get(r["project"]), head=_plain(r["head_code"]),
                 head_name=labels.get((r["project"], r["head_code"])), why=r["why"], hint_action=_plain(r["hint_action"]),
                 hint_project=_plain(r["hint_project"]), hint_head=_plain(r["hint_head"])) for r in shown.to_dict("records")]
    return dict(count=len(x), total=round(float(x["net"].sum()), 2), rows=rows, page=page, size=size)
