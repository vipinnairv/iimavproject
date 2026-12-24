"""Writes the config tables. The whole config is read with the change before any file is replaced."""
import csv
import io
import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

import yaml

from core.config.loader import CSV_TABLES, SEED, load_config
from core.config.schema import Config, CostCentreMap, OutOfScope, ReviewHint

FIELDS = dict(cost_centre_map=list(CostCentreMap.model_fields), out_of_scope=list(OutOfScope.model_fields), review_hints=list(ReviewHint.model_fields))
START = ("projects", "budget_heads", "overhead_rules", "startup_list", *CSV_TABLES)
NOT_TABLES = ("unmapped_cost_centres.csv",)


def file_name(table: str) -> str:
    return f"{table}.csv" if table in CSV_TABLES else f"{table}.yaml"


def text(table: str, rows) -> str:
    if table not in CSV_TABLES:
        return yaml.safe_dump(rows, sort_keys=False, allow_unicode=True)
    out = io.StringIO()
    w = csv.DictWriter(out, FIELDS[table], lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return out.getvalue()


def start(folder: Path) -> None:
    """A new copy begins with the account rules and no projects. The user adds them on the screen."""
    if (folder / "projects.yaml").exists():
        return
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "rules.yaml").exists():
        shutil.copy(SEED / "rules.yaml", folder)
    for t in START:
        if not (path := folder / file_name(t)).exists():
            path.write_text(text(t, []), encoding="utf-8")


def files(folder: Path) -> dict[str, Path]:
    return {p.name: p for p in sorted(folder.iterdir()) if p.suffix in (".yaml", ".csv") and p.name not in NOT_TABLES}


def save_text(folder: Path, history: Path, changes: dict[str, str]) -> Config:
    """changes: file name and its new text. Keeps the earlier version of each file."""
    with tempfile.TemporaryDirectory() as tmp:
        for n, p in files(folder).items():
            Path(tmp, n).write_bytes(p.read_bytes())
        for n, x in changes.items():
            Path(tmp, n).write_bytes(x.replace("\r\n", "\n").encode())
        config = load_config(Path(tmp))
        history.mkdir(parents=True, exist_ok=True)
        for n in changes:
            target = folder / n
            if target.exists():
                (history / f"{datetime.now():%Y%m%d_%H%M%S_%f} {n}").write_bytes(target.read_bytes())
            new = target.with_name(n + ".new")
            new.write_bytes(Path(tmp, n).read_bytes())
            os.replace(new, target)
    return config


def save(folder: Path, history: Path, old: Config, new: Config) -> Config:
    """Writes only the tables that differ."""
    a, b = (c.model_dump(mode="json", exclude={"account_rules", "settings"}) for c in (old, new))
    return save_text(folder, history, {file_name(t): text(t, rows) for t, rows in b.items() if rows != a[t]})
