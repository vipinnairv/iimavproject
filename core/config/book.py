"""Projects and budgets as an Excel file: one sheet to fill, and the same file back with everything the app knows.

Only the sheet "Budgets" is needed. The other sheets come with a file saved from the app and carry what the first
sheet has no column for. A project in the file takes the place of the project of the same name here. Others stay.
"""
import io
from datetime import date, datetime
from decimal import Decimal

import openpyxl
import xlsxwriter

from core.config.register import HeadIn, Link, ProjectIn, RegisterError, get_project, put_project, slug
from core.config.schema import Category, Config, CostCentreMap, Entity, OutOfScope, Project

MAIN = "Budgets"
COLUMNS = ["Project", "FCRA or Non FCRA", "Budget head", "Budget amount", "Cost centres", "Category", "Revised budget", "Group", "Source"]
FILL = COLUMNS[:6]
WIDTHS = [30, 18, 48, 17, 60, 28, 17, 22, 30]
# Sheet: (config table, how rows of one project are picked). All columns of the table are written.
MORE = {"Project details": "projects", "Overhead": "overhead_rules", "Cost centre rules": "cost_centre_map", "Left out": "out_of_scope",
        "Suggestions": "review_hints", "Startups": "startup_list", "Grant ledgers": "grant_ledgers", "Funds": "fund_lines", "Interest": "interest_map",
        "Reco items": "reco_items", "Entries by hand": "manual_entries"}
SEP = " ; "
GUIDE = ["Fill the sheet Budgets, one row for each budget head, and load this file in Projects and budgets.",
         "Write the project name on every row. A new name makes a new project.",
         "Cost centres are written as in ERPNext. Put a semicolon between two of them.",
         "Categories: " + ", ".join(c.value for c in Category) + ". It may be left empty.",
         "Overhead that is worked out as a percentage is set on the screen, after the file is loaded."]
EXAMPLE = [["Example Project", "FCRA", "Manpower Cost", 2500000, "Example Project :Manpower Cost - FC", "Manpower"],
           ["Example Project", "FCRA", "Travel", 450000, "Example Project :Travel - FC ; Example Project :Local Travel - FC", "Travel"]]


def _plain(m: CostCentreMap) -> bool:
    return bool(m.head_code) and not (m.account_pattern or m.valid_from or m.valid_to)


