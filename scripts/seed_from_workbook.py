"""One-time extractor: builds config_seed/ from the 30.11.2026 workbook and the Nov 2026 GL dumps.

    uv run python -m scripts.seed_from_workbook <folder with the three files>

The files are opened for reading only. Nothing is written back to them.
"""
import csv
import re
import sys
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import openpyxl
import pandas as pd
import yaml

from core.config.loader import SEED, load_account_rules, load_config, load_settings
from core.config.schema import Category, CostCentreMap, OutOfScope, ReviewHint, Treatment, classify
from core.ingest.erpnext_gl import read_gl
from core.ingest.trial_balance import read_tb

# Overview name: (code, cost centre prefixes in the GL). No prefix means no cost centre in the dumps.
PROJECTS = {
    "MSDF 2": ("MSDF2", ["MSDF 2"]),
    "BMGF 2": ("BMGF2", ["BMGF 2"]),
    "BMGF WEE": ("WEE", ["BMGF-WEE"]),
    "GF AI4FI": ("AI4FI", ["GF AI4FI"]),
    "BMGF Fintech Innovations": ("FINTECH", ["Fintech Innovations"]),
    "MUFG GIFT City 26-27": ("MUFG_GIFT", ["MUFG GIFT 26-27"]),
    "MUFG IIMA Ventures 26-27": ("MUFG_IIMAV", []),
    "SISFS": ("SISFS", ["SISFS"]),
    "IDEX 2022": ("IDEX22", ["IDEX 22"]),
    "IIMAvericks": ("IIMAVERICKS", ["IIMAvericks", "Endowment Fund"]),
    "Shree N M Electrical": ("SNM", ["Shree NM Electricals Ltd"]),
    "Sona BLW": ("SONA", []),
}
# In the startup sheet only. It has no budget sheet in the workbook.
WFII = ("WFII", "BMGF WFII", ["BMGF WFII", "BMGF- WFII"])
# Rules given by Vipin Nair on 24.12.2026. (cost centre, account pattern): head label.
EXPLICIT = {
    # MUFG: startup support is Operations Exp, the rest is Administrative Exp.
    **{(cc, pattern): label
       for cc in ("MUFG GIFT 26-27 - FC", "MUFG GIFT 26-27: Operational Exp - FC",
                  "MUFG GIFT 26-27: Administrative Cost - FC")
       for pattern, label in (("^Financial Assistance", "Catalytic Support"),
                              ("^Overheads Expense", "CIIE Expense"), (None, "Manpower & Travel"))},
    # IDEX: one cost centre, split by account.
    ("IDEX 22 - NFC", "^(Financial Assistance|Legal and Professional)"): "Manpower",
    ("IDEX 22 - NFC", "^(Travelling|Office and Administrative)"): "Travel",
    ("IDEX 22 - NFC", "^(Programme|Web and Promotional)"): "Events / Outreach",
    ("IDEX 22 - NFC", None): None,
}
REPORT_GROUPS = {"Catalytic Support": "Operations Exp", "Manpower & Travel": "Administrative Exp",
                 "CIIE Expense": "Administrative Exp"}
