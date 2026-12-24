"""Bring F&A's own workbook to a new as on date (ARCHITECTURE.md section 5).

Works on the XML inside a copy of the file, since saving it any other way breaks the pivots. Only typed amounts are changed.
A cell with a formula stays as it is, and is listed when it does not agree with the app after a recalculation.
"""
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

from lxml import etree

from core.config.schema import Config
from core.engine.run import Result
from core.outputs.excel.validate import all_worked_out, formula_errors, structure_problems

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
M = f"{{{NS['m']}}}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
TYPED = re.compile(r"[\d\s.+\-*/()]+")
REF = re.compile(r"""("[^"]*")|((?:'(?:[^']|'')+'|[A-Za-z_][\w.]*)!\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?)"""
                 r"""|(?<![\w$.!'])(\$?)([A-Z]{1,3})(\$?)(\d+)(?![\w(])""")
SOURCE = re.compile(r"N\(('(?:[^']|'')+'|[\w.]+)!([A-Z]+\d+)\)")
MONTH = re.compile(r"[A-Z][a-z]{2}-\d\d")
TILL = re.compile(r"(?:till|as on) (\d\d\.\d\d\.\d{4})")
NEAR = 0.6  # rupee
BY_HAND = ["Grant receipts, carry forward and the reco items", "The startup register and its tranche dates", "Remarks and notes that mention a date"]


class UpdateError(ValueError):
    """The workbook cannot be updated, with the reason for the user."""


def number(col: str) -> int:
    n = 0
    for ch in col:
        n = n * 26 + ord(ch) - 64
    return n


def letters(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def move_columns(formula: str, start: int) -> str:
    """References to this sheet from column `start` go one to the right. Other sheets stay."""
    def change(m):
        if m[1] or m[2]:
            return m[0]
        n = number(m[4])
        return f"{m[3]}{letters(n + (n >= start))}{m[5]}{m[6]}"
    return REF.sub(change, formula)


def copy_right(formula: str) -> str:
    """The formula as Excel gives it when the cell is copied one column to the right."""
    def change(m):
        return m[0] if m[1] or m[2] else f"{m[3]}{m[4] if m[3] else letters(number(m[4]) + 1)}{m[5]}{m[6]}"
    return REF.sub(change, formula)


def widen(formula: str, first: int, last: int) -> str:
    """A range over all months gets the new month too."""
    return re.sub(rf"(?<![\w!'$]){letters(first)}(\d+):{letters(last)}\1(?!\d)", lambda m: f"{letters(first)}{m[1]}:{letters(last + 1)}{m[1]}", formula)


@dataclass
class Report:
    before: str
    after: str
    months_added: list[str] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)  # sheet, cell, what, old, new
    left: list[dict] = field(default_factory=list)  # sheet, cell, what, workbook, app
    by_hand: list[str] = field(default_factory=lambda: list(BY_HAND))
    tested: bool = True


