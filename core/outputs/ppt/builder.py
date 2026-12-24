"""The management deck and the slides of each project manager (ARCHITECTURE.md 13)."""
from io import BytesIO

import pandas as pd
from pptx.enum.dml import MSO_THEME_COLOR as T

from core.engine.run import Result
from core.insights.metrics import ABOVE, FLAGS, GOING, NIL, Insights
from core.insights.narrative import Notes
from core.insights.words import count, day, pct, rs
from core.outputs.ppt.style import BAR, COLUMN, FULL, LEFT, STACK, chart, cover, fit, new_deck, page, stat, table, write

CR, LAC = 1e7, 1e5
TWO = "#,##0.00;(#,##0.00)"
TRANCHES = "Startup support is paid in tranches, so its rate moves a lot from month to month."


def short(name: str, size: int) -> str:
    return name if len(name) <= size else name[:size - 2].rstrip(" -,") + ".."


def num(v: float, unit: float) -> str:
    v = round(v / unit, 2) + 0.0
    return "-" if v == 0 else f"({-v:,.2f})" if v < 0 else f"{v:,.2f}"


def left_over(v: float) -> str:
    if abs(v) < 0.5:
        return "the budget is fully used"
    return f"{rs(v)} stays unspent" if v > 0 else f"spending is above the budget by {rs(-v)}"


def unit_of(values) -> tuple[float, str]:
    return (CR, "Rs Cr") if max(map(abs, values), default=0) >= CR else (LAC, "Rs Lacs")


def out(prs) -> bytes:
    f = BytesIO()
    prs.save(f)
    return f.getvalue()


def text_page(slide, name, paragraphs, y, h, x=LEFT, w=FULL, size=16):
    items, pt = fit(paragraphs, w, h, size)
    write(slide, name, items, x, y, w, h, pt)


def flag_rows(flags: pd.DataFrame, project: bool, most: int) -> list[list[str]]:
    """Amounts in Rs Lacs."""
    rows = []
    for x in flags.head(most).itertuples():
        lead = [short(x.name, 26)] if project else []
        rows.append([*lead, short(x.head, 44), FLAGS[x.kind], *(num(v, LAC) for v in (x.budget, x.actual, x.amount))])
    return rows