BANK_CHARGES = {"BMGF2": "currency_gain", "WEE": "currency_gain", "AI4FI": "currency_gain", "SISFS": "management_fee"}
# Shown to F&A as suggestions, never applied without a click.
SUGGESTIONS = {
    "Endowment Fund - NFC": "IIMAvericks Fellowship Support - Financial Support",
    "Endowment Fund:IIMAvericks Fellowships - NFC": "IIMAvericks Fellowship Support - Financial Support",
    "Endowment Fund:Events - NFC": "IIMAvericks - Miscellaneous expenses",
    "Endowment Fund:Miscellaneous expenses - NFC": "IIMAvericks - Miscellaneous expenses",
}
# MSDF 2 takes overhead budget / direct budget, 12.4992% for FY 2026-27. Vipin Nair, 24.12.2026.
BUDGET_RATIO = {"MSDF2"}
# Grant received ledger and capital fund ledger in the books.
CAPITAL = "Non Recurring Expenditure Out of "
LEDGERS = {
    "MSDF2": ("Grant received from MSDF 2 - FC - FC", CAPITAL + "MSDF 2 - FC"),
    "BMGF2": ("Grant received from BMGF 2 - FC", CAPITAL + "BMGF 2 - FC"),
    "WEE": ("Grant received from BMGF WEE - FC", CAPITAL + "BMGF WEE - FC"),
    "AI4FI": ("Grant received from GF AI4FI - FC", None),
    "FINTECH": ("Grant received from BMGF (Fintech Innovations) - FC", None),
    "MUFG_GIFT": ("Grant received from MUFG Bank (GIFT City) 26-27 - FC", None),
    "SISFS": ("Grant received for Startup India Seed Fund Scheme (SISFS) - NFC", "Loan Fund out of Grants - NFC"),
    "IDEX22": ("Grant received from IDEX 22 - NFC", CAPITAL + "IDEX 22 - NFC"),
    "IIMAVERICKS": ("IIMA ENDOWMENT Fund - NFC", None),
    "SNM": ("Grant Received from Shree NM Electricals Pvt Ltd - NFC", None),
    "SONA": ("Grant received from Sona Blw Precision Forgings - NFC", CAPITAL + "Sona BLW - NFC"),
}
# Receipt Vs Actual in each project sheet: carry forward column, receipt column.
FUND_COLUMNS = {"MSDF2": ("AJ", "AK"), "BMGF2": ("AQ", "AR"), "WEE": ("U", "V"), "AI4FI": ("R", "S"),
                "MUFG_GIFT": (None, "H"), "MUFG_IIMAV": (None, "H"), "SISFS": ("BG", "BH"),
                "IDEX22": ("CW", "CX"), "IIMAVERICKS": ("J", "K"), "SNM": (None, "AO"), "SONA": ("BC", "BD")}
# Rows without a budget head. Carry forward cell of interest, and the currency gain row.
GAIN_ROW = {"BMGF2": 22, "WEE": 21, "AI4FI": 18}
INTEREST_CARRY = {"BMGF2": "AQ23", "WEE": "U22"}
BANK_CHARGE_CELL = {"BMGF2": ("BMGF 2.0", "E30"), "WEE": ("BMGF WEE", "E29")}
# (project, workbook sheet, amount cell, label). Items the GL cannot give.
RECO_ITEMS = [
    ("MSDF2", "MSDF 2.0", "AG38", "Interest of FY 2025-26 added to grant, not in carry forward"),
    ("BMGF2", "BMGF 2.0", "AO53", "Part of 3rd tranche not taken in this year receipts"),
    ("WEE", "BMGF WEE", "W38", "Currency gain shown as fund above, moved to Forex income in books"),
    ("AI4FI", "GF AI4FI", "P30", "Currency gain on 1st tranche, booked in Forex income"),
    ("FINTECH", "Fintech BMGF", "F43", "Interest of FY 2025-26 added to grant"),
    ("FINTECH", "Fintech BMGF", "F44", "Grant received over INR budget"),
    ("FINTECH", "Fintech BMGF", "F45", "FY 2025-26 expenses in books over this sheet"),
    ("IDEX22", "IDEX - 2022", "CT34", "Free money received, no budget head for it"),
    ("SONA", "Sona", "AZ20", "1st tranche of FY 2026-27 received, not yet in GL"),
]
INTEREST = {  # cost centre: (project, goes to the grant)
    "MSDF 2 - FC": ("MSDF2", True), "BMGF 2 - FC": ("BMGF2", True), "BMGF-WEE - FC": ("WEE", True),
    "SISFS - NFC": ("SISFS", True), "IDEX 22 - NFC": ("IDEX22", False), "IIMAvericks - NFC": ("IIMAVERICKS", False)}
STARTUP_NAMES = {"MUFG": "MUFG_GIFT", "Sona": "SONA", WFII[1]: WFII[0]}
CATEGORY_NAMES = {"Overhead and Management Fees": "Overhead"}
REF = re.compile(r"([+-]?)\(?(?:'([^']+)'|(\w+))!\$?([A-Z]+)\$?(\d+)")


@dataclass
class Head:
    code: str
    label: str
    budget: Decimal
    actual: float
    actual_formula: str
    source: str
    category: str | None


def strip_calculated_items(src: Path, dst: Path) -> None:
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        for item in zi.infolist():
            data = zi.read(item)
            if "pivotCache/pivotCacheDefinition" in item.filename:
                data = re.sub(rb"<calculatedItems\b.*?</calculatedItems>", b"", data, flags=re.S)
            zo.writestr(item, data)