class Sheet:
    def __init__(self, book: "Book", name: str, part: str):
        self.book, self.name, self.part = book, name, part
        self.root = etree.fromstring(book.files[part])
        self.data = self.root.find("m:sheetData", NS)
        self.rows = {int(r.get("r")): r for r in self.data}
        self.cells = {c.get("r"): c for c in self.data.iter(M + "c")}

    def formula(self, ref: str) -> str | None:
        c = self.cells.get(ref)
        f = c.find("m:f", NS) if c is not None else None
        return None if f is None else (f.text or "SHARED")

    def value(self, ref: str):
        c = self.cells.get(ref)
        v = c.findtext("m:v", None, NS) if c is not None else None
        if v is None:
            return None
        return self.book.text(int(v)) if c.get("t") == "s" else v if c.get("t") in ("str", "e") else float(v)

    def amount(self, ref: str) -> float:
        v = self.value(ref)
        return v if isinstance(v, float) else 0.0

    def typed(self, ref: str) -> bool:
        f = self.formula(ref)
        return f is None or bool(TYPED.fullmatch(f))

    def _clear(self, ref: str):
        c = self.cells[ref]
        for x in list(c):
            c.remove(x)
        c.attrib.pop("t", None)
        return c

    def put(self, ref: str, value: float, formula: str | None = None) -> None:
        c = self._clear(ref)
        if formula:
            etree.SubElement(c, M + "f").text = formula
        etree.SubElement(c, M + "v").text = f"{value:.10g}" if value != int(value) else str(int(value))

    def put_text(self, ref: str, text: str) -> None:
        c = self._clear(ref)
        c.set("t", "s")
        etree.SubElement(c, M + "v").text = str(self.book.add_text(text))

    def insert_after(self, col: int, first: int) -> None:
        """A new column after `col`, the last month. It copies the look and the formulas of `col`."""
        if self.root.find("m:mergeCells", NS) is not None or any(f.get("t") for f in self.data.iter(M + "f")):
            raise UpdateError(f"{self.name} has merged cells or shared formulas, so a month cannot be added safely")
        for f in self.data.iter(M + "f"):
            f.text = widen(move_columns(f.text, col + 1), first, col)
        for n, row in self.rows.items():
            row.attrib.pop("spans", None)
            new = None
            for c in row:
                at = number(re.match("[A-Z]+", c.get("r"))[0])
                if at > col:
                    c.set("r", f"{letters(at + 1)}{n}")
                elif at == col:
                    new = (c, etree.fromstring(etree.tostring(c)))
            if new:
                new[1].set("r", f"{letters(col + 1)}{n}")
                f = new[1].find("m:f", NS)
                if f is not None:
                    f.text = copy_right(f.text)
                elif new[1].get("t") != "s":
                    for x in list(new[1]):
                        new[1].remove(x)
                new[0].addnext(new[1])
        self.cells = {c.get("r"): c for c in self.data.iter(M + "c")}
        cols = self.root.find("m:cols", NS)
        if cols is not None:
            for c in list(cols):
                lo, hi = int(c.get("min")), int(c.get("max"))
                if lo <= col <= hi:
                    if lo == hi:
                        new = etree.fromstring(etree.tostring(c))
                        new.set("min", str(col + 1))
                        new.set("max", str(col + 1))
                        c.addnext(new)
                    else:
                        c.set("max", str(hi + 1))
                elif lo > col:
                    c.set("min", str(lo + 1))
                    c.set("max", str(hi + 1))
        size = self.root.find("m:dimension", NS)
        if size is not None and ":" in size.get("ref"):
            a, b = size.get("ref").split(":")
            m = re.fullmatch(r"([A-Z]+)(\d+)", b)
            size.set("ref", f"{a}:{letters(number(m[1]) + 1)}{m[2]}")


class Book:
    def __init__(self, data: bytes):
        try:
            with zipfile.ZipFile(BytesIO(data)) as z:
                self.order = z.namelist()
                self.files = {n: z.read(n) for n in self.order}
            self.workbook = etree.fromstring(self.files["xl/workbook.xml"])
            links = etree.fromstring(self.files["xl/_rels/workbook.xml.rels"])
        except (zipfile.BadZipFile, KeyError) as e:
            raise UpdateError("This is not an Excel workbook") from e
        target = {r.get("Id"): "xl/" + r.get("Target").removeprefix("/xl/") for r in links}
        self.parts = {s.get("name"): target[s.get(RID)] for s in self.workbook.iterfind("m:sheets/m:sheet", NS)}
        self.strings = etree.fromstring(self.files["xl/sharedStrings.xml"])
        self.items = list(self.strings.iterfind("m:si", NS))
        self.sheets: dict[str, Sheet] = {}

    def sheet(self, name: str) -> Sheet:
        if name not in self.sheets:
            if name not in self.parts:
                raise UpdateError(f"The workbook has no sheet {name}")
            self.sheets[name] = Sheet(self, name, self.parts[name])
        return self.sheets[name]

    def text(self, i: int) -> str:
        return "".join(t.text or "" for t in self.items[i].iter(M + "t"))

    def add_text(self, text: str) -> int:
        si = etree.SubElement(self.strings, M + "si")
        etree.SubElement(si, M + "t").text = text
        self.items.append(si)
        return len(self.items) - 1

    def change_date(self, old: str, new: str) -> None:
        for t in self.strings.iter(M + "t"):
            if t.text and old in t.text:
                t.text = re.sub(rf"(till|as on) {re.escape(old)}", rf"\g<1> {new}", t.text)

    def save(self) -> bytes:
        for s in self.sheets.values():
            self.files[s.part] = _xml(s.root)
        used = sum(len(re.findall(rb'<c [^>]*t="s"', self.files[p])) for p in self.parts.values())
        self.strings.set("count", str(used))
        self.strings.set("uniqueCount", str(len(self.items)))
        self.files["xl/sharedStrings.xml"] = _xml(self.strings)
        calc = self.workbook.find("m:calcPr", NS)
        if calc is None:
            calc = etree.Element(M + "calcPr")
            last = [e for t in ("sheets", "functionGroups", "externalReferences", "definedNames") for e in self.workbook.iterfind(f"m:{t}", NS)][-1]
            last.addnext(calc)
        calc.set("fullCalcOnLoad", "1")  # Excel works out every formula again on opening
        self.files["xl/workbook.xml"] = _xml(self.workbook)
        if self.files.pop("xl/calcChain.xml", None):
            for part, key in (("[Content_Types].xml", "PartName"), ("xl/_rels/workbook.xml.rels", "Target")):
                root = etree.fromstring(self.files[part])
                for e in [e for e in root if e.get(key, "").endswith("calcChain.xml")]:
                    root.remove(e)
                self.files[part] = _xml(root)
        out = BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for n in self.order:
                if n in self.files:
                    z.writestr(n, self.files[n])
        return out.getvalue()


