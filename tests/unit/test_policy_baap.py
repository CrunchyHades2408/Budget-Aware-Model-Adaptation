"""BAAP-v1 alone: windows, deterioration, threshold, alarm, cooldown, acceptance (Phase 4 M4d; A-109)."""
from __future__ import annotations

import ast
import dataclasses
import inspect
import math

import pytest
import yaml

from budget_adaptation.experiments.config import ConfigError
from budget_adaptation.experiments.phase4_config import load_baap
from budget_adaptation.feedback.tracker import REVEALED, UNAVAILABLE, Feedback, PredictionRecord
from budget_adaptation.policies import PolicyError
from budget_adaptation.policies import baap as module
from budget_adaptation.policies.baap import (AttemptView, BudgetAwareContext, BudgetView, HoldoutComparison, cost_fraction)
from budget_adaptation.policies.base import ALL_CODES, PHASE4_CODES, REASON_CODES, PolicyContext, PolicyDecision
from budget_adaptation.utils.paths import repo_root
from tests.fixtures.baap import baap

RICH = BudgetView(1000, 1e9, 1000, 1e9, 1.0)                # phi = 0.001
V1, V2 = "ridge-v1", "ridge-v2"


class Feed:
    """Drives a policy session by session with made-up errors and returns."""

    def __init__(self, policy=None):
        self.policy, self.s, self.seq, self.version, self.attempt, self.budget = policy or baap(), 100, 0, V1, None, RICH

    def item(self, error, y=0.01, version=None, status=REVEALED):
        r = PredictionRecord(f"s:{self.seq}", "s", self.seq, self.seq + 1, 0, self.seq + 1, 0.0, version or self.version)
        ok = status == REVEALED
        fb = Feedback(r, status, y if ok else None, error if ok else None, self.s, self.seq)
        self.seq += 1
        return fb

    def step(self, *items, volatility=0.01, budget=None):
        out = self.policy.decide(BudgetAwareContext(self.s, self.version, tuple(items), (volatility,) * len(items),
                                                    budget or self.budget, self.attempt))
        self.s += 1
        return out

    def errors(self, n, size, y=0.01, **k):
        out = None
        for _ in range(n):
            out = self.step(self.item(size, y), **k)
        return out


def code(d):
    return d.reason_code


# ------------------------------------------------------------------ first decision and windows
@pytest.mark.parametrize("n", [1, 39, 40, 79])
def test_first_model_waits_for_80_errors(n):
    d = Feed().errors(n, 0.01)
    assert code(d) == "W_INSUFFICIENT_FEEDBACK" and d.diagnostics.n_errors == n and d.diagnostics.threshold is None


@pytest.mark.parametrize("n", [80, 81])
def test_first_decision_at_80(n):
    d = Feed().errors(n, 0.01)
    assert code(d) == "W_NO_EVIDENCE" and d.diagnostics.deterioration == 0.0


def test_first_windows_do_not_overlap_and_the_reference_stays():
    f = Feed()
    f.errors(40, 0.01)
    d = f.errors(40, 0.02)
    assert code(d) == "T_DETERIORATION"
    assert d.diagnostics.skill_reference == pytest.approx(1.0) and d.diagnostics.skill_recent == pytest.approx(2.0)
    d = f.errors(40, 0.01)                                  # the recent window rolls, the reference does not move
    assert (d.diagnostics.skill_reference, d.diagnostics.skill_recent) == (pytest.approx(1.0), pytest.approx(1.0))


def test_recent_window_drops_the_oldest_error():
    f = Feed()
    f.errors(80, 0.01)
    d = f.errors(1, 0.05)
    assert d.diagnostics.skill_recent == pytest.approx((39 * 0.01 + 0.05) / 0.4)
    d = f.errors(40, 0.01)
    assert d.diagnostics.skill_recent == pytest.approx(1.0)


def test_missing_labels_and_other_models_do_not_count():
    f = Feed()
    f.errors(79, 0.01)
    f.step(f.item(None, status=UNAVAILABLE), f.item(9.0, version="ridge-v0"))
    d = f.step()
    assert d.diagnostics.n_errors == 79 and code(d) == "W_INSUFFICIENT_FEEDBACK"
    assert code(f.errors(1, 0.01)) == "W_NO_EVIDENCE"


def test_later_model_uses_its_holdout_and_needs_40():
    f = Feed()
    f.errors(80, 0.01)
    assert f.policy.accept(HoldoutComparison(1, 40, 40, 0.5, 1.0, 0.8)) is True
    f.attempt, f.version = AttemptView(f.s - 1, "T_DETERIORATION"), V2
    d = f.errors(39, 0.0088)
    assert code(d) == "W_INSUFFICIENT_FEEDBACK" and d.diagnostics.n_errors == 39
    d = f.errors(1, 0.0088)
    assert d.diagnostics.skill_reference == 0.8 and d.diagnostics.deterioration == pytest.approx(0.1) and code(d) == "T_DETERIORATION"