def write_book(config: Config | None = None) -> bytes:
    """With a config, everything in it. Without one, an empty file to fill."""
    out = io.BytesIO()
    book = xlsxwriter.Workbook(out, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    head = book.add_format(dict(bold=True, font_name="Arial", font_size=10, font_color="white", bg_color="#0057D9", valign="vcenter", border=1, border_color="#C9D3E3"))
    cell = book.add_format(dict(font_name="Arial", font_size=10))
    money = book.add_format(dict(font_name="Arial", font_size=10, font_color="#0000FF", num_format="#,##0.##"))
    bold = book.add_format(dict(font_name="Arial", font_size=12, bold=True))

    def sheet(name: str, columns: list[str], rows: list[list], widths: list[int], amounts: tuple = ()):
        s = book.add_worksheet(name)
        s.write_row(0, 0, columns, head)
        s.set_row(0, 22)
        for n, w in enumerate(widths):
            s.set_column(n, n, w, money if columns[n] in amounts else cell)
        for r, row in enumerate(rows, 1):
            for c, v in enumerate(row):
                if v is not None and v != "":
                    s.write(r, c, v)
        s.freeze_panes(1, 0)
        return s

    rows = []
    if config:
        names = {p.code: p for p in config.projects}
        links: dict[tuple, list[str]] = {}
        for m in config.cost_centre_map:
            if _plain(m):
                links.setdefault((m.project, m.head_code), []).append(m.cost_centre)
        for p in config.projects:
            for h in (h for h in config.budget_heads if h.project == p.code):
                rows.append([p.name, p.entity.value, h.head_label, float(h.fy_budget), SEP.join(links.get((p.code, h.head_code), [])),
                             h.category and h.category.value, None if h.revised_budget is None else float(h.revised_budget), h.report_group, h.source])
    columns = COLUMNS if config else FILL
    s = sheet(MAIN, columns, rows, WIDTHS[:len(columns)], ("Budget amount", "Revised budget"))
    s.data_validation(1, 1, 2000, 1, dict(validate="list", source=[e.value for e in Entity]))
    s.data_validation(1, 5, 2000, 5, dict(validate="list", source=[c.value for c in Category]))
    if config:
        data = config.model_dump(mode="json")
        labels = {(h.project, h.head_code): h.head_label for h in config.budget_heads}
        for title, table in MORE.items():
            items = [m.model_dump(mode="json") for m in config.cost_centre_map if not _plain(m)] if table == "cost_centre_map" else data[table]
            if not items:
                continue
            fields = list(items[0])
            body = []
            for r in items:
                x = dict(r)
                if "head_code" in x:
                    x["head_code"] = labels.get((x["project"], x["head_code"]))
                if "project" in x:
                    x["project"] = names[x["project"]].name
                body.append([SEP.join(v) if isinstance(v, list) else ("yes" if v else "no") if isinstance(v, bool) else v for v in (x[f] for f in fields)])
            sheet(title, fields, body, [26] * len(fields))
    g = book.add_worksheet("How to fill")
    g.set_column(0, 0, 30, cell)
    g.set_column(1, 5, 26, cell)
    g.write(0, 0, "How to fill", bold)
    for n, x in enumerate(GUIDE, 2):
        g.write(n, 0, x)
    g.write(8, 0, "Example", bold)
    g.write_row(9, 0, FILL, head)
    for n, x in enumerate(EXAMPLE, 10):
        g.write_row(n, 0, x)
    book.close()
    return out.getvalue()


def _text(v) -> str:
    return "" if v is None else str(v)


def _amount(v, where: str) -> Decimal:
    if isinstance(v, str):
        v = v.replace(",", "").replace("Rs", "").strip()
    try:
        d = Decimal(repr(v) if isinstance(v, float) else str(v))
        if not d.is_finite() or d < 0:
            raise ValueError
    except (ArithmeticError, ValueError):
        raise RegisterError(f"{where}: {v} is not an amount") from None
    return d.quantize(Decimal(1)) if d == d.to_integral_value() else d


def _rows(sheet) -> tuple[list[str], list[dict]]:
    lines = sheet.iter_rows(values_only=True)
    columns = [_text(c).strip() for c in next(lines, [])]
    return columns, [dict(zip(columns, r)) | {"#": n} for n, r in enumerate(lines, 2) if any(v not in (None, "") for v in r)]


def read_book(data: bytes, config: Config, who: str, today: date, used: set[tuple[str, str]] = frozenset()) -> tuple[Config, list[str]]:
    """Returns the new config and the names of the projects that were in the file."""
    try:
        book = openpyxl.load_workbook(io.BytesIO(data), data_only=True)
    except Exception:
        raise RegisterError("This Excel file could not be read") from None
    if MAIN not in book.sheetnames:
        raise RegisterError(f"There is no sheet named {MAIN} in this file. Use the Excel format from this screen")
    columns, rows = _rows(book[MAIN])
    if missing := [c for c in FILL[:4] if c not in columns]:
        raise RegisterError(f"The sheet {MAIN} has no column {', '.join(missing)}")
    groups: dict[str, list[dict]] = {}
    for r in rows:
        name = " ".join(_text(r["Project"]).split())
        if not name:
            raise RegisterError(f"Row {r['#']}: the project name is missing")
        groups.setdefault(name, []).append(r)
    if not groups:
        raise RegisterError(f"The sheet {MAIN} is empty")

    extra = {t: _rows(book[title])[1] for title, t in MORE.items() if title in book.sheetnames}
    code_of = {_text(r.get("name")): _text(r.get("code")) for r in extra.get("projects", [])}
    for name, items in groups.items():
        old = next((p for p in config.projects if p.name.casefold() == name.casefold()), None)
        config = _put(config, old and old.code, name, items, who, today, used)
        if not old and (code := code_of.get(name)) and code not in {p.code for p in config.projects}:
            config = _recode(config, config.projects[-1].code, code)
    config = _more(config, extra, {n.casefold() for n in groups}, "Cost centre rules" in book.sheetnames)
    return config, list(groups)


def _put(config: Config, code: str | None, name: str, items: list[dict], who: str, today: date, used) -> Config:
    was = get_project(config, code) if code else None
    known = {slug(h.label): h for h in was.heads} if was else {}
    entity, heads = None, []
    for r in items:
        where = f"Row {r['#']}"
        if e := _text(r["FCRA or Non FCRA"]).strip():
            entity = next((x for x in Entity if x.value.casefold() == e.casefold()), None)
            if not entity:
                raise RegisterError(f"{where}: write FCRA or Non FCRA")
        label = _text(r["Budget head"])
        if not label.strip():
            raise RegisterError(f"{where}: the budget head is missing")
        if r["Budget amount"] in (None, ""):
            raise RegisterError(f"{where}: the budget amount of {label.strip()} is missing")
        category = None
        if c := _text(r.get("Category")).strip():
            category = next((x for x in Category if x.value.casefold() == c.casefold()), None)
            if not category:
                raise RegisterError(f"{where}: {c} is not one of the categories")
        old = known.get(slug(label))
        links = [Link(cost_centre=c.strip()) for c in _text(r.get("Cost centres")).replace("\n", ";").split(";") if c.strip()]
        if old:
            links += [k for k in old.links if k.pattern or k.valid_from or k.valid_to]
        revised = r.get("Revised budget")
        heads.append((HeadIn(code=old and old.code, label=label, budget=_amount(r["Budget amount"], where), category=category or (old and old.category),
                             revised=_amount(revised, where) if revised not in (None, "") else old.revised if old and "Revised budget" not in r else None,
                             group=_text(r.get("Group")) or (old and old.group), carried=old and old.carried, received=old and old.received, links=links),
                      _text(r.get("Source"))))
    entity = entity or (was and was.entity)
    if not entity:  # ERPNext ends the name of a cost centre with the entity
        ends = {k.cost_centre.endswith("NFC") for h, _ in heads for k in h.links}
        if len(ends) != 1:
            raise RegisterError(f"Write FCRA or Non FCRA for {name}")
        entity = Entity.NON_FCRA if ends.pop() else Entity.FCRA
    x = (was or ProjectIn(name=name, entity=entity, heads=[])).model_copy(update=dict(name=was.name if was else name, entity=entity, heads=[h for h, _ in heads]))
    config, code = put_project(config, code, x, who, today, used=used)
    sources = iter(s for _, s in heads)
    config.budget_heads = [h.model_copy(update=dict(source=next(sources) or h.source)) if h.project == code else h for h in config.budget_heads]
    return config


def _recode(config: Config, old: str, new: str) -> Config:
    """A file saved from the app brings the short code of a project along, so earlier choices still find it."""
    data = config.model_dump()
    for t, rows in data.items():
        if isinstance(rows, list):
            for r in rows:
                if r.get("project") == old:
                    r["project"] = new
    data["projects"][-1]["code"] = new
    return Config.model_validate(data)


def _more(config: Config, extra: dict[str, list[dict]], names: set[str], rules: bool) -> Config:
    """The other sheets, as they are, for the projects that are in the file."""
    data = config.model_dump(mode="json")
    codes = {p.name.casefold(): p.code for p in config.projects}
    for r in extra.get("projects", []):  # a stopped project can be there without a budget
        name = _text(r.get("name"))
        if r.get("active") == "no" and name and name.casefold() not in codes and r.get("code") not in codes.values():
            data["projects"].append(Project(**{k: _value(Project, k, v) for k, v in r.items() if k in Project.model_fields and v not in (None, "")}).model_dump(mode="json"))
            codes[name.casefold()] = r["code"]
            names = names | {name.casefold()}
    inside = {codes[n] for n in names}
    heads = {(h.project, slug(h.head_label)): h.head_code for h in config.budget_heads}
    fields = Config.model_fields
    for table, rows in extra.items():
        model = fields[table].annotation.__args__[0]
        new = []
        for r in rows:
            x = {k: _value(model, k, v) for k, v in r.items() if k in model.model_fields and v not in (None, "")}
            if "project" in x:
                code = codes.get(x["project"].casefold())
                if code not in inside:
                    continue
                x["project"] = code
                if "head_code" in x:
                    x["head_code"] = heads.get((code, slug(x["head_code"])), x["head_code"])
            elif table == "projects":
                if codes.get(x.get("name", "").casefold()) not in inside:
                    continue
                x["code"] = codes[x["name"].casefold()]
            new.append(model(**x).model_dump(mode="json"))
        if table == "projects":
            by = {x["code"]: x for x in new}
            data[table] = [by.get(p["code"], p) for p in data[table]]
        elif table == "out_of_scope":
            mapped, there = {m.cost_centre for m in config.cost_centre_map}, {o["cost_centre"] for o in data[table]}
            data[table] += [OutOfScope(**x).model_dump() for x in new if x["cost_centre"] not in mapped | there]
        elif table == "cost_centre_map":
            data[table] = [m for m in data[table] if m["project"] not in inside or _plain(CostCentreMap(**m))] + new
        else:
            data[table] = [x for x in data[table] if x["project"] not in inside] + new
    return Config.model_validate(data)


def _value(model, field: str, v):
    kind = str(model.model_fields[field].annotation)
    if "list[" in kind:
        return [x.strip() for x in _text(v).split(SEP.strip()) if x.strip()]
    if v in ("yes", "no") and "bool" in kind:
        return v == "yes"
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, (int, float)) and "str" in kind:
        return str(v)
    return v
