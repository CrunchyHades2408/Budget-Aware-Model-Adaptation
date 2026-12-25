"""Decision vocabulary, policy interface and P0 (Phase 3 M3d; A-52)."""
from __future__ import annotations

import dataclasses
import subprocess
import sys

import pytest

from budget_adaptation.experiments.config import PHASE3_POLICIES
from budget_adaptation.feedback.tracker import Feedback, PredictionRecord
from budget_adaptation.policies import (REASON_CODES, REJECT, RETRAIN, WAIT, NoRetraining, Policy, PolicyContext,
                                        PolicyDecision, PolicyError)

APPROVED = {
    "WAIT": ["W_NO_RETRAINING_POLICY", "W_PERIOD_NOT_ELAPSED", "W_INSUFFICIENT_FEEDBACK", "W_NO_EVIDENCE",
             "W_NO_ALARM", "W_NO_NEW_LABELS"],
    "RETRAIN": ["T_PERIODIC", "T_ERROR_THRESHOLD", "T_DRIFT_ALARM"],
    "REJECT": ["R_BUDGET_COUNT_EXHAUSTED", "R_BUDGET_TIME_INSUFFICIENT", "R_FIT_FAILED"],
}


def feedback(y_true, k=0) -> Feedback:
    r = PredictionRecord(f"s:{k}", "s", k, k + 1, 0, k + 1, 0.0, "ridge-v1")
    return Feedback(r, "unavailable" if y_true is None else "revealed", y_true, y_true, k + 1, k)


def test_vocabulary_is_exactly_the_approved_one():
    assert (WAIT, RETRAIN, REJECT) == ("WAIT", "RETRAIN", "REJECT")
    assert dict(REASON_CODES) == {code: decision for decision, codes in APPROVED.items() for code in codes}
    assert len(REASON_CODES) == 12
    with pytest.raises(TypeError):
        REASON_CODES["W_NEW"] = WAIT


@pytest.mark.parametrize("code", [c for codes in APPROVED.values() for c in codes])
def test_a_code_goes_with_its_own_decision_only(code):
    for decision, codes in APPROVED.items():
        if code in codes:
            assert PolicyDecision(decision, code).decision == decision
        else:
            with pytest.raises(PolicyError, match="belongs to"):
                PolicyDecision(decision, code)


@pytest.mark.parametrize("decision, code", [("WAIT", "W_OTHER"), ("WAIT", ""), ("WAIT", None), ("wait", "W_NO_ALARM"),
                                            (None, "W_NO_ALARM")])
def test_unknown_codes_and_decisions_are_refused(decision, code):
    with pytest.raises(PolicyError):
        PolicyDecision(decision, code)


@pytest.mark.parametrize("released", [(), (feedback(None),), (feedback(1e6),), tuple(feedback(-1e6, k) for k in
                                                                                      range(500))])
def test_p0_always_waits(released):
    p0 = NoRetraining()
    for session in (0, 984, 10**6):
        got = p0.decide(PolicyContext(session, "ridge-v1", released))
        assert got == PolicyDecision("WAIT", "W_NO_RETRAINING_POLICY")
    assert vars(p0) == {}                                     # it keeps no state between sessions


def test_p0_implements_the_interface_under_its_configured_name():
    assert isinstance(NoRetraining(), Policy) and NoRetraining.name == PHASE3_POLICIES[0] == "p0_no_retraining"


def test_context_is_immutable_and_holds_three_fields_only():
    assert [f.name for f in dataclasses.fields(PolicyContext)] == ["session", "model_version", "feedback"]
    with pytest.raises(dataclasses.FrozenInstanceError):
        PolicyContext(1, "ridge-v1", ()).session = 2


def test_policies_load_no_model_budget_stream_or_experiment_code():
    code = ("import sys, budget_adaptation.policies; print([m for m in sys.modules if m.startswith(("
            "'budget_adaptation.models', 'budget_adaptation.budget', 'budget_adaptation.streams', "
            "'budget_adaptation.experiments', 'sklearn', 'river'))])")
    r = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=600)
    assert (r.returncode, r.stdout.strip()) == (0, "[]"), r.stderr
