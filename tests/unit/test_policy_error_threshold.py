"""P2, error-threshold retraining (Phase 3 M3e). Invented errors."""
from __future__ import annotations

import math

import numpy as np
import pytest

from budget_adaptation.experiments.config import PHASE3_POLICIES, load_phase3_config
from budget_adaptation.feedback.tracker import Feedback, PredictionRecord
from budget_adaptation.policies import Diagnostics, ErrorThreshold, Policy, PolicyContext, PolicyError
from budget_adaptation.policies.error_threshold import MIN_NEW_FACTOR


class Feed:
    """Hands a policy errors at consecutive sessions, with the release order of a tracker."""

    def __init__(self, policy, session=100):
        self.policy, self.session, self.seq, self.version = policy, session, 0, 1

    def item(self, error, version=None) -> Feedback:
        k, v = self.seq, f"ridge-v{version or self.version}"
        self.seq += 1
        record = PredictionRecord(f"s:{k}", "s", k, k + 1, 0, k + 1, 0.0, v)
        return Feedback(record, "unavailable" if error is None else "revealed", error, error, k + 1, k)

    def show(self, *items):
        got = self.policy.decide(PolicyContext(self.session, f"ridge-v{self.version}", tuple(items)))
        self.session += 1
        return got

    def errors(self, values):
        """One error per session; the last answer."""
        for v in values:
            got = self.show(self.item(v))
        return got


def p2(**over) -> Feed:
    return Feed(ErrorThreshold(**{"tau_e": 0.3, "n_e": 40, **over}))


def codes(d):
    return d.decision, d.reason_code


INSUFFICIENT, NOTHING = ("WAIT", "W_INSUFFICIENT_FEEDBACK"), ("WAIT", "W_NO_EVIDENCE")
ASKS = ("RETRAIN", "T_ERROR_THRESHOLD")


def test_name_and_approved_parameters():
    cfg = load_phase3_config().policies.p2_error_threshold
    assert (cfg.pilot.tau_e, cfg.pilot.n_e, cfg.min_new_factor) == (0.3, 40, MIN_NEW_FACTOR) == (0.3, 40, 2)
    p = ErrorThreshold(cfg.pilot.tau_e, cfg.pilot.n_e)
    assert isinstance(p, Policy) and p.name == PHASE3_POLICIES[2] == "p2_error_threshold"


def test_79_and_80_errors():
    f = p2()
    got = f.errors([0.01] * 40 + [0.05] * 39)
    assert codes(got) == INSUFFICIENT and got.diagnostics == Diagnostics(n_errors=79)
    got = f.errors([0.05])
    assert codes(got) == ASKS and got.diagnostics.n_errors == 80


def test_no_feedback_at_all():
    got = p2().show()
    assert codes(got) == INSUFFICIENT and got.diagnostics == Diagnostics(n_errors=0)


@pytest.mark.parametrize("recent, expected", [
    (math.nextafter(1.5, 0), NOTHING), (1.5, NOTHING), (math.nextafter(1.5, 2), ASKS)])
def test_strict_boundary(recent, expected):
    """tau_e = 0.5 and a reference of 1 make the threshold exactly 1.5: equality does not trigger, one ulp more does."""
    got = p2(tau_e=0.5).errors([1.0] * 40 + [recent] * 40)
    assert (got.diagnostics.mae_reference, got.diagnostics.mae_recent) == (1.0, recent)
    assert codes(got) == expected


def test_boundary_at_the_approved_setting():
    limit = 1.3 * 0.25                                        # an MAE of 0.25 is exact
    for recent, expected in ((math.nextafter(limit, 0), NOTHING), (limit, NOTHING), (math.nextafter(limit, 1), ASKS)):
        f = p2()
        f.errors([0.25] * 79)
        f.policy._recent.clear()
        f.policy._recent.extend([recent] * 39)
        assert codes(f.errors([recent])) == expected


def test_hand_calculated_windows():
    """Errors 1..80: the first 40 have mean 20.5, the last 40 have mean 60.5; after five more the last 40 have 65.5."""
    f = p2()
    got = f.errors([float(k) for k in range(1, 81)])
    assert got.diagnostics == Diagnostics(n_errors=80, mae_reference=20.5, mae_recent=60.5) and codes(got) == ASKS
    got = f.errors([float(k) for k in range(81, 86)])
    assert got.diagnostics == Diagnostics(n_errors=85, mae_reference=20.5, mae_recent=65.5)


