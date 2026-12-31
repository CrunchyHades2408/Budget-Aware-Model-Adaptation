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
import os
import pickle
import platform
import signal
import statistics
import subprocess
import sys
import threading
import time
import traceback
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
from tests.fixtures.worker_faults import ANSWERS, Fault  # noqa: E402

WINDOWS = os.name == "nt"
OVERSHOOT_LIMIT_S = 0.250                                   # review threshold of the plan
HANDLE_GROWTH, MEMORY_GROWTH_MB = 5, 20.0                   # second against last quarter of the leak test
STATES = ("idle", "starting", "warm_up", "fitting", "sending")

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

    class _Memory(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                           "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                                           "PagefileUsage", "PeakPagefileUsage", "PrivateUsage")]
    _K.K32GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)


class Watch:
    """Independent view of another process, opened while it is running."""

    def __init__(self, pid: int):
        self.pid = pid
        if WINDOWS:
            self.handle = _K.OpenProcess(0x00100000 | 0x1000, False, pid)     # SYNCHRONIZE | QUERY_LIMITED_INFORMATION
            if not self.handle:
                raise OSError(f"process {pid} cannot be opened (error {ctypes.get_last_error()})")

    def gone(self, timeout_s: float = 0.0) -> bool:
        if WINDOWS:
            return _K.WaitForSingleObject(self.handle, int(timeout_s * 1000)) == 0
        end = time.perf_counter() + timeout_s
        while True:
            try:
                if Path(f"/proc/{self.pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z":
                    return True
            except (FileNotFoundError, ProcessLookupError):
                return True
            if time.perf_counter() >= end:
                return False
            time.sleep(0.002)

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

    # ------------------------------------------------------------------ the tests
    def startup(self) -> None:
        n, good = self.size["starts"], 0
        for i in range(n):
            worker = new_worker(family=FAMILIES[i % len(FAMILIES)])
            s = self.start(worker)                          # compares code, versions and clock, and does the warm-up
            j = job(FAMILIES[i % len(FAMILIES)], i)
            good += same_model(worker.fit(j, 600.0), j)
            self.trial("startup", startup_s=s.startup_s, warm_up_fit_s=s.warm_up_fit_s, warm_up_total_s=s.warm_up_total_s)
            worker.close()
        self.check("startup", f"{n} starts with warm-up, same code and libraries, first fit correct", good == n, f"{good}/{n}")
        refused = {}
        for fault, kind in {"other_code": "code_mismatch", "other_checkout": "code_mismatch",
                            "other_clock": "clock_mismatch", "warm_up_fails": "warm_up_failed"}.items():
            try:
                new_worker(fault).start()
                refused[fault] = "accepted"
            except WorkerError as e:
                refused[fault] = "refused" if e.kind == kind else e.kind
        self.check("startup", "a worker with other code, another checkout, another clock or a failed warm-up is refused",
                   set(refused.values()) == {"refused"}, refused)

    def families(self) -> None:
        n = self.size["fits"]
        for family in FAMILIES:
            worker, good, fits = new_worker(family=family), 0, []
            self.start(worker)
            for i in range(n):
                j = job(family, 100 + i)
                fit = worker.fit(j, 600.0)
                fits.append(fit)
                good += same_model(fit, j)
                self.trial("families", family=family, **times(fit))
            worker.close()
            self.measured[f"fit_{family}"] = {k: spread(getattr(f, k) for f in fits) for k in ("fit_s", "before_s", "after_s")}
            self.check("families", f"{family}: {n} models identical to fits in the parent", good == n, f"{good}/{n}")
        for fault, what in (("needs_one_thread", "every fit runs with one thread"),
                            ("writes_are_errors", "no file is opened for writing and none is changed during a job")):
            outcomes = []
            for family in FAMILIES:
                worker = new_worker(fault)
                self.start(worker)
                fit = worker.fit(job(family), 600.0)
                outcomes.append(f"{fit.outcome} {fit.error or ''}".strip())
                worker.close()
            self.check("families", what, set(outcomes) == {w.COMPLETED}, outcomes)

    def timeouts(self) -> None:
        n, fits, survivors, worker = self.size["timeouts"], [], 0, new_worker()
        for i in range(n):
            self.start(worker)
            watch = Watch(worker.pid)
            fit = worker.fit(overlong(i), (0.05, 0.1, 0.25, 0.5, 1.0)[i % 5])
            survivors += not watch.gone()                   # asked of the operating system, not of the worker object
            watch.close()
            fits.append(fit)
            self.trial("timeouts", **times(fit))
            if (i + 1) % 25 == 0:
                print(f"    {i + 1} of {n} timeouts", flush=True)
        worker.close()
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
        worker = new_worker("crash_in_third_fit")           # the warm-up and one fit work, the next one crashes
        self.start(worker)
        for i in range(n + 1):
            j = job(FAMILIES[i % len(FAMILIES)], 200 + i)
            fit = worker.fit(j, 600.0)
            good += i > 0 and same_model(fit, j)            # fit 0 was made before any replacement
            if i == n:
                break
            crash = worker.fit(job(), 600.0)
            crashes += crash.outcome == w.FIT_CRASH and crash.basis == w.UPPER_BOUND and not worker.alive
            begin = time.perf_counter()
            self.start(worker)
            seconds.append(time.perf_counter() - begin)
            self.trial("replacements", replaced_in_s=seconds[-1], crash=times(crash), fit_before=times(fit))
        worker.close()
        self.measured["replacement_s"] = spread(seconds)
        self.check("replacements", f"{n} crashes in a fit recognised", crashes == n, f"{crashes}/{n}")
        self.check("replacements", f"the fit after each of {n} replacements is correct", good == n, f"{good}/{n}")

    def boundary(self) -> None:
        n, contradictions, cut, seen, worker = self.size["boundary"], 0, 0, {}, new_worker()
        for family in FAMILIES:
            if worker.alive:
                worker.close()
            self.start(worker)
            usual = statistics.median(worker.fit(job(family, 300 + i), 600.0).fit_s for i in range(9))
            for i in range(n):
                if not worker.alive:
                    self.start(worker)
                    worker.fit(job(family, 300), 600.0)
                fit = worker.fit(job(family, 310 + i), usual * (0.7 + 0.6 * i / max(1, n - 1)))
                late = fit.fit_s > fit.allowance_s
                contradictions += (fit.outcome == w.COMPLETED) == late
                cut += fit.outcome == w.TIMEOUT and not late
                seen[f"{fit.outcome} {fit.timeout_kind or ''}".strip()] = \
                    seen.get(f"{fit.outcome} {fit.timeout_kind or ''}".strip(), 0) + 1
                self.trial("boundary", family=family, **times(fit))
        worker.close()
        total = n * len(FAMILIES)
        self.check("boundary", f"{total} fits around their deadline: outcome and own fit time agree", contradictions == 0,
                   f"{contradictions} contradictions, {cut} valid fits stopped; {seen}")

    def answers(self) -> None:
        n, accepted, wrong = 0, 0, []
        for _ in range(self.size["answers"]):
            for fault in (*sorted(ANSWERS), "crash_after_fit", "late_answer"):
                worker = new_worker(fault)
                self.start(worker)
                worker._guard_s = 5.0                       # the late answer comes after 60 s
                watch = Watch(worker.pid)
                fit = worker.fit(job(), 600.0)
                expected = w.LOST_ANSWER if fault in ("crash_after_fit", "late_answer") else w.INVALID_ANSWER
                accepted += fit.model is not None
                if fit.outcome != expected or worker.alive or not watch.gone():
                    wrong.append(f"{fault}: {fit.outcome}")
                watch.close()
                self.trial("answers", fault=fault, **times(fit))
                worker.close()
                n += 1
        self.check("answers", f"{n} damaged, wrong, missing or late answers: none accepted", accepted == 0, f"{accepted} accepted")
        self.check("answers", "each one recognised for what it is, and its worker discarded", not wrong, wrong or None)

    def hangs(self) -> None:
        got = {}
        for fault, kinds in {"hang_before_fit": ("hang_before_fit",), "deaf": ("hang_before_fit", "lost_before_fit"),
                             "crash_before_fit": ("lost_before_fit",)}.items():
            worker = new_worker(fault)
            self.start(worker)
            worker._guard_s = 5.0
            watch = Watch(worker.pid)
            try:
                worker.fit(job(), 600.0)
                got[fault] = "not noticed"
            except WorkerError as e:
                got[fault] = "noticed" if e.kind in kinds and watch.gone() and not worker.alive else e.kind
            watch.close()
            worker.close()
        silent = new_worker("silent_start")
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

        me, worker = Watch(os.getpid()), new_worker()
        self.start(worker)
        child, n = Watch(worker.pid), self.size["leak_fits"]
        parent_samples, child_samples, failed = [], [], 0
        for i in range(n):
            family = "random_forest" if i % 10 == 9 else ("linear", "ridge", "gradient_boosting")[i % 3]
            failed += worker.fit(job(family, i, **({"n_estimators": 60} if family.endswith(("forest", "boosting")) else {})),
                                 600.0).outcome != w.COMPLETED
            if i % max(1, n // 100) == 0:
                parent_samples.append(me.usage())
                child_samples.append(child.usage())
        child.close()
        worker.close()
        self.check("leaks", f"{n} fits in one worker completed", failed == 0, f"{failed} failed")
        growth(f"parent, {n} fits", parent_samples)
        growth(f"worker, {n} fits", child_samples)
        samples = []
        for _ in range(self.size["cycles"]):
            self.start(worker)
            worker.fit(job(), 600.0)
            worker.close()
            samples.append(me.usage())
        growth(f"parent, {self.size['cycles']} starts and ends", samples)
        me.close()

    def orphans(self) -> None:
        area = self.out / "orphan_area"
        area.mkdir()
        lives: dict[str, list[float]] = {s: [] for s in STATES}
        problems = []
        begin = time.perf_counter()
        fit_model(slow_spec(), rows(1), stream_id="gate", delay=0, version=1)
        longest_fit = time.perf_counter() - begin
        for i in range(self.size["kills"]):
            for state in STATES:
                folder = area / f"{state}_{i}"
                (folder / "results").mkdir(parents=True)
                parent = subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "--parent", state,
                                           "--out", str(folder)], stdout=subprocess.PIPE, text=True, cwd=folder,
                                          env={**os.environ, "TMP": str(folder), "TEMP": str(folder), "TMPDIR": str(folder)})
                parent_pid, pid = map(int, parent.stdout.readline().split())
                watch = Watch(pid)
                mark = parent.stdout.readline().strip()
                before = _listing(folder)
                killed = time.perf_counter()
                os.kill(parent_pid, signal.SIGTERM if WINDOWS else signal.SIGKILL)     # not only the launcher of a venv
                parent.wait()
                lock = _lock_free_after(folder / "results") # a new experiment can start, also beside a worker
                gone = watch.gone(3 * longest_fit + 60)
                lives[state].append(time.perf_counter() - killed)
                changed = _listing(folder) != before
                if mark != state or not gone or changed or lock is None:
                    problems.append({"state": state, "mark": mark, "gone": gone, "changed": changed, "lock_free_after_s": lock})
                self.trial("orphans", state=state, lived_s=lives[state][-1], gone=gone, changed=changed, lock_free_after_s=lock)
                watch.close()
        self.measured["orphan_lifetime_s"] = {s: spread(v) for s, v in lives.items()}
        self.measured["slow_fit_in_this_process_s"] = longest_fit
        self.check("orphans", "after its parent is killed, the worker ends by itself in every state; nothing is written, "
                   "and a new experiment gets the results lock", not problems, problems or
                   ", ".join(f"{s} max {max(v):.2f} s" for s, v in lives.items()) + f"; the running fit took {longest_fit:.2f} s")
        # Idle, starting and warm-up workers have no candidate fit to finish; a fitting one may finish its own (A-111).
        limits = {"idle": 10.0, "starting": 45.0, "sending": 15.0, "warm_up": 2 * longest_fit + 15, "fitting": 2 * longest_fit + 15}
        late = {s: max(v) for s, v in lives.items() if max(v) > limits[s]}
        self.check("orphans", "no worker lives longer than its current step", not late, late or None)

    def clock(self) -> None:
        trips = spread(s.clock_round_trip_s for s in self.starts)
        self.measured["clock_round_trip_s"], self.measured["startup_s"] = trips, spread(s.startup_s for s in self.starts)
        self.measured["warm_up_fit_s"] = spread(s.warm_up_fit_s for s in self.starts)
        # Every start compares both clocks five times, and every fit checks the order of its times; either failure raises.
        self.check("clock", f"{5 * len(self.starts)} clock comparisons in {len(self.starts)} starts, all consistent",
                   len(self.starts) > 0, f"longest round trip {trips['max'] * 1000:.2f} ms")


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


