"""Phase 4 M4b: the feasibility gate of the fit worker (BUDGET_MANAGER_DESIGN §11.5, §11.6; A-107, A-108, A-111).

    python scripts/phase4_worker_gate.py --out <new folder>            the gate (Windows: about one hour)
    python scripts/phase4_worker_gate.py --out <new folder> --quick    a rehearsal with few trials; never evidence

Tests the project's own worker with real fits, real deadlines and real process ends. Every test runs even if an earlier
one failed. The folder receives ``trials.jsonl`` (one line per trial, written at once) and ``summary.json``. Exit code 0:
every criterion met; 1: at least one not met; 2: the gate itself could not run. Training rows are random numbers with the
size of the real training window; no market data and no synthetic stream is read.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import pickle
import platform
import queue
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import numpy as np  # noqa: E402

from budget_adaptation.budget import worker as w  # noqa: E402
from budget_adaptation.budget.protocol import FitJob  # noqa: E402
from budget_adaptation.budget.worker import FitWorker, WorkerError  # noqa: E402
from budget_adaptation.features.core import FEATURES  # noqa: E402
from budget_adaptation.models import FAMILIES, ModelSpec, fit_model  # noqa: E402
from budget_adaptation.streams import TrainingRows  # noqa: E402
from tests.fixtures.worker_faults import ANSWERS, Fault, Observed  # noqa: E402

WINDOWS = os.name == "nt"
OVERSHOOT_LIMIT_S = 0.250                                   # review threshold of the plan
HANDLE_GROWTH, MEMORY_GROWTH_MB = 5, 20.0                   # second against last quarter of the leak test
STATES = ("idle", "starting", "warm_up", "fitting", "sending")
HANDSHAKE_S = 90.0                                          # for each line that the parent of an orphan trial must say
CLEANUP_S = 30.0                                            # for the confirmed end of a process that the gate itself ends

#            starts, fits per family, timeouts, replacements, boundary per family, answers, leak fits, cycles, kills per state
FULL = dict(starts=20, fits=30, timeouts=200, replacements=100, boundary=10, answers=2, leak_fits=500, cycles=50, kills=5)
QUICK = dict(starts=2, fits=2, timeouts=6, replacements=4, boundary=3, answers=1, leak_fits=40, cycles=8, kills=1)


# ---------------------------------------------------------------------------------------------- operating system
if WINDOWS:
    import ctypes
    from ctypes import wintypes
    _K = ctypes.WinDLL("kernel32", use_last_error=True)
    _K.OpenProcess.restype, _K.OpenProcess.argtypes = wintypes.HANDLE, (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _K.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    _K.GetProcessHandleCount.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    _K.CloseHandle.argtypes = (wintypes.HANDLE,)
    _K.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)

    class _Memory(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                           "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                                           "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]
    _K.K32GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)


class Watch:
    """Independent view of one process, opened while it is running. It never confuses it with a later process of that number."""

    def __init__(self, pid: int):
        self.pid = pid
        if WINDOWS:                                         # TERMINATE | SYNCHRONIZE | QUERY_LIMITED_INFORMATION
            self.handle = _K.OpenProcess(0x0001 | 0x00100000 | 0x1000, False, pid)
            if not self.handle:
                raise OSError(f"process {pid} cannot be opened (error {ctypes.get_last_error()})")
        else:
            self.born = self._stat()[19]

    def __enter__(self) -> Watch:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _stat(self) -> list[str]:
        """Linux: state, …, start time of the process."""
        return Path(f"/proc/{self.pid}/stat").read_text().rsplit(")", 1)[1].split()

    def gone(self, timeout_s: float = 0.0) -> bool:
        if WINDOWS:
            return _K.WaitForSingleObject(self.handle, int(timeout_s * 1000)) == 0
        end = time.perf_counter() + timeout_s
        while True:
            try:
                stat = self._stat()
                if stat[0] == "Z" or stat[19] != self.born:
                    return True
            except (FileNotFoundError, ProcessLookupError):
                return True
            if time.perf_counter() >= end:
                return False
            time.sleep(0.002)

    def end(self) -> bool:
        """End exactly this process. True once its end is confirmed."""
        if not self.gone():
            if WINDOWS:
                _K.TerminateProcess(self.handle, 1)
            else:
                try:
                    os.kill(self.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        return self.gone(CLEANUP_S)

    def usage(self) -> tuple[int, float]:
        """Open handles (Linux: file descriptors) and private memory in MB."""
        if WINDOWS:
            count, memory = wintypes.DWORD(), _Memory()
            memory.cb = ctypes.sizeof(memory)
            if not _K.GetProcessHandleCount(self.handle, ctypes.byref(count)) or \
                    not _K.K32GetProcessMemoryInfo(self.handle, ctypes.byref(memory), memory.cb):
                raise OSError(f"no usage of process {self.pid} (error {ctypes.get_last_error()})")
            return count.value, memory.PrivateUsage / 2**20
        kb = next(int(x.split()[1]) for x in Path(f"/proc/{self.pid}/status").read_text().splitlines()
                  if x.startswith("RssAnon"))
        return len(os.listdir(f"/proc/{self.pid}/fd")), kb / 1024

    def close(self) -> None:
        if WINDOWS and self.handle:
            _K.CloseHandle(self.handle)
            self.handle = None


def stay_awake(on: bool) -> None:
    if WINDOWS:
        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(0x80000001 if on else 0x80000000))


# ---------------------------------------------------------------------------------------------- jobs
def _params() -> dict:
    import yaml
    config = yaml.safe_load((REPO / "configs" / "models.yaml").read_text(encoding="utf-8"))
    return {family: config["families"][family]["params"] for family in FAMILIES}


PARAMS = _params()


def rows(seed: int, n: int = 750) -> TrainingRows:
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, len(FEATURES)))
    return TrainingRows(origin_idx=np.arange(n), X=X, y=0.002 * X[:, 0] + 0.015 * rng.standard_t(4, size=n))


def job(family: str = "ridge", seed: int = 0, **params) -> FitJob:
    return FitJob(ModelSpec(family, {**PARAMS[family], **params}, 42), rows(seed), 0, 2)


def overlong(i: int) -> FitJob:
    return job(("random_forest", "gradient_boosting")[i % 2], i, n_estimators=100_000)


def new_worker(fault: str | None = None, family: str = "ridge") -> FitWorker:
    worker = FitWorker(job(family), "gate")
    if fault:
        worker._target = Fault(fault)
    return worker


@contextmanager
def owned(worker: FitWorker):
    """Whatever happens inside, this worker is ended afterwards."""
    try:
        yield worker
    finally:
        worker.close()


def same_model(fit: w.WorkerFit, j: FitJob) -> bool:
    """The worker's model against a fit of the same job in this process: every byte and 50 forecasts."""
    here = fit_model(j.spec, j.rows, stream_id="gate", delay=0, version=2)
    x = rows(10_000, 50).X
    return (fit.outcome == w.COMPLETED
            and pickle.dumps(fit.model._pipeline) == pickle.dumps(pickle.loads(pickle.dumps(here._pipeline, protocol=5)))
            and fit.model.training_sha256 == here.training_sha256 and fit.model.train_mean == here.train_mean
            and [fit.model.predict(r) for r in x] == [here.predict(r) for r in x])