class Book:
    """Formulas and saved values of the workbook, read once per sheet."""

    def __init__(self, path: Path):
        try:
            self._open(path)
        except (TypeError, ValueError, KeyError):
            copy = Path(tempfile.mkdtemp()) / "readable.xlsx"
            strip_calculated_items(path, copy)
            self._open(copy)
        self._cells = {}

    def _open(self, path: Path) -> None:
        self.books = [openpyxl.load_workbook(path, read_only=True, data_only=d) for d in (False, True)]

    def sheet(self, name: str) -> tuple[dict, dict]:
        # The size stored in a sheet can be out of date (Sona stops at AT but has data in AX),
        # and openpyxl trusts it, so the area to read is given here.
        if name not in self._cells:
            self._cells[name] = tuple(
                {c.coordinate: c.value for row in b[name].iter_rows(max_row=200, max_col=200) for c in row if c.value is not None}
                for b in self.books)
        return self._cells[name]

    def formula(self, name: str, ref: str):
        return self.sheet(name)[0].get(ref)

    def value(self, name: str, ref: str):
        return self.sheet(name)[1].get(ref)


def refs(formula) -> list[tuple[str, str, str]]:
    """(sign, sheet, cell) for every sheet reference in a formula."""
    return [(s or "+", q or w, c + r) for s, q, w, c, r in REF.findall(str(formula or ""))]


def dec(v) -> Decimal:
    """Excel keeps about 15 digits, so anything past 6 decimals is float noise."""
    d = round(Decimal(str(v or 0)), 6).normalize()
    return d.quantize(Decimal(1)) if d == d.to_integral_value() else d


