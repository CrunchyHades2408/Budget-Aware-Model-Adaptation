"""The separate fit process (Phase 4 M4b): same models, true times, deadline, and no wrong answer accepted."""
from __future__ import annotations

import multiprocessing
import os
import pickle
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import numpy as np
import pytest

from budget_adaptation.budget import worker as w
from budget_adaptation.budget.protocol import FitJob
from budget_adaptation.budget.worker import FitWorker, WorkerError
from budget_adaptation.experiments.config import load_models_config
from budget_adaptation.features.core import FEATURES
from budget_adaptation.models import FAMILIES, ModelError, ModelSpec, fit_model
from budget_adaptation.streams import TrainingRows
from tests.fixtures.worker_faults import ANSWERS, Fault

CONFIG = load_models_config()
SRC = Path(w.__file__).resolve().parents[2]


def rows(n=120, seed=5) -> TrainingRows:
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, len(FEATURES)))
    return TrainingRows(origin_idx=np.arange(n) * 2, X=X, y=0.01 * X[:, 0] + 0.001 * rng.normal(size=n))


def job(family="ridge", r=None, version=2, **params) -> FitJob:
    return FitJob(ModelSpec(family, {**CONFIG.family_params(family), **params}, 42), rows() if r is None else r, 0, version)


def long_job() -> FitJob:
    return job("random_forest", rows(750), n_estimators=20_000)


def make(fault=None, guard_s=30.0) -> FitWorker:
    worker = FitWorker(job(), "s", guard_s=guard_s)
    if fault:
        worker._target = Fault(fault)
    return worker


@pytest.fixture(scope="module")
def shared():
    """One healthy worker for the tests that leave it healthy."""
    worker = make()
    worker.start()
    yield worker
    worker.close()


@pytest.fixture
def broken():
    """Starts workers with a fault and ends them after the test."""
    started = []

    def start(fault, guard_s=30.0):
        worker = make(fault, 60.0)                          # a slow start is no fault; the guard is for the fits
        started.append(worker)
        worker.start()
        worker._guard_s = guard_s
        return worker
    yield start
    for worker in started:
        worker.close()


def gone(pid) -> bool:
    return all(p.pid != pid for p in multiprocessing.active_children())


# ---------------------------------------------------------------------------------------------- normal fits
@pytest.mark.parametrize("family", FAMILIES)
def test_worker_gives_the_same_model_as_a_fit_in_this_process(shared, family):
    j = job(family)
    here = fit_model(j.spec, j.rows, stream_id="s", delay=0, version=2)
    fit = shared.fit(j, 60.0)
    assert (fit.outcome, fit.error, fit.timeout_kind) == (w.COMPLETED, None, None)
    there = fit.model
    # One round trip each: pickle writes shared strings differently before and after a transfer.
    assert pickle.dumps(there._pipeline) == pickle.dumps(pickle.loads(pickle.dumps(here._pipeline, protocol=5)))
    assert [there.predict(x) for x in j.rows.X[:20]] == [here.predict(x) for x in j.rows.X[:20]]
    for name in ("spec", "stream_id", "delay", "version", "n_rows", "first_origin", "last_origin", "training_sha256",
                 "train_mean"):
        assert getattr(there, name) == getattr(here, name), name
    assert shared.alive


def test_times_of_a_completed_fit(shared):
    fit = shared.fit(job("random_forest"), 60.0)
    assert fit.t_submit <= fit.t_start < fit.t_end <= fit.t_recorded
    assert fit.basis == w.EXACT and fit.uncertainty_s == 0.0 and fit.overrun_s == 0.0
    assert fit.fit_s == fit.t_end - fit.t_start and fit.t_deadline == fit.t_start + 60.0
    assert fit.t_detected is fit.t_request is fit.t_stopped is None
    assert fit.before_s + fit.fit_s + fit.after_s == pytest.approx(fit.t_recorded - fit.t_submit, abs=1e-9)