# ------------------------------------------------------------------ threshold
@pytest.mark.parametrize("left, s, cost, phi", [(10, 8.0, 1.0, 0.125), (4, 100.0, 1.0, 0.25), (1, 100.0, 1.0, 1.0), (5, 1.0, 3.0, 1.0),
                                                (0, 5.0, 1.0, 1.0), (5, 0.0, 1.0, 1.0), (0, 0.0, 1.0, 1.0)])
def test_cost_fraction(left, s, cost, phi):
    assert cost_fraction(left, s, cost) == phi


@pytest.mark.parametrize("left, tau", [(1, 0.15), (2, 0.10), (1000, 0.0501)])
def test_scarce_budget_needs_more_deterioration(left, tau):
    b = dataclasses.replace(RICH, remaining_deployments=left)
    for change, wanted in ((tau + 1e-6, "T_DETERIORATION"), (tau - 1e-6, "W_NO_EVIDENCE")):
        f = Feed()
        f.errors(40, 0.01)
        f.errors(39, 0.01 * (1 + change))
        d = f.step(f.item(0.01 * (1 + change)), budget=b)
        assert code(d) == wanted and d.diagnostics.threshold == pytest.approx(tau)


def test_exhausted_budget_gives_a_valid_threshold():
    f = Feed()
    f.errors(40, 0.01)
    f.errors(39, 0.02)
    d = f.step(f.item(0.02), budget=BudgetView(3, 1.0, 0, 0.0, 1.0))
    assert (d.diagnostics.cost_fraction, d.diagnostics.threshold, code(d)) == (1.0, pytest.approx(0.15), "T_DETERIORATION")


@pytest.mark.parametrize("reference, recent, y_reference, y_recent, cause", [
    (0.01, 0.01, 0.0, 0.01, "zero_reference_returns"), (0.01, 0.01, 0.01, 0.0, "zero_recent_returns"),
    (0.0, 0.01, 0.01, 0.01, "zero_reference_error"), (0.01, 0.01, 0.0, 0.0, "zero_reference_returns")])
def test_zero_denominator_is_no_evidence_with_its_cause(reference, recent, y_reference, y_recent, cause):
    f = Feed()
    f.errors(40, reference, y_reference)
    d = f.errors(40, recent, y_recent)
    assert (code(d), d.diagnostics.no_evidence_cause, d.diagnostics.deterioration) == ("W_NO_EVIDENCE", cause, None)


# ------------------------------------------------------------------ alarm
def alarmed(change, y=0.01):
    """80 errors, the last 40 larger by ``change``, and an alarm made by low volatility at their own sessions."""
    f = Feed()
    f.errors(40, 0.01, y)
    d = f.errors(40, 0.01 * (1 + change), y, volatility=0.0001)
    assert d.diagnostics.alarm is True
    return f, d


def test_alarm_halves_the_required_deterioration():
    assert code(alarmed(0.03)[1]) == "T_DETERIORATION_WITH_ALARM"
    assert code(alarmed(0.06)[1]) == "T_DETERIORATION"
    assert code(alarmed(0.02)[1]) == "W_ALARM_WITHOUT_DETERIORATION"


def test_alarm_stays_until_an_attempt_and_then_starts_anew():
    f, _ = alarmed(0.0)
    assert f.errors(5, 0.01).diagnostics.alarm is True
    f.attempt = AttemptView(f.s - 1, "R_CANDIDATE_NOT_BETTER")
    assert f.errors(1, 0.01).diagnostics.alarm is False
    assert f.errors(3, 0.01).diagnostics.alarm is False


def test_detector_gets_the_error_over_the_volatility_of_its_session(monkeypatch):
    seen = []

    class Spy:
        def __init__(self, *a): ...

        def update(self, z):
            seen.append(z)
            return False
    monkeypatch.setattr(module, "ErrorDetector", Spy)
    f = Feed(baap())
    f.step(f.item(-0.02), volatility=0.01)
    f.step(f.item(0.02), volatility=0.0)                    # not below sigma_min
    assert seen == [pytest.approx(2.0), pytest.approx(200.0)]