def slug(label: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", label.upper()).strip("_")


def norm(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", label.lower()).strip()


def read_projects(b: Book) -> list[dict]:
    out, entity, o = [], None, "Combined Overview"
    for r in range(6, 24):
        a, name = str(b.value(o, f"A{r}") or ""), b.value(o, f"B{r}")
        if a.endswith("FCRA Projects"):
            entity = a.removesuffix(" Projects")
        elif name in PROJECTS:
            out.append(dict(code=PROJECTS[name][0], name=name, entity=entity,
                            sheet_name=refs(b.formula(o, f"D{r}"))[0][1],
                            bank_charges=BANK_CHARGES.get(PROJECTS[name][0], "grant_received"),
                            funds_as_per_books=name == "BMGF Fintech Innovations",  # as in the Overview, H11
                            one_line=name == "IDEX 2022"))
        elif name and not name.startswith("Total"):
            raise ValueError(f"new project in the Overview, add it to PROJECTS: {name}")
    if len(out) != len(PROJECTS):
        raise ValueError("a project in PROJECTS is missing from the Overview")
    out.append(dict(code=WFII[0], name=WFII[1], entity="FCRA", sheet_name=None, active=False))  # not considered for now
    return out


def read_categories(b: Book) -> dict[tuple[str, str], str]:
    out = {}
    for r in range(33, 42):
        label = b.value("Combined Overview", f"B{r}")
        category = Category(CATEGORY_NAMES.get(label, label)).value
        for _, sheet, cell in refs(b.formula("Combined Overview", f"D{r}")):
            if out.setdefault((sheet, cell), category) != category:
                raise ValueError(f"{sheet}!{cell} is in two categories")
    return out


def read_heads(b: Book, project: dict, categories: dict) -> list[Head]:
    """Each trend sheet has one block per project that points to the project sheet."""
    trend = "FCRA Monthly Trend" if project["entity"] == "FCRA" else "Monthly Trend"
    starts = [r for r in range(1, 200) if b.value(trend, f"A{r}") == project["name"]
              and b.value(trend, f"A{r + 1}") == "Budget Head"]
    if len(starts) != 1:
        raise ValueError(f"expected one block for {project['name']} in {trend}")
    heads, r = [], starts[0] + 2
    while (label := b.value(trend, f"A{r}")) != "Total":
        if label is None:
            raise ValueError(f"no Total row for {project['name']} in {trend}")
        if label != "Total Direct Cost":
            parts = refs(b.formula(trend, f"B{r}"))
            budget = sum((dec(b.value(s, c)) * (-1 if sign == "-" else 1) for sign, s, c in parts), Decimal(0))
            if abs(budget - dec(b.value(trend, f"B{r}"))) > Decimal("0.00001"):
                raise ValueError(f"budget of {project['name']} / {label} differs from {trend}!B{r}")
            _, sheet, cell = refs(b.formula(trend, f"M{r}"))[0]
            found = {categories[(s, c)] for _, s, c in parts if (s, c) in categories}
            heads.append(Head(slug(label), label, dec(budget), float(b.value(sheet, cell) or 0),
                              str(b.formula(sheet, cell) or ""),
                              "".join(f"{sign}{s}!{c}" for sign, s, c in parts).lstrip("+"),
                              found.pop() if len(found) == 1 else None))
        r += 1
    return heads


def overhead_rule(b: Book, project: dict, heads: list[Head]) -> dict | None:
    for h in (h for h in heads if h.category == "Overhead"):
        f = h.actual_formula
        if m := re.search(r"\*\s*([\d.]+)(%?)", f):
            rate = Decimal(m[1]) / (100 if m[2] else 1)
        elif project["code"] in BUDGET_RATIO:
            return dict(project=project["code"], method="budget_ratio")
        elif m := re.search(r"\*\s*([A-Z]+\d+)", f):  # rate kept in a cell
            rate = round(Decimal(str(b.value(project["sheet_name"], m[1]))), 4)
        elif re.search(r"SUM\(\w+\)\s*/\s*SUM", f):
            return dict(project=project["code"], method="budget_ratio")
        else:
            continue
        return dict(project=project["code"], method="percent_of_direct", rate=str(rate.normalize()))
    return None


def read_startups(b: Book) -> list[dict]:
    s, out = "Start up Support", []
    codes = {name: code for name, (code, _) in PROJECTS.items()} | STARTUP_NAMES
    for r in range(18, 200):
        if b.value(s, f"B{r}") == "Total":
            return out
        amount = {k: b.value(s, f"{c}{r}") for k, c in dict(
            sanctioned="F", tranche_1="G", tranche_2="H", paid="I", paid_in_fy="K", pending="J").items()}
        out.append(dict(project=codes[b.value(s, f"B{r}")], startup=b.value(s, f"C{r}").strip(),
                        nature=b.value(s, f"D{r}"), support_type=b.value(s, f"E{r}"),
                        **{k: None if v is None else str(dec(v)) for k, v in amount.items()},
                        remarks=b.value(s, f"L{r}")))
    raise ValueError("no Total row in the startup sheet")


def read_funds(b: Book, projects: list[dict], heads: dict[str, list[Head]]) -> list[dict]:
    out = []
    for p in (p for p in projects if p["sheet_name"]):
        code, sheet = p["code"], p["sheet_name"]
        carry, receipt = FUND_COLUMNS.get(code, (None, None))
        cells = lambda row: (carry and f"{carry}{row}", receipt and f"{receipt}{row}")  # noqa: E731

        def add(kind, c, r, head=None, **more):
            out.append(dict(project=code, kind=kind, head_code=head, carry_forward=str(dec(c and b.value(sheet, c))),
                            receipt=str(dec(r and b.value(sheet, r))), source=f"{sheet}!" + " and ".join(filter(None, (c, r)))) | more)
        for h in heads[code]:
            if receipt:
                add("head", *cells(int(re.search(r"\d+$", refs("'" + h.source.replace("!", "'!", 1))[0][2])[0])), h.code)
            else:  # Fintech keeps no receipt columns, what is left of the budget is the fund
                out.append(dict(project=code, kind="head", head_code=h.code, carry_forward=str(h.budget), receipt="0", source=h.source))
        if code in GAIN_ROW:
            add("currency_gain", *cells(GAIN_ROW[code]))
            if code in BANK_CHARGE_CELL:
                s, cell = BANK_CHARGE_CELL[code]  # typed in the cell, or taken off inside its formula
                out[-1]["bank_charges_taken"] = str(b.formula(s, cell)).rsplit("-", 1)[-1]
        if code in INTEREST_CARRY:
            add("interest", INTEREST_CARRY[code], None)
    first = re.match(r"=(\d+)\+", b.formula("SISFS", "BA6"))[1]  # opening + Q1 + Q2, and the quarters come from the GL
    out.append(dict(project="SISFS", kind="interest", carry_forward=first, receipt="0", source="SISFS!BA6, first figure"))
    return out


def read_reco_items(b: Book, funds: list[dict]) -> list[dict]:
    charges = sum(dec(f.get("bank_charges_taken")) for f in funds if f["project"] == "BMGF2")
    out = []
    for project, sheet, cell, label in RECO_ITEMS:
        amount, source = dec(b.value(sheet, cell)), f"{sheet}!{cell}"
        if project == "BMGF2":  # the bank charges have their own line in the app
            amount, source = amount - charges, f"{source} less bank charges {charges}"
        out.append(dict(project=project, label=label, amount=str(amount), source=source))
    out.append(dict(project="MUFG_IIMAV", label="Received on 17.11.2026, not yet in GL", amount=str(-dec(b.value("MUFG", "H18"))),
                    source="MUFG!L18. The Overview has it in books at J13, but it is in neither GL dump"))
    return out


def read_ledgers(folder: Path) -> list[dict]:
    opening = {}
    for pattern in ("FCRA_Trial_Balance*.xlsx", "Non_FCRA_Trial_Balance*.xlsx"):
        path = find(folder, pattern)
        opening |= {a: (o, path.name) for a, o in read_tb(path).set_index("Account")["opening"].items()}
    return [dict(project=p, grant_received_accounts=[grant], capital_fund_accounts=[capital] if capital else [],
                 opening_balance=str(dec(-round(opening[grant][0], 2))), source=f"{opening[grant][1]}, opening balance")
            for p, (grant, capital) in LEDGERS.items()]


def load_gl(path: Path) -> pd.DataFrame:
    rules, df = load_account_rules(), read_gl(path)
    treatment = [classify(rules, *x)[0] for x in zip(df["Account"], df["Voucher Type"], df["Remarks"])]
    df["expense"] = [t is Treatment.EXPENSE for t in treatment]
    df["bank_charge"] = [t is Treatment.BANK_CHARGE for t in treatment]
    return df


def idex_hints(b: Book) -> list[dict]:
    """Vouchers that the workbook's own IDEX list puts under another head than their account would."""
    sheet, cc = "IDEX - 2022", "IDEX 22 - NFC"
    rules = [(p, label) for (c, p), label in EXPLICIT.items() if c == cc and p]
    out = {}
    for r in range(4, 61):
        voucher, account, head = (b.value(sheet, f"{c}{r}") for c in ("DH", "DD", "DE"))
        by_account = next((label for p, label in rules if re.search(p, account or "")), None)
        if voucher and head != by_account:
            out[voucher, account] = dict(cost_centre=cc, voucher_no=voucher, account=account, project="IDEX22",
                                         head_code=slug(head), note=f"The 30.11.2026 workbook has this voucher under {head}")
    return list(out.values())


def map_cost_centres(gl: pd.DataFrame, entity: str, projects: list[dict], heads: dict[str, list[Head]]):
    """Map on an exact label match or on a total that ties to one head only. Never on likeness."""
    prefixes = [(p, code) for code, ps in [*PROJECTS.values(), (WFII[0], WFII[2])] for p in ps]
    names = {p["code"]: p["name"] for p in projects}
    mapped, unmapped = [], []
    for cc, lines in gl[gl["Cost Center"] != ""].groupby("Cost Center"):
        exp = lines[lines["expense"]]
        total = float(exp["net"].sum())
        bare = re.sub(r"\s*-\s*N?FC$", "", cc)
        if explicit := [(p, label) for (c, p), label in EXPLICIT.items() if c == cc]:
            owner = next(c for p, c in prefixes if bare.startswith(p))
            mapped += [dict(cost_centre=cc, account_pattern=p, project=owner, head_code=label and slug(label),
                            basis="given by F&A and", total=0) for p, label in explicit]
            continue
        code = next((c for p, c in prefixes if re.match(re.escape(p) + r"(?![\w-])", bare)), None)
        row = dict(cost_centre=cc, entity=entity, project=names.get(code, ""), lines=len(lines),
                   expense_lines=len(exp), expense_total=round(total, 2))
        if code in heads:
            label = norm(bare.split(":", 1)[1] if ":" in bare else bare)
            by_label = [h for h in heads[code] if norm(h.label) == label]
            by_total = [h for h in heads[code] if abs(total) >= 1 and abs(h.actual - total) < 1]
            hits = {h.code: h for h in by_label + by_total}
            if len(hits) == 1:
                h = next(iter(hits.values()))
                basis = " and ".join(["same name"] * bool(by_label) + ["total ties"] * (h in by_total))
                mapped.append(dict(cost_centre=cc, project=code, head_code=h.code, basis=basis, total=total))
                continue
            reason = "Head not clear" if len(exp) else "No expense lines"
            mapped.append(dict(cost_centre=cc, project=code, head_code=None, basis="project only and", total=0))
        elif code:
            reason = "Not considered for now"
        else:
            used = len(exp) or lines["bank_charge"].any()
            reason = "Project not in the workbook" if used else "No expense lines"
        unmapped.append(row | dict(reason=reason))
    return mapped, unmapped


def find(folder: Path, pattern: str) -> Path:
    hits = sorted(folder.glob(pattern))
    if len(hits) != 1:
        raise SystemExit(f"expected one file for {pattern} in {folder}, found {len(hits)}")
    return hits[0]


def golden_files(folder: Path) -> tuple[Path, dict[str, Path]]:
    return find(folder, "Catalyst*30.11.2026*.xlsx"), {
        "FCRA": find(folder, "FCRA_GL*Apr_26_to_Nov_26*.xlsx"),
        "Non FCRA": find(folder, "Non_FCRA_GL*Apr_26_to_Nov_26*.xlsx")}


def main(folder: Path, out: Path = SEED) -> None:
    workbook, dumps = golden_files(folder)
    b = Book(workbook)
    projects, categories = read_projects(b), read_categories(b)
    heads = {p["code"]: read_heads(b, p, categories) for p in projects if p["sheet_name"]}
    funds = read_funds(b, projects, heads)
    tables = dict(
        fund_lines=funds,
        reco_items=read_reco_items(b, funds),
        grant_ledgers=read_ledgers(folder),
        interest_map=[dict(account_pattern=load_settings().interest_accounts, cost_centre=cc, project=p,
                           treatment="receipt_to_grant_at_year_end" if to_grant else "income_only")
                      for cc, (p, to_grant) in INTEREST.items()],
        manual_entries=[dict(project="SNM", head_code="CIIE_EXPENSE", booked_on="2026-08-31",
                             amount=str(dec(b.value("Shree N M Electrical", "AK5"))),
                             source="Shree N M Electrical!AK5, in Aug-26 as per Monthly Trend. Not in the GL")],
        projects=projects,
        budget_heads=[dict(project=c, head_code=h.code, head_label=h.label, category=h.category,
                           fy_budget=str(h.budget), source=h.source,
                           report_group=REPORT_GROUPS.get(h.label) if c.startswith("MUFG") else None) for c, hs in heads.items() for h in hs],
        overhead_rules=[r for p in projects if p["sheet_name"] and (r := overhead_rule(b, p, heads[p["code"]]))],
        startup_list=read_startups(b),
        reporting_period=dict(as_on=datetime.strptime(
            re.search(r"\d{2}\.\d{2}\.\d{4}", b.value("Combined Overview", "A2"))[0], "%d.%m.%Y").date()),
    )
    for name, rows in tables.items():
        (out / f"{name}.yaml").write_text(yaml.safe_dump(rows, sort_keys=False, allow_unicode=True), encoding="utf-8")

    mapped, unmapped = [], []
    for entity, path in dumps.items():
        m, u = map_cost_centres(load_gl(path), entity, projects, heads)
        mapped += m
        unmapped += u
    hints = idex_hints(b) + [dict(cost_centre=cc, project="IIMAVERICKS", head_code=slug(label),
                                  note="Cost centre name is close to this head. Please confirm")
                             for cc, label in SUGGESTIONS.items()]
    outside = [u for u in unmapped if u["reason"] in ("Project not in the workbook", "Not considered for now")]

    def write(name: str, fields: list[str], rows: list[dict]) -> None:
        with open(out / f"{name}.csv", "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
    write("cost_centre_map", list(CostCentreMap.model_fields), mapped)
    write("review_hints", list(ReviewHint.model_fields), hints)
    write("out_of_scope", list(OutOfScope.model_fields), outside)
    write("unmapped_cost_centres", list(unmapped[0]), unmapped)

    load_config(out)  # fails here if any table does not hold together
    print(f"{len(projects)} projects, {sum(map(len, heads.values()))} heads, "
          f"{len(tables['overhead_rules'])} overhead rules, {len(tables['startup_list'])} startup rows")
    with_head = {m["cost_centre"] for m in mapped if m["head_code"]}
    print(f"{len(with_head)} cost centres mapped to a head, {len(unmapped)} not mapped, {len(hints)} suggestions")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]))