def test_start_reports_overhead_and_warm_up_apart():
    worker = make()
    begin = time.perf_counter()
    start = worker.start()
    assert start.pid == worker.pid != os.getpid()
    assert 0 < start.warm_up_fit_s < start.warm_up_total_s < time.perf_counter() - begin
    assert start.startup_s > 0 and 0 < start.clock_round_trip_s < 1
    with pytest.raises(WorkerError, match="already_started"):
        worker.start()
    pid = worker.pid
    worker.close()
    assert not worker.alive and gone(pid)
    with pytest.raises(WorkerError, match="not_started"):
        worker.fit(job(), 1.0)


def test_exception_in_the_fit_keeps_the_worker(broken):
    worker = broken("fit_raises")
    pid = worker.pid
    for _ in range(2):
        fit = worker.fit(job(), 60.0)
        assert fit.outcome == w.FIT_EXCEPTION and fit.model is None and "the fit broke down" in fit.error
        assert fit.basis == w.EXACT and 0 <= fit.fit_s < 1
        assert worker.alive and worker.pid == pid


@pytest.mark.parametrize("allowance", [0, -1.0, float("nan"), float("inf"), "1", True])
def test_invalid_allowance_is_refused(shared, allowance):
    with pytest.raises(ValueError, match="allowance_s"):
        shared.fit(job(), allowance)
    assert shared.alive


def test_invalid_input_is_refused_before_anything_is_sent(shared):
    bad = rows()
    X = bad.X.copy()
    X[3, 3] = np.nan
    jobs_before = shared._jobs
    for j in (job(r=TrainingRows(bad.origin_idx, X, bad.y)), job(version=0)):
        with pytest.raises(ModelError):
            shared.fit(j, 1.0)
    assert shared.alive and shared._jobs == jobs_before


# ---------------------------------------------------------------------------------------------- deadline
def test_long_fit_is_stopped_and_charged_to_the_confirmed_end():
    worker = make()
    worker.start()
    pid = worker.pid
    fit = worker.fit(long_job(), 0.25)
    assert (fit.outcome, fit.timeout_kind, fit.model) == (w.TIMEOUT, w.STOPPED, None)
    assert fit.t_end is None and fit.basis == w.UPPER_BOUND
    assert fit.t_start < fit.t_deadline <= fit.t_detected <= fit.t_request < fit.t_stopped <= fit.t_recorded
    assert fit.fit_s == fit.t_stopped - fit.t_start > 0.25
    assert fit.overrun_s == fit.fit_s - 0.25 and 0 < fit.uncertainty_s <= fit.overrun_s < 1.0
    assert fit.before_s + fit.fit_s + fit.after_s == pytest.approx(fit.t_recorded - fit.t_submit, abs=1e-9)
    assert not worker.alive and gone(pid)
    worker.start()                                          # a new process, and nothing of the old one
    assert worker.pid != pid and worker.fit(job(), 60.0).outcome == w.COMPLETED
    worker.close()


def test_deadline_counts_from_the_start_of_the_fit(broken, monkeypatch):
    """A slow transfer does not shorten the allowance."""
    worker = broken("slow_fit")
    send = worker._send
    monkeypatch.setattr(worker, "_send", lambda m: (time.sleep(0.5), send(m)))
    fit = worker.fit(job(), 0.6)
    assert fit.outcome == w.COMPLETED and fit.before_s >= 0.5 and fit.t_recorded - fit.t_submit > 0.6


def test_fit_that_ended_late_is_a_timeout_even_if_its_answer_arrived(shared, monkeypatch):
    monkeypatch.setattr(shared, "_wait_for_end", lambda deadline: True)       # the parent looks too late
    fit = shared.fit(job("random_forest"), 0.001)
    assert (fit.outcome, fit.timeout_kind, fit.model, fit.basis) == (w.TIMEOUT, w.FINISHED_LATE, None, w.EXACT)
    assert fit.fit_s > 0.001 and fit.overrun_s == fit.fit_s - 0.001
    assert shared.alive