def management_deck(i: Insights, result: Result, notes: Notes, gaps: list[dict] | None = None) -> bytes:
    """gaps: from core.plans.plan_gaps, when project managers have sent their plans back."""
    t, when, pr = i.total, day(i.as_on), i.projects
    end = i.as_on.year + (i.as_on.month >= 4)
    fy = f"FY {end - 1}-{end % 100:02d}"
    prs = new_deck(f"CIIE Initiatives, Budget Vs Actual as on {when}", f"Budget Vs Actual as on {when}")
    cover(prs, "Budget Vs Actual", f"CIIE Initiatives, {fy}, as on {when}")

    s = page(prs, f"{pct(t['used'])} of the budget is spent with {pct(i.pace.elapsed)} of the year over")
    stats = [("Budget of the year", rs(t["budget"])), (f"Actual till {when}", rs(t["actual"])), ("Utilised", pct(t["used"])),
             ("Funds available", rs(t["funds"])), ("Interest earned", rs(t["interest"]))]
    for n, (label, value) in enumerate(stats):
        stat(s, label, value, LEFT + n * 2.47, 1.55, 2.25, n == 2)
    text_page(s, "Notes", notes.management, 3.25, 3.6)

    by = pr.groupby("entity", sort=False)[["budget", "actual", "balance", "funds", "interest"]].sum()
    big = by["budget"].idxmax()
    s = page(prs, f"{big} projects hold {pct(by.loc[big, 'budget'] / t['budget'])} of the budget" if t["budget"] else "FCRA and Non FCRA")
    rows = [["Rs Cr", "Budget", "Actual", "Balance", "Utilised", "Funds available", "Interest"]]
    for name, r in [*by.iterrows(), ("Total", by.sum())]:
        rows.append([name, *(num(r[c], CR) for c in ("budget", "actual", "balance")), pct(r["actual"] / r["budget"] if r["budget"] else 0),
                     num(r["funds"], CR), num(r["interest"], CR)])
    table(s, "FCRA and Non FCRA", rows, LEFT, 1.6, [2.53, 1.6, 1.6, 1.6, 1.6, 1.6, 1.6], total=True, size=14, row=0.42)
    chart(s, "Budget and actual, Rs Cr", COLUMN, list(by.index), [("Budget, Rs Cr", list(by["budget"] / CR), T.ACCENT_2),
                                                               ("Actual, Rs Cr", list(by["actual"] / CR), T.ACCENT_1)], LEFT, 3.6, FULL, 3.2, TWO, gap=120)

    order = pr[pr["budget"] > 0].sort_values("used", ascending=False)
    top = order.iloc[0]
    s = page(prs, f"{top['name']} has used the most, {pct(top['used'])} of its budget")
    chart(s, "Utilised % by project", BAR, list(order["name"]), [("Utilised", list(order["used"]), T.ACCENT_1)], LEFT, 1.5, 6.6, 5.3, "0%", gap=45)
    rows = [["Rs Cr", "Budget", "Actual", "Balance"], *([r["name"], *(num(r[c], CR) for c in ("budget", "actual", "balance"))] for _, r in order.iterrows()),
            ["Total", *(num(order[c].sum(), CR) for c in ("budget", "actual", "balance"))]]
    table(s, "Projects", rows, 7.5, 1.55, [2.43, 0.95, 0.9, 0.95], total=True, size=12, row=0.35)

    cat = result.categories
    top = cat.loc[cat["budget"].idxmax()]
    s = page(prs, f"{top['category']} is the largest head and has used {pct(top['actual'] / top['budget'] if top['budget'] else 0)} of its budget")
    chart(s, "Budget and actual by head, Rs Cr", BAR, list(cat["category"]), [("Budget, Rs Cr", list(cat["budget"] / CR), T.ACCENT_2),
          ("Actual, Rs Cr", list(cat["actual"] / CR), T.ACCENT_1)], LEFT, 1.45, FULL, 5.4, TWO, gap=40)

    trend = result.trend(["entity"]).drop(columns="Total")
    total = trend.sum()
    s = page(prs, f"Spending was highest in {total.idxmax()} at {rs(total.max())}")
    colours = [T.ACCENT_1, T.ACCENT_3]
    order = [e for e in by.index if e in trend.index]
    if (trend < 0).any().any() or len(order) < 2:
        chart(s, "Monthly expenses, Rs Cr", COLUMN, list(trend.columns), [(f"{e}, Rs Cr", list(trend.loc[e] / CR), colours[n]) for n, e in enumerate(order)],
              LEFT, 1.45, FULL, 3.7, TWO)
    else:
        chart(s, "Monthly expenses, Rs Cr", STACK, list(trend.columns), [(f"{e}, Rs Cr", list(trend.loc[e] / CR), colours[n]) for n, e in enumerate(order)],
              LEFT, 1.45, FULL, 3.7, TWO)
    rows = [["Rs Cr", *trend.columns], *([e, *(num(v, CR) for v in trend.loc[e])] for e in order), ["Total", *(num(v, CR) for v in total)]]
    table(s, "Monthly expenses", rows, LEFT, 5.25, [1.73, *[10.4 / len(total)] * len(total)], total=True, size=12, row=0.36)

    over, going = i.flagged(ABOVE), i.flagged(GOING)
    s = page(prs, f"{count(len(over), 'head')} {'is' if len(over) == 1 else 'are'} above budget and {len(going)} more will cross it at this rate")
    both = pd.concat([over.head(5), going.head(5)])
    rows = [["Rs Lacs", "Budget head", "Flag", "Budget", "Actual", "Over by"], *flag_rows(both, True, 10)]
    table(s, "Heads above budget", rows, LEFT, 1.5, [2.4, 3.73, 2.9, 1.05, 1.0, 1.05], size=12, row=0.37, text=3,
          alert={(n, 5) for n in range(1, len(over.head(5)) + 1)})
    nil = i.flagged(NIL)
    below = [f"The table has the 5 largest of each kind. All {count(len(i.flags), 'flag')} are in the Insights sheet of the workbook."]
    if len(nil):
        x = next(nil.itertuples())
        below.insert(0, f"{count(len(nil), 'head')} with a balance of {rs(nil['amount'].sum())} {'has' if len(nil) == 1 else 'have'} had no spending in the "
                        f"last three months. The largest is {x.head} in {x.name} with {rs(x.amount)}.")
    write(s, "Notes", below, LEFT, 1.5 + 0.37 * len(rows) + 0.25, FULL, 1.1, 14, gap=6)

    st = i.startups
    s = page(prs, f"{rs(st['pending'].sum())} of the sanctioned support is still to be paid to startups")
    rows = [["Rs Cr", "Startups paid in the year", "Sanctioned", "Paid till date", "Paid in the year", "Pending"],
            *([r["name"], str(int(r["startups"])), *(num(r[c], CR) for c in ("sanctioned", "paid", "paid_in_fy", "pending"))] for _, r in st.iterrows()),
            ["Total", str(int(st["startups"].sum())), *(num(st[c].sum(), CR) for c in ("sanctioned", "paid", "paid_in_fy", "pending"))]]
    table(s, "Startup support", rows, LEFT, 1.55, [3.13, 2.4, 1.65, 1.65, 1.65, 1.65], total=True, size=13, row=0.38)
    wait = st[st["pending"] > 0]
    low = 1.55 + 0.38 * len(rows) + 0.25
    if len(wait) and low < 5.6:
        chart(s, "Pending by project, Rs Lacs", BAR, list(wait["name"]), [("Pending, Rs Lacs", list(wait["pending"] / LAC), T.ACCENT_3)],
              LEFT, low + 0.3, FULL, 6.85 - low - 0.3, "0.0", gap=50)
        write(s, "Chart title", ["Pending by project, Rs Lacs"], LEFT, low, 6, 0.3, 14, bold=True)

    s = page(prs, f"At the present rate {left_over(t['unspent'])} on 31 March {end}")
    got = {g["project"]: g for g in gaps or [] if g["planned"] is not None}
    rows = [["Rs Cr", "Budget", "Actual", "Monthly average", "Expected by 31 March", "Unspent at this rate",
             *(["Plan till 31 March", "Unspent as per plan"] if got else [])]]
    alert = set()
    for n, (_, r) in enumerate(pr.iterrows(), 1):
        g = got.get(r["project"])
        rows.append([r["name"], *(num(r[c], CR) for c in ("budget", "actual", "burn", "expected", "unspent")),
                     *((num(g["planned"], CR), num(g["unspent"], CR)) if g else ("Not received",) * 2 if got else ())])
        alert |= {(n, 5)} if r["unspent"] < -0.5 else set()
        alert |= {(n, 7)} if g and g["unspent"] < -0.5 else set()
    rows.append(["Total", *(num(t[c], CR) for c in ("budget", "actual", "burn", "expected", "unspent")), *(["", ""] if got else [])])
    widths = [2.83, 1.1, 1.1, 1.5, 1.6, 1.5, 1.25, 1.25] if got else [3.13, 1.6, 1.6, 1.8, 2.0, 2.0]
    table(s, "Spending till 31 March", rows, LEFT, 1.5, widths, total=True, size=11 if got else 12, row=0.34, alert=alert)
    more = f" Spend plans have come from {len(got)} of {count(len(pr), 'project')}." if got else ""
    write(s, "Basis", [f"The average is of the last {count(len(i.pace.used), 'full month')}. {TRANCHES} Figures in brackets go above the budget.{more}"],
          LEFT, 1.5 + 0.34 * len(rows) + 0.25, FULL, 0.45, 12, muted=True)

    s = page(prs, "Notes and open points")
    write(s, "Open points title", ["Open points"], LEFT, 1.5, 6, 0.35, 18, bold=True)
    text_page(s, "Open points", notes.open_points or ["There is no open point."], 1.95, 2.3, size=15)
    write(s, "Basis title", ["How the figures are made"], LEFT, 4.35, 6, 0.35, 18, bold=True)
    write(s, "Basis", ["Actuals are from the FCRA and Non FCRA GL dumps, with overhead worked out on the direct cost of each month.",
                       "Interest is a receipt and goes to the grant at year end. Interest from the last payout date till the as on date is booked at year end.",
                       "Plans of project managers are on the slide before this one. All other figures are from the GL." if got else
                       "The spend plans of project managers are not in these figures."], LEFT, 4.8, FULL, 1.9, 15)
    return out(prs)


