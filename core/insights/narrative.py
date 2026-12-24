"""Notes in words. Fixed sentences by default, and the LLM only when it is switched on for the run.

The LLM gets the facts of core/insights/facts.py and nothing else. A reply with a figure that is not in them, or with wording
that breaks the house rules, is sent back. After three tries the fixed sentences are used.
"""
import json
from dataclasses import dataclass, field

from pydantic import BaseModel

from core.checks.tieouts import ACCEPTED, Check
from core.config.schema import Config
from core.insights import style
from core.insights.facts import Facts, build_facts
from core.insights.metrics import ABOVE, GOING, LOW, NEAR, NIL, SPIKE, Insights
from core.insights.words import count, day, pct, rs

TRIES = 3


@dataclass
class Notes:
    management: list[str]
    projects: dict[str, list[str]]
    open_points: list[str]
    by_llm: bool = False
    message: str = ""  # why the LLM text was not used
    log: list[dict] = field(default_factory=list)  # every payload sent and reply got


def _has(n: int) -> str:
    return "has" if n == 1 else "have"


def _is(n: int) -> str:
    return "is" if n == 1 else "are"


def _spent(name: str, r, when: str) -> str:
    if round(r["actual"]) == 0:
        return f"{name} has no spending till {when}. The budget is {rs(r['budget'])}."
    return f"{name} has spent {rs(r['actual'])} till {when} against a budget of {rs(r['budget'])}, which is {pct(r['used'])}."


def _rate(r) -> str | None:
    if round(r["burn"]) <= 0:
        return None
    end = f"{rs(r['unspent'])} stays unspent" if r["unspent"] >= 0.5 else "the budget is fully used"
    if r["unspent"] < -0.5:
        end = f"goes above the budget by {rs(-r['unspent'])}"
        return f"The recent average is {rs(r['burn'])} a month. At this rate the year closes at {rs(r['expected'])} and {end}."
    return f"The recent average is {rs(r['burn'])} a month. At this rate the year closes at {rs(r['expected'])} and {end}."


def _flag_lines(i: Insights, project: str | None = None) -> list[str]:
    def where(x):
        return x.head if project else f"{x.head} in {x.name}"
    out = []
    for kind, one, tail in (
            (ABOVE, "above budget", "over by"), (GOING, "within budget now but will cross it by 31 March at this rate", "going over by"),
            (NEAR, "close to the budget", "with a balance of")):
        f = i.flagged(kind, project)
        if len(f):
            x = next(f.itertuples())
            if len(f) == 1:
                out.append(f"{where(x)} is above budget by {rs(x.amount)}." if kind == ABOVE else f"{where(x)} is {one}, {tail} {rs(x.amount)}.")
            else:
                out.append(f"{count(len(f), 'head')} are {one}. The largest is {where(x)}, {tail} {rs(x.amount)}.")
    f = i.flagged(NIL, project)
    if len(f):
        x = next(f.itertuples())
        lead = f"{count(len(f), 'head')} with a balance of {rs(f['amount'].sum())} {_has(len(f))} had no spending in the last three months."
        out.append(f"{x.head if project else where(x)} has a balance of {rs(x.amount)} and no spending in the last three months."
                   if len(f) == 1 else f"{lead} The largest is {where(x)} with {rs(x.amount)}.")
    f = i.flagged(LOW, project)
    if len(f):
        out.append(f"{count(len(f), 'head')} {_is(len(f))} at low use with the year end near, and the balance there is {rs(f['amount'].sum())}.")
    f = i.flagged(SPIKE, project)
    if len(f):
        x = next(f.itertuples())
        out.append(f"{where(x)} rose to {rs(x.latest)} in {i.pace.used[-1]:%b-%y} from an average of {rs(x.earlier)} in the months before.")
    return out


