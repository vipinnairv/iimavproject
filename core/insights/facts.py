"""What the LLM may see, and the check that a text has only these figures.

Project and head names are replaced by codes like [P1] and [H7] before anything leaves the computer, since a head name can
hold a person's name. No GL line, party, employee or startup name is in the facts.
"""
import json
import re
from dataclasses import dataclass, field

from core.insights.metrics import ABOVE, GOING, LOW, NEAR, NIL, SPIKE, Insights
from core.insights.words import count, day, pct, rs

WORDS = {w: n for n, w in enumerate("two three four five six seven eight nine ten eleven twelve".split(), 2)}
NUMBER = re.compile(
    r"(?P<date>\d{1,2}\.\d{1,2}\.\d{4})|(?P<fy>\b20\d\d-\d\d\b)|(?P<march>\b31(?:st)? March(?: 20\d\d)?)"
    r"|Rs\.?\s*(?P<rs>[\d,]+(?:\.\d+)?)\s*(?P<unit>Cr|Lacs)?\b"
    r"|(?P<pct>\d+(?:\.\d+)?)\s*(?:%|per ?cent\b)|(?P<month>\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-\d\d\b)"
    rf"|(?P<plain>\d[\d,]*(?:\.\d+)?)|\b(?P<word>{'|'.join(WORDS)})\b", re.I)


def numbers(text: str) -> set[tuple]:
    out = set()
    for m in NUMBER.finditer(text):
        kind = m.lastgroup if m.lastgroup != "unit" else "rs"
        v = m[kind]
        if kind in ("date", "fy", "month"):
            out.add((kind, v.lower()))
        elif kind == "march":
            out.add(("march", v[-4:] if v[-4:].isdigit() else ""))
        elif kind == "word":
            out.add(("plain", str(WORDS[v.lower()])))
        else:
            out.add((kind + (m["unit"] or "").lower() if kind == "rs" else kind, v.replace(",", "")))
    return out


def _known(n: tuple, allowed: set[tuple]) -> bool:
    """Same figure in the same unit, or the same figure with fewer decimals."""
    if n in allowed or n[0] == "march" and not n[1]:
        return True
    if n[0] not in ("rscr", "rslacs", "pct"):
        return False
    places = len(n[1].partition(".")[2])
    return any(k == n[0] and abs(float(v) - float(n[1])) <= 0.5 * 10 ** -places + 1e-9 for k, v in allowed)


@dataclass
class Facts:
    data: dict
    names: dict[str, str] = field(default_factory=dict)  # code: name
    owner: dict[str, str] = field(default_factory=dict)  # head code [H7]: its project [P1]
    projects: dict[str, str] = field(default_factory=dict)  # project in config: [P1]

    def show(self, text: str) -> str:
        """Puts the names back."""
        return re.sub(r"\[[PH]\d+\]", lambda m: self.names.get(m[0], m[0]), text)

    def mask(self, text: str, project: str | None = None) -> str:
        """Names to codes. A head name used in many projects takes the code of the project given, when there is one."""
        order = sorted(self.names.items(), key=lambda x: (-len(x[1]), self.owner.get(x[0]) != project))
        for code, name in order:
            text = re.sub(rf"(?<![\w\[]){re.escape(name)}(?!\w)", lambda _: code, text)
        return text

    def problems(self, text: str, project: str | None = None) -> list[str]:
        """Figures of a masked text that are not in the facts. A sentence that names projects may use only their figures and the
        totals, and the next sentence may go on with them."""
        out = [f"{c} is not in the figures" for c in re.findall(r"\[[PH]\d+\]", text) if c not in self.names]
        total = numbers(json.dumps(self.data["organisation"])) | numbers(json.dumps(self.data["period"]))
        for para in text.split("\n"):
            now = {project} if project else set()
            for sentence in re.split(r"(?<=[.!?])\s+", para):
                codes = [c for c in re.findall(r"\[[PH]\d+\]", sentence) if c in self.names]
                now = {self.owner.get(c, c) for c in codes} or now
                if project and now - {project}:
                    out.append("it speaks of another project")
                allowed = set(total) if not project else numbers(json.dumps(self.data["period"]))
                for p in now:
                    allowed |= numbers(json.dumps(self.data["projects"][p]))
                bare = re.sub(r"\[[PH]\d+\]", "", sentence)
                out += [f"{' '.join(n)} is not in the figures of this sentence" for n in numbers(bare) if not _known(n, allowed)]
        return list(dict.fromkeys(out))


