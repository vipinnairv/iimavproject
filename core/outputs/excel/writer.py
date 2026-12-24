"""Builds the Budget Vs Actual workbook with live formulas.

Budgets, carry forward, receipts, opening balances and reco items that the GL cannot give are typed in (blue text),
each with its source beside it. Everything else is a formula.
"""
from datetime import date
from pathlib import Path

import pandas as pd
import xlsxwriter
from xlsxwriter.utility import xl_col_to_name, xl_rowcol_to_cell

from core.checks.tieouts import Check
from core.config.schema import Category, Config, OverheadMethod
from core.engine.actuals import overhead_heads
from core.engine.run import Result
from core.engine.run_rate import pace
from core.insights.metrics import ABOVE, FLAGS, GOING, SPIKE, insights
from core.insights.narrative import Notes, fixed_notes
from core.outputs.excel import detail as d
from core.outputs.excel.styles import ACCENT, FONT, STYLES

DETAIL = {"FCRA": "GL Detail FCRA", "Non FCRA": "GL Detail Non FCRA"}
FIRST = 4  # first data row of a GL Detail sheet, counted from 0
BOLD = {"text": "total", "num": "total_num", "pct": "total_pct"}


def cell(row: int, col: int, fixed: bool = False) -> str:
    return xl_rowcol_to_cell(row, col, row_abs=fixed, col_abs=fixed)


class Sheet:
    """A worksheet that looks up the worked out value of each formula, so previews show figures too."""

    def __init__(self, book: "Builder", name: str):
        self.book, self.name, self.ws = book, name, book.wb.add_worksheet(name)

    def ref(self, row: int, col: int) -> str:
        return f"'{self.name}'!{cell(row, col)}"

    def put(self, row: int, col: int, value, style: str = "text") -> None:
        f = self.book.formats[style]
        if isinstance(value, str) and value.startswith("="):
            self.ws.write_formula(row, col, value, f, self.book.values.get((self.name, cell(row, col)), 0))
        elif value is None or value == "":
            self.ws.write_blank(row, col, None, f)
        elif isinstance(value, (date, pd.Timestamp)):
            self.ws.write_datetime(row, col, pd.Timestamp(value).to_pydatetime(), f)
        elif isinstance(value, str):
            self.ws.write_string(row, col, value, f)
        else:
            self.ws.write_number(row, col, float(value), f)

    def title(self, text: str, under: str) -> None:
        self.put(0, 0, text, "title")
        self.put(1, 0, under, "small")
        self.ws.set_row(0, 26)

    def section(self, row: int, text: str, last: int) -> int:
        for c in range(last + 1):
            self.put(row, c, text if c == 0 else "", "section")
        return row + 1

    def heads(self, row: int, labels: list, text: int = 1) -> int:
        for c, label in enumerate(labels):
            if isinstance(label, tuple):  # a month: (first day, format)
                self.ws.write_datetime(row, c, label[0].to_pydatetime(), label[1])
            else:
                self.put(row, c, label, "head" if c < text else "head_note" if label in self.book.text_heads else "head_num")
        self.ws.set_row(row, 32)
        return row + 1