def times(fit: w.WorkerFit) -> dict:
    return {"outcome": fit.outcome, "timeout_kind": fit.timeout_kind, "basis": fit.basis, "allowance_s": fit.allowance_s,
            "fit_s": fit.fit_s, "overrun_s": fit.overrun_s, "uncertainty_s": fit.uncertainty_s, "before_s": fit.before_s,
            "after_s": fit.after_s, "error": fit.error,
            "detected_after_s": None if fit.t_detected is None or fit.t_deadline is None else fit.t_detected - fit.t_deadline,
            "stopped_after_s": None if fit.t_request is None else fit.t_stopped - fit.t_request}


def spread(values) -> dict | None:
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    return {"n": len(v), "min": v[0], "median": statistics.median(v), "p90": v[min(len(v) - 1, int(0.9 * len(v)))],
            "max": v[-1]}


class Gate:
    def __init__(self, out: Path, size: dict):
        self.out, self.size = out, size
        self.trials = (out / "trials.jsonl").open("x", encoding="utf-8", newline="\n")
        self.starts: list[w.WorkerStart] = []
        self.criteria: list[dict] = []
        self.measured: dict[str, object] = {}
        self.forced: list[dict] = []                        # processes that the gate itself had to end; never a success

    def trial(self, test: str, **values) -> None:
        self.trials.write(json.dumps({"test": test, **values}, sort_keys=True) + "\n")
        self.trials.flush()

    def check(self, test: str, what: str, ok: bool, detail: object = None) -> None:
        self.criteria.append({"test": test, "criterion": what, "met": bool(ok), "detail": detail})
        print(f"  {'PASS' if ok else 'FAIL'}: {what}" + ("" if detail is None else f"   [{detail}]"), flush=True)

    def start(self, worker: FitWorker) -> w.WorkerStart:
        info = worker.start()
        self.starts.append(info)
        return info

    def survived(self, test: str, watch: Watch) -> bool:
        """True if a worker that should have ended is still there. It is then ended, so that it cannot disturb later tests."""
        if watch.gone():
            return False
        self.forced.append({"test": test, "pid": watch.pid, "confirmed": watch.end()})
        return True

    def sweep(self, test: str) -> None:
        """After every test: end each worker that it left behind, and fail the test for it."""
        for process in multiprocessing.active_children():
            pid = process.pid
            process.kill()
            process.join(CLEANUP_S)
            self.forced.append({"test": test, "pid": pid, "confirmed": not process.is_alive()})
        mine = [f for f in self.forced if f["test"] == test]
        if mine:
            self.trial("forced_cleanup", of=test, processes=mine)
            self.check(test, "no worker had to be ended by the gate", False, mine)

    # ------------------------------------------------------------------ the tests
    def startup(self) -> None:
        n, good = self.size["starts"], 0
        for i in range(n):
            with owned(new_worker(family=FAMILIES[i % len(FAMILIES)])) as worker:
                s = self.start(worker)                      # compares code, versions and clock, and does the warm-up
                j = job(FAMILIES[i % len(FAMILIES)], i)
                good += same_model(worker.fit(j, 600.0), j)
            self.trial("startup", startup_s=s.startup_s, warm_up_fit_s=s.warm_up_fit_s, warm_up_total_s=s.warm_up_total_s)
        self.check("startup", f"{n} starts with warm-up, same code and libraries, first fit correct", good == n, f"{good}/{n}")
        refused = {}
        for fault, kind in {"other_code": "code_mismatch", "other_checkout": "code_mismatch",
                            "other_clock": "clock_mismatch", "warm_up_fails": "warm_up_failed"}.items():
            try:
                with owned(new_worker(fault)) as worker:
                    worker.start()
                refused[fault] = "accepted"
            except WorkerError as e:
                refused[fault] = "refused" if e.kind == kind else e.kind
        self.check("startup", "a worker with other code, another checkout, another clock or a failed warm-up is refused",
                   set(refused.values()) == {"refused"}, refused)

    def families(self) -> None:
        n = self.size["fits"]
        for family in FAMILIES:
            good, fits = 0, []
            with owned(new_worker(family=family)) as worker:
                self.start(worker)
                for i in range(n):
                    j = job(family, 100 + i)
                    fit = worker.fit(j, 600.0)
                    fits.append(fit)
                    good += same_model(fit, j)
                    self.trial("families", family=family, **times(fit))
            self.measured[f"fit_{family}"] = {k: spread(getattr(f, k) for f in fits) for k in ("fit_s", "before_s", "after_s")}
            self.check("families", f"{family}: {n} models identical to fits in the parent", good == n, f"{good}/{n}")
        for fault, what in (("needs_one_thread", "every fit runs with one thread"),
                            ("writes_are_errors", "no file is opened for writing and none is changed during a job")):
            outcomes = []
            for family in FAMILIES:
                with owned(new_worker(fault)) as worker:
                    self.start(worker)
                    fit = worker.fit(job(family), 600.0)
                outcomes.append(f"{fit.outcome} {fit.error or ''}".strip())
            self.check("families", what, set(outcomes) == {w.COMPLETED}, outcomes)

    def timeouts(self) -> None:
        n, fits, survivors = self.size["timeouts"], [], 0
        with owned(new_worker()) as worker:
            for i in range(n):
                self.start(worker)
                with Watch(worker.pid) as watch:
                    fit = worker.fit(overlong(i), (0.05, 0.1, 0.25, 0.5, 1.0)[i % 5])
                    survivors += self.survived("timeouts", watch)         # asked of the operating system, not of the worker
                worker.close()                              # already ended, unless this trial went wrong
                fits.append(fit)
                self.trial("timeouts", **times(fit))
                if (i + 1) % 25 == 0:
                    print(f"    {i + 1} of {n} timeouts", flush=True)
        stopped = sum(f.outcome == w.TIMEOUT and f.model is None and f.timeout_kind == w.STOPPED for f in fits)
        self.check("timeouts", f"{n} overlong fits, every one stopped and discarded as a timeout", stopped == n, f"{stopped}/{n}")
        self.check("timeouts", "no worker is alive after its confirmed end", survivors == 0, f"{survivors} alive")
        overrun = spread(f.overrun_s for f in fits)
        self.check("timeouts", f"no overshoot above {OVERSHOOT_LIMIT_S * 1000:.0f} ms", overrun["max"] <= OVERSHOOT_LIMIT_S,
                   f"max {overrun['max'] * 1000:.1f} ms, median {overrun['median'] * 1000:.1f} ms")
        self.measured["timeouts"] = {
            "overshoot_s": overrun, "deadline_to_detection_s": spread(f.t_detected - f.t_deadline for f in fits),
            "request_to_confirmed_end_s": spread(f.t_stopped - f.t_request for f in fits),
            "charge_uncertainty_s": spread(f.uncertainty_s for f in fits)}

    def replacements(self) -> None:
        n, good, crashes, seconds = self.size["replacements"], 0, 0, []
        with owned(new_worker("crash_in_third_fit")) as worker:       # the warm-up and one fit work, the next one crashes
            self.start(worker)
            for i in range(n + 1):
                j = job(FAMILIES[i % len(FAMILIES)], 200 + i)
                fit = worker.fit(j, 600.0)
                good += i > 0 and same_model(fit, j)        # fit 0 was made before any replacement
                if i == n:
                    break
                with Watch(worker.pid) as watch:
                    crash = worker.fit(job(), 600.0)
                    crashes += crash.outcome == w.FIT_CRASH and crash.basis == w.UPPER_BOUND and not worker.alive
                    worker.close()                          # already ended, unless this trial went wrong
                    self.survived("replacements", watch)
                begin = time.perf_counter()
                self.start(worker)
                seconds.append(time.perf_counter() - begin)
                self.trial("replacements", replaced_in_s=seconds[-1], crash=times(crash), fit_before=times(fit))
        self.measured["replacement_s"] = spread(seconds)
        self.check("replacements", f"{n} crashes in a fit recognised", crashes == n, f"{crashes}/{n}")
        self.check("replacements", f"the fit after each of {n} replacements is correct", good == n, f"{good}/{n}")

    def boundary(self) -> None:
        n, contradictions, cut, seen = self.size["boundary"], 0, 0, {}
        with owned(new_worker()) as worker:
            for family in FAMILIES:
                worker.close()
                self.start(worker)
                usual = statistics.median(worker.fit(job(family, 300 + i), 600.0).fit_s for i in range(9))
                for i in range(n):
                    if not worker.alive:
                        worker.close()
                        self.start(worker)
                        worker.fit(job(family, 300), 600.0)
                    fit = worker.fit(job(family, 310 + i), usual * (0.7 + 0.6 * i / max(1, n - 1)))
                    late = fit.fit_s > fit.allowance_s
                    contradictions += (fit.outcome == w.COMPLETED) == late
                    cut += fit.outcome == w.TIMEOUT and not late
                    kind = f"{fit.outcome} {fit.timeout_kind or ''}".strip()
                    seen[kind] = seen.get(kind, 0) + 1
                    self.trial("boundary", family=family, **times(fit))
        total = n * len(FAMILIES)
        self.check("boundary", f"{total} fits around their deadline: outcome and own fit time agree", contradictions == 0,
                   f"{contradictions} contradictions, {cut} valid fits stopped; {seen}")

    def answers(self) -> None:
        n, accepted, wrong = 0, 0, []
        for _ in range(self.size["answers"]):
            for fault in (*sorted(ANSWERS), "crash_after_fit", "late_answer"):
                with owned(new_worker(fault)) as worker:
                    self.start(worker)
                    worker._guard_s = 5.0                   # the late answer comes after 60 s
                    with Watch(worker.pid) as watch:
                        fit = worker.fit(job(), 600.0)
                        expected = w.LOST_ANSWER if fault in ("crash_after_fit", "late_answer") else w.INVALID_ANSWER
                        accepted += fit.model is not None
                        if fit.outcome != expected or worker.alive or not watch.gone():
                            wrong.append(f"{fault}: {fit.outcome}")
                        worker.close()                      # already ended, unless this trial went wrong
                        self.survived("answers", watch)
                self.trial("answers", fault=fault, **times(fit))
                n += 1
        self.check("answers", f"{n} damaged, wrong, missing or late answers: none accepted", accepted == 0, f"{accepted} accepted")
        self.check("answers", "each one recognised for what it is, and its worker discarded", not wrong, wrong or None)

    def hangs(self) -> None:
        got = {}
        for fault, kinds in {"hang_before_fit": ("hang_before_fit",), "deaf": ("hang_before_fit", "lost_before_fit"),
                             "crash_before_fit": ("lost_before_fit",)}.items():
            with owned(new_worker(fault)) as worker:
                self.start(worker)
                worker._guard_s = 5.0
                with Watch(worker.pid) as watch:
                    try:
                        worker.fit(job(), 600.0)
                        got[fault] = "not noticed"
                    except WorkerError as e:
                        got[fault] = "noticed" if e.kind in kinds and watch.gone() and not worker.alive else e.kind
                    worker.close()                          # already ended, unless this trial went wrong
                    self.survived("hangs", watch)
        with owned(new_worker("silent_start")) as silent:
            silent._guard_s = 8.0
            try:
                silent.start()
                got["silent_start"] = "not noticed"
            except WorkerError as e:
                got["silent_start"] = "noticed" if e.kind == "no_answer" else e.kind
        self.trial("hangs", **got)
        self.check("hangs", "a hang or crash outside a fit is noticed by the guard, and the worker is ended",
                   set(got.values()) == {"noticed"}, got)

    def leaks(self) -> None:
        def growth(name, samples):
            q = max(1, len(samples) // 4)
            early, last = samples[q:2 * q], samples[-q:]
            handles = statistics.median(s[0] for s in last) - statistics.median(s[0] for s in early)
            memory = statistics.median(s[1] for s in last) - statistics.median(s[1] for s in early)
            self.measured[f"leak_{name}"] = {"handles_growth": handles, "memory_growth_mb": memory, "first": samples[0],
                                             "last": samples[-1], "samples": len(samples)}
            self.check("leaks", f"{name}: no continuing growth of handles or memory",
                       handles <= HANDLE_GROWTH and memory <= MEMORY_GROWTH_MB, f"handles {handles:+g}, memory {memory:+.1f} MB")

        n, parent_samples, child_samples, failed, samples = self.size["leak_fits"], [], [], 0, []
        with Watch(os.getpid()) as me, owned(new_worker()) as worker:
            self.start(worker)
            with Watch(worker.pid) as child:
                for i in range(n):
                    family = "random_forest" if i % 10 == 9 else ("linear", "ridge", "gradient_boosting")[i % 3]
                    small = {"n_estimators": 60} if family.endswith(("forest", "boosting")) else {}
                    failed += worker.fit(job(family, i, **small), 600.0).outcome != w.COMPLETED
                    if i % max(1, n // 100) == 0:
                        parent_samples.append(me.usage())
                        child_samples.append(child.usage())
            worker.close()
            self.check("leaks", f"{n} fits in one worker completed", failed == 0, f"{failed} failed")
            growth(f"parent, {n} fits", parent_samples)
            growth(f"worker, {n} fits", child_samples)
            for _ in range(self.size["cycles"]):
                self.start(worker)
                worker.fit(job(), 600.0)
                worker.close()
                samples.append(me.usage())
            growth(f"parent, {self.size['cycles']} starts and ends", samples)

    def orphans(self) -> None:
        begin = time.perf_counter()
        fit_model(slow_spec(), rows(1), stream_id="gate", delay=0, version=1)
        fit_s, results, area = time.perf_counter() - begin, [], working_area()
        journals = area / "journals"
        journals.mkdir()
        try:
            for i in range(self.size["kills"]):
                for state in STATES:
                    r = orphan_trial(state, area / f"{state}_{i}", journals / f"{state}_{i}.jsonl", fit_s)
                    self.trial("orphans", **r)
                    self.forced += [{"test": "orphans", "state": state, **f} for f in r["forced_cleanup"]]
                    results.append(r)
        finally:
            shutil.copytree(journals, self.out / "orphan_journals")       # evidence; the results folders may not go there (A-03)
            self.measured["orphan_area"] = self._leave(area, results)
        self.measured["orphan_lifetime_s"] = {
            s: spread(r["lived_s"] for r in results if r["state"] == s and r["executed"] and not r["forced_cleanup"])
            for s in STATES}
        self.measured["orphan_behaviour"] = {s: sorted({str(r["behaviour"]) for r in results if r["state"] == s}) for s in STATES}
        self.measured["slow_fit_in_this_process_s"] = fit_s
        self.orphan_criteria(results)

    def _leave(self, area: Path, results: list[dict]) -> str:
        """Remove the working area, but only if every trial was carried out and every process of it has ended."""
        if len(results) != self.size["kills"] * len(STATES) or not all(r["executed"] and r["stopped"] for r in results):
            print(f"    kept as evidence: {area}", flush=True)
            return f"kept as evidence: {area}"
        end = time.perf_counter() + 10.0
        while True:                                         # Windows: a scanner may hold a new file for a moment
            try:
                shutil.rmtree(area)
                return "removed"
            except OSError as e:
                if time.perf_counter() >= end:
                    print(f"    not removed ({e}): {area}", flush=True)
                    return f"not removed ({e}): {area}"
                time.sleep(0.2)

    def orphan_criteria(self, results: list[dict]) -> None:
        """A criterion is met only if every planned trial was carried out in every state and none of them broke it."""
        n = self.size["kills"]
        executed = {s: sum(r["state"] == s and r["executed"] for r in results) for s in STATES}
        complete = all(executed[s] == n for s in STATES) and len(results) == n * len(STATES)
        count = f"{sum(executed.values())} of {n * len(STATES)} trials executed: " + ", ".join(
            f"{s} {executed[s]}/{n}" for s in STATES)

        def check(what: str, *faults: str) -> None:
            bad = [{k: r[k] for k in ("state", "faults", "detail")} for r in results if set(faults) & set(r["faults"])]
            self.check("orphans", what, complete and not bad,
                       f"{count}; {bad}" if bad else count if complete else f"NOT SHOWN, {count}")
        check("every trial reached its state and its parent was ended", *NOT_EXECUTED, "process_left")
        check("after its parent is killed, the worker ends by itself in every state", "refused_to_exit")
        # Only a worker in a fit may live on, and only until that fit is over (A-111).
        check("no worker lives longer than its current step", "refused_to_exit", "outlived_its_step")
        check("no worker takes another job", "accepted_another_job")
        check("no worker writes a file", "wrote_files")
        check("no worker stores or deploys a candidate", "persisted_candidate")
        check("a new experiment gets the results lock", "lock_not_free")

    def clock(self) -> None:
        trips = spread(s.clock_round_trip_s for s in self.starts)
        self.measured["clock_round_trip_s"], self.measured["startup_s"] = trips, spread(s.startup_s for s in self.starts)
        self.measured["warm_up_fit_s"] = spread(s.warm_up_fit_s for s in self.starts)
        # Every start compares both clocks five times, and every fit checks the order of its times; either failure raises.
        self.check("clock", f"{5 * len(self.starts)} clock comparisons in {len(self.starts)} starts, all consistent",
                   len(self.starts) > 0, f"longest round trip {trips['max'] * 1000:.2f} ms")


# ---------------------------------------------------------------------------------------------- orphans (J4, A-111)
# With one of these faults a trial shows nothing about the worker's life after its parent.
NOT_EXECUTED = ("handshake_failed", "parent_survived", "worker_not_confirmed", "state_not_exercised")


def working_area(base: Path | None = None) -> Path:
    """A new folder for the results folders of the orphan trials, outside OneDrive (A-03), whatever ``--out`` is."""
    if base is None:
        if WINDOWS and not os.environ.get("LOCALAPPDATA"):
            raise RuntimeError("LOCALAPPDATA is not set; there is no verified temporary folder")
        base = Path(os.environ["LOCALAPPDATA"]) / "Temp" if WINDOWS else Path(tempfile.gettempdir())
    base = base.resolve(strict=True)
    _require_outside_onedrive(base)
    area = Path(tempfile.mkdtemp(prefix="bama_m4b_orphans_", dir=base)).resolve(strict=True)
    _require_outside_onedrive(area)
    return area


def _require_outside_onedrive(folder: Path) -> None:
    """The rule of the real storage (it only looks at the path here), and the OneDrive folders that Windows knows."""
    from budget_adaptation.persistence.runs import ResultsFolder, StorageError
    ResultsFolder(folder / "results")                       # raises StorageError for a path in OneDrive
    for name in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        if os.environ.get(name) and folder.is_relative_to(Path(os.environ[name]).resolve()):
            raise StorageError(f"the working area must be outside OneDrive (A-03): {folder}")


class HandshakeError(RuntimeError):
    """The parent of an orphan trial did not say what it had to say in time."""


class ParentProcess:
    """The process that an orphan trial kills, and its worker. On leaving, both are ended and nothing stays open."""

    def __init__(self, command: list[str], folder: Path):
        self.parent: Watch | None = None                    # the Python process; in a Windows venv not the started launcher
        self.worker: Watch | None = None
        self.forced: list[dict] = []
        self.stopped = False                                # set on leaving: every process of the trial has ended
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._popen = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, cwd=folder,
                                       env={**os.environ, "TMP": str(folder), "TEMP": str(folder), "TMPDIR": str(folder)})
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        for line in self._popen.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def __enter__(self) -> ParentProcess:
        return self

    def __exit__(self, *exc) -> None:
        try:
            self.end_parent()
            self.end_worker()
            self.stopped = self._popen.poll() is not None and all(x is None or x.gone() for x in (self.parent, self.worker))
        finally:
            for watch in (self.parent, self.worker):
                if watch is not None:
                    watch.close()
            self._reader.join(CLEANUP_S)                    # it ends with the last process that holds the pipe
            if not self._reader.is_alive():
                self._popen.stdout.close()

    def expect(self, word: str, timeout_s: float) -> str:
        """The rest of the next line, which must begin with ``word``. Never waits longer than ``timeout_s``."""
        end, exited = time.perf_counter() + timeout_s, None
        while True:
            try:
                line = self._lines.get(timeout=0.05)
                break
            except queue.Empty:
                now = time.perf_counter()
                if now >= end:
                    raise HandshakeError(f"no line {word!r} within {timeout_s:g} s") from None
                if self._popen.poll() is not None:          # what it said before it ended may still be on its way
                    exited = exited or now
                    if now - exited > 1.0:
                        raise HandshakeError(f"the parent ended with code {self._popen.returncode} before {word!r}") from None
        first, _, rest = ("" if line is None else line.strip()).partition(" ")
        if line is None or first != word or not rest:
            raise HandshakeError(f"expected a line {word!r}, got {line!r}")
        return rest

    def expect_process(self, word: str, timeout_s: float) -> Watch:
        text = self.expect(word, timeout_s)
        if not text.isdecimal():
            raise HandshakeError(f"{word}: {text!r} is no process number")
        try:
            return Watch(int(text))
        except OSError as e:
            raise HandshakeError(f"{word}: {e}") from e

    def end_parent(self) -> bool:
        """End the parent without any chance to clean up, as a crash would. True once its end is confirmed."""
        ended = self.parent is None or self.parent.end()
        if self.parent is None:                             # it never said its number, so it has no worker yet
            self._popen.kill()
        try:
            self._popen.wait(CLEANUP_S)
        except subprocess.TimeoutExpired:
            self._popen.kill()
            self._popen.wait(CLEANUP_S)
        return ended

    def end_worker(self) -> None:
        """Forced cleanup of exactly this trial's worker, if it is still there. Never part of a successful trial."""
        if self.worker is not None and not self.worker.gone():
            self.forced.append({"pid": self.worker.pid, "confirmed": self.worker.end()})


def orphan_limit_s(state: str, fit_s: float) -> float:
    """How long a worker may live after its parent. A worker in a fit may finish it; the others have nothing to finish."""
    return {"idle": 10.0, "starting": 45.0, "sending": 15.0}.get(state, 2 * fit_s + 15)


def observed_state(events: list[dict], killed: float) -> str:
    """In which state the worker really was when its parent was killed, from the worker's own journal."""
    jobs = [e for e in events if e["event"] == "job" and e["at_s"] <= killed]
    if not jobs:
        return "starting"
    later = events[events.index(jobs[-1]) + 1:]
    if any(e["event"] == "sent" for e in later):            # its answer arrived, so the worker waited for the next job
        return "idle"
    fit_end = next((e["fit_end_s"] for e in later if e["event"] == "job_ended"), None)
    if fit_end is not None and fit_end <= killed:
        return "sending"
    return "warm_up" if len(jobs) == 1 else "fitting"


def orphan_trial(state: str, folder: Path, journal: Path, fit_s: float, *, command: list[str] | None = None,
                 wait_s: float | None = None, handshake_s: float = HANDSHAKE_S) -> dict:
    """Kill a parent in ``state`` and report what its worker did. ``faults`` is empty only if J4 was respected in every point.

    The worker is observed through a journal outside ``folder`` and through the operating system. ``executed`` is true only if
    parent and worker existed, the worker was in ``state`` by its own journal, the parent was ended and the worker was observed
    afterwards; without that, the trial shows nothing. The worker is ended by force only after ``wait_s``, which is longer than
    any permitted life, and that is always a fault."""
    (folder / "results").mkdir(parents=True)
    command = command or [sys.executable, "-B", str(Path(__file__).resolve()), "--parent", state, "--out", str(folder),
                          "--journal", str(journal)]
    wait_s = 3 * fit_s + 60 if wait_s is None else wait_s
    r = {"state": state, "executed": False, "observed_state": None, "faults": [], "detail": None, "behaviour": None,
         "parent_pid": None, "worker_pid": None, "lived_s": None, "lock_free_after_s": None, "forced_cleanup": [],
         "stopped": False, "jobs": None, "writes": None}
    p = ParentProcess(command, folder)
    try:
        with p:
            r["forced_cleanup"] = p.forced
            p.parent = p.expect_process("parent", handshake_s)
            r["parent_pid"] = p.parent.pid
            p.worker = p.expect_process("worker", handshake_s)
            r["worker_pid"] = p.worker.pid
            said = p.expect("state", handshake_s + 3 * fit_s)
            if said != state:
                raise HandshakeError(f"state {said!r} instead of {state!r}")
            if p.worker.pid == p.parent.pid or p.parent.gone() or p.worker.gone():
                raise HandshakeError("parent and worker are not two running processes")
            before, killed = _listing(folder), time.perf_counter()
            if not p.end_parent():
                r["faults"].append("parent_survived")
            r["lock_free_after_s"] = _lock_free_after(folder / "results")     # a new experiment can start, also beside a worker
            gone = p.worker.gone(wait_s)
            r["lived_s"] = time.perf_counter() - killed
            if not gone:
                r["faults"].append("refused_to_exit")
                p.end_worker()
            elif r["lived_s"] > orphan_limit_s(state, fit_s):
                r["faults"].append("outlived_its_step")
            new = sorted(set(_listing(folder)) - set(before))
    except HandshakeError as e:                             # leaving the block has ended the parent and the worker
        r["faults"], r["detail"], r["behaviour"] = ["handshake_failed"], str(e), "not_executed"
        return r
    finally:
        r["stopped"] = p.stopped
    if not p.stopped:
        r["faults"].append("process_left")
    events = [json.loads(x) for x in journal.read_text(encoding="utf-8").splitlines()] if journal.exists() else []
    r["observed_state"] = observed_state(events, killed)
    if r["observed_state"] != state:
        r["faults"].append("state_not_exercised")
        r["detail"] = f"the journal shows {r['observed_state']!r}"
    # A worker whose parent is killed while it starts may end before it can write its journal; the others have written it.
    pids = {e["pid"] for e in events if e["event"] == "started"}
    if pids != {r["worker_pid"]} and not (state == "starting" and not events):
        r["faults"].append("worker_not_confirmed")
        r["detail"] = f"worker {r['worker_pid']}, journal of {sorted(pids)}"
    jobs = [e for e in events if e["event"] == "job"]
    ended = [e for e in events if e["event"] == "job_ended"]
    r["jobs"], r["writes"] = len(jobs), [e["what"] for e in events if e["event"] == "write"] + [n for n, _ in new]
    if any(e["at_s"] > killed for e in jobs):
        r["faults"].append("accepted_another_job")
    if r["writes"]:
        r["faults"].append("wrote_files")
    if any(e.get("storage_code") for e in events) or any(b"sklearn" in (folder / n).read_bytes() for n, _ in new
                                                         if (folder / n).is_file()):
        r["faults"].append("persisted_candidate")
    if r["lock_free_after_s"] is None:
        r["faults"].append("lock_not_free")
    r["executed"] = not set(r["faults"]) & set(NOT_EXECUTED)
    if not r["executed"]:
        r["behaviour"] = "not_executed"
    elif r["faults"]:
        r["behaviour"] = "fault"
    elif len(jobs) > len(ended):
        r["behaviour"] = "ended_during_its_job"
    elif state in ("warm_up", "fitting"):
        r["behaviour"] = "finished_its_current_fit"
    else:
        r["behaviour"] = "ended_without_another_fit"
    return r


def slow_spec() -> ModelSpec:
    return ModelSpec("random_forest", {**PARAMS["random_forest"], "n_estimators": 3000}, 42)


def _listing(folder: Path) -> list:
    return sorted((str(p.relative_to(folder)), p.stat().st_size) for p in folder.rglob("*"))


def _lock_free_after(results: Path, limit_s: float = 2.0) -> float | None:
    """Seconds until a new experiment could take the results lock; ``None`` if not within the limit.

    Windows releases the locks of a killed process on its own, not at a promised moment."""
    from budget_adaptation.persistence.runs import ResultsFolder, StorageError
    begin = time.perf_counter()
    while time.perf_counter() - begin < limit_s:
        try:
            with ResultsFolder(results):
                return time.perf_counter() - begin
        except StorageError:
            time.sleep(0.02)
    return None


def parent_process(state: str, folder: Path, journal: Path, fault: str | None = None) -> None:
    """The process that is killed. It holds the results lock like an experiment, and says when it is in ``state``.

    It first says its own number, before it has a worker, then the worker's, then the state."""
    from budget_adaptation.persistence.runs import ResultsFolder

    def say(word: str, text: object) -> None:
        print(word, text, flush=True)

    say("parent", os.getpid())

    class Parent(FitWorker):
        def _message(self, stage, kind):
            if stage == "start":
                say("worker", self.pid)
                if state == "starting":
                    say("state", state)
            return super()._message(stage, kind)

    slow = FitJob(slow_spec(), rows(1), 0, 2)
    worker = Parent(slow if state == "warm_up" else job(), "gate")
    worker._target = Observed(str(journal), fault)          # the real worker, with a journal

    def when(slot: int) -> None:
        while worker._slots is None or not worker._reached(slot):
            time.sleep(0.001)
        time.sleep(0.05 if slot == w._START else 0.0)
        say("state", state)

    with ResultsFolder(folder / "results"), owned(worker):
        if state == "warm_up":
            threading.Thread(target=when, args=(w._START,), daemon=True).start()
        worker.start()
        if state == "idle":
            say("state", state)
        elif state in ("fitting", "sending"):
            worker._slots[w._START] = worker._slots[w._END] = float("nan")
            threading.Thread(target=when, args=(w._START if state == "fitting" else w._END,), daemon=True).start()
            worker.fit(slow, 600.0)
        time.sleep(600)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--parent", choices=STATES, help=argparse.SUPPRESS)
    parser.add_argument("--journal", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.parent:
        parent_process(args.parent, args.out, args.journal)
        return 0
    try:
        args.out.mkdir(parents=True)
    except FileExistsError:
        print(f"STOPPED: {args.out} exists already")
        return 2
    gate, began = Gate(args.out.resolve(), QUICK if args.quick else FULL), time.time()
    identity = w.code_identity()
    print(f"code: {identity['package_dir']}\nsource SHA-256: {identity['source_sha256']}\nPython {sys.version}", flush=True)
    stay_awake(True)
    try:
        for test in (gate.startup, gate.families, gate.timeouts, gate.replacements, gate.boundary, gate.answers, gate.hangs,
                     gate.leaks, gate.orphans, gate.clock):
            t = time.time()
            print(f"\n## {test.__name__}  {time.strftime('%H:%M:%S')}", flush=True)
            try:
                test()
            except Exception as e:                          # one broken test must not hide the others
                traceback.print_exc(file=sys.stdout)
                gate.check(test.__name__, "the test ran to its end", False, f"{type(e).__name__}: {e}")
            finally:
                gate.sweep(test.__name__)
            print(f"  ({time.time() - t:.0f} s)", flush=True)
    finally:
        stay_awake(False)
        gate.trials.close()
    failed = [c for c in gate.criteria if not c["met"]]
    evidence = WINDOWS and not args.quick
    summary = {"schema": "bama.phase4_worker_gate/1", "official_evidence": evidence, "size": gate.size, "platform": platform.platform(),
               "processor": platform.processor(), "logical_cpus": os.cpu_count(), "identity": identity, "seconds": time.time() - began,
               "passed": not failed, "criteria": gate.criteria, "forced_cleanups": gate.forced, "measured": gate.measured}
    with (args.out / "summary.json").open("x", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=1, sort_keys=True)
        f.write("\n")
    kind = "GATE" if evidence else "REHEARSAL (no evidence)"
    print(f"\n{kind}: {len(gate.criteria) - len(failed)} of {len(gate.criteria)} criteria met, {time.time() - began:.0f} s")
    print(f"{kind} {'PASSED' if not failed else 'FAILED'}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