def build_facts(i: Insights) -> Facts:
    f = Facts({})
    f.projects = {c: f"[P{n}]" for n, c in enumerate(i.projects["project"], 1)}
    f.names = {f.projects[c]: name for c, name in zip(i.projects["project"], i.projects["name"])}
    code = {}
    for n, h in enumerate(i.heads.itertuples(), 1):
        code[h.project, h.head_code] = c = f"[H{n}]"
        f.names[c], f.owner[c] = h.head, f.projects[h.project]

    def money(r):
        out = dict(budget=rs(r["budget"]), actual=rs(r["actual"]), balance=rs(r["balance"]), utilised=pct(r["used"]),
                   monthly_average_of_last_three_months=rs(r["burn"]), expected_by_31_march=rs(r["expected"]))
        out["unspent_at_this_rate" if r["unspent"] >= 0 else "above_budget_at_this_rate"] = rs(abs(r["unspent"]))
        return out

    def flags(kind, rows, item):
        rows = rows[rows["kind"] == kind]
        if rows.empty:
            return None
        return dict(heads=count(len(rows), "head"), total=rs(rows["amount"].sum()),
                    largest=[item(x) for x in rows.head(3).itertuples()])
    plain = lambda x: dict(head=code[x.project, x.head_code], amount=rs(x.amount), utilised=pct(x.used))  # noqa: E731
    rise = lambda x: dict(head=code[x.project, x.head_code], latest_month=rs(x.latest), average_before=rs(x.earlier))  # noqa: E731
    kinds = {ABOVE: ("above_budget", plain), GOING: ("will_go_above_budget_at_this_rate", plain), NEAR: ("close_to_budget", plain),
             SPIKE: ("sudden_rise_in_latest_month", rise), NIL: ("no_spending_in_last_three_months_with_balance", plain),
             LOW: ("low_use_near_year_end_with_balance", plain)}

    def all_flags(rows):
        return {name: v for k, (name, item) in kinds.items() if (v := flags(k, rows, item))}

    st = i.startups.set_index("project")
    projects = {}
    for _, r in i.projects.iterrows():
        p = projects[f.projects[r["project"]]] = money(r) | dict(
            entity=r["entity"], funds_available=rs(r["funds"]), balance_fund=rs(r["fund_balance"]), interest_earned=rs(r["interest"]))
        if r["project"] in st.index:
            s = st.loc[r["project"]]
            p["startup_support"] = dict(startups_paid_this_year=int(s["startups"]), sanctioned=rs(s["sanctioned"]), paid=rs(s["paid"]),
                                        paid_this_year=rs(s["paid_in_fy"]), pending=rs(s["pending"]))
        if fl := all_flags(i.flags[i.flags["project"] == r["project"]]):
            p["flags"] = fl
        p["heads"] = {code[h["project"], h["head_code"]]: dict(category=h["category"], budget=rs(h["budget"]), actual=rs(h["actual"]),
                                                             utilised=pct(h["used"])) for _, h in
                      i.heads[i.heads["project"] == r["project"]].iterrows()}
    t = i.total
    organisation = money(t) | dict(
        funds_available=rs(t["funds"]), balance_fund=rs(t["fund_balance"]), interest_earned=rs(t["interest"]), projects=len(i.projects),
        flags={kinds[k][0]: dict(heads=len(x), total=rs(x["amount"].sum())) for k in kinds if len(x := i.flagged(k))},
        startup_support=dict(startups_paid_this_year=int(i.startups["startups"].sum()), sanctioned=rs(i.startups["sanctioned"].sum()),
                             paid_this_year=rs(i.startups["paid_in_fy"].sum()), pending=rs(i.startups["pending"].sum())))
    end = i.as_on.year + (i.as_on.month >= 4)
    f.data = dict(period=dict(as_on=day(i.as_on), latest_full_month=f"{i.pace.used[-1]:%b-%y}", year_end=f"31 March {end}",
                              financial_year=f"{end - 1}-{end % 100:02d}", part_of_year_over=pct(i.pace.elapsed),
                              months_left=f"{i.pace.left:.1f}".removesuffix(".0"), months_in_average=f"{len(i.pace.used)}"),
                  organisation=organisation, projects=projects)
    return f