class Builder:
    text_heads = {"Source", "Remarks", "Treatment", "Detail", "Result", "Entity", "Support", "Account", "What it is", "Group"}

    def __init__(self, target, lines: pd.DataFrame, config: Config, result: Result, checks: list[Check], values: dict,
                 notes: Notes | None = None):
        self.config, self.result, self.checks, self.values = config, result, checks, values
        self.insights = insights(result, config)
        self.words = notes or fixed_notes(self.insights, config, checks)
        self.wb = xlsxwriter.Workbook(target, {"nan_inf_to_errors": False})
        self.wb.formats[0].set_font_name(FONT)
        self.formats = {n: self.wb.add_format({"font_name": FONT, "font_size": 11} | s) for n, s in STYLES.items()}
        self.wb.set_calc_mode("auto")
        self.projects = [p for p in config.projects if p.active]
        self.labels = d.head_names(config)
        self.detail = d.detail_lines(lines, config, result.as_on)
        self.split = {p.code: self.accounts(p) for p in self.projects if p.one_line}
        self.day = f"{result.as_on:%d.%m.%Y}"
        self.months = []
        for start, label in result.months.items():
            tail = f' "{label[label.index("("):]}"' if "(" in label else ""
            self.months.append((start, self.wb.add_format(
                {"font_name": FONT, "font_size": 11, "num_format": "mmm-yy" + tail} | STYLES["head_num"])))
        self.at: dict[str, dict] = {}  # where each project keeps its figures

    def accounts(self, p) -> list[tuple[str, str]]:
        rows = self.detail[p.entity.value]
        rows = rows[(rows["Project"] == p.name) & (rows["Used as"] == d.EXPENSE)]
        return sorted(set(zip(rows["Budget head"], rows["Account"])))

    def sums(self, entity: str, **where) -> str:
        """SUMIFS on the GL Detail sheet. where: column name with _ for a space = a cell or a quoted text."""
        n = FIRST + max(len(self.detail[entity]), 1)

        def area(name):
            c = xl_col_to_name(d.COLUMNS.index(name))
            return f"'{DETAIL[entity]}'!${c}${FIRST + 1}:${c}${n}"
        parts = [area("Amount")]
        for k, v in where.items():
            parts += [area(k.replace("_", " ")), v]
        return f"SUMIFS({','.join(parts)})"

    def build(self) -> dict[tuple[str, str], float]:
        names = ["Overview", "Monthly Trend", *(p.name for p in self.projects), "Startup Support", "Spend Plan", "Insights", "Checks",
                 *DETAIL.values(), "Read Me"]
        self.sheets = {n: Sheet(self, n) for n in names}
        for p in self.projects:
            self.project(p)
        self.trend()
        self.overview()
        self.startups()
        self.spend_plan()
        self.insight_sheet()
        self.check_sheet()
        self.read_me()  # before GL Detail, which takes its list of uses from here
        for entity in DETAIL:
            self.detail_sheet(entity)
        for name, s in self.sheets.items():
            s.ws.hide_gridlines(2)
            s.ws.set_landscape()
            s.ws.set_paper(9)
            s.ws.fit_to_pages(1, 0)
            s.ws.set_footer("&L&A&RPage &P of &N")
        for n, row in [*((x, FIRST - 1) for x in DETAIL.values()), ("Spend Plan", 4)]:
            self.sheets[n].ws.repeat_rows(row)
        for n in DETAIL.values():
            self.sheets[n].ws.set_tab_color("#8A94A6")
        self.sheets["Overview"].ws.set_tab_color(ACCENT)
        self.sheets["Overview"].ws.activate()
        self.wb.close()
        return self.expected()

    def expected(self) -> dict[tuple[str, str], float]:
        """What the main formulas must come to, as worked out in Python."""
        out = {}
        monthly = self.result.monthly.set_index(["project", "head_code", "month"])["amount"]
        for x in self.result.overview.itertuples():
            at, reco = self.at[x.project], self.result.recos[x.project]
            for (row, col), v in ((at["funds"], reco.available), (at["fund_balance"], reco.balance), (at["books"], reco.books),
                                  (at["unreconciled"], reco.unreconciled), ((at["total"], at["cols"]["actual"]), x.actual)):
                out[x.name, cell(row, col)] = v
            for code, row in at["heads"].items():
                for i, m in enumerate(self.result.months):
                    out[x.name, cell(row, 2 + i)] = monthly.get((x.project, code, m), 0.0)
        for col, name in ((1, "budget"), (2, "actual"), (5, "funds"), (6, "fund_balance"), (7, "books")):
            out["Overview", cell(self.grand, col)] = self.result.overview[name].sum()
        for x in self.insights.heads.itertuples():
            row = self.plan_rows[x.project, x.head_code]
            out["Spend Plan", cell(row, 5)], out["Spend Plan", cell(row, 6)] = x.burn, x.expected
        out |= {("Insights", at): amount for at, amount in self.flag_cells.items()}
        return out

    # Project sheet

    def project(self, p) -> None:
        s, e, at = self.sheets[p.name], p.entity.value, {}
        self.at[p.code] = at
        n, first = len(self.months), 2
        actual, balance, used, last = first + n, first + n + 1, first + n + 2, first + n + 3
        s.title(p.name, f"{e} project, FY {self.fy()}, as on {self.day}. Amounts in INR")
        name = "$A$1"  # every SUMIFS on this sheet looks for the title
        r = s.section(3, "Budget Vs Actual", last)
        hdr = r
        r = s.heads(r, ["Budget head", "Budget", *self.months, "Actual", "Balance", "Utilised %", "Source"])
        heads = [h for h in self.config.budget_heads if h.project == p.code]
        over, rule = overhead_heads(self.config).get(p.code), next((x for x in self.config.overhead_rules if x.project == p.code), None)
        direct = [h for h in heads if h.head_code != over]
        overhead = [h for h in heads if h.head_code == over]
        at["heads"], at["hdr"], start = {}, hdr, r

        def tail(row, bold=False):
            b = (lambda k: BOLD[k]) if bold else (lambda k: k)
            s.put(row, actual, f"=SUM({cell(row, first)}:{cell(row, actual - 1)})", b("num"))
            s.put(row, balance, f"={cell(row, 1)}-{cell(row, actual)}", b("num"))
            s.put(row, used, f"=IF({cell(row, 1)}=0,0,{cell(row, actual)}/{cell(row, 1)})", b("pct"))

        def add_up(row, label, rows):
            s.put(row, 0, label, "total")
            for c in (1, *range(first, actual)):
                s.put(row, c, "=" + "+".join(cell(x, c) for x in rows) if len(rows) < 4 else
                      f"=SUM({cell(rows[0], c)}:{cell(rows[-1], c)})", "total_num")
            tail(row, True)
            s.put(row, last, "", "total")

        def head_row(row, h, formula):
            s.put(row, 0, self.labels[p.code, h.head_code])
            s.put(row, 1, h.fy_budget if h.revised_budget is None else h.revised_budget, "input")
            for i, c in enumerate(range(first, actual)):
                s.put(row, c, formula(c), "num")
            tail(row)
            group = f"{h.report_group}. " if h.report_group else ""
            s.put(row, last, f"{group}{h.source}", "note")
            at["heads"][h.head_code] = row

        def booked(row):
            return lambda c: "=" + self.sums(e, Project=name, Budget_head=f"$A{row + 1}", Used_as=f'"{d.EXPENSE}"',
                                             Month=xl_rowcol_to_cell(hdr, c, row_abs=True))
        for h in direct:
            head_row(r, h, booked(r))
            r += 1
        add_up(r, "Total direct cost" if overhead else "Total", list(range(start, r)))
        direct_row = r
        r += 1
        rate_row = None
        for h in overhead:
            if rule:
                rate_row = r + 3
                head_row(r, h, lambda c: f"={cell(direct_row, c)}*$B${rate_row + 1}")
            else:
                head_row(r, h, booked(r))
            r += 1
        if overhead:
            add_up(r, "Total", [direct_row, *(at["heads"][h.head_code] for h in overhead)])
        else:
            r = direct_row
        at.update(total=r, cols=dict(budget=1, actual=actual, balance=balance, used=used))
        total = r
        r += 2
        if rule:
            r = rate_row
            s.put(r, 0, "Overhead rate on direct cost")
            if rule.method is OverheadMethod.BUDGET_RATIO:
                s.put(r, 1, f"={cell(at['heads'][over], 1)}/{cell(direct_row, 1)}", "rate")
                s.put(r, 2, "Overhead budget by direct budget", "note")
            else:
                s.put(r, 1, rule.rate, "input_rate")
            s.put(r + 1, 0, "Bills booked in overhead cost centres")
            s.put(r + 1, 1, "=" + self.sums(e, Project=name, Used_as=f'"{d.COVERED}"'), "num")
            s.put(r + 1, 2, "Covered by the computed overhead, so not added again", "note")
            r += 3

        if p.code in self.split:
            r = s.section(r, "Split by budget head and account", last)
            r = s.heads(r, ["Budget head", "Account", *self.months, "Actual"], 2)
            top = r
            for head, account in self.split[p.code]:
                s.put(r, 0, head)
                s.put(r, 1, account)
                for c in range(first, actual):
                    s.put(r, c, "=" + self.sums(e, Project=name, Budget_head=f"$A{r + 1}", Account=f"$B{r + 1}", Used_as=f'"{d.EXPENSE}"',
                                                Month=xl_rowcol_to_cell(hdr, c, row_abs=True)), "num")
                s.put(r, actual, f"=SUM({cell(r, first)}:{cell(r, actual - 1)})", "num")
                r += 1
            s.put(r, 0, "Total", "total")
            s.put(r, 1, "", "total")
            for c in range(first, actual + 1):
                s.put(r, c, f"=SUM({cell(top, c)}:{cell(r - 1, c)})" if r > top else 0, "total_num")
            at["split_total"] = (r, actual)
            r += 2

        r = self.funds(s, p, at, r, name, last)
        r = self.reco(s, p, at, r, name, last)
        self.notes(s, p, at, r)
        s.ws.set_column(0, 0, 58)
        s.ws.set_column(1, 1, 44 if p.code in self.split else 14)
        s.ws.set_column(2, balance, 14)
        s.ws.set_column(used, used, 11)
        s.ws.set_column(last, last, 48)
        s.ws.freeze_panes(hdr + 1, 1)
        red = {"type": "cell", "criteria": "<", "value": -0.5, "format": self.formats["alert"]}
        s.ws.conditional_format(start, balance, total, balance, red)

    def funds(self, s, p, at, r, name, last) -> int:
        e = p.entity.value
        r = s.section(r, "Receipt Vs Actual", last)
        r = s.heads(r, ["Particulars", "Carry forward", "Receipt of the year", "Total receipt", "Actual", "Balance fund", "Spent % of receipt", "Source"])
        top, taken = r, 0
        kinds = {"currency_gain": "Currency Gain", "interest": "Interest"}

        def row(label, carry, receipt, source, spent=None, style="input"):
            nonlocal r
            s.put(r, 0, label)
            s.put(r, 1, carry, "input")
            s.put(r, 2, receipt, style)
            s.put(r, 3, f"={cell(r, 1)}+{cell(r, 2)}", "num")
            s.put(r, 4, spent or 0, "num")
            s.put(r, 5, f"={cell(r, 3)}-{cell(r, 4)}", "num")
            s.put(r, 6, f"=IF({cell(r, 3)}=0,0,{cell(r, 4)}/{cell(r, 3)})", "pct")
            s.put(r, 7, source, "note")
            r += 1
        placed = set()
        interest = "=-" + self.sums(e, Project=name, Used_as=f'"{d.INCOME}"') + "-" + self.sums(e, Project=name, Used_as=f'"{d.GRANT_INTEREST}"')
        lines = [f for f in self.config.fund_lines if f.project == p.code]
        for f in lines:
            taken += float(f.bank_charges_taken)
            if f.kind == "interest":
                row("Interest", f.carry_forward, interest, f"Carry forward: {f.source}. Interest of the year from the GL", style="num")
                continue
            spent = None
            if f.head_code:
                spent = f"={cell(at['heads'][f.head_code], at['cols']['actual'])}"
                placed.add(f.head_code)
            row(self.labels.get((p.code, f.head_code)) or kinds[f.kind], f.carry_forward, f.receipt, f.source, spent)
        earns = any(i.project == p.code and i.treatment.value == "receipt_to_grant_at_year_end" for i in self.config.interest_map)
        if earns and not any(f.kind == "interest" for f in lines):
            row("Interest", 0, interest, "Interest of the year from the GL", style="num")
        for code, x in at["heads"].items():
            if code not in placed:
                row(self.labels[p.code, code], 0, 0, "No receipt line in the workbook", f"={cell(x, at['cols']['actual'])}")
        less = f"-({self.sums(e, Project=name, Used_as=chr(34) + d.CHARGE + chr(34))}-{taken:g})"
        note = f"GL bank charges, less Rs {taken:,.0f} already taken off the receipts above" if taken else "GL bank charges"
        row("Bank charges reduced from receipts", 0, "=" + less, note, style="num")
        s.put(r, 0, "Total", "total")
        for c in range(1, 6):
            s.put(r, c, f"=SUM({cell(top, c)}:{cell(r - 1, c)})", "total_num")
        s.put(r, 6, f"=IF({cell(r, 3)}=0,0,{cell(r, 4)}/{cell(r, 3)})", "total_pct")
        s.put(r, 7, "", "total")
        at["funds"], at["fund_balance"] = (r, 3), (r, 5)
        return r + 2

    def reco(self, s, p, at, r, name, last) -> int:
        e, ledger = p.entity.value, next((g for g in self.config.grant_ledgers if g.project == p.code), None)
        r = s.section(r, f"Grant balance reco as on {self.day}", last)
        r = s.heads(r, ["Particulars", "Amount", "Source"])
        top = r

        def row(label, value, source, style="num", text="text"):
            nonlocal r
            s.put(r, 0, label, text)
            s.put(r, 1, value, style)
            s.put(r, 2, source, "note")
            r += 1
            return r - 1
        a = row("Balance fund as per Budget Vs Actual (A)", f"={cell(*at['fund_balance'])}", "Receipt Vs Actual above")
        opening = row("Grant ledger, opening balance of the year", ledger.opening_balance if ledger else 0,
                      ledger.source if ledger else "No grant ledger in the GL dumps", "input")
        moved = row("Grant ledger, movement of the year", "=-" + self.sums(e, Project=name, Used_as=f'"{d.GRANT}*"'),
                    ledger.grant_received_accounts[0] if ledger else "No grant ledger in the GL dumps")
        b = row("Grant balance as per books (B)", f"={cell(opening, 1)}+{cell(moved, 1)}", "Opening and movement above")
        diff = row("Difference (A) less (B)", f"={cell(a, 1)}-{cell(b, 1)}", "", "total_num", "total")
        items = r
        row("Expenses of the year, reversed against the grant at year end", f"={cell(at['total'], at['cols']['actual'])}", "Budget Vs Actual above")
        row("Capital fund entries already booked in the grant ledger", "=-" + self.sums(e, Project=name, Used_as=f'"{d.CAPITAL}"'), self.vouchers(p, d.CAPITAL))
        row("Expenses already reversed from the grant", "=" + self.sums(e, Project=name, Used_as=f'"{d.REVERSED}"'), self.vouchers(p, d.REVERSED))
        row("Interest still in income, goes to the grant at year end", "=" + self.sums(e, Project=name, Used_as=f'"{d.INCOME}"'), "GL interest accounts")
        row("Bank charges booked as expense, reduced from receipts above", "=" + self.sums(e, Project=name, Used_as=f'"{d.CHARGE}"'), "GL bank charges")
        for i in self.config.reco_items:
            if i.project == p.code:
                row(i.label, i.amount, i.source, "input")
        u = row("Unreconciled", f"={cell(diff, 1)}+SUM({cell(items, 1)}:{cell(r - 1, 1)})", "Within 5 on either side is rounding", "total_num", "total")
        at.update(books=(b, 1), unreconciled=(u, 1))
        limit = float(self.config.settings.reco_tolerance)
        s.ws.conditional_format(u, 1, u, 1, {"type": "cell", "criteria": "not between", "minimum": -limit, "maximum": limit, "format": self.formats["alert"]})
        return r + 1

    def vouchers(self, p, use) -> str:
        rows = self.detail[p.entity.value]
        found = list(dict.fromkeys(rows.loc[(rows["Project"] == p.name) & (rows["Used as"] == use), "Voucher No"]))
        return ", ".join(found[:6]) + (f" and {len(found) - 6} more" if len(found) > 6 else "") if found else "None in the GL"

    def notes(self, s, p, at, r) -> None:
        out = [f"{self.labels[m.project, m.head_code]} has a manual entry of Rs {float(m.amount):,.0f}. {m.source}"
               for m in self.config.manual_entries if m.project == p.code and m.booked_on <= self.result.as_on]
        if p.funds_as_per_books:
            out.append("The Overview shows the grant ledger balance as funds available.")
        if any(i.project == p.code and i.treatment.value == "income_only" for i in self.config.interest_map):
            out.append("Savings interest is in income and is not part of the grant. It is shown only in the Overview.")
        if out:
            r = s.section(r, "Notes", 7)
            for text in out:
                s.put(r, 0, text, "small")
                r += 1

    # Summary sheets

    def link(self, p, what) -> str:
        at, s = self.at[p.code], self.sheets[p.name]
        row, col = (at["total"], at["cols"][what]) if what in at["cols"] else at[what]
        return "=" + s.ref(row, col)

    def groups(self):
        for e in DETAIL:
            yield e, [p for p in self.projects if p.entity.value == e]

    def trend(self) -> None:
        s, n = self.sheets["Monthly Trend"], len(self.months)
        s.title("Monthly Trend", f"Expenses with overhead, and interest earned, till {self.day}. Amounts in INR")
        self.cat = {}

        def total(row, label, rows, last):
            s.put(row, 0, label, "total")
            for c in range(1, last + 1):
                s.put(row, c, "=" + ("+".join(cell(x, c) for x in rows) or "0"), "total_num")

        def line(row, label, formula, source_cols=n):
            s.put(row, 0, label)
            for c in range(1, n + 1):
                s.put(row, c, formula(c), "num")
            s.put(row, n + 1, f"=SUM({cell(row, 1)}:{cell(row, n)})", "num")
        r = s.section(3, "Project-wise expenses", n + 1)
        hdr = r
        r = s.heads(r, ["Project", *self.months, "Total"])
        subs, self.trend_rows = [], (hdr, None)
        for e, projects in self.groups():
            rows = []
            for p in projects:
                src = self.sheets[p.name]
                line(r, p.name, lambda c: "=" + src.ref(self.at[p.code]["total"], c + 1))
                rows.append(r)
                r += 1
            total(r, f"Total {e} projects", rows, n + 1)
            subs.append(r)
            r += 1
        total(r, "Grand total", subs, n + 1)
        self.trend_rows = (hdr, r)
        r = s.section(r + 2, "Budget head-wise expenses", n + 1)
        r = s.heads(r, ["Budget head", *self.months, "Total"])
        rows = []
        for c_ in Category:
            hits = [(h.project, h.head_code) for h in self.config.budget_heads if h.category is c_ and h.project in self.at]
            if not hits:
                continue
            name = {p.code: p.name for p in self.projects}
            line(r, c_.value, lambda c: "=" + "+".join(self.sheets[name[p]].ref(self.at[p]["heads"][h], c + 1) for p, h in hits))
            self.cat[c_] = (r, hits)
            rows.append(r)
            r += 1
        total(r, "Total", rows, n + 1)
        self.cat_total = r
        r = s.section(r + 2, "Interest earned", n + 1)
        r = s.heads(r, ["Project", *self.months, "Total"])
        rows, self.interest = [], {}
        earners = {i.project for i in self.config.interest_map}
        for p in self.projects:
            if p.code not in earners:
                continue
            uses = [u for u in (d.INCOME, d.GRANT_INTEREST, d.NOTE_ONLY)]
            line(r, p.name, lambda c: "=" + "".join("-" + self.sums(p.entity.value, Project=f"$A{r + 1}", Used_as=f'"{u}"',
                                                                  Month=xl_rowcol_to_cell(hdr, c, row_abs=True)) for u in uses))
            self.interest[p.code] = r
            rows.append(r)
            r += 1
        total(r, "Total", rows, n + 1)
        # Charts cannot scale to crores, so they read this small table.
        r = s.section(r + 2, "Figures for the charts, Rs Cr", n + 1)
        s.heads(r, ["", *self.result.months.values()])
        s.put(r + 1, 0, "Expenses")
        for c in range(1, n + 1):
            s.put(r + 1, c, f"={cell(self.trend_rows[1], c)}/10000000", "crore")
        self.chart_months = r
        r = s.heads(r + 3, ["Budget head", "Budget", "Actual"])
        self.chart_heads = (r, r + len(self.cat) - 1)
        names = {p.code: p.name for p in self.projects}
        for c_, (row, hits) in self.cat.items():
            s.put(r, 0, c_.value)
            s.put(r, 1, "=(" + "+".join(self.sheets[names[p]].ref(self.at[p]["heads"][h], 1) for p, h in hits) + ")/10000000", "crore")
            s.put(r, 2, f"={cell(row, n + 1)}/10000000", "crore")
            r += 1
        s.ws.set_column(0, 0, 36)
        s.ws.set_column(1, n + 1, 14)
        s.ws.freeze_panes(2, 1)

    def overview(self) -> None:
        s, t = self.sheets["Overview"], self.sheets["Monthly Trend"]
        s.title("Budget Vs Actual", f"CIIE Initiatives, FY {self.fy()}, as on {self.day}. Amounts in INR")
        cols = ["Project", "Budget", "Actual", "Balance", "Utilised %", "Funds available", "Balance fund", "Grant as per books", "Unreconciled"]
        last = len(cols) - 1
        r = s.section(3, "Project-wise", last)
        r = s.heads(r, cols)
        subs, names, top = [], [], r

        def total(row, label, rows, columns=range(1, last + 1)):
            for c in columns:
                s.put(row, c, f"=IF({cell(row, 1)}=0,0,{cell(row, 2)}/{cell(row, 1)})" if c == 4 else
                      "=" + ("+".join(cell(x, c) for x in rows) or "0"), "total_pct" if c == 4 else "total_num")
            s.put(row, 0, label, "total")
        for e, projects in self.groups():
            rows = []
            for p in projects:
                s.ws.write_url(r, 0, f"internal:'{p.name}'!A1", self.formats["text"], p.name)
                for c, what in ((1, "budget"), (2, "actual"), (3, "balance"), (7, "books"), (8, "unreconciled")):
                    s.put(r, c, self.link(p, what), "num")
                s.put(r, 4, f"=IF({cell(r, 1)}=0,0,{cell(r, 2)}/{cell(r, 1)})", "pct")
                s.put(r, 5, self.link(p, "books" if p.funds_as_per_books else "funds"), "num")
                s.put(r, 6, f"={cell(r, 5)}-{cell(r, 2)}", "num")
                rows.append(r)
                r += 1
            names.append((rows[0], rows[-1]) if rows else None)
            total(r, f"Total {e} projects", rows)
            subs.append(r)
            r += 1
        total(r, "Grand total", subs)
        self.grand = r
        s.ws.conditional_format(top, 4, r, 4, {"type": "data_bar", "bar_color": "#9DC0F5", "bar_solid": True, "min_type": "num", "min_value": 0,
                                              "max_type": "num", "max_value": 1})
        r = s.section(r + 2, "Budget head-wise", 4)
        r = s.heads(r, cols[:5] and ["Budget head", *cols[1:5]])
        rows, by_name = [], {p.code: p.name for p in self.projects}
        for c_, (tr, hits) in self.cat.items():
            s.put(r, 0, c_.value)
            s.put(r, 1, "=" + "+".join(self.sheets[by_name[p]].ref(self.at[p]["heads"][h], 1) for p, h in hits), "num")
            s.put(r, 2, "=" + t.ref(tr, len(self.months) + 1), "num")
            s.put(r, 3, f"={cell(r, 1)}-{cell(r, 2)}", "num")
            s.put(r, 4, f"=IF({cell(r, 1)}=0,0,{cell(r, 2)}/{cell(r, 1)})", "pct")
            rows.append(r)
            r += 1
        total(r, "Total", rows, range(1, 5))
        self.head_total = r
        r = s.section(r + 2, "Interest earned", 4)
        r = s.heads(r, ["Project", "Interest", "Treatment"])
        rows = []
        to_grant = {i.project for i in self.config.interest_map if i.treatment.value == "receipt_to_grant_at_year_end"}
        for code, tr in self.interest.items():
            s.put(r, 0, by_name[code])
            s.put(r, 1, "=" + t.ref(tr, len(self.months) + 1), "num")
            s.put(r, 2, "Goes to the grant at year end" if code in to_grant else "In income, not part of the grant", "note")
            rows.append(r)
            r += 1
        s.put(r, 0, "Total", "total")
        s.put(r, 1, "=" + ("+".join(cell(x, 1) for x in rows) or "0"), "total_num")

        def chart(kind, at_row, title, series):
            c = self.wb.add_chart(kind)
            for x in series:
                c.add_series(x)
            c.set_title({"name": title, "name_font": {"name": FONT, "size": 13, "bold": True}, "overlay": False})
            amounts = {"num_format": "0", "line": {"none": True}, "major_gridlines": {"visible": True, "line": {"color": "#E3E8F0"}}}
            if kind["type"] == "bar":  # in a bar chart the y axis is the one with the names
                c.set_y_axis({"reverse": True})
                c.set_x_axis({"visible": False, "major_gridlines": {"visible": False}})
            else:
                c.set_y_axis(amounts)
            c.set_legend({"position": "bottom"} if len(series) > 1 else {"none": True})
            c.set_size({"width": 620, "height": 330})
            s.ws.insert_chart(at_row, last + 2, c, {"description": title})
        n, m, (h1, h2) = len(self.months), self.chart_months, self.chart_heads
        chart({"type": "column"}, 3, "Monthly expenses, Rs Cr", [
            {"name": "Expenses", "categories": ["Monthly Trend", m, 1, m, n], "values": ["Monthly Trend", m + 1, 1, m + 1, n],
             "fill": {"color": ACCENT}, "gap": 60, "data_labels": {"value": True, "num_format": "0.0"}}])
        chart({"type": "bar"}, 21, "Budget and actual by head, Rs Cr", [
            {"name": label, "categories": ["Monthly Trend", h1, 0, h2, 0], "values": ["Monthly Trend", h1, c, h2, c],
             "fill": {"color": colour}, "gap": 50, "data_labels": {"value": True, "num_format": "0.0"}} for label, c, colour in (("Budget", 1, "#B9CDEE"), ("Actual", 2, ACCENT))])
        s.ws.set_column(0, 0, 36)
        s.ws.set_column(1, last, 16)
        s.ws.set_column(4, 4, 12)
        s.ws.set_column(last + 1, last + 1, 3)
        s.ws.freeze_panes(2, 1)

    def startups(self) -> None:
        s, rows = self.sheets["Startup Support"], [x for x in self.config.startup_list if x.project in self.at]
        names = {p.code: p.name for p in self.projects}
        s.title("Startup Support", f"Sanctioned, paid and pending, as on {self.day}. Amounts in INR")
        used = [p for p in self.projects if any(x.project == p.code for x in rows)]
        top = 3 + 1 + 1 + len(used) + 1 + 2 + 1  # first row of the list
        end = top + max(len(rows), 1) - 1
        area = lambda c: f"${xl_col_to_name(c)}${top + 1}:${xl_col_to_name(c)}${end + 1}"  # noqa: E731
        r = s.section(3, "By project", 9)
        r = s.heads(r, ["Project", "Startups paid in the year", "Sanctioned", "Paid till date", "Paid in the year", "Pending"])
        start = r
        for p in used:
            s.put(r, 0, p.name)
            s.put(r, 1, f'=COUNTIFS({area(0)},$A{r + 1},{area(7)},">0")', "int")
            for c, src in ((2, 3), (3, 6), (4, 7), (5, 8)):
                s.put(r, c, f"=SUMIFS({area(src)},{area(0)},$A{r + 1})", "num")
            r += 1
        s.put(r, 0, "Total", "total")
        for c in range(1, 6):
            s.put(r, c, f"=SUM({cell(start, c)}:{cell(r - 1, c)})" if used else 0, "total_num")
        r = s.section(r + 2, "Startups", 9)
        r = s.heads(r, ["Project", "Startup", "Support", "Sanctioned", "Tranche 1", "Tranche 2", "Paid till date", "Paid in the year", "Pending", "Remarks"], 3)
        assert r == top
        for x in rows:
            s.put(r, 0, names[x.project])
            s.put(r, 1, x.startup)
            s.put(r, 2, x.support_type)
            s.put(r, 3, x.sanctioned, "input")
            for c, v in ((4, x.tranche_1), (5, x.tranche_2)):
                s.put(r, c, v, "input")
            s.put(r, 6, x.paid if x.tranche_1 is None else f"={cell(r, 4)}+{cell(r, 5)}", "input" if x.tranche_1 is None else "num")
            s.put(r, 7, x.paid_in_fy, "input")
            s.put(r, 8, f"={cell(r, 3)}-{cell(r, 6)}", "num")
            s.put(r, 9, x.remarks, "note")
            r += 1
        s.ws.autofilter(top - 1, 0, end, 9)
        for c, w in enumerate((28, 52, 22, 14, 14, 14, 14, 14, 14, 48)):
            s.ws.set_column(c, c, w)
        s.ws.freeze_panes(2, 1)

    def spend_plan(self) -> None:
        s, p_ = self.sheets["Spend Plan"], pace(self.result.as_on, list(self.result.months))
        self.plan_rows = {}
        s.title("Spend Plan", f"To 31.03.{self.fy_end()}. Fill the yellow cells with the plan of each month. Amounts in INR")
        order = list(self.result.months)
        first, back = 2 + order.index(p_.used[0]), len(p_.used)
        ahead = p_.ahead
        s.put(2, 0, "Months left in the year", "text")
        s.put(2, 1, p_.left, "months")
        plain = self.wb.add_format({"font_name": FONT, "font_size": 11, "num_format": "mmm-yy"} | STYLES["head_num"])
        labels = ["Project", "Budget head", "Budget", "Actual", "Balance", "Monthly average" if p_.divisor < 1 else f"Monthly average, last {back} full months", "Expected by 31 March at this rate",
                  "Unspent at this rate", *((m, plain) if share == 1 else f"Rest of {m:%b-%y}" for m, share in ahead), "Total plan", "Balance after plan"]
        r = s.heads(4, labels, 2)
        plan, after, top = 8 + len(ahead), 9 + len(ahead), r
        for p in self.projects:
            src, at = self.sheets[p.name], self.at[p.code]
            for code, row in at["heads"].items():
                s.put(r, 0, p.name)
                s.put(r, 1, self.labels[p.code, code])
                for c, what in ((2, "budget"), (3, "actual")):
                    s.put(r, c, "=" + src.ref(row, at["cols"][what]), "num")
                s.put(r, 4, f"={cell(r, 2)}-{cell(r, 3)}", "num")
                s.put(r, 5, f"=SUM('{p.name}'!{cell(row, first)}:{cell(row, first + back - 1)})/{p_.divisor:.10g}", "num")
                s.put(r, 6, f"={cell(r, 3)}+{cell(r, 5)}*$B$3", "num")
                s.put(r, 7, f"={cell(r, 2)}-{cell(r, 6)}", "num")
                self.plan_rows[p.code, code] = r
                for c in range(8, plan):
                    s.put(r, c, None, "plan")
                s.put(r, plan, f"=SUM({cell(r, 8)}:{cell(r, plan - 1)})" if ahead else 0, "num")
                s.put(r, after, f"={cell(r, 4)}-{cell(r, plan)}", "num")
                r += 1
        s.put(r, 0, "Total", "total")
        s.put(r, 1, "", "total")
        for c in range(2, after + 1):
            s.put(r, c, f"=SUM({cell(top, c)}:{cell(r - 1, c)})", "total_num")
        s.ws.autofilter(top - 1, 0, r - 1, after)
        s.ws.conditional_format(top, 7, r - 1, 7, {"type": "cell", "criteria": "<", "value": -0.5, "format": self.formats["alert"]})
        s.ws.set_column(0, 0, 28)
        s.ws.set_column(1, 1, 52)
        s.ws.set_column(2, after, 15)
        s.ws.set_row(4, 48)
        s.ws.freeze_panes(5, 2)

    def insight_sheet(self) -> None:
        s, plan, i = self.sheets["Insights"], self.sheets["Spend Plan"], self.insights
        s.title("Insights", f"What to look at, as on {self.day}. The flags are as found when this file was made. Amounts in INR")
        r = s.section(3, "Notes", 8)
        for text in self.words.management:
            s.put(r, 0, text, "plain")
            r += 1
        r = s.section(r + 1, "Open points", 8)
        for text in self.words.open_points or ["There is no open point."]:
            s.put(r, 0, text, "plain")
            r += 1
        r = s.section(r + 1, "Flags", 8)
        s.put(r, 0, "Above, or will go above, the budget: the amount over it. Sudden rise: latest month less the average of the three before. "
                    "All others: balance of the head", "small")
        r = s.heads(r + 1, ["Project", "Budget head", "Flag", "Budget", "Actual", "Utilised %", "Monthly average", "Expected by 31 March", "Amount"], 3)
        top, order, self.flag_cells = r, list(self.result.months), {}
        latest = 2 + order.index(i.pace.used[-1])
        before = max(2, latest - 3)
        for x in i.flags.itertuples():
            at, src, row = self.at[x.project], self.sheets[x.name], self.plan_rows[x.project, x.head_code]
            line = at["heads"][x.head_code]
            for c, v in enumerate((x.name, x.head, FLAGS[x.kind])):
                s.put(r, c, v)
            for c, link in ((3, plan.ref(row, 2)), (4, plan.ref(row, 3)), (6, plan.ref(row, 5)), (7, plan.ref(row, 6))):
                s.put(r, c, f"={link}", "num")
            s.put(r, 5, f"=IF({cell(r, 3)}=0,0,{cell(r, 4)}/{cell(r, 3)})", "pct")
            if x.kind == ABOVE:
                amount = f"={cell(r, 4)}-{cell(r, 3)}"
            elif x.kind == GOING:
                amount = f"={cell(r, 7)}-{cell(r, 3)}"
            elif x.kind == SPIKE:
                amount = f"={src.ref(line, latest)}-AVERAGE('{x.name}'!{cell(line, before)}:{cell(line, latest - 1)})"
            else:
                amount = f"={cell(r, 3)}-{cell(r, 4)}"
            s.put(r, 8, amount, "num")
            self.flag_cells[cell(r, 8)] = x.amount
            r += 1
        if r > top:
            s.ws.autofilter(top - 1, 0, r - 1, 8)
        for c, w in enumerate((28, 58, 36, 15, 15, 12, 15, 15, 15)):
            s.ws.set_column(c, c, w)

    def check_sheet(self) -> None:
        s, o, t = self.sheets["Checks"], self.sheets["Overview"], self.sheets["Monthly Trend"]
        s.title("Checks", f"As on {self.day}. The first part is live, and the second is what the app found when it made this file")
        r = s.section(3, "Live checks", 3)
        r = s.heads(r, ["Check", "Difference", "Allowed", "Result"])
        top, limit = r, float(self.config.settings.reco_tolerance)
        rows = [("Project-wise actual less head-wise actual", f"={o.ref(self.grand, 2)}-{o.ref(self.head_total, 2)}", 1),
                ("Project-wise budget less head-wise budget", f"={o.ref(self.grand, 1)}-{o.ref(self.head_total, 1)}", 1),
                ("Overview actual less monthly trend", f"={o.ref(self.grand, 2)}-{t.ref(self.trend_rows[1], len(self.months) + 1)}", 1)]
        for e, projects in self.groups():
            # Lines moved to a head that is not on the project sheet would drop out of it, and this shows that.
            parts = []
            for p in projects:
                at, src = self.at[p.code], self.sheets[p.name]
                rule = any(x.project == p.code for x in self.config.overhead_rules)
                over = overhead_heads(self.config).get(p.code)
                parts.append("-" + src.ref(at["total"], at["cols"]["actual"]) + ("+" + src.ref(at["heads"][over], at["cols"]["actual"]) if rule else ""))
            rows.append((f"{e} expense lines in GL Detail less direct cost in the project sheets",
                         "=" + self.sums(e, Used_as=f'"{d.EXPENSE}"') + "".join(parts), 1))
            rows.append((f"{e} lines still to check", "=" + f"COUNTIFS('{DETAIL[e]}'!$J${FIRST + 1}:$J${FIRST + max(len(self.detail[e]), 1)},\"{d.CHECK}\")", 0))
        for p in self.projects:
            if "split_total" in self.at[p.code]:
                src = self.sheets[p.name]
                rows.append((f"{p.name}, split by account less actual", f"={src.ref(*self.at[p.code]['split_total'])}-{src.ref(self.at[p.code]['total'], self.at[p.code]['cols']['actual'])}", 1))
            rows.append((f"Grant reco of {p.name}", self.link(p, "unreconciled"), limit))
        for label, formula, allowed in rows:
            s.put(r, 0, label)
            s.put(r, 1, f"=ROUND({formula[1:]},2)", "num")
            s.put(r, 2, allowed, "num")
            s.put(r, 3, f'=IF(ABS({cell(r, 1)})<={cell(r, 2)},"Ties","To fix")', "note")
            r += 1
        s.ws.conditional_format(top, 3, r - 1, 3, {"type": "cell", "criteria": "==", "value": '"To fix"', "format": self.formats["alert"]})
        r = s.section(r + 1, "Found by the app", 3)
        r = s.heads(r, ["Check", "Result", "Detail"], 3)
        words = {"pass": "Ties", "fail": "To fix", "accepted": "Accepted", "note": "Note"}
        for c in self.checks:
            s.put(r, 0, c.title)
            s.put(r, 1, words[c.status], "note")
            s.put(r, 2, c.detail, "note")
            r += 1
        h = self.result.heads
        above = h[h["actual"] > h["budget"] + 1]
        if len(above):
            r = s.section(r + 1, "Heads above budget", 3)
            r = s.heads(r, ["Budget head", "Budget", "Actual", "Above budget by"])
            names = {p.code: p.name for p in self.projects}
            for x in above.itertuples():
                src, at = self.sheets[names[x.project]], self.at[x.project]
                s.put(r, 0, f"{names[x.project]}: {x.head.strip()}")
                s.put(r, 1, "=" + src.ref(at["heads"][x.head_code], 1), "num")
                s.put(r, 2, "=" + src.ref(at["heads"][x.head_code], at["cols"]["actual"]), "num")
                s.put(r, 3, f"={cell(r, 2)}-{cell(r, 1)}", "num")
                r += 1
        s.ws.set_column(0, 0, 72)
        s.ws.set_column(1, 3, 18)

    def detail_sheet(self, entity: str) -> None:
        s, rows = self.sheets[DETAIL[entity]], self.detail[entity]
        end = FIRST + max(len(rows), 1) - 1
        s.title(DETAIL[entity], "Debit is positive. Change Used as, Project or Budget head on a line and every summary follows")
        s.put(2, 7, "Total of the lines shown", "small")
        s.put(2, 8, f"=SUBTOTAL(109,I{FIRST + 1}:I{end + 1})", "total_num")
        s.heads(FIRST - 1, d.COLUMNS, len(d.COLUMNS))
        month = self.wb.add_format({"font_name": FONT, "font_size": 10, "num_format": "mmm-yy"})
        day = self.wb.add_format({"font_name": FONT, "font_size": 10, "num_format": "dd.mm.yyyy"})
        text = self.wb.add_format({"font_name": FONT, "font_size": 10})
        amount = self.wb.add_format({"font_name": FONT, "font_size": 10, "num_format": '#,##0.00;(#,##0.00);"-"'})
        for r, row in enumerate(rows.itertuples(index=False), FIRST):
            for c, v in enumerate(row):
                if c < 2:
                    s.ws.write_datetime(r, c, v.to_pydatetime(), day if c == 0 else month)
                elif c == 8:
                    s.ws.write_number(r, c, v, amount)
                elif v:
                    s.ws.write_string(r, c, v, text)
        s.ws.autofilter(FIRST - 1, 0, end, len(d.COLUMNS) - 1)
        c = d.COLUMNS.index("Used as")
        s.ws.data_validation(FIRST, c, end, c, {"validate": "list", "source": self.uses, "error_title": "Used as",
                                               "error_message": "Pick one from the list. The Read Me sheet says what each one does."})
        s.ws.freeze_panes(FIRST, 3)
        for c, w in enumerate((12, 9, 24, 16, 40, 42, 28, 60, 16, 28, 26, 36, 30)):
            s.ws.set_column(c, c, w)

    def read_me(self) -> None:
        s = self.sheets["Read Me"]
        s.title("Read Me", f"Budget Vs Actual as on {self.day}, made from the ERPNext GL dumps")
        r = s.section(3, "Sheets", 1)
        for name, what in (("Overview", "All projects, all heads and interest, with two charts. Click a project name to open its sheet"),
                           ("Monthly Trend", "Project-wise, head-wise and interest by month"),
                           ("Project sheets", "Budget Vs Actual by month, Receipt Vs Actual and the grant reco"),
                           ("Startup Support", "Sanctioned, paid and pending by startup"),
                           ("Spend Plan", "Rate of spending till 31 March, with yellow cells for the plan"),
                           ("Insights", "Notes, open points and the heads to look at"),
                           ("Checks", "Every tie-out"),
                           ("GL Detail", "The GL lines behind the figures. Balance sheet lines that no figure uses are not listed")):
            s.put(r, 0, name)
            s.put(r, 1, what, "wrap")
            r += 1
        r = s.section(r + 1, "How the figures are made", 1)
        for label, what in (
                ("Blue figures", "Typed in, with the source beside them. All other figures are formulas"),
                ("Expense", "Debit less credit in the GL, under the project and head of its cost centre"),
                ("Overhead", "Worked out on the direct cost of each month at the rate on the project sheet"),
                ("Bank charges", "Reduced from Grant received or Currency Gain. In SISFS they are part of Management Fees"),
                ("Prepaid expense", "Not counted"),
                ("Assets", "Counted as expense in the cost centre they are booked in"),
                ("MUFG", "Financial Assistance is Operations Exp. All the rest is Administrative Exp"),
                ("Interest", "FD and savings interest, net of what is reversed on premature closure. It is a receipt and goes to the grant at year end"),
                ("Accrued interest", "Interest from the last payout date till the as on date is booked only at year end, so it is not here")):
            s.put(r, 0, label)
            s.put(r, 1, what, "wrap")
            r += 1
        r = s.section(r + 1, "What Used as means in GL Detail", 1)
        first = r
        for label, what in (
                (d.EXPENSE, "In the project sheet under its budget head"),
                (d.COVERED, "Bill in an overhead cost centre. The computed overhead covers it"),
                (d.CHARGE, "Reduced from receipts"), (d.GRANT, "Movement in the grant received ledger"),
                (d.CAPITAL, "Capital fund entry in the grant ledger"), (d.GRANT_INTEREST, "Interest already moved to the grant ledger"),
                (d.INCOME, "Shown as a receipt, and in the reco"), (d.NOTE_ONLY, "Shown in the Overview only"),
                (d.REVERSED, "Expense taken back against the grant. Only in the reco"), (d.RECO, "Year end transfer that is not in any total"),
                (d.OUT, "Left out by choice or nil amount"), (d.OUTSIDE, "Cost centre of a project that is not in this workbook"),
                (d.ELSEWHERE, "Interest of a cost centre that is not in this workbook"), (d.CHECK, "Not yet decided, so in no total")):
            s.put(r, 0, label)
            s.put(r, 1, what, "wrap")
            r += 1
        self.uses = f"='Read Me'!$A${first + 1}:$A${r}"
        s.ws.set_column(0, 0, 34)
        s.ws.set_column(1, 1, 110)

    def fy(self) -> str:
        y = self.fy_end()
        return f"{y - 1}-{y % 100:02d}"

    def fy_end(self) -> int:
        return self.result.as_on.year + (self.result.as_on.month >= 4)


def write_workbook(target: Path, lines: pd.DataFrame, config: Config, result: Result, checks: list[Check] = (), values: dict | None = None,
                   notes: Notes | None = None) -> dict[tuple[str, str], float]:
    """Returns what the main formulas must come to."""
    return Builder(str(target), lines, config, result, list(checks), values or {}, notes).build()
