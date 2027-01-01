"""The budget manager with limits (Phase 4 M4c). Real models, artificial times unless the name says "real"."""
from __future__ import annotations

import dataclasses
import math

import pytest

from budget_adaptation.budget import BudgetError, BudgetManager, BudgetState, FitResult, PermissiveBudgetManager
from budget_adaptation.budget import worker as W
from budget_adaptation.budget.calibration import Calibration, CalibrationError, calibrate
from budget_adaptation.budget.enforcing import EnforcingBudgetManager
from budget_adaptation.budget.protocol import FitJob
from budget_adaptation.policies.base import REASON_CODES
from tests.fixtures.budget import AFTER, BEFORE, STOP_LATENCY, ScriptedWorker, budget, manager
from tests.unit.test_fit_worker import job

K, B = "R_BUDGET_COUNT_EXHAUSTED", "R_BUDGET_TIME_INSUFFICIENT"


def begun(**k):
    m = manager(**k)
    assert m.run_initial_fit("s", 10, job(version=1)).status == "completed"
    return m


def attempt(m, s, deploy=True, version=None):
    """One request as the update step makes it. Returns (admission reason, fit)."""
    state = m.state("s")
    a = m.admit("s", s, state.next_cost_s)
    if not a.granted:
        return a.reason, None
    version = 2 + state.n_deployed if version is None else version
    fit = m.run_fit("s", s, job(version=version), state.max_charged_seconds - state.charged_s)
    if fit.model is not None and deploy:
        m.register_deployment("s", s, version)
    return None, fit


# ------------------------------------------------------------------ interface
def test_it_is_a_budget_manager_with_the_unchanged_six_methods():
    m = manager()
    assert isinstance(m, BudgetManager) and isinstance(m.state("s"), BudgetState)
    public = {n for n in dir(EnforcingBudgetManager) if not n.startswith("_")}
    assert public == {"run_initial_fit", "admit", "run_fit", "register_deployment", "state", "events",       # the interface
                      "close", "starts", "initial_fit", "attempts"}                                         # owner and storage
    assert not hasattr(PermissiveBudgetManager("s").state("s"), "next_cost_s")


def test_records_fit_where_the_old_ones_are_expected():
    m = begun()
    _, fit = attempt(m, 20)
    assert isinstance(fit, FitResult) and fit.status == "completed" and fit.reason_code is None


# ------------------------------------------------------------------ estimate
def test_first_estimate_uses_the_slower_of_initial_fit_and_reference():
    assert manager().state("s").next_cost_s is None
    assert begun(b=budget(tau=4.0)).state("s").next_cost_s == 5.0
    assert begun(b=budget(tau=0.5), initial_s=2.0).state("s").next_cost_s == 2.5


def test_estimate_after_completed_fits_is_the_largest_of_the_last_five():
    times = [2.0, 0.5, 0.25, 0.5, 0.25, 0.125, 0.125]
    m = begun(b=budget(k=20, b=64, tau=8.0), seconds=lambda n, j: times[n - 1])
    seen = []
    for i in range(len(times)):
        attempt(m, 20 + i)
        seen.append(m.state("s").next_cost_s / 1.25)
    assert seen == [2.0, 2.0, 2.0, 2.0, 2.0, 0.5, 0.5]


def test_failed_fits_count_in_the_history_but_do_not_end_the_first_rule():
    m = begun(b=budget(k=9, b=64, tau=4.0), seconds=lambda n, j: W.FIT_EXCEPTION if n < 3 else 0.25)
    attempt(m, 20), attempt(m, 21)
    assert m.state("s").next_cost_s == 5.0                  # no candidate completed yet
    attempt(m, 22)
    assert m.state("s").next_cost_s == 1.25 * 0.5           # the failed fits took 0.5 s


@pytest.mark.parametrize("supplied", [0.0, 0.001, 1e9])
def test_a_wrong_estimate_of_the_caller_decides_nothing(supplied):
    rich, poor = begun(b=budget(b=64)), begun(b=budget(b=1.0))
    assert rich.admit("s", 20, supplied).granted is True
    assert (poor.admit("s", 20, supplied).granted, poor.admit("s", 21, supplied).reason) == (False, B)
    e = rich.events("s")[-1]
    assert (e.est_cost_s, e.supplied_cost_s) == (1.25, supplied)


