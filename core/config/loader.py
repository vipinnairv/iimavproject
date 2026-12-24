"""Read the config files."""
import csv
from datetime import date
from pathlib import Path

import yaml

from core.config.schema import AccountRule, Config, Settings

SEED = Path(__file__).resolve().parents[2] / "config_seed"
OPTIONAL = ("interest_map", "grant_ledgers", "fund_lines", "reco_items", "manual_entries")
CSV_TABLES = ("cost_centre_map", "out_of_scope", "review_hints")


def _yaml(path: Path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_account_rules(folder: Path = SEED) -> list[AccountRule]:
    return [AccountRule(**row) for row in _yaml(folder / "rules.yaml")["account_rules"]]


def load_settings(folder: Path = SEED) -> Settings:
    return Settings(**_yaml(folder / "rules.yaml")["settings"])


def load_config(folder: Path = SEED) -> Config:
    data = {t: _yaml(folder / f"{t}.yaml")
            for t in ("projects", "budget_heads", "overhead_rules", "startup_list")}
    period = folder / "reporting_period.yaml"  # not there till the user gives the first as on date
    data["reporting_period"] = _yaml(period) if period.exists() else dict(as_on=date.today())
    data |= {t: _yaml(folder / f"{t}.yaml") for t in OPTIONAL if (folder / f"{t}.yaml").exists()}
    for t in CSV_TABLES:
        with open(folder / f"{t}.csv", encoding="utf-8", newline="") as f:
            data[t] = [{k: v or None for k, v in r.items()} for r in csv.DictReader(f)]
    return Config(account_rules=load_account_rules(folder), settings=load_settings(folder), **data)