def parent_process(state: str, folder: Path) -> None:
    """The process that is killed. It holds the results lock like an experiment, and says when it is in ``state``."""
    from budget_adaptation.persistence.runs import ResultsFolder

    def say(text: object) -> None:
        print(text, flush=True)

    class Parent(FitWorker):
        def _message(self, stage, kind):
            if stage == "start":
                say(f"{os.getpid()} {self.pid}")
                if state == "starting":
                    say(state)
            return super()._message(stage, kind)

    slow = FitJob(slow_spec(), rows(1), 0, 2)
    worker = Parent(slow if state == "warm_up" else job(), "gate")

    def when(slot: int) -> None:
        while worker._slots is None or not worker._reached(slot):
            time.sleep(0.001)
        time.sleep(0.05 if slot == w._START else 0.0)
        say(state)

    with ResultsFolder(folder / "results"):
        if state == "warm_up":
            threading.Thread(target=when, args=(w._START,), daemon=True).start()
        worker.start()
        if state == "idle":
            say(state)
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
    args = parser.parse_args()
    if args.parent:
        parent_process(args.parent, args.out)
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
            print(f"  ({time.time() - t:.0f} s)", flush=True)
    finally:
        stay_awake(False)
        gate.trials.close()
    failed = [c for c in gate.criteria if not c["met"]]
    evidence = WINDOWS and not args.quick
    summary = {"schema": "bama.phase4_worker_gate/1", "official_evidence": evidence, "size": gate.size, "platform": platform.platform(),
               "processor": platform.processor(), "logical_cpus": os.cpu_count(), "identity": identity, "seconds": time.time() - began,
               "passed": not failed, "criteria": gate.criteria, "measured": gate.measured}
    with (args.out / "summary.json").open("x", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=1, sort_keys=True)
        f.write("\n")
    kind = "GATE" if evidence else "REHEARSAL (no evidence)"
    print(f"\n{kind}: {len(gate.criteria) - len(failed)} of {len(gate.criteria)} criteria met, {time.time() - began:.0f} s")
    print(f"{kind} {'PASSED' if not failed else 'FAILED'}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