@pytest.mark.parametrize("supplied", [-1.0, math.nan, math.inf, "1", True])
def test_an_invalid_estimate_is_an_error(supplied):
    with pytest.raises(BudgetError, match="est_cost_s"):
        begun().admit("s", 20, supplied)


# ------------------------------------------------------------------ admission
def test_time_boundary_is_inclusive():
    exactly = begun(b=budget(b=1.25))
    assert exactly.admit("s", 20, None).granted is True
    below = begun(b=budget(b=math.nextafter(1.25, 0)))
    assert below.admit("s", 20, None).reason == B


def test_count_boundary():
    m = begun(b=budget(k=2, b=64))
    assert [attempt(m, s)[0] for s in (20, 21, 22, 23)] == [None, None, K, K]
    st = m.state("s")
    assert (st.n_deployed, st.remaining_deployments, st.n_blocked_count, st.n_blocked_time) == (2, 0, 2, 0)
    assert len(m.attempts) == 2


def test_both_limits_exhausted_names_the_count():
    m = begun(b=budget(k=1, b=1.25))
    attempt(m, 20)
    assert attempt(m, 21)[0] == K


def test_a_fit_needs_its_own_admission_at_its_own_session():
    m = begun()
    with pytest.raises(BudgetError, match="no admission"):
        m.run_fit("s", 20, job(version=2), 8.0)
    m.admit("s", 20, None)
    with pytest.raises(BudgetError, match="no admission"):
        m.run_fit("s", 21, job(version=2), 8.0)
    m.admit("s", 21, None)
    m.run_fit("s", 21, job(version=2), 8.0)
    with pytest.raises(BudgetError, match="no admission"):  # used up
        m.run_fit("s", 21, job(version=2), 7.0)


@pytest.mark.parametrize("deadline", [7.999, 9.0, math.inf, 0.0, None])
def test_the_deadline_cannot_be_moved_by_the_caller(deadline):
    m = begun()
    m.admit("s", 20, None)
    with pytest.raises(BudgetError, match="remaining time"):
        m.run_fit("s", 20, job(version=2), deadline)
    assert m.state("s").n_attempts == 0


# ------------------------------------------------------------------ charge
def test_only_the_candidate_fit_is_charged():
    m = begun(b=budget(b=64), initial_s=4.0, seconds=lambda n, j: 1.5)
    assert m.state("s").charged_s == 0.0
    _, fit = attempt(m, 20)
    st, e = m.state("s"), m.events("s")
    assert fit.charged_s == fit.pipeline_fit_s == st.charged_s == 1.5 and fit.wall_s == BEFORE + 1.5 + AFTER
    assert [x.charged_s for x in e if x.event in ("WORKER_STARTED", "FIT_COMPLETED")] == [0.0, 0.0, 1.5]
    assert st.remaining_s == 62.5


@pytest.mark.parametrize("what, code, charged, basis", [
    (W.FIT_EXCEPTION, "R_FIT_FAILED", 0.5, W.EXACT), (W.FIT_CRASH, "R_WORKER_CRASH", 0.5, W.UPPER_BOUND),
    (W.LOST_ANSWER, "R_WORKER_CRASH", 0.5, W.EXACT), (W.INVALID_ANSWER, "R_INVALID_ANSWER", 0.5, W.EXACT),
    (100.0, "R_FIT_TIMEOUT", 8.0 + STOP_LATENCY, W.UPPER_BOUND)])
def test_every_failure_is_charged_and_has_its_own_code(what, code, charged, basis):
    m = begun(seconds=lambda n, j: what)
    _, fit = attempt(m, 20)
    st, (a,) = m.state("s"), m.attempts
    assert (fit.status, fit.model, fit.reason_code) == ("failed", None, code) and REASON_CODES.get(code, "REJECT") == "REJECT"
    assert st.charged_s == a.fit.fit_s == charged and a.fit.basis == basis and a.reason_code == code
    assert (st.n_attempts, st.n_completed, st.n_failed, st.n_deployed, st.remaining_deployments) == (1, 0, 1, 0, 3)
    with pytest.raises(BudgetError, match="not a completed candidate"):
        m.register_deployment("s", 20, 2)