def _xml(root) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _trend_sheets(book: Book) -> list[str]:
    return [n for n in book.parts if n.endswith("Monthly Trend")]


def update_workbook(data: bytes, result: Result, config: Config) -> tuple[bytes, Report]:
    book = Book(data)
    names = {p.name: p.code for p in config.projects if p.active}
    heads = {(h.project, " ".join(h.head_label.split())): h.head_code for h in config.budget_heads}
    months = [m.split(" ")[0] for m in result.months.values()]
    labels, starts = dict(zip(months, result.months.values())), dict(zip(months, result.months))
    monthly = {(p, h, m): float(v) for p, h, m, v in result.monthly.itertuples(index=False)}
    i = result.interest
    earned = i[i["status"] != "outside"].groupby(["project", "month"])["amount"].sum().to_dict()

    blocks = []  # trend sheet, header row, project, rows of heads, row of interest
    for name in _trend_sheets(book):
        s = book.sheet(name)
        project = head_row = None
        for r in sorted(s.rows):
            a = s.value(f"A{r}")
            a = " ".join(a.split()) if isinstance(a, str) else a
            if a in names and s.value(f"A{r + 1}") == "Budget Head":
                project, head_row = names[a], r + 1
                blocks.append((s, head_row, project, {}, []))
            elif project and a:
                if a.startswith("Interest earned"):
                    blocks[-1][4].append(r)
                elif (project, a) in heads:
                    blocks[-1][3][r] = heads[project, a]
    if not blocks:
        raise UpdateError("No Monthly Trend sheet with the projects of the config was found, so there is nothing to update")
    missing = [n for n, c in names.items() if c not in {b[2] for b in blocks}]
    if missing:
        raise UpdateError(f"The Monthly Trend sheets have no table for {', '.join(missing)}")

    # Months in the workbook, and the ones to add.
    old = None
    report = Report("", f"{result.as_on:%d.%m.%Y}")
    for s in {id(b[0]): b[0] for b in blocks}.values():
        row = next(b[1] for b in blocks if b[0] is s)
        have = [(number(re.match("[A-Z]+", ref)[0]), str(s.value(ref))) for ref in (c.get("r") for c in s.rows[row])
                if MONTH.match(str(s.value(ref)))]
        if [m[:6] for _, m in have] != months[:len(have)]:
            raise UpdateError(f"{s.name} has the months {have[0][1]} to {have[-1][1]}, and the app has {months[0]} to {months[-1]}")
        first, last = have[0][0], have[-1][0]
        found = TILL.search(str(s.value(f"{letters(last + 1)}{row}")))
        old = old or (found and found[1])
        for m in months[len(have):]:
            s.insert_after(last, first)
            last += 1
            if m not in report.months_added:
                report.months_added.append(m)
        for b in [b for b in blocks if b[0] is s]:
            _month_heads(s, b[1], first, labels)
        for r in [r for r in s.rows if r not in [b[1] for b in blocks if b[0] is s] and MONTH.match(str(s.value(f"{letters(first)}{r}")))]:
            _month_heads(s, r, first, labels)
    report.before = old or ""

    def change(s, ref, what, new, formula=None):
        was = s.amount(ref)
        if abs(was - new) > NEAR:
            s.put(ref, round(new, 2), formula)
            report.changes.append(dict(sheet=s.name, cell=ref, what=what, old=was, new=round(new, 2)))

    expected = {}  # cell with a formula or a typed amount in the project sheet: (what, amount as per app)
    for s, row, project, lines, interest in blocks:
        title = next(n for n, c in names.items() if c == project)
        cols = {str(s.value(c.get("r")))[:6]: re.match("[A-Z]+", c.get("r"))[0] for c in s.rows[row] if MONTH.match(str(s.value(c.get("r"))))}
        for r, code in [*lines.items(), *((r, None) for r in interest)]:
            what = f"{title}, {' '.join(str(s.value(f'A{r}')).split())}"
            by_month = [earned.get((project, starts[m]), 0.0) if code is None else monthly.get((project, code, starts[m]), 0.0) for m in months]
            for m, v in zip(months, by_month):
                ref = f"{cols[m]}{r}"
                if ref in s.cells and s.typed(ref):
                    change(s, ref, f"{what}, {m}", v)
            source = next((x for x in (SOURCE.fullmatch(s.formula(c.get("r")) or "") for c in s.rows[r]) if x), None)
            if source:
                sheet = book.sheet(source[1].strip("'").replace("''", "'"))
                total = sum(by_month)
                if source[2] in sheet.cells and sheet.typed(source[2]):
                    parts = [round(v, 2) for v in by_month if abs(v) >= 0.005]
                    change(sheet, source[2], what, total, "+".join(f"{v:.10g}" for v in parts).replace("+-", "-") if len(parts) > 1 else None)
                expected[sheet.name, source[2]] = (what, total)
    new_day = f"{result.as_on:%d.%m.%Y}"
    if old and old != new_day:
        book.change_date(old, new_day)
    return _finish(data, book, report, expected, result)


