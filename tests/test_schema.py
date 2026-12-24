from datetime import date

import pytest
from pydantic import ValidationError

from core.config.loader import load_settings
from core.config.schema import AccountRule, Config, OverheadRule, ReportingPeriod


def make(**change):
    data = dict(
        projects=[dict(code="P1", name="Project 1", entity="FCRA", sheet_name="P1")],
        budget_heads=[dict(project="P1", head_code="H1", head_label="Travel", category="Travel",
                           fy_budget="100.50", source="P1!B4")],
        cost_centre_map=[dict(cost_centre="CC1", project="P1", head_code="H1")],
        account_rules=[], settings=load_settings(), overhead_rules=[], interest_map=[], grant_ledgers=[], startup_list=[],
        reporting_period=dict(as_on="2026-11-25"),
    )
    return Config(**(data | change))


def test_valid_config_loads():
    assert str(make().budget_heads[0].fy_budget) == "100.50"


@pytest.mark.parametrize("change, message", [
    (dict(cost_centre_map=[dict(cost_centre="CC1", project="P1", head_code="NO")]), "unknown head"),
    (dict(cost_centre_map=[dict(cost_centre="CC1", project="P1", head_code="H1")] * 2), "mapped twice"),
    (dict(overhead_rules=[dict(project="NO", method="budget_ratio")]), "unknown project"),
    (dict(projects=[dict(code="P1", name="A", entity="FCRA", sheet_name="A")] * 2), "duplicate project"),
])
def test_broken_links_are_rejected(change, message):
    with pytest.raises(ValidationError, match=message):
        make(**change)


def test_cost_centre_can_move_to_another_head_from_a_date():
    rows = [dict(cost_centre="CC1", project="P1", head_code="H1", valid_to="2026-06-30"),
            dict(cost_centre="CC1", project="P1", head_code="H1", valid_from="2026-07-01")]
    assert len(make(cost_centre_map=rows).cost_centre_map) == 2


@pytest.mark.parametrize("row", [
    dict(method="percent_of_direct"), dict(method="budget_ratio", rate="0.15"),
    dict(method="percent_of_direct", rate="12.5"),
])
def test_overhead_rate_must_suit_the_method(row):
    with pytest.raises(ValidationError):
        OverheadRule(project="P1", **row)


def test_bad_or_empty_pattern_is_rejected():
    for p in ("(", ""):
        with pytest.raises(ValidationError):
            AccountRule(name="x", treatment="expense", account_pattern=p, note="n")


def test_reporting_period():
    p = ReportingPeriod(as_on=date(2026, 11, 25))
    assert (p.fy, p.month_labels[0], p.month_labels[-1]) == ("2026-27", "Apr-26", "Nov-26 (till 25th)")
    assert ReportingPeriod(as_on=date(2026, 11, 30)).month_labels[-1] == "Nov-26"
    end = ReportingPeriod(as_on=date(2027, 3, 31))
    assert (end.fy, len(end.month_labels), end.month_labels[-1]) == ("2026-27", 12, "Mar-27")
