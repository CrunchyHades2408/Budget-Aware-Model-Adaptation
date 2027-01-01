"""Which budget a run gets (Phase 4 M4c; D-05, D-06, A-106)."""
from __future__ import annotations

import dataclasses
import math

import pytest
import yaml

from budget_adaptation.budget.profiles import (BudgetConfigError, BudgetRequest, ResolvedBudget, deployment_cap,
                                               load_budgets_phase4, parse_request, resolve_budget)
from budget_adaptation.utils.paths import repo_root

SHA = "b" * 64
CUSTOM = {"label": "tight", "max_deployments": 8, "max_charged_seconds": 4.5}


def resolved(budget=None, length=739, tau=0.5):
    return resolve_budget(parse_request(budget), stream_length=length, tau_ref_s=tau, calibration_sha256=SHA)


@pytest.mark.parametrize("length, caps", [(739, (6, 12, 35)), (1221, (10, 19, 58)), (745, (6, 12, 35)), (1230, (10, 20, 59))])
def test_caps_from_the_actual_length(length, caps):
    assert tuple(deployment_cap(p, length) for p in ("strict", "moderate", "relaxed")) == caps


@pytest.mark.parametrize("profile, k, m", [("strict", 6, 0.8), ("moderate", 12, 1.0), ("relaxed", 35, 1.25)])
def test_time_budget_of_a_profile(profile, k, m):
    b = resolved({"profile": profile}, tau=0.3)
    assert (b.source, b.label, b.max_deployments, b.max_charged_seconds) == ("profile", profile, k, m * k * 0.3)
    assert (b.stream_length, b.multiplier, b.tau_ref_s, b.calibration_sha256) == (739, m, 0.3, SHA)
    assert ResolvedBudget.from_json(b.to_json()) == b


def test_exact_half_goes_to_the_even_number():
    assert [deployment_cap("strict", n) for n in (189, 315)] == [2, 2]         # 1.5 and 2.5


@pytest.mark.parametrize("profile, length", [("strict", 62), ("strict", 63), ("moderate", 31), ("relaxed", 10)])
def test_cap_of_zero_is_refused_and_not_raised_to_one(profile, length):
    with pytest.raises(BudgetConfigError, match="too short"):
        resolved({"profile": profile}, length=length)


def test_moderate_is_the_default():
    assert parse_request(None) == parse_request({"profile": "moderate"}) == BudgetRequest("profile", "moderate")


def test_custom_budget_is_taken_as_it_is():
    b = resolved({"custom": CUSTOM}, tau=9.0)
    assert (b.source, b.label, b.max_deployments, b.max_charged_seconds) == ("custom", "customtight", 8, 4.5)
    assert (b.period_sessions, b.multiplier) == (None, None) and b.tau_ref_s == 9.0        # still needed for the estimate


@pytest.mark.parametrize("bad", [
    {}, {"profile": "moderate", "custom": CUSTOM}, {"profile": None}, {"profile": "permissive"}, {"profile": "Strict"}, "strict",
    {"custom": None}, {"custom": {}}, {"custom": {k: v for k, v in CUSTOM.items() if k != "label"}},
    {"custom": {k: v for k, v in CUSTOM.items() if k != "max_deployments"}},
    {"custom": {k: v for k, v in CUSTOM.items() if k != "max_charged_seconds"}}, {"custom": {**CUSTOM, "profile": "strict"}},
    *({"custom": {**CUSTOM, "max_deployments": v}} for v in (0, -1, 2.0, "8", True, None, math.inf)),
    *({"custom": {**CUSTOM, "max_charged_seconds": v}} for v in (0, 0.0, -1.0, math.nan, math.inf, "4", True, None)),
    *({"custom": {**CUSTOM, "label": v}} for v in ("", "Tight", "a" * 13, "a1", "a_b", "a b", None, 5, "ä"))])
def test_invalid_budget_is_refused(bad):
    with pytest.raises(BudgetConfigError):
        parse_request(bad)


@pytest.mark.parametrize("change", [{"tau": 0.0}, {"tau": -1.0}, {"tau": math.nan}, {"tau": 1}, {"length": 0}, {"length": 739.0}])
def test_invalid_reference_or_length_is_refused(change):
    with pytest.raises(BudgetConfigError):
        resolved(**change)


def test_a_resolved_budget_cannot_be_changed_or_made_invalid():
    b = resolved()
    with pytest.raises(dataclasses.FrozenInstanceError):
        b.max_deployments = 99
    for change in ({"max_deployments": 0}, {"max_charged_seconds": math.inf}, {"calibration_sha256": "x"}):
        with pytest.raises(BudgetConfigError):
            dataclasses.replace(b, **change)


def test_configuration_file_is_the_approved_one(tmp_path):
    found = load_budgets_phase4()
    path = tmp_path / "b.yaml"
    for change in (("default_profile", "strict"), ("extra", 1), ("schema_version", True)):
        path.write_text(yaml.safe_dump({**found, change[0]: change[1]}))
        with pytest.raises(BudgetConfigError, match="approved"):
            load_budgets_phase4(path)
    found["profiles"]["strict"]["multiplier"] = 0.9
    path.write_text(yaml.safe_dump(found))
    with pytest.raises(BudgetConfigError, match="approved"):
        load_budgets_phase4(path)
    assert (repo_root() / "configs" / "budgets.yaml").read_text().count("permissive") > 0