def test_timeout_uses_up_the_time_and_its_overrun_is_reported_once():
    m = begun(b=budget(k=9, b=4.0), seconds=lambda n, j: 1.0 if n == 1 else 50.0)
    attempt(m, 20), attempt(m, 21)
    st = m.state("s")
    assert m.attempts[1].allowance_s == 3.0
    assert (st.charged_s, st.overrun_s, st.remaining_s, st.n_timeouts) == (4.0 + STOP_LATENCY, STOP_LATENCY, 0.0, 1)
    assert [attempt(m, s)[0] for s in (22, 23)] == [B, B]
    assert sum(e.event == "WORKER_STARTED" for e in m.events("s")) == 1         # no restart without another admission


def test_attempt_parts_add_up_without_double_counting():
    m = begun(b=budget(b=2.0), seconds=lambda n, j: 9.0)
    _, fit = attempt(m, 20)
    f = m.attempts[0].fit
    assert f.before_s + f.fit_s + f.after_s == f.t_recorded - f.t_submit == fit.wall_s
    assert f.overrun_s < f.fit_s == fit.charged_s


# ------------------------------------------------------------------ deployments
def test_rejected_candidate_costs_time_but_no_deployment_and_its_version_is_used_again():
    m = begun(b=budget(k=1))
    attempt(m, 20, deploy=False)
    st = m.state("s")
    assert (st.n_completed, st.n_deployed, st.remaining_deployments, st.charged_s) == (1, 0, 1, 1.0)
    with pytest.raises(BudgetError, match="not a completed candidate"):         # it lapses with its session
        m.register_deployment("s", 21, 2)
    attempt(m, 21)
    assert [(a.index, a.version) for a in m.attempts] == [(1, 2), (2, 2)] and m.state("s").n_deployed == 1


def test_deployment_counts_only_after_registration_and_only_once():
    m = begun()
    m.admit("s", 20, None)
    m.run_fit("s", 20, job(version=2), 8.0)
    assert m.state("s").n_deployed == 0
    m.register_deployment("s", 20, 2)
    assert m.state("s").n_deployed == 1
    with pytest.raises(BudgetError):
        m.register_deployment("s", 20, 2)


@pytest.mark.parametrize("version", [1, 3])
def test_candidate_version_is_the_next_one(version):
    m = begun()
    m.admit("s", 20, None)
    with pytest.raises(BudgetError, match="version 2"):
        m.run_fit("s", 20, job(version=version), 8.0)


# ------------------------------------------------------------------ worker
def test_new_worker_only_after_a_loss_and_only_for_an_admitted_candidate():
    m = begun(b=budget(k=9, b=4.0), seconds=lambda n, j: W.FIT_CRASH if n in (1, 2) else 1.0)
    attempt(m, 20)
    starts = len(m.starts)
    m.admit("s", 21, None)
    assert len(m.starts) == starts == 1
    attempt(m, 22), attempt(m, 23), attempt(m, 24)
    assert [s.origin_idx for s in m.starts] == [10, 22, 23] and [a.worker_started for a in m.attempts] == [False, True, True, False]


def test_failed_restart_is_an_error_of_its_own():
    m = begun(seconds=lambda n, j: W.FIT_CRASH)
    attempt(m, 20)
    m._worker.start = lambda: (_ for _ in ()).throw(W.WorkerError("start_failed", "no process"))
    with pytest.raises(W.WorkerError, match="restart_failed"):
        attempt(m, 21)
    assert m.state("s").n_attempts == 1


def test_close_ends_the_worker():
    with begun() as m:
        worker = m._worker
        assert worker.alive
    assert not worker.alive and worker.closed
    assert m.state("s").n_attempts == 0                     # the records stay