def project_deck(i: Insights, result: Result, notes: Notes, code: str) -> bytes:
    r, when = i.of(code), day(i.as_on)
    heads = i.heads[i.heads["project"] == code]
    prs = new_deck(f"{r['name']}, Budget Vs Actual as on {when}", f"{r['name']}, Budget Vs Actual as on {when}")
    size, unit = LAC, "Rs Lacs"

    s = page(prs, f"{r['name']} has used {pct(r['used'])} of its budget till {when}")
    rows, alert = [[unit, "Budget", "Actual", "Balance", "Utilised"]], set()
    for n, h in enumerate(heads.itertuples(), 1):
        rows.append([short(h.head, 62), num(h.budget, size), num(h.actual, size), num(h.balance, size), pct(h.used) if h.actual else "-"])
        if h.balance < -0.5:
            alert.add((n, 3))
    rows.append(["Total", *(num(r[c], size) for c in ("budget", "actual", "balance")), pct(r["used"])])
    high = min(0.36, 5.4 / len(rows))
    table(s, "Budget Vs Actual", rows, LEFT, 1.45, [5.73, 1.6, 1.6, 1.6, 1.6], total=True, size=13 if high > 0.33 else 11, row=high, alert=alert)

    trend = result.trend(["project"])
    monthly = trend.loc[code].drop("Total") if code in trend.index else pd.Series(0.0, index=list(result.months.values()))
    small, name = unit_of([monthly.abs().max()])
    s = page(prs, f"The recent average is {rs(r['burn'])} a month" if r["burn"] >= 0.5 else "There is no spending in the recent months")
    chart(s, f"Monthly expenses, {name}", COLUMN, list(monthly.index), [(f"Expenses, {name}", list(monthly / small), T.ACCENT_1)], LEFT, 1.9, FULL, 4.9, TWO, 13)
    write(s, "Chart title", [f"Monthly expenses, {name}"], LEFT, 1.45, 8, 0.35, 16, bold=True)

    s = page(prs, f"At the present rate {left_over(r['unspent'])} on 31 March")
    stats = [("Budget of the year", rs(r["budget"])), (f"Actual till {when}", rs(r["actual"])), ("Expected by 31 March", rs(r["expected"])),
             ("Balance fund", rs(r["fund_balance"]))]
    for n, (label, value) in enumerate(stats):
        stat(s, label, value, LEFT + n * 3.09, 1.5, 2.86, n == 2)
    busy = heads[(heads["budget"] != 0) | (heads["actual"] != 0)].sort_values("budget", ascending=False).head(6)
    chart(s, f"Budget and expected by 31 March, {unit}", BAR, [short(x, 46) for x in busy["head"]],
          [(f"Budget, {unit}", list(busy["budget"] / size), T.ACCENT_2), (f"Expected by 31 March, {unit}", list(busy["expected"] / size), T.ACCENT_1)],
          LEFT, 3.05, FULL, 3.45, TWO, gap=40)
    more = f"The chart has the 6 largest heads out of {len(heads)}. " if len(heads) > 6 else ""
    write(s, "Basis", [more + (TRANCHES if (heads["category"] == "Startup Support").any() else "")], LEFT, 6.55, FULL, 0.3, 12, muted=True)

    flags = i.flags[i.flags["project"] == code]
    s = page(prs, f"{count(len(flags), 'point')} to look at" if len(flags) else "No head needs attention now")
    lines = 0
    if len(flags):
        lines = min(len(flags), 7) + 1
        rows = [["Rs Lacs", "Flag", "Budget", "Actual", "Amount"], *flag_rows(flags, False, 7)]
        table(s, "Flags", rows, LEFT, 1.45, [4.83, 3.7, 1.2, 1.2, 1.2], size=12, row=0.35, text=2)
    more = ["The table has the first 7. The spend plan file marks them all."] if len(flags) > 7 else []
    text_page(s, "Notes", [*more, *notes.projects[code]], 1.45 + 0.35 * lines + 0.25, 5.1 - 0.35 * lines, size=15)
    return out(prs)
