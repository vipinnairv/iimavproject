"""Spend plans sent back by project managers, and the gap against the run rate (ARCHITECTURE.md 12.1)."""
import json
import re
import zipfile
from datetime import date, datetime
from io import BytesIO
from pathlib import Path

import openpyxl

from core.config.schema import Config
from core.engine.actuals import overhead_heads, overhead_rate
from core.insights.metrics import Insights

SHEET, TOP, FIRST = "Spend Plan", 6, 5  # heading row and first month column of the pack file


class PlanError(ValueError):
    """The plan cannot be taken, with the reason for the user."""


def _clean(v) -> str:
    return " ".join(str(v or "").split())


def read_plan(data: bytes, i: Insights, config: Config) -> dict:
    """Amount by head and month. Overhead is worked out again here, so a changed formula in the file does no harm."""
    try:
        ws = openpyxl.load_workbook(BytesIO(data), data_only=True)[SHEET]
    except (KeyError, zipfile.BadZipFile, OSError) as e:
        raise PlanError("This is not a spend plan file of the app") from e
    codes = {_clean(p.name): p.code for p in config.projects if p.active}
    code = codes.get(_clean(ws["A1"].value))
    if not code:
        raise PlanError(f"The project in cell A1 is {_clean(ws['A1'].value) or 'empty'}, and it is not in the app")
    m = re.search(r"from (\d\d)\.(\d\d)\.(\d{4})", str(ws["A2"].value))
    if not m:
        raise PlanError("The date in cell A2 is missing")
    as_on = date(int(m[3]), int(m[2]), int(m[1]))
    if as_on != i.as_on:
        raise PlanError(f"This plan is from {as_on:%d.%m.%Y}, and the run is as on {i.as_on:%d.%m.%Y}")
    head = [ws.cell(TOP, c).value for c in range(1, ws.max_column + 1)]
    want = [f"{x:%b-%y}" if share == 1 else f"Rest of {x:%b-%y}" for x, share in i.pace.ahead]
    got = [f"{x:%b-%y}" if isinstance(x, (date, datetime)) else _clean(x) for x in head[FIRST - 1:FIRST - 1 + len(want)]]
    if got != want or _clean(head[0]) != "Budget head":
        raise PlanError("The columns of the plan were changed. Use the file from the pack and change only the yellow cells")
    remark = next((n for n, x in enumerate(head, 1) if _clean(x) == "Your remarks"), None)
    rows = {_clean(ws.cell(r, 1).value): r for r in range(TOP + 1, ws.max_row + 1) if ws.cell(r, 1).value}
    mine = i.heads[i.heads["project"] == code]
    plan, remarks, wrong = {}, {}, []
    for h in mine.itertuples():
        r = rows.get(_clean(h.head))
        if r is None:
            raise PlanError(f"The row of {h.head} is missing")
        if remark and _clean(ws.cell(r, remark).value):
            remarks[h.head_code] = _clean(ws.cell(r, remark).value)[:500]
        if h.computed:
            continue
        amounts = []
        for n, month in enumerate(want):
            v = ws.cell(r, FIRST + n).value
            if v is None:
                v = 0
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                wrong.append(f"{h.head}, {month}: {_clean(v)[:30]}")
                v = 0
            amounts.append(round(float(v), 2))
        plan[h.head_code] = amounts
    if wrong:
        raise PlanError(f"These cells must be an amount of nil or more: {'; '.join(wrong[:5])}")
    if mine["computed"].any():
        rate = overhead_rate(config, code)
        plan[overhead_heads(config)[code]] = [round(sum(x) * rate, 2) for x in zip(*plan.values())]
    return dict(project=code, as_on=str(as_on), months=want, plan=plan, remarks=remarks)


def save_plan(root: Path, plan: dict, data: bytes, who: str) -> None:
    folder = root / "plans" / plan["as_on"]
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    # Every file is kept. The json is the plan in use, and it is the last one taken.
    (folder / f"{plan['project']} {now:%Y%m%d_%H%M%S_%f}.xlsx").write_bytes(data)
    (folder / f"{plan['project']}.json").write_text(json.dumps(plan | dict(taken_by=who, taken_at=now.isoformat(timespec="seconds")), indent=1),
                                                    encoding="utf-8")


def load_plans(root: Path, as_on: date) -> dict[str, dict]:
    folder = root / "plans" / str(as_on)
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))} if folder.is_dir() else {}


def plan_gaps(plans: dict[str, dict], i: Insights) -> list[dict]:
    """Per project: plan till 31 March against the run rate. gap = plan less run rate."""
    out = []
    for r in i.projects.itertuples():
        p = plans.get(r.project)
        rate = r.expected - r.actual
        planned = sum(map(sum, p["plan"].values())) if p else None
        heads = []
        if p:
            for h in i.heads[i.heads["project"] == r.project].itertuples():
                amount = sum(p["plan"].get(h.head_code, []))
                heads.append(dict(head_code=h.head_code, head=h.head, balance=h.balance, planned=amount, rate=h.expected - h.actual,
                                  gap=amount - (h.expected - h.actual), after=h.balance - amount, months=p["plan"].get(h.head_code, []),
                                  remark=p["remarks"].get(h.head_code, "")))
        out.append(dict(project=r.project, name=r.name, budget=r.budget, actual=r.actual, rate=rate, planned=planned,
                        gap=None if p is None else planned - rate, unspent=None if p is None else r.balance - planned,
                        months=p["months"] if p else [], heads=heads, taken_by=p and p["taken_by"], taken_at=p and p["taken_at"]))
    return out
