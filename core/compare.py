"""What changed between two saved runs, and why (ARCHITECTURE.md section 16, screen 8)."""
import json
from datetime import date
from pathlib import Path

import pandas as pd

from core.config.schema import Action, Config
from core.engine.actuals import overhead_heads, overhead_rate

REASONS = {"later": "Entries after the first run", "backdated": "Backdated, edited or removed entries", "moved": "Choices or mapping changed",
           "computed": "Overhead and manual entries"}


def list_runs(root: Path) -> list[dict]:
    out = []
    for p in root.glob("*/*/run.json"):
        r = json.loads(p.read_text(encoding="utf-8"))
        made = p.parent / "outputs"
        out.append(dict(id=f"{p.parent.parent.name}/{p.parent.name}", as_on=r["as_on"], saved_by=r["saved_by"], saved_at=r["saved_at"],
                        checks=r["checks"], signed=r.get("signed"), files=sorted(x.name for x in made.iterdir()) if made.is_dir() else [],
                        inputs=sorted(r["files"])))
    return sorted(out, key=lambda r: r["saved_at"], reverse=True)


def compare_runs(first: Path, second: Path, config: Config) -> dict:
    keys = ["project", "head_code"]
    a, b = (pd.read_csv(p / "heads.csv").set_index(keys) for p in (first, second))
    day = date.fromisoformat(first.parent.name)
    names = {p.code: p.name for p in config.projects}
    over = {(p, h) for p, h in overhead_heads(config).items() if overhead_rate(config, p) is not None}

    def counted(folder):
        x = pd.read_parquet(folder / "lines.parquet", columns=["key", "Posting Date", "action", *keys, "net"])
        x = x[(x["action"] == Action.COUNT) & ~pd.Series(list(zip(x["project"], x["head_code"])), index=x.index).isin(over)]
        return x.set_index("key")
    old, new = counted(first), counted(second)
    every_old = set(pd.read_parquet(first / "lines.parquet", columns=["key"])["key"])
    every_new = set(pd.read_parquet(second / "lines.parquet", columns=["key"])["key"])

    parts = []
    def add(x, reason, sign):
        parts.append(pd.DataFrame({"project": x["project"], "head_code": x["head_code"], "reason": reason, "amount": x["net"] * sign}))
    came = new[~new.index.isin(every_old)]
    late = came["Posting Date"].dt.date > day
    add(came[late], "later", 1)
    add(came[~late], "backdated", 1)
    add(old[~old.index.isin(every_new)], "backdated", -1)
    # In both files. Taking the old place out and putting the new place in leaves only what moved.
    add(old[old.index.isin(every_new)], "moved", -1)
    add(new[new.index.isin(every_old)], "moved", 1)
    why = pd.concat(parts).pivot_table(index=keys, columns="reason", values="amount", aggfunc="sum").fillna(0.0)

    rows = []
    for key in dict.fromkeys([*b.index, *a.index]):
        x, y = (t.loc[key] if key in t.index else None for t in (a, b))
        was, now = (0.0 if t is None else float(t["actual"]) for t in (x, y))
        budget = [0.0 if t is None else float(t["budget"]) for t in (x, y)]
        reason = {r: float(why.loc[key, r]) if key in why.index and r in why else 0.0 for r in REASONS}
        reason["computed"] = now - was - sum(reason[r] for r in ("later", "backdated", "moved"))
        reason = {r: round(v, 2) if abs(v) >= 0.5 else 0.0 for r, v in reason.items()}
        if abs(now - was) >= 0.5 or abs(budget[1] - budget[0]) >= 0.5 or any(reason.values()):
            rows.append(dict(project=key[0], name=names.get(key[0], key[0]), head=str((y if y is not None else x)["head"]).strip(), before=was, after=now,
                             change=now - was, budget_before=budget[0], budget_after=budget[1], **reason))
    total = dict(before=float(a["actual"].sum()), after=float(b["actual"].sum()), budget_before=float(a["budget"].sum()),
                 budget_after=float(b["budget"].sum()), **{r: sum(x[r] for x in rows) for r in REASONS})
    return dict(first=str(day), second=second.parent.name, rows=rows, total=total, reasons=REASONS)
