"""Checks a finished workbook before anyone downloads it (ARCHITECTURE.md 11.3)."""
import os
import re
import shutil
import subprocess
import tempfile
import warnings
import zipfile
from pathlib import Path

import openpyxl
from lxml import etree

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
M = f"{{{NS['m']}}}"


def _pos(ref: str) -> tuple[int, int]:
    letters, digits = re.fullmatch(r"\$?([A-Z]+)\$?(\d+)", ref).groups()
    col = 0
    for ch in letters:
        col = col * 26 + ord(ch) - 64
    return int(digits), col


def _box(ref: str) -> tuple[int, int, int, int]:
    a, b = (ref.split(":") * 2)[:2]
    return (*_pos(a), *_pos(b))


def _sheet_problems(name: str, root, styles: int, strings: int) -> tuple[list[str], int]:
    out, string_cells, last_row = [], 0, 0
    masters, children = {}, []
    for row in root.iterfind("m:sheetData/m:row", NS):
        n, last_col = int(row.get("r")), 0
        if n <= last_row:
            out.append(f"{name}: row {n} is out of order")
        last_row = n
        span = [int(x) for x in row.get("spans", "1:16384").split(":")]
        for c in row.iterfind("m:c", NS):
            r, col = _pos(c.get("r"))
            if r != n or col <= last_col:
                out.append(f"{name}: cell {c.get('r')} is out of order")
            last_col = col
            if not span[0] <= col <= span[1]:
                out.append(f"{name}: cell {c.get('r')} is outside its row span")
            if int(c.get("s", 0)) >= styles:
                out.append(f"{name}: cell {c.get('r')} has a style that does not exist")
            if c.get("t") == "s":
                string_cells += 1
                if int(c.findtext("m:v", "-1", NS)) not in range(strings):
                    out.append(f"{name}: cell {c.get('r')} points to a text that does not exist")
            f = c.find("m:f", NS)
            if f is not None and f.get("t") == "shared":
                if f.get("ref"):
                    masters[f.get("si")] = _box(f.get("ref"))
                children.append((f.get("si"), r, col, c.get("r")))
    for si, r, col, ref in children:
        box = masters.get(si)
        if box is None or not (box[0] <= r <= box[2] and box[1] <= col <= box[3]):
            out.append(f"{name}: shared formula of {ref} has no range that covers it")
    merges = [(m.get("ref"), _box(m.get("ref"))) for m in root.iterfind("m:mergeCells/m:mergeCell", NS)]
    for i, (ref, a) in enumerate(merges):
        out += [f"{name}: merged cells {ref} and {other} overlap" for other, b in merges[:i]
                if a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]]
    return out, string_cells


def _without_ignorable(root):
    """The standard lets a file name extension namespaces as ignorable. The schema covers only the rest."""
    root = etree.fromstring(etree.tostring(root))
    mc = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Ignorable"
    drop = {"http://www.w3.org/XML/1998/namespace"} | {root.nsmap[p] for p in root.attrib.pop(mc, "").split() if p in root.nsmap}
    for e in list(root.iter(etree.Element)):
        for a in [a for a in e.attrib if etree.QName(a).namespace in drop]:
            del e.attrib[a]
    return root


def structure_problems(path: Path, schemas: Path | None = None) -> list[str]:
    """schemas: folder with sml.xsd. Taken from BVA_XSD_DIR when not given, and skipped when there is none."""
    schemas = schemas or (Path(os.environ["BVA_XSD_DIR"]) if os.environ.get("BVA_XSD_DIR") else None)
    xsd = etree.XMLSchema(etree.parse(str(schemas / "sml.xsd"))) if schemas else None
    out = []
    with zipfile.ZipFile(path) as z:
        parts = {n: etree.fromstring(z.read(n)) for n in z.namelist() if n.endswith((".xml", ".rels"))}
    sheets = {n: p for n, p in parts.items() if n.startswith("xl/worksheets/sheet")}
    styles = len(parts["xl/styles.xml"].findall("m:cellXfs/m:xf", NS))
    shared = parts.get("xl/sharedStrings.xml")
    strings = len(shared.findall("m:si", NS)) if shared is not None else 0
    used = 0
    for name, root in sheets.items():
        found, n = _sheet_problems(name, root, styles, strings)
        out, used = out + found, used + n
    if shared is not None and int(shared.get("count", used)) != used:
        out.append(f"sharedStrings count is {shared.get('count')}, and {used} cells use it")
    for x in parts["xl/workbook.xml"].iterfind("m:definedNames/m:definedName", NS):
        if x.get("localSheetId") and int(x.get("localSheetId")) >= len(sheets):
            out.append(f"defined name {x.get('name')} belongs to a sheet that does not exist")
    if xsd is not None:
        for name in [*sheets, "xl/workbook.xml", "xl/styles.xml", *(["xl/sharedStrings.xml"] if shared is not None else [])]:
            if not xsd.validate(_without_ignorable(parts[name])):
                out += [f"{name}: {e.message}" for e in list(xsd.error_log)[:5]]
    return out


# LibreOffice trusts the saved values of an xlsx unless it is told to recalculate always.
RECALC = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema">
<item oor:path="/org.openoffice.Office.Calc/Formula/Load"><prop oor:name="OOXMLRecalcMode" oor:op="fuse"><value>0</value></prop></item>
</oor:items>"""


def find_office() -> str | None:
    return shutil.which("soffice") or shutil.which("libreoffice") or next(
        (p for p in (r"C:\Program Files\LibreOffice\program\soffice.exe", "/Applications/LibreOffice.app/Contents/MacOS/soffice")
         if Path(p).exists()), None)


def worked_out(path: Path, timeout: int = 180) -> dict[tuple[str, str], object] | None:
    """Value of every formula after a full recalc in LibreOffice. None when LibreOffice is not installed."""
    values = all_worked_out([path], timeout)
    return values and values[0]


def all_worked_out(paths: list[Path], timeout: int = 180) -> list[dict[tuple[str, str], object]] | None:
    """The same for many files, opening LibreOffice once. The file names must differ."""
    office = find_office()
    if not office:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "profile", "user").mkdir(parents=True)
        Path(tmp, "profile", "user", "registrymodifications.xcu").write_text(RECALC, encoding="utf-8")
        subprocess.run([office, "--headless", f"-env:UserInstallation={Path(tmp, 'profile').as_uri()}", "--convert-to", "xlsx:Calc MS Excel 2007 XML",
                        "--outdir", str(Path(tmp, "out")), *map(str, paths)], check=True, capture_output=True, timeout=timeout)
        warnings.filterwarnings("ignore", message=".*extension is not supported", module="openpyxl")
        return [_formula_values(path, Path(tmp, "out", path.name)) for path in paths]


def _formula_values(path: Path, recalculated: Path) -> dict[tuple[str, str], object]:
    done = openpyxl.load_workbook(recalculated, read_only=True, data_only=True)
    asked = openpyxl.load_workbook(path, read_only=True)
    out = {}
    for ws in asked.worksheets:
        for f_row, v_row in zip(ws.iter_rows(), done[ws.title].iter_rows(max_col=ws.max_column)):
            for f, v in zip(f_row, v_row):
                if isinstance(f.value, str) and f.value.startswith("="):
                    out[ws.title, f.coordinate] = v.value
    done.close()
    asked.close()
    return out


def formula_errors(values: dict) -> list[str]:
    return [f"{s}!{c} gives {v}" for (s, c), v in values.items() if v is None or (isinstance(v, str) and v.startswith("#"))]