def _month_heads(s: Sheet, row: int, first: int, labels: dict[str, str]) -> None:
    for n, label in enumerate(labels.values()):
        ref = f"{letters(first + n)}{row}"
        if s.value(ref) != label:
            s.put_text(ref, label)


def _finish(data: bytes, book: Book, report: Report, expected: dict, result: Result) -> tuple[bytes, Report]:
    """Recalculate the old and the new file, list what does not agree, and stop on any new error."""
    out = book.save()
    with tempfile.TemporaryDirectory() as tmp:
        was, now = Path(tmp, "was.xlsx"), Path(tmp, "now.xlsx")
        was.write_bytes(data)
        now.write_bytes(out)
        faults = set(structure_problems(now)) - set(structure_problems(was))
        if faults:
            raise UpdateError(f"The updated file is not right: {'; '.join(sorted(faults)[:5])}")
        values = all_worked_out([was, now])
    if values is None:
        report.tested = False
        return out, report
    before, after = values
    if len(formula_errors(after)) > len(formula_errors(before)):
        fresh = sorted(set(formula_errors(after)) - set(formula_errors(before)))
        raise UpdateError(f"The update gives new formula errors: {'; '.join(fresh[:5])}")
    for (sheet, ref), (what, amount) in expected.items():
        s = book.sheet(sheet)
        got = after.get((sheet, ref), s.value(ref))
        got = float(got) if isinstance(got, (int, float)) else 0.0
        if abs(got - amount) > 1:
            report.left.append(dict(sheet=sheet, cell=ref, what=what, workbook=got, app=round(amount, 2)))
    # Saved values, so the file also reads right in a preview. Only where LibreOffice agreed with Excel before the update.
    original = Book(data)
    for name in {s for s, _ in after} & set(book.parts):
        s = book.sheet(name)
        same = original.sheet(name)
        moved = name in _trend_sheets(book) and report.months_added
        for (sheet, ref), v in after.items():
            if sheet != name or isinstance(v, bool) or not isinstance(v, (int, float)) or ref not in s.cells:
                continue
            x, y = before.get((name, ref)), same.value(ref)
            if moved or (isinstance(x, (int, float)) and isinstance(y, float) and abs(x - y) < 0.01):
                c = s.cells[ref]
                c.attrib.pop("t", None)
                tag = c.find("m:v", NS)
                if tag is None:
                    tag = etree.SubElement(c, M + "v")
                tag.text = repr(float(v)) if v != int(v) else str(int(v))
    return book.save(), report