def test_fit_that_ends_just_before_the_termination(broken, monkeypatch):
    worker = broken("slow_fit")

    def look_then_dawdle(deadline):
        time.sleep(0.6)                                     # the parent decided to stop; the fit ends meanwhile
        return False
    monkeypatch.setattr(worker, "_wait_for_end", look_then_dawdle)
    fit = worker.fit(job(), 0.1)
    assert (fit.outcome, fit.timeout_kind, fit.basis) == (w.TIMEOUT, w.ENDED_AT_DEADLINE, w.EXACT)
    assert fit.model is None and fit.t_end < fit.t_stopped and not worker.alive


def test_times_around_the_deadline_agree_with_the_outcome(shared):
    """Real fits near their allowance: whichever way each one goes, its own time and its outcome must agree."""
    usual = np.median([shared.fit(job("gradient_boosting"), 60.0).fit_s for _ in range(5)])
    worker, seen = make(), set()
    for factor in (0.5, 0.8, 0.9, 1.0, 1.1, 1.2, 3.0):
        if not worker.alive:
            worker.close()
            worker.start()
        fit = worker.fit(job("gradient_boosting"), float(usual * factor))
        seen.add(fit.outcome)
        if fit.outcome == w.COMPLETED:
            assert fit.fit_s <= fit.allowance_s
        else:
            assert fit.outcome == w.TIMEOUT
            assert fit.fit_s > fit.allowance_s or fit.timeout_kind == w.ENDED_AT_DEADLINE
    worker.close()
    assert w.TIMEOUT in seen and w.COMPLETED in seen


# ---------------------------------------------------------------------------------------------- failures
def test_crash_in_the_fit(broken):
    worker = broken("crash_in_fit")
    fit = worker.fit(job(), 60.0)
    assert (fit.outcome, fit.basis, fit.model) == (w.FIT_CRASH, w.UPPER_BOUND, None)
    assert 0 < fit.fit_s < 30 and fit.t_request is None and fit.uncertainty_s == fit.fit_s
    assert not worker.alive


@pytest.mark.parametrize("fault", sorted(ANSWERS))
def test_wrong_answer_is_never_accepted(broken, fault):
    worker = broken(fault)
    fit = worker.fit(job(), 60.0)
    assert (fit.outcome, fit.model) == (w.INVALID_ANSWER, None), fit.error
    assert not worker.alive and fit.fit_s > 0
    assert fit.basis == (w.UPPER_BOUND if fault == "unnoted_end" else w.EXACT)


@pytest.mark.parametrize("fault", ["crash_after_fit", "late_answer"])
def test_fit_without_an_answer(broken, fault):
    worker = broken(fault, guard_s=3.0)
    fit = worker.fit(job(), 60.0)
    assert (fit.outcome, fit.model, fit.basis) == (w.LOST_ANSWER, None, w.EXACT)
    assert fit.fit_s < 2.5 and not worker.alive               # the waiting is not fitting time


@pytest.mark.parametrize("fault, kind", [("crash_before_fit", "lost_before_fit"), ("hang_before_fit", "hang_before_fit"),
                                         ("deaf", "hang_before_fit|lost_before_fit")])
def test_failure_before_the_fit_is_an_error_and_no_attempt(broken, fault, kind):
    worker = broken(fault, guard_s=3.0)
    with pytest.raises(WorkerError) as e:
        worker.fit(job(r=rows(4000)), 60.0)
    assert e.value.kind in kind.split("|") and not worker.alive


@pytest.mark.parametrize("fault, kind", [("other_code", "code_mismatch"), ("other_checkout", "code_mismatch"),
                                         ("other_clock", "clock_mismatch"), ("crash_at_start", "lost_before_fit"),
                                         ("silent_start", "no_answer"), ("warm_up_fails", "warm_up_failed")])
def test_unusable_worker_is_refused_at_the_start(fault, kind):
    worker = make(fault, guard_s=8.0 if fault == "silent_start" else 60.0)
    with pytest.raises(WorkerError) as e:
        worker.start()
    assert e.value.kind == kind
    assert worker.pid is None and not worker.alive


def test_process_that_cannot_be_created(monkeypatch):
    context = multiprocessing.get_context("spawn")
    monkeypatch.setattr(context.Process, "start", lambda self: (_ for _ in ()).throw(OSError("no more processes")))
    worker = make()
    with pytest.raises(WorkerError, match="start_failed"):
        worker.start()
    assert not worker.alive