def fixed_notes(i: Insights, config: Config, checks: list[Check] = ()) -> Notes:
    t, when = i.total, day(i.as_on)
    management = [_spent("CIIE Initiatives", t, when) + f" {pct(i.pace.elapsed)} of the year is over."]
    if rate := _rate(t):
        top = i.projects.sort_values("unspent", ascending=False).iloc[0]
        if t["unspent"] > 0:
            rate += f" The largest part of it is in {top['name']} with {rs(top['unspent'])}."
        management.append(rate)
    management += _flag_lines(i)
    if t["interest"] >= 1:
        management.append(f"Interest earned in the year is {rs(t['interest'])}, net of what was reversed on premature closure.")
    if (pending := i.startups["pending"].sum()) >= 1:
        management.append(f"Startups are still to be paid {rs(pending)} out of the sanctioned support.")

    projects, st = {}, i.startups.set_index("project")
    for _, r in i.projects.iterrows():
        code = r["project"]
        lines = [_spent(r["name"], r, when), _rate(r), *_flag_lines(i, code)]
        if code in st.index and st.loc[code, "pending"] >= 1:
            lines.append(f"Startups are still to be paid {rs(st.loc[code, 'pending'])} out of the sanctioned support.")
        if r["fund_balance"] >= 1:
            lines.append(f"The balance fund is {rs(r['fund_balance'])}.")
        projects[code] = [x for x in lines if x]

    names = {p.code: p.name for p in config.projects}
    labels = {(h.project, h.head_code): h.head_label.strip() for h in config.budget_heads}
    points = [f"{names[x.project]}: {rs(abs(float(x.amount)))} {x.label[0].lower()}{x.label[1:]}." for x in config.reco_items
              if "not yet in gl" in x.label.lower() and x.project in st.index.union(i.projects["project"])]
    points += [f"{names[m.project]}: {labels[m.project, m.head_code]} has a manual entry of {rs(float(m.amount))} that is not in the GL."
               for m in config.manual_entries if m.booked_on <= i.as_on and m.project in set(i.projects["project"])]
    points += [f"{c.title} was accepted with a difference. {c.detail}" for c in checks if c.status == ACCEPTED]
    return Notes(management, projects, points)


class ProjectNote(BaseModel):
    project: str
    notes: list[str]


class Reply(BaseModel):
    management: list[str]
    projects: list[ProjectNote]


SYSTEM = """You write short notes on Budget Vs Actual for the F&A team of an Indian startup incubator. The readers are the management \
and the project managers.

You get the figures as JSON. Projects are codes like [P1] and budget heads are codes like [H7]. Write the codes exactly as given, with \
the brackets. The names are put in later. The category tells you what a head is about.

What to write:
- management: 5 to 7 notes, each of one or two sentences, on the whole organisation and the projects that need attention.
- projects: for every project code, 2 to 5 notes of one or two sentences on that project alone.

Figures:
- Use only figures that are in the JSON, written the same way, such as Rs 2.09 Cr or 27%. Never add, subtract or work out a new one.
- Keep a figure with the project it belongs to. In a sentence on a project, use only that project's figures or the organisation totals.
- Startup support is paid in tranches, so its monthly average moves a lot. Do not call it a problem from the average alone.
- Do not guess a reason that the figures do not show.

Wording:
- Plain Indian business English, as a colleague would write it. Full sentences, no headings, no bold, no lists inside a note.
- No em or en dashes. Use a comma or a full stop.
- Say what is so. Do not set it against what it is not, and do not use "rather than" or "instead of".
- Do not list things in threes for effect, and do not end with a line that repeats the point.
- Do not use these words: leverage, delve, robust, seamless, elevate, crucial, streamline, landscape."""


class LLMError(ValueError):
    pass


