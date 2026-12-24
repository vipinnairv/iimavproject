"""The file of choices made by F&A. Rows are only added, so it is also the audit log."""
import csv
from pathlib import Path

from core.config.schema import Decision

FIELDS = list(Decision.model_fields)


def load_decisions(path: Path) -> list[Decision]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return [Decision(**{k: v or None for k, v in r.items()}) for r in csv.DictReader(f)]


def add_decisions(path: Path, decisions: list[Decision]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        if new:
            w.writeheader()
        w.writerows(d.model_dump(mode="json") for d in decisions)
