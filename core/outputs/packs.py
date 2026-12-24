"""Pack of each project manager: slides, a one sheet spend plan and a draft email. Nothing is sent from here."""
import re
import tempfile
import zipfile
from datetime import date
from io import BytesIO
from pathlib import Path

import xlsxwriter

from core.config.schema import Config
from core.engine.actuals import overhead_rate
from core.engine.run import Result
from core.insights.metrics import FLAGS, Insights
from core.insights.narrative import Notes, project_email
from core.insights.words import day
from core.outputs.excel.make import WorkbookError
from core.outputs.excel.styles import FONT, STYLES
from core.outputs.excel.formulas import own_values
from core.outputs.excel.validate import all_worked_out, formula_errors, structure_problems
from core.outputs.excel.writer import cell
from core.outputs.ppt.builder import project_deck

SHEET = "Spend Plan"


def safe(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', " ", name).strip(" .")


def write_plan(target: Path, i: Insights, config: Config, code: str, values: dict | None = None) -> dict[str, float]:
    """One sheet. The yellow cells start at the present rate of spending. Returns what the total cells must come to."""
    r_, heads, values = i.of(code), i.heads[i.heads["project"] == code], values or {}
    rate = overhead_rate(config, code)
    wb = xlsxwriter.Workbook(str(target))
    f = {n: wb.add_format({"font_name": FONT, "font_size": 11} | s) for n, s in STYLES.items()}
    f["month"] = wb.add_format({"font_name": FONT, "font_size": 11, "num_format": "mmm-yy"} | STYLES["head_num"])
    f["words"] = wb.add_format({"font_name": FONT, "font_size": 11} | STYLES["plan"] | {"num_format": "@"})
    ws = wb.add_worksheet(SHEET)
    want: dict[str, float] = {}

    def put(row, col, v, style="text", expect=None):
        if isinstance(v, str) and v.startswith("="):
            ws.write_formula(row, col, v, f[style], values.get(cell(row, col), 0))
            if expect is not None:
                want[cell(row, col)] = expect
        elif isinstance(v, str):
            ws.write_string(row, col, v, f[style]) if v else ws.write_blank(row, col, None, f[style])
        else:
            ws.write_number(row, col, v, f[style])
    end = i.as_on.year + (i.as_on.month >= 4)
    put(0, 0, r_["name"], "title")
    put(1, 0, f"Spend plan from {day(i.as_on)} to 31.03.{end}. Amounts in INR", "small")
    put(2, 0, "Change the yellow cells to your own plan and send the file back to F&A. They are filled now at the rate of the last "
              f"{len(i.pace.used)} months.", "small")
    if rate:
        put(3, 0, "Overhead on direct cost")
        put(3, 1, float(rate), "rate")
    top, first, n = 5, 4, len(i.pace.ahead)
    total, after = first + n, first + n + 1
    labels = ["Budget head", "Budget", f"Actual till {day(i.as_on)}", "Balance"]
    for c, x in enumerate(labels):
        put(top, c, x, "head" if c == 0 else "head_num")
    for c, (m, share) in enumerate(i.pace.ahead, first):
        if share == 1:
            ws.write_datetime(top, c, m.to_pydatetime(), f["month"])
        else:
            put(top, c, f"Rest of {m:%b-%y}", "head_num")
    for c, x in ((total, "Total plan"), (after, "Balance after plan"), (after + 1, "Flag"), (after + 2, "Your remarks")):
        put(top, c, x, "head_num" if c <= after else "head_note")
    ws.set_row(top, 34)
    marks = i.flags[i.flags["project"] == code].groupby("head_code", sort=False)["kind"].agg(lambda k: ". ".join(FLAGS[x] for x in k))
    r = start = top + 1
    direct = heads[~heads["computed"]]
    planned = 0.0
    for h in [*direct.itertuples(), *heads[heads["computed"]].itertuples()]:
        put(r, 0, h.head)
        put(r, 1, h.budget, "num")
        put(r, 2, round(h.actual, 2), "num")
        put(r, 3, f"={cell(r, 1)}-{cell(r, 2)}", "num", h.balance)
        row_plan = 0.0
        for c, (_, share) in enumerate(i.pace.ahead, first):
            if h.computed:
                v = f"=SUM({cell(start, c)}:{cell(start + len(direct) - 1, c)})*$B$4" if len(direct) else 0
                put(r, c, v, "num")
                row_plan += sum(max(0, round(b * share)) for b in direct["burn"]) * float(rate)
            else:
                put(r, c, max(0, round(h.burn * share)), "plan")
                row_plan += max(0, round(h.burn * share))
        planned += row_plan
        put(r, total, f"=SUM({cell(r, first)}:{cell(r, total - 1)})" if n else 0, "num", row_plan)
        put(r, after, f"={cell(r, 3)}-{cell(r, total)}", "num", h.balance - row_plan)
        put(r, after + 1, marks.get(h.head_code, ""), "note")
        put(r, after + 2, "", "words")
        r += 1
    put(r, 0, "Total", "total")
    for c in range(1, after + 1):
        put(r, c, f"=SUM({cell(start, c)}:{cell(r - 1, c)})", "total_num",
            {1: r_["budget"], 2: r_["actual"], 3: r_["balance"], total: planned, after: r_["balance"] - planned}.get(c))
    for c in (after + 1, after + 2):
        put(r, c, "", "total")
    ws.conditional_format(start, after, r, after, {"type": "cell", "criteria": "<", "value": -0.5, "format": f["alert"]})
    if n and len(direct):
        ws.data_validation(start, first, start + len(direct) - 1, total - 1, {
            "validate": "decimal", "criteria": ">=", "value": 0, "error_title": "Spend plan", "error_message": "Give the amount in rupees, without text."})
    ws.set_column(0, 0, max(30, min(60, heads["head"].str.len().max() + 2)))
    ws.set_column(1, after, 14)
    ws.set_column(after + 1, after + 1, 46)
    ws.set_column(after + 2, after + 2, 40)
    ws.freeze_panes(top + 1, 1)
    ws.hide_gridlines(2)
    ws.set_landscape()
    ws.set_paper(9)
    ws.fit_to_pages(1, 0)
    wb.close()
    return want


def make_packs(i: Insights, result: Result, config: Config, notes: Notes) -> tuple[dict[str, dict[str, bytes]], list[str]]:
    """{project name: {file name: bytes}} and any notes for the user."""
    out, say = {}, []
    codes = list(i.projects["project"])
    with tempfile.TemporaryDirectory() as tmp:
        files = {c: Path(tmp, f"{n}.xlsx") for n, c in enumerate(codes)}
        want = {c: write_plan(p, i, config, c) for c, p in files.items()}
        values = all_worked_out(list(files.values()))
        if values is None:
            own = [own_values(p) for p in files.values()]
            values = own if all(own) else None
            say.append("LibreOffice is not on this computer, so the app worked out the formulas in the spend plans itself." if values else
                       "The formulas in the spend plans could not be tested on this computer. They show zeros till you press Enable Editing in Excel.")
        for n, code in enumerate(codes):
            name = i.of(code)["name"]
            if values is not None:
                got = {c: v for (_, c), v in values[n].items()}
                if bad := formula_errors(values[n]) or [f"{c} is {got[c]:,.2f}, not {v:,.2f}" for c, v in want[code].items() if abs(got[c] - v) > 0.05]:
                    raise WorkbookError(f"The spend plan of {name} is not right: {'; '.join(bad[:5])}")
                write_plan(files[code], i, config, code, got)
            if bad := structure_problems(files[code]):
                raise WorkbookError(f"The spend plan of {name} is not right: {'; '.join(bad[:5])}")
            tail = f"{safe(name)} {day(i.as_on)}"
            out[name] = {f"Budget Vs Actual {tail}.pptx": project_deck(i, result, notes, code), f"Spend Plan {tail}.xlsx": files[code].read_bytes(),
                         "Draft email.txt": project_email(i, notes, code).encode("utf-8")}
    return out, say


def zipped(packs: dict[str, dict[str, bytes]]) -> bytes:
    f = BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        for name, files in packs.items():
            for file, data in files.items():
                z.writestr(f"{safe(name)}/{file}", data)
    return f.getvalue()


def deck_name(as_on: date) -> str:
    return f"Budget Vs Actual {day(as_on)}.pptx"


def packs_name(as_on: date) -> str:
    return f"Project packs {day(as_on)}.zip"
