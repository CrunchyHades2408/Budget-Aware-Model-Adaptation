"""Set D of the Phase 4 validation: constructed stress cases (M4f; A-113). Artificial times, invented labels.

Every case is a complete run that is stored, read back, recalculated and replayed. The expected counts are written down here
beforehand. ``test_*_with_a_real_worker`` uses separate processes.
"""
from __future__ import annotations

import math

import pytest

from budget_adaptation.budget import worker as W
from budget_adaptation.budget.calibration import CalibrationError
from budget_adaptation.experiments.phase4_storage import verify_run
from budget_adaptation.experiments.runner import RunError
from budget_adaptation.experiments.storage import rows_of
from budget_adaptation.experiments.timing_trace import replay_run
from budget_adaptation.persistence import runs as R
from budget_adaptation.persistence.runs_phase4 import list_runs
from budget_adaptation.policies.periodic import PeriodicRetraining
from tests.fixtures.baap import baap
from tests.fixtures.budget import STOP_LATENCY, ScriptedWorker
from tests.fixtures.phase4 import custom, make_stream, store
from tests.fixtures.runs import short_folder


@pytest.fixture(scope="module")
def data():
    return make_stream()


@pytest.fixture
def results():
    with short_folder() as root, R.ResultsFolder(root / "r") as folder:
        yield folder


def first(what, then=1.0):
    return lambda n, job: what if n == 1 else then


def checked(results, data, **k):
    """Store, verify, replay. Returns the counts and the compliance report."""
    run, s = store(results, data, **k)
    metrics, compliance = verify_run(run)
    replayed = replay_run(run, s)
    assert replayed.identical, replayed.different
    assert compliance["counts"]["attempts"] == metrics["updates"]["n_attempts"] and metrics["compute"]["charged_s"] == compliance["used"]["charged_s"]
    return run, metrics, compliance


P = {"name": "p1_periodic"}


def periodic(n=20):
    return PeriodicRetraining(n)


CASES = {
    # name: (arguments, expected counts, expected use (deployments, seconds), within time)
    "deployments exhausted": ({**P, "request": custom(3, 1024.0)}, {"attempts": 3, "blocked_by_time": 0}, (3, 3.0), True),
    "time exhausted exactly": ({**P, "request": custom(50, 3.0), "seconds": lambda n, job: 0.75}, {"attempts": 3}, (3, 2.25), True),
    "remaining time below the estimate": ({**P, "request": custom(50, 4.0)}, {"attempts": 3, "blocked_by_deployments": 0}, (3, 3.0), True),
    "estimate never fits": ({**P, "request": custom(50, 1.0)}, {"attempts": 0, "blocked_by_deployments": 0}, (0, 0.0), True),
    "timeout, stopped": ({**P, "request": custom(50, 8.0), "seconds": first(99.0)}, {"attempts": 1, "timeouts": 1, "worker_starts": 1},
                         (0, 8.0 + STOP_LATENCY), False),
    "timeout, finished late": ({**P, "request": custom(50, 8.0), "seconds": first(W.FINISHED_LATE)}, {"attempts": 1, "timeouts": 1},
                               (0, 8.25), False),
    "worker crash in the fit": ({**P, "seconds": first(W.FIT_CRASH)}, {"worker_crashes": 1, "worker_starts": 2, "failed_fits": 0}, None, True),
    "answer lost after the fit": ({**P, "seconds": first(W.LOST_ANSWER)}, {"worker_crashes": 1, "worker_starts": 2}, None, True),
    "exception in the fit": ({**P, "seconds": first(W.FIT_EXCEPTION)}, {"failed_fits": 1, "worker_starts": 1}, None, True),
    "damaged answer": ({**P, "seconds": first(W.INVALID_ANSWER)}, {"invalid_answers": 1, "worker_starts": 2}, None, True),
    "profile strict": ({**P, "request": {"profile": "strict"}}, {"timeouts": 0}, None, True),
    "labels delayed": ({"delay": 5}, {"timeouts": 0}, None, True),
}


@pytest.mark.parametrize("name", CASES)
def test_case(results, data, name):
    k, counts, used, within = CASES[name]
    k = dict(k)
    if k.get("name") == "p1_periodic" and "strict" not in str(k.get("request")):
        k["policy"] = periodic()
    run, metrics, c = checked(results, data, **k)
    assert {n: c["counts"][n] for n in counts} == counts
    if used is not None:
        assert (c["used"]["deployments"], c["used"]["charged_s"]) == used
    assert c["within"] == {"deployments": True, "time": within} and c["compliant"] is within
    assert c["overrun_s"] == max(0.0, c["used"]["charged_s"] - c["allocated"]["charged_s"])


def test_strict_profile_numbers(results, data):
    """L = 300: K = round(300/126) = 2 and B = 0.8 * 2 * tau_ref."""
    _, _, c = checked(results, data, name="p1_periodic", request={"profile": "strict"})
    assert c["allocated"] == {"deployments": 2, "charged_s": 1.6} and c["budget"] == "strict" and c["source"] == "profile"


