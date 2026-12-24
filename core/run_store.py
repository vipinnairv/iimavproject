"""Every saved run keeps its inputs, config and results, so a past month can be looked up or rebuilt."""
import hashlib
import json
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from core.checks.tieouts import FAIL, Check
from core.config.schema import Config
from core.engine.run import Result


def save_run(root: Path, as_on: date, who: str, lines: pd.DataFrame, result: Result, checks: list[Check], config: Config,
             files: dict[str, bytes], outputs: dict[str, bytes] | None = None) -> Path:
    if failed := [c.title for c in checks if c.status == FAIL]:
        raise ValueError(f"these checks are still to be fixed or accepted: {', '.join(failed)}")
    now = datetime.now()
    folder = root / str(as_on) / now.strftime("%Y%m%d_%H%M%S_%f")
    (folder / "inputs").mkdir(parents=True)
    hashes = {}
    for name, data in files.items():
        name = Path(name).name
        (folder / "inputs" / name).write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    for name, data in (outputs or {}).items():
        (folder / "outputs").mkdir(exist_ok=True)
        (folder / "outputs" / name).write_bytes(data)
    settings = config.model_dump_json(indent=1)
    (folder / "config.json").write_text(settings, encoding="utf-8")
    text = [c for c in lines if not pd.api.types.is_numeric_dtype(lines[c]) and c != "Posting Date"]
    lines.assign(**{c: lines[c].map(lambda v: None if v is None or v != v else str(v)) for c in text}).to_parquet(folder / "lines.parquet")
    for name in ("overview", "heads", "monthly", "categories", "interest"):
        getattr(result, name).to_csv(folder / f"{name}.csv", index=False)
    recos = {p: dict(funds=r.funds, actual=r.actual, books=r.books, items=r.items, unreconciled=r.unreconciled)
             for p, r in result.recos.items()}
    (folder / "recos.json").write_text(json.dumps(recos, indent=1), encoding="utf-8")
    # Written last, so a folder without it is a run that did not finish saving.
    (folder / "run.json").write_text(json.dumps(dict(
        as_on=str(as_on), saved_by=who, saved_at=now.isoformat(timespec="seconds"), files=hashes,
        config_version=hashlib.sha256(settings.encode()).hexdigest()[:12],
        checks=[dict(id=c.id, title=c.title, status=c.status, detail=c.detail) for c in checks]), indent=1), encoding="utf-8")
    return folder


def last_run(root: Path, as_on: date) -> tuple[pd.DataFrame, date] | None:
    """Lines and as on date of the latest saved run of the same FY, up to this as on date."""
    start = date(as_on.year - (as_on.month < 4), 4, 1)
    done = [p.parent for p in root.glob("*/*/run.json") if str(start) <= p.parent.parent.name <= str(as_on)]
    if not done:
        return None
    folder = max(done, key=lambda p: (p.parent.name, p.name))
    return pd.read_parquet(folder / "lines.parquet"), date.fromisoformat(folder.parent.name)