def test_absolute_errors():
    got = p2().errors([1.0, -1.0] * 20 + [-3.0, 3.0] * 20)
    assert (got.diagnostics.mae_reference, got.diagnostics.mae_recent) == (1.0, 3.0) and codes(got) == ASKS


def test_exact_summation():
    """fsum: a plain running sum of these values is off in the last bits."""
    values = [0.1] * 40
    got = p2().errors(values + values[::-1])
    running = 0.0
    for v in values:
        running += v
    assert got.diagnostics.mae_reference == math.fsum(values) / 40 != running / 40
    big = [1e16, 1.0, 1.0] + [0.0] * 37
    assert p2().errors(big + big).diagnostics.mae_recent == (1e16 + 2) / 40


def test_middle_errors_belong_to_no_window():
    got = p2().errors([1.0] * 40 + [100.0] * 30 + [1.0] * 40)
    assert got.diagnostics == Diagnostics(n_errors=110, mae_reference=1.0, mae_recent=1.0) and codes(got) == NOTHING


def test_several_items_in_one_session_are_taken_in_first():
    """The rule is evaluated once per session, after the whole batch."""
    f = p2()
    f.errors([1.0] * 78)
    got = f.show(*(f.item(e) for e in (100.0, 100.0, 1.0)))
    assert got.diagnostics.n_errors == 81 and got.diagnostics.mae_recent == (38 + 200) / 40
    one, many = p2(), p2()
    values = list(np.random.default_rng(4).normal(size=95))
    a = one.errors([float(v) for v in values])
    b = many.show(*(many.item(float(v)) for v in values))
    assert a == b


def test_missing_labels_do_not_count():
    f = p2()
    for k in range(40):
        f.show(f.item(1.0))
        f.show(f.item(None))
    got = f.errors([2.0] * 39)
    assert got.diagnostics.n_errors == 79 and codes(got) == INSUFFICIENT
    assert codes(f.show(f.item(None))) == INSUFFICIENT
    got = f.errors([2.0])
    assert got.diagnostics == Diagnostics(n_errors=80, mae_reference=1.0, mae_recent=2.0)


def test_new_model_starts_again_and_late_feedback_of_the_old_one_is_ignored():
    f = p2()
    assert codes(f.errors([1.0] * 40 + [2.0] * 40)) == ASKS
    f.version = 2
    for _ in range(21):                                       # D = 20: the old model's labels still arrive
        got = f.show(f.item(1000.0, version=1))
        assert codes(got) == INSUFFICIENT and got.diagnostics.n_errors == 0
    got = f.errors([5.0] * 79)
    assert codes(got) == INSUFFICIENT and got.diagnostics.n_errors == 79
    got = f.show(f.item(1000.0, version=1), f.item(5.0))
    assert got.diagnostics == Diagnostics(n_errors=80, mae_reference=5.0, mae_recent=5.0) and codes(got) == NOTHING


def test_it_asks_again_while_the_condition_holds():
    """After a failed update nothing is reset: same reference, sliding recent window."""
    f = p2()
    f.errors([1.0] * 40 + [2.0] * 40)
    for k in range(1, 4):
        got = f.show()                                        # no new feedback: the condition still holds
        assert codes(got) == ASKS and got.diagnostics.n_errors == 80
    got = f.errors([0.0] * 40)
    assert codes(got) == NOTHING and got.diagnostics.mae_reference == 1.0


def test_duplicate_or_reordered_feedback_is_refused():
    for order in ((0, 0), (1, 0)):
        f = p2()
        items = [f.item(1.0), f.item(1.0)]
        with pytest.raises(PolicyError, match="already seen or is out of order"):
            f.show(*(items[k] for k in order))
    f = p2()
    item = f.item(1.0)
    f.show(item)
    with pytest.raises(PolicyError, match="already seen"):
        f.show(item)


@pytest.mark.parametrize("session", [100, 101, 103, 0])
def test_sessions_must_follow_each_other(session):
    f = p2()
    f.show(), f.show()
    f.session = session
    with pytest.raises(PolicyError, match="one run"):
        f.show()


@pytest.mark.parametrize("over", [{"tau_e": 0.0}, {"tau_e": -0.3}, {"tau_e": math.nan}, {"tau_e": math.inf},
                                  {"tau_e": 1}, {"tau_e": None}, {"n_e": 0}, {"n_e": 40.0}, {"n_e": True}])
def test_invalid_parameters(over):
    with pytest.raises(PolicyError, match=next(iter(over))):
        p2(**over)