# ------------------------------------------------------------------ cooldown
@pytest.mark.parametrize("outcome", ["R_CANDIDATE_NOT_BETTER", "R_FIT_FAILED", "R_FIT_TIMEOUT", "R_WORKER_CRASH", "R_INVALID_ANSWER"])
def test_cooldown_blocks_19_sessions_after_an_attempt(outcome):
    f = Feed()
    f.errors(40, 0.01)
    f.errors(40, 0.02)
    f.attempt = AttemptView(f.s - 1, outcome)
    got = [f.errors(1, 0.02) for _ in range(20)]
    assert [code(d) for d in got] == ["W_COOLDOWN"] * 19 + ["T_DETERIORATION"]
    assert [d.diagnostics.sessions_since_attempt for d in got] == list(range(1, 21))


def test_blocked_request_starts_no_cooldown():
    f = Feed()
    f.errors(40, 0.01)
    assert [code(f.errors(1, 0.02)) for _ in range(42)][39:] == ["T_DETERIORATION"] * 3         # the runner showed no attempt


def test_too_little_feedback_comes_before_the_cooldown():
    f = Feed()
    f.attempt = AttemptView(f.s - 1, "R_FIT_FAILED")
    assert code(f.errors(1, 0.01)) == "W_INSUFFICIENT_FEEDBACK"


# ------------------------------------------------------------------ acceptance
@pytest.mark.parametrize("candidate, accepted", [(0.99, True), (math.nextafter(0.99, 1), False), (1.0, False), (0.5, True)])
def test_candidate_must_be_one_percent_better(candidate, accepted):
    assert baap().accept(HoldoutComparison(1, 40, 40, candidate, 1.0, 1.0)) is accepted


def test_rejected_candidate_leaves_no_reference():
    f = Feed()
    f.policy.accept(HoldoutComparison(1, 40, 40, 0.1, 1.0, 0.1))
    f.policy.accept(HoldoutComparison(1, 40, 40, 1.0, 1.0, 1.0))
    assert f.policy._next_reference is None


def test_holdout_of_another_size_is_refused():
    with pytest.raises(PolicyError, match="39 rows"):
        baap().accept(HoldoutComparison(1, 39, 39, 0.1, 1.0, 0.1))


# ------------------------------------------------------------------ separation
def test_policy_needs_its_own_context_and_cannot_change_the_budget():
    with pytest.raises(PolicyError, match="context"):
        baap().decide(PolicyContext(1, V1, ()))
    with pytest.raises(dataclasses.FrozenInstanceError):
        RICH.remaining_deployments = 5
    imported = {n.module for n in ast.walk(ast.parse(inspect.getsource(module))) if isinstance(n, ast.ImportFrom)}
    assert not any(x and x.split(".")[0] in ("budget", "models", "streams", "experiments", "persistence") for x in imported)


def test_sessions_and_feedback_in_order():
    f = Feed()
    f.step()
    f.s += 1
    with pytest.raises(PolicyError, match="does not follow"):
        f.step()
    f = Feed()
    item = f.item(0.1)
    f.step(item)
    with pytest.raises(PolicyError, match="already seen"):
        f.step(item)


def test_codes_of_phase_3_are_untouched_and_the_new_ones_are_apart():
    assert len(REASON_CODES) == 12 and not set(REASON_CODES) & set(PHASE4_CODES) and len(ALL_CODES) == 12 + 8
    with pytest.raises(PolicyError):
        PolicyDecision("WAIT", "R_FIT_TIMEOUT")
    with pytest.raises(PolicyError, match="unknown"):
        PolicyDecision("WAIT", "W_SOMETHING")


# ------------------------------------------------------------------ configuration
def test_starting_values():
    p = load_baap()
    assert (p.n_min, p.n_r, p.h, p.c, p.tau0, p.kappa, p.gamma, p.delta_acc, p.sigma_min) == (40, 40, 40, 20, 0.05, 0.1, 0.5, 0.01, 1e-4)
    assert dict(p.detector_params) == {"mode": "up", "threshold": 50.0, "delta": 0.005, "min_instances": 30, "alpha": 0.9999}


@pytest.mark.parametrize("change", [{"delta_acc": 0.02}, {"delta_acc": 0.0}, {"delta_acc": [0.0, 0.02]}, {"n_min": 50}, {"c": 0}, {"grid": {}},
                                    {"status": "tuned"}])
def test_other_values_and_grids_are_refused(tmp_path, change):
    c = yaml.safe_load((repo_root() / "configs" / "baap_v1.yaml").read_text())
    path = tmp_path / "b.yaml"
    path.write_text(yaml.safe_dump({**c, **change}))
    with pytest.raises((ConfigError, ValueError)):
        load_baap(path)


@pytest.mark.parametrize("change", [{"n_min": 39}, {"tau0": 1}, {"gamma": 1.5}, {"sigma_min": 0.0}, {"kappa": math.nan}])
def test_invalid_parameters(change):
    with pytest.raises(PolicyError):
        baap(**change)
