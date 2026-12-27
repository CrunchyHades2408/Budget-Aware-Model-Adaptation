"""P3, drift-detector retraining (Phase 3 M3f). Invented errors, large enough for the preliminary settings."""
from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from budget_adaptation.experiments.config import PHASE3_POLICIES, load_phase3_config
from budget_adaptation.experiments.descriptor import p3_policy
from budget_adaptation.policies import Diagnostics, DriftRetraining, Policy, PolicyContext, PolicyDecision, PolicyError
from tests.unit.test_drift_detector import APPROVED, FALL, RISE, river
from tests.unit.test_policy_error_threshold import Feed

each_detector = pytest.mark.parametrize("kind", sorted(APPROVED))


def p3(kind) -> Feed:
    return Feed(p3_policy(load_phase3_config().policies.p3_drift_detector, kind))


def waits(n):
    return PolicyDecision("WAIT", "W_NO_ALARM", Diagnostics(n_errors=n))


def asks(n):
    return PolicyDecision("RETRAIN", "T_DRIFT_ALARM", Diagnostics(n_errors=n))


def first_alarm(kind, values=RISE) -> int:
    """Number of errors up to and including the first alarm, from a bare River detector."""
    d = river(kind)(**APPROVED[kind])
    for k, v in enumerate(values, start=1):
        d.update(v)
        if d.drift_detected:
            return k
    raise AssertionError("no alarm")


def with_alarm(kind) -> tuple[Feed, int]:
    f, n = p3(kind), first_alarm(kind)
    assert f.errors(RISE[:n]) == asks(n)
    return f, n


def test_name_and_interface():
    p = DriftRetraining("adwin", APPROVED["adwin"])
    assert isinstance(p, Policy) and p.name == PHASE3_POLICIES[3] == "p3_drift_detector"


@each_detector
def test_waits_until_the_alarm_and_asks_from_it_on(kind):
    f, n = p3(kind), first_alarm(kind)
    assert f.show() == waits(0)                               # no feedback at all
    for k, v in enumerate(RISE[:n - 1], start=1):
        assert f.show(f.item(v)) == waits(k)
    assert f.errors([RISE[n - 1]]) == asks(n)


def test_direction():
    """ADWIN may ask for an update after an improvement, Page-Hinkley does not (A-95)."""
    assert p3("adwin").errors(FALL).reason_code == "T_DRIFT_ALARM"
    assert p3("page_hinkley").errors(FALL) == waits(len(FALL))


@each_detector
def test_signed_errors_are_taken_as_absolute_errors(kind):
    f, n = p3(kind), first_alarm(kind)
    sign = np.random.default_rng(5).choice([-1.0, 1.0], size=n)
    assert f.errors((np.array(RISE[:n - 1]) * sign[:-1]).tolist()) == waits(n - 1)
    assert f.errors([-RISE[n - 1]]) == asks(n)


@each_detector
def test_the_pending_request_outlives_the_alarm_of_the_detector(kind):
    """Nothing is deployed (refused, failed or without a newer label): P3 asks at every session, with and without
    feedback, although River has cleared its own state."""
    f, n = with_alarm(kind)
    assert f.policy._monitor._river.drift_detected
    for _ in range(3):
        assert f.show() == asks(n)
    for k in range(1, 101):
        assert f.errors([0.1]) == asks(n + k)
        assert not f.policy._monitor._river.drift_detected or k > 1
    assert f.show(f.item(None)) == asks(n + 100)


@each_detector
def test_further_errors_reach_the_detector_while_pending(kind):
    f, n = with_alarm(kind)
    taken, original = [], f.policy._monitor.update
    f.policy._monitor.update = lambda e: taken.append(e) or original(e)
    f.errors([0.3, -0.4])
    f.show(f.item(None), f.item(9.0, version=7))
    assert taken == [0.3, 0.4]


@each_detector
def test_the_answer_is_read_after_every_error(kind):
    """The alarm of the first item of a session is not lost behind the second one."""
    f, n = p3(kind), first_alarm(kind)
    f.errors(RISE[:n - 1])
    assert f.show(f.item(RISE[n - 1]), f.item(0.1), f.item(0.1)) == asks(n + 2)
    assert not f.policy._monitor._river.drift_detected


@each_detector
def test_batches_and_single_errors_give_the_same_state(kind):
    one, many = p3(kind), p3(kind)
    assert one.errors(RISE) == many.show(*(many.item(v) for v in RISE)) == asks(len(RISE))


@each_detector
def test_a_new_model_version_starts_with_a_new_detector(kind):
    f, n = with_alarm(kind)
    old = f.policy._monitor
    f.version = 2
    assert f.show() == waits(0)                               # the request is cleared, the count starts again
    assert f.policy._monitor is not old and f.policy._monitor._river is not old._river
    assert f.errors(RISE[:n - 1]) == waits(n - 1)             # the same errors alarm at the same place again
    assert f.errors([RISE[n - 1]]) == asks(n)
    new = f.policy._monitor
    f.show(), f.show(f.item(1.0))
    assert f.policy._monitor is new                           # and not without a new version


@each_detector
def test_a_new_version_without_an_alarm_also_starts_again(kind):
    f, n = p3(kind), first_alarm(kind)
    f.errors(RISE[:n - 1])
    f.version = 2
    assert f.errors(RISE[n - 1:n]) == waits(1)


@each_detector
def test_late_feedback_of_the_old_model_is_ignored(kind):
    f, n = with_alarm(kind)
    f.version = 2
    for _ in range(80):
        assert f.show(f.item(1000.0, version=1)) == waits(0)
    f.errors(RISE[:n - 1])
    assert f.show(f.item(1000.0, version=1)) == waits(n - 1)
    assert f.show(f.item(1000.0, version=1), f.item(RISE[n - 1])) == asks(n)


@each_detector
def test_missing_labels_are_ignored(kind):
    f, n = p3(kind), first_alarm(kind)
    for k, v in enumerate(RISE[:n - 1], start=1):
        assert f.show(f.item(v), f.item(None)) == waits(k)
    assert f.show(f.item(None)) == waits(n - 1)
    assert f.errors([RISE[n - 1]]) == asks(n)


@each_detector
def test_duplicate_or_reordered_feedback_is_refused(kind):
    for order in ((0, 0), (1, 0)):
        f = p3(kind)
        items = [f.item(1.0), f.item(1.0)]
        with pytest.raises(PolicyError, match="already seen or is out of order"):
            f.show(*(items[k] for k in order))
    f = p3(kind)
    item = f.item(1.0, version=9)                             # also if it would not count
    f.show(item)
    with pytest.raises(PolicyError, match="already seen"):
        f.show(item)


@each_detector
@pytest.mark.parametrize("session", [100, 101, 103, 0])
def test_sessions_must_follow_each_other(kind, session):
    f = p3(kind)
    f.show(), f.show()
    f.session = session
    with pytest.raises(PolicyError, match="one run"):
        f.show()


@each_detector
def test_two_objects_share_nothing(kind):
    a, n = with_alarm(kind)
    b = p3(kind)
    assert b.show() == waits(0) and a.show() == asks(n)


def test_the_policy_never_reads_the_label_itself():
    """Only the released error is used; y_true may be anything."""
    a, b = p3("adwin"), p3("adwin")
    for v in RISE:
        x, y = a.item(v), dataclasses.replace(b.item(v), y_true=123.0)
        assert a.policy.decide(PolicyContext(a.session, "ridge-v1", (x,))) == b.policy.decide(
            PolicyContext(b.session, "ridge-v1", (y,)))
        a.session += 1
        b.session += 1