def test_baap_accepts_rejects_and_cools_down(results):
    run, metrics, c = checked(results, make_stream(10))
    u = metrics["updates"]
    assert u["n_deployed"] >= 1 and c["counts"]["rejected_candidates"] >= 1 and u["n_cooldown_sessions"] >= 19
    assert c["used"]["charged_s"] == u["n_attempts"]                                        # a rejected candidate is charged as well
    kinds = [e["event"] for e in rows_of(run.table("events"))]
    assert kinds.count("CANDIDATE_REJECTED") == c["counts"]["rejected_candidates"] and c["uncharged_s"]["holdout_evaluation"] > 0


def test_alarm_without_deterioration_is_recorded_and_requests_nothing(results):
    """All returns and errors become eight times as large: the detector sees it, the error relative to the returns does not change."""
    run, metrics, c = checked(results, make_stream(flip=None, scale=4.0, grow=8.0))
    codes = [d["reason_code"] for d in rows_of(run.table("decisions"))]
    kinds = [e["event"] for e in rows_of(run.table("events"))]
    assert codes.count("W_ALARM_WITHOUT_DETERIORATION") >= 1 and "DRIFT_ALARM" in kinds


def test_missing_labels_and_returns_of_zero(results):
    """Labels are missing in the holdout and in the reference; a block of returns is exactly zero."""
    data = make_stream(missing=(5, 30, 121, 130, 150), zero=range(60, 75))
    run, metrics, c = checked(results, data)
    assert metrics["observations"]["n_missing_label"] == 5 and c["compliant"]


def test_denominator_of_zero_is_no_evidence(results):
    """All returns of the recent window are zero: no ratio exists, so nothing is requested and nothing is invented."""
    data = make_stream(flip=None, zero=range(0, 299))
    run, metrics, c = checked(results, data)
    codes = {d["reason_code"] for d in rows_of(run.table("decisions"))}
    assert codes == {"W_INSUFFICIENT_FEEDBACK", "W_NO_EVIDENCE"} and c["counts"]["attempts"] == 0
    assert metrics["relative"]["mae_vs_zero"] is None and metrics["null_reasons"]["relative.mae_vs_zero"] == "zero_denominator"


def test_unequal_budgets_of_streams_and_families_stay_separate(results):
    """Each run reports the budget it was given, and none inherits that of another."""
    for seed, k, b in ((7, 2, 16.0), (8, 5, 32.0), (9, 1, 1024.0)):
        store(results, make_stream(seed), name="p1_periodic", policy=periodic(), request=custom(k, b, "own"))
    got = sorted((r.json("compliance.json")["allocated"]["deployments"], r.json("compliance.json")["used"]["deployments"])
                 for r in list_runs(results))
    assert got == [(1, 1), (2, 2), (5, 5)]


def test_calibration_failure_stops_before_the_run(data):
    """Two invalid fits in a row: no tau_ref, hence no budget and no run."""
    from budget_adaptation.budget.calibration import calibrate
    from budget_adaptation.budget.protocol import FitJob
    from budget_adaptation.streams import LabelGate
    from tests.fixtures.baap import RIDGE
    from tests.fixtures.baap import W as WINDOW
    job = FitJob(RIDGE, LabelGate(data[0], 0).initial_training_rows(WINDOW), 0, 1)
    with pytest.raises(CalibrationError, match="calibration fit 1 failed twice") as e:
        calibrate(job, "s", make_worker=lambda j, s: ScriptedWorker(j, s, initial_s=W.FIT_EXCEPTION))
    assert [f["valid"] for f in e.value.record["fits"]] == [False, False] and e.value.record["tau_ref_s"] is None


def test_failed_stream_is_stored_as_failed(results, data):
    with pytest.raises(RunError) as e:
        store(results, data, make_worker=lambda j, s: ScriptedWorker(
            j, s, initial_s=W.FIT_EXCEPTION))
    (run,) = list_runs(results)
    assert run.status == "failed" and "stored as failed run" in e.value.__notes__[0]
    assert sorted(f["name"] for f in run.manifest["files"]) == ["config.json", "timing_trace.json"]
    assert run.json("timing_trace.json")["complete"] is False and run.manifest["replay_digest"] is None


def test_complete_run_with_a_real_worker(results, data):
    """Separate processes and measured times."""
    for name, policy in (("p4_baap_v1", baap()), ("p1_periodic", periodic())):
        run, metrics, c = checked(results, data, name=name, policy=policy, make_worker=W.FitWorker)
        assert c["counts"]["attempts"] >= 1 and c["compliant"] and math.isfinite(c["used"]["charged_s"])


def test_timeout_with_a_real_worker(results, data):
    """10 microseconds for a fit that needs more, with an estimate that lets it start."""
    run, metrics, c = checked(results, data, name="p1_periodic", policy=periodic(), request=custom(9, 1e-5), tau=2.0 ** -30,
                              make_worker=lambda j, s: Underestimated(j, s))
    assert c["counts"]["timeouts"] == 1 and c["counts"]["attempts"] == 1 and not c["compliant"] and c["used"]["deployments"] == 0
    assert c["overrun_s"] > 0 and c["counts"]["blocked_by_time"] >= 1


class Underestimated(W.FitWorker):
    """A real worker whose initial fit is reported as very short, so that the first candidate is admitted."""

    def fit(self, job, allowance_s):
        import dataclasses
        f = super().fit(job, allowance_s)
        return dataclasses.replace(f, t_end=f.t_start + 1e-9) if allowance_s is None else f