def ask_llm(model: str, payload: str, client=None) -> Reply:
    try:
        import anthropic
    except ImportError as e:
        raise LLMError("The LLM package is not installed. Run uv sync --extra llm.") from e
    try:
        reply = (client or anthropic.Anthropic()).beta.messages.parse(
            model=model, max_tokens=16000, system=SYSTEM, messages=[{"role": "user", "content": payload}], output_format=Reply,
            output_config={"effort": "medium"}, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    except anthropic.AuthenticationError as e:
        raise LLMError("The LLM did not accept the key or sign in.") from e
    except anthropic.RateLimitError as e:
        raise LLMError("The LLM is busy. Try again after some time.") from e
    except anthropic.APIStatusError as e:
        raise LLMError(f"The LLM gave error {e.status_code}.") from e
    except anthropic.APIConnectionError as e:
        raise LLMError("The LLM could not be reached.") from e
    except (anthropic.AnthropicError, TypeError) as e:  # raised when there is no key or sign in at all
        raise LLMError("There is no key or sign in for the LLM on this computer.") from e
    except ValueError as e:
        raise LLMError("The reply of the LLM was cut or not in the asked form.") from e
    if reply.stop_reason != "end_turn" or reply.parsed_output is None:
        raise LLMError(f"The LLM gave no usable reply ({reply.stop_reason}).")
    return reply.parsed_output


def reply_problems(reply: Reply, facts: Facts) -> list[str]:
    out = [f"management: {p}" for text in reply.management for p in facts.problems(text) + style.problems(text)]
    got = [x.project for x in reply.projects]
    if sorted(got) != sorted(facts.projects.values()):
        out.append("projects: every project code must be there once")
    for x in reply.projects:
        if x.project in facts.data["projects"]:
            out += [f"{x.project}: {p}" for text in x.notes for p in facts.problems(text, x.project) + style.problems(text)]
    if not reply.management or not all(x.notes for x in reply.projects):
        out.append("a part has no notes")
    return list(dict.fromkeys(out))


def llm_notes(i: Insights, fixed: Notes, model: str, client=None) -> Notes:
    facts = build_facts(i)
    base = json.dumps(facts.data, indent=1)
    payload, log, why = base, [], ""
    for _ in range(TRIES):
        entry = dict(model=model, sent=payload)
        log.append(entry)
        try:
            reply = ask_llm(model, payload, client)
        except LLMError as e:
            entry["error"] = why = str(e)
            break
        reply = Reply(management=[style.clean(x) for x in reply.management],
                      projects=[ProjectNote(project=x.project, notes=[style.clean(n) for n in x.notes]) for x in reply.projects])
        entry["reply"] = reply.model_dump()
        entry["problems"] = wrong = reply_problems(reply, facts)
        if not wrong:
            back = {v: k for k, v in facts.projects.items()}
            return Notes([facts.show(x) for x in reply.management], {back[x.project]: [facts.show(n) for n in x.notes] for x in reply.projects},
                         fixed.open_points, True, "", log)
        why = f"The LLM text had figures or wording that did not pass, {TRIES} times."
        payload = (f"{base}\n\nYour last notes were:\n{reply.model_dump_json(indent=1)}\n\nWrite them again in full with these points put right:\n"
                   + "\n".join(f"- {p}" for p in wrong[:40]))
    return Notes(fixed.management, fixed.projects, fixed.open_points, False, why + " The fixed sentences are used.", log)


def edited_problems(i: Insights, notes: Notes) -> list[str]:
    """For text that F&A has edited: figures that the app cannot find, as a warning only."""
    facts = build_facts(i)
    out = [f"Management: {p}" for x in notes.management for p in facts.problems(facts.mask(x))]
    names = dict(zip(i.projects["project"], i.projects["name"]))
    for code, lines in notes.projects.items():
        out += [f"{names[code]}: {p}" for x in lines for p in facts.problems(facts.mask(x, facts.projects[code]), facts.projects[code])]
    return list(dict.fromkeys(facts.show(x) for x in out))


SIGN = "Regards,\nF&A, CIIE Initiatives"


def management_email(i: Insights, notes: Notes) -> str:
    return "\n\n".join([f"Subject: Budget Vs Actual as on {day(i.as_on)}", "Dear Sir / Madam,",
                        f"Please find attached the Budget Vs Actual workbook and the deck as on {day(i.as_on)}.", *notes.management[:4],
                        "Please let us know if you need any other detail.", SIGN]) + "\n"


def project_email(i: Insights, notes: Notes, code: str) -> str:
    name = i.of(code)["name"]
    return "\n\n".join([f"Subject: {name}: Budget Vs Actual as on {day(i.as_on)} and spend plan", "Hello,",
                        f"Please find attached the Budget Vs Actual slides of {name} as on {day(i.as_on)}, with a spend plan till 31 March.",
                        *notes.projects[code],
                        "The yellow cells in the spend plan are filled at the present rate of spending. Please change them to your own plan "
                        "and send the file back to us.", SIGN]) + "\n"