def test_unlimited_fit_has_a_guard(monkeypatch):
    worker = make()
    worker.start()
    monkeypatch.setattr(w, "UNLIMITED_FIT_GUARD_S", 0.2)
    with pytest.raises(WorkerError, match="unlimited_fit_guard"):
        worker.fit(long_job(), None)
    assert not worker.alive


@pytest.mark.parametrize("damage", [lambda m: b"", lambda m: m[:30], lambda m: m[:-1], lambda m: m + b"x",
                                    lambda m: m[:45] + bytes([m[45] ^ 1]) + m[46:], lambda m: m[:-1] + bytes([m[-1] ^ 1])])
def test_every_damage_of_a_message_is_noticed(damage):
    message = w._pack({"type": "answer", "n": 1}, b"one", b"", b"three")
    assert w._unpack(message) == ({"type": "answer", "n": 1}, [b"one", b"", b"three"])
    with pytest.raises(ValueError):
        w._unpack(damage(message))


# ---------------------------------------------------------------------------------------------- isolation (A-111)
def test_job_holds_training_rows_and_plain_values_only(shared, monkeypatch):
    sent = []
    send = shared._send
    monkeypatch.setattr(shared, "_send", lambda m: (sent.append(m), send(m)))
    j = job(r=rows(50))
    shared.fit(j, 60.0)
    header, blobs = w._unpack(sent[0])
    assert set(header) == {"type", "job", "family", "params", "seed", "stream_id", "delay", "version"}
    assert [len(b) for b in blobs] == [50 * 8, 50 * 8 * len(FEATURES), 50 * 8]
    assert np.array_equal(np.frombuffer(blobs[2]), j.rows.y)


@pytest.mark.parametrize("probe", ["needs_one_thread", "writes_are_errors"])
@pytest.mark.parametrize("family", FAMILIES)
def test_worker_uses_one_thread_and_writes_no_file(broken, probe, family):
    fit = broken(probe).fit(job(family), 60.0)
    assert (fit.outcome, fit.error) == (w.COMPLETED, None)


def test_worker_loads_no_storage_code():
    code = ("import sys, budget_adaptation.budget.worker\n"
            "print([m for m in sys.modules if m.startswith(('budget_adaptation.persistence', "
            "'budget_adaptation.experiments', 'budget_adaptation.reporting', 'budget_adaptation.policies'))])")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=SRC)
    assert out.stdout.strip() == "[]"


PARENT = """
    import os, sys, time
    sys.path.insert(0, {repo!r})
    from tests.unit.test_fit_worker import job, long_job, make
    if __name__ == "__main__":
        worker = make()
        worker.start()
        print(os.getpid(), worker.pid, flush=True)
        if {busy}:
            worker._send = (lambda send: lambda m: (send(m), print("sent", flush=True)))(worker._send)
            worker.fit(job("random_forest", n_estimators=3000), 600.0)
        time.sleep(600)
"""


def _running(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"], capture_output=True, text=True)
        return f'"{pid}"' in out.stdout
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


@pytest.mark.parametrize("busy", [False, True])
def test_worker_ends_itself_after_its_parent_was_killed(tmp_path, busy):
    script = tmp_path / "parent.py"
    script.write_text(textwrap.dedent(PARENT.format(repo=str(SRC.parent), busy=busy)))
    before = sorted(p.name for p in tmp_path.iterdir())
    parent = subprocess.Popen([sys.executable, "-B", str(script)], stdout=subprocess.PIPE, text=True, cwd=tmp_path)
    parent_pid, pid = map(int, parent.stdout.readline().split())
    if busy:
        assert parent.stdout.readline().strip() == "sent"
        time.sleep(0.3)
    os.kill(parent_pid, signal.SIGTERM if os.name == "nt" else signal.SIGKILL)   # not only the launcher of a venv
    parent.wait()
    end = time.monotonic() + 60
    while _running(pid) and time.monotonic() < end:
        time.sleep(0.05)
    assert not _running(pid)
    assert sorted(p.name for p in tmp_path.iterdir()) == before
