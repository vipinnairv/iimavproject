"""The settings as a normal user sees them: how each account is treated, and the limits for alerts."""
import re
from pathlib import Path

import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field

from core.config.schema import Config, Treatment, classify

RULES = "rules.yaml"
MINE = "account: "  # the rules made on the screen, for one account each
CHOICES = {Treatment.EXPENSE: "Expense", Treatment.BALANCE_SHEET: "Not an expense", Treatment.BANK_CHARGE: "Bank charge"}


class Limits(BaseModel):
    """Percentages are whole numbers here, 90 means 90%."""

    model_config = ConfigDict(extra="forbid")
    near_budget: float = Field(gt=0, le=100)
    low_use: float = Field(ge=0, lt=100)
    low_use_months: float = Field(ge=0, le=12)
    spike_times: float = Field(gt=1, le=100)
    reco_tolerance: float = Field(ge=0, le=100000)


class SettingError(ValueError):
    """Shown to the user as it is."""


def limits(config: Config) -> dict:
    s = config.settings
    return dict(near_budget=round(s.near_budget * 100, 2), low_use=round(s.low_use * 100, 2), low_use_months=s.low_use_months, spike_times=s.spike_times,
                reco_tolerance=float(s.reco_tolerance))


def _fixed(config: Config, account: str) -> str:
    """Accounts that have a place of their own in the reports, so they are not for changing."""
    if re.search(config.settings.interest_accounts, account, re.I):
        return "Interest, shown as a receipt"
    return "Grant received, used in the grant reco" if re.match("grant received", account, re.I) else ""


def accounts(lines: pd.DataFrame | None, config: Config) -> list[dict]:
    mine = {r.name.removeprefix(MINE) for r in config.account_rules if r.name.startswith(MINE)}
    total = {} if lines is None else lines.groupby("Account")["net"].sum().round(2).to_dict()
    out = []
    for a in sorted({*total, *mine}, key=str.casefold):
        t = classify(config.account_rules, a)[0]
        out.append(dict(name=a, amount=float(total.get(a, 0)), treatment=t if t in CHOICES else Treatment.BALANCE_SHEET, fixed=_fixed(config, a), mine=a in mine))
    return out


def _text(folder: Path, change) -> dict[str, str]:
    data = yaml.safe_load((folder / RULES).read_text(encoding="utf-8"))
    change(data)
    return {RULES: yaml.safe_dump(data, sort_keys=False, allow_unicode=True)}


def with_limits(folder: Path, x: Limits) -> dict[str, str]:
    new = x.model_dump() | dict(near_budget=round(x.near_budget / 100, 4), low_use=round(x.low_use / 100, 4))
    return _text(folder, lambda d: d["settings"].update(new))


def with_account(folder: Path, config: Config, account: str, treatment: Treatment | None, note: str) -> dict[str, str]:
    """A rule for one account, ahead of the others. None goes back to the rule the app came with."""
    if treatment is not None and treatment not in CHOICES:
        raise SettingError("Choose Expense, Not an expense or Bank charge")
    if not account.strip():
        raise SettingError("Choose an account")
    if fixed := _fixed(config, account):
        raise SettingError(f"{account} cannot be changed. It is {fixed[0].lower()}{fixed[1:]}")

    def change(d: dict) -> None:
        rows = [r for r in d["account_rules"] if r["name"] != MINE + account]
        if treatment:
            rows.insert(0, dict(name=MINE + account, treatment=treatment.value, account_pattern=f"^{re.escape(account)}$", note=note))
        d["account_rules"] = rows
    return _text(folder, change)
