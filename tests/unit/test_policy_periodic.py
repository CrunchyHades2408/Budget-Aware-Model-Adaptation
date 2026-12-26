"""P1, periodic retraining (Phase 3 M3e)."""
from __future__ import annotations

import pytest

from budget_adaptation.experiments.config import PHASE3_POLICIES, load_phase3_config
from budget_adaptation.policies import (Diagnostics, PeriodicRetraining, Policy, PolicyContext, PolicyDecision,
                                        PolicyError)

START = 984


def ask(policy, session, version=1, feedback=()):
    return policy.decide(PolicyContext(session, f"ridge-v{version}", feedback))


def waits(elapsed):
    return PolicyDecision("WAIT", "W_PERIOD_NOT_ELAPSED", Diagnostics(elapsed_sessions=elapsed))


def asks(elapsed):
    return PolicyDecision("RETRAIN", "T_PERIODIC", Diagnostics(elapsed_sessions=elapsed))


def test_name_and_approved_period():
    period = load_phase3_config().policies.p1_periodic.pilot_period_sessions
    p = PeriodicRetraining(period)
    assert period == 63 and isinstance(p, Policy) and p.name == PHASE3_POLICIES[1] == "p1_periodic"


def test_boundary_of_63_sessions():
    """62 sessions after the start of the stage it waits, at 63 it asks. Exactly the sessions count."""
    p = PeriodicRetraining(63)
    got = [ask(p, START + k) for k in range(64)]
    assert got == [*(waits(k) for k in range(63)), asks(63)]


def test_it_asks_again_until_a_deployment():
    """A failed or blocked update leaves the version, and so the clock, alone."""
    p = PeriodicRetraining(63)
    for k in range(63):
        ask(p, START + k)
    assert [ask(p, START + 63 + k) for k in range(5)] == [asks(63 + k) for k in range(5)]


def test_only_a_deployment_resets_the_clock():
    """Deployed at 1050 (three sessions late), first used at 1051: the next request is at 1050 + 63."""
    p = PeriodicRetraining(63)
    for s in range(START, 1051):
        last = ask(p, s)
    assert last == asks(66)
    got = {s: ask(p, s, version=2) for s in range(1051, 1114)}
    assert got[1051] == waits(1) and got[1112] == waits(62) and got[1113] == asks(63)


def test_consecutive_deployments_are_exactly_one_period_apart():
    p, version, deployed = PeriodicRetraining(63), 1, []
    for s in range(START, 1723):
        if ask(p, s, version).decision == "RETRAIN":
            deployed.append(s)
            version += 1
    assert deployed == list(range(1047, 1723, 63)) and len(deployed) == 11


def test_period_of_one_session():
    p = PeriodicRetraining(1)
    assert ask(p, 5) == waits(0)
    assert [ask(p, 5 + k, version=k) for k in range(1, 4)] == [asks(1)] * 3


@pytest.mark.parametrize("session", [START, START + 1, START + 3, 0])
def test_sessions_must_follow_each_other(session):
    """In particular a used policy object cannot start another run."""
    p = PeriodicRetraining(63)
    ask(p, START), ask(p, START + 1)
    with pytest.raises(PolicyError, match="one run"):
        ask(p, session)


@pytest.mark.parametrize("period", [0, -1, 63.0, True, None, "63"])
def test_invalid_period(period):
    with pytest.raises(PolicyError, match="period"):
        PeriodicRetraining(period)