# ------------------------------------------------------------------ one budget per run
def test_budgets_are_independent():
    a, b = begun(b=budget(k=1)), begun(b=budget(k=1))
    attempt(a, 20)
    assert (a.state("s").remaining_deployments, b.state("s").remaining_deployments) == (0, 1)
    with pytest.raises(BudgetError, match="belongs to"):
        a.admit("other", 30, None)


@pytest.mark.parametrize("call", [lambda m: m.admit("s", 9, None), lambda m: m.admit("s", -1, None),
                                  lambda m: m.run_initial_fit("s", 10, job(version=1)), lambda m: m.admit("s", 1.0, None)])
def test_calls_out_of_order_are_refused(call):
    with pytest.raises(BudgetError):
        call(begun())


def test_no_candidate_before_the_initial_fit_and_none_after_a_failed_one():
    with pytest.raises(BudgetError, match="initial fit"):
        manager().admit("s", 10, None)
    m = manager()
    m._make_worker = lambda j, s: type("Broken", (ScriptedWorker,), {"fit": lambda self, job, a: dataclasses.replace(
        ScriptedWorker.fit(self, job, a), outcome=W.FIT_EXCEPTION, model=None)})(j, s)
    assert m.run_initial_fit("s", 10, job(version=1)).status == "failed"
    with pytest.raises(BudgetError, match="initial fit"):
        m.admit("s", 11, None)


# ------------------------------------------------------------------ calibration
def test_calibration_is_the_median_of_seven_fresh_workers():
    made = []

    def make(j, sid):
        made.append(ScriptedWorker(j, sid, initial_s=[4.0, 1.0, 8.0, 2.0, 0.5, 3.0, 16.0][len(made)]))
        return made[-1]
    c = calibrate(job(version=1), "s", make_worker=make)
    assert c.tau_ref_s == 3.0 and len(made) == 7 and all(w.n_starts == 1 and w.closed for w in made)
    assert [f["warm_up_fit_s"] for f in c.record["fits"]] == [0.5] * 7          # measured apart
    assert Calibration.from_json(c.record) == c


def test_invalid_calibration_fit_is_kept_and_repeated_once():
    n = [0]

    def make(j, sid, bad=(3,)):
        n[0] += 1
        w = ScriptedWorker(j, sid)
        if n[0] in bad:
            w.start = lambda: (_ for _ in ()).throw(W.WorkerError("start_failed", "x"))
        return w
    c = calibrate(job(version=1), "s", make_worker=make)
    assert [(f["number"], f["attempt"], f["valid"]) for f in c.record["fits"]][2:4] == [(3, 1, False), (3, 2, True)]
    n[0] = 0
    with pytest.raises(CalibrationError, match="failed twice") as e:
        calibrate(job(version=1), "s", make_worker=lambda j, sid: make(j, sid, (3, 4)))
    assert e.value.record["tau_ref_s"] is None and len(e.value.record["fits"]) == 4


@pytest.mark.parametrize("change", [{"tau_ref_s": 2.0}, {"fits": []}, {"schema": "x"}])
def test_changed_calibration_is_refused(change):
    c = calibrate(job(version=1), "s", make_worker=ScriptedWorker)
    with pytest.raises(CalibrationError):
        Calibration.from_json({**c.record, **change})


# ------------------------------------------------------------------ with the real worker
def test_real_worker_under_the_manager():
    """A fit, a timeout and the block after it, with real processes."""
    quick = FitJob(job().spec, job().rows, 0, 1)
    with EnforcingBudgetManager("s", budget(k=5, b=0.5, tau=0.01)) as m:
        assert m.run_initial_fit("s", 10, quick).status == "completed"
        assert attempt(m, 20)[1].status == "completed"
        m.admit("s", 21, None)
        st = m.state("s")
        slow = m.run_fit("s", 21, job("random_forest", version=3, n_estimators=20_000), st.max_charged_seconds - st.charged_s)
        assert slow.reason_code == "R_FIT_TIMEOUT" and slow.model is None
        st = m.state("s")
        assert st.charged_s > 0.5 and st.overrun_s == pytest.approx(st.charged_s - 0.5) and st.remaining_s == 0.0
        assert attempt(m, 22)[0] == B and m._worker.alive is False
