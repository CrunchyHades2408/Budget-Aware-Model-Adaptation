"""One separate process that fits candidate models under a deadline (Phase 4 M4b; A-87, A-107, A-108, A-111).

``FitWorker`` lives in the parent. It starts ``worker_main`` in a child process (start method ``spawn``), sends one job
at a time and stops the process if a fit takes longer than its allowance. It makes no budget decision: it reports what
happened and when, and the budget manager decides what that means.

**What crosses the boundary.** A message is a JSON header plus raw bytes. To the worker: training rows, family,
parameters, seed and a job number; never a holdout row, a path or a budget. From the worker: the fitted pipeline and
the facts needed to check it. The pipeline bytes are loaded only after their hash and the header agree with the job.

**Times.** The worker writes the start and the end of ``Pipeline.fit`` into shared memory, so the parent can read them
after the process has been terminated. All times are ``time.perf_counter`` readings; ``start`` checks that both
processes read the same clock. The deadline is the start of the fit plus the allowance.

**Isolation.** The worker imports no storage code and gets no path to write to, but it is an ordinary process of the
same user, not a sandbox (A-111). If the parent disappears, the worker finishes at most the fit it is running.
"""
from __future__ import annotations

import hashlib
import json
import math
import multiprocessing
import os
import pickle
import secrets
import signal
import sys
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from multiprocessing import connection
from pathlib import Path

import numpy as np
from sklearn.pipeline import Pipeline

from ..features.core import FEATURES
from ..models.forecaster import (FittedModel, ModelError, ModelSpec, _check_rows, _fingerprint, _require_int,
                                 _train_mean, fit_model, make_pipeline)
from ..streams.gate import TrainingRows
from ..utils.environment import package_versions
from ..utils.hashing import normalize_line_endings
from .protocol import FitJob

PROTOCOL = "bama.fit_worker/1"
GUARD_S = 60.0                                              # start, transfer and process end; never fitting time
UNLIMITED_FIT_GUARD_S = 900.0                               # a fit without an allowance (initial, calibration, warm-up)
_POLL_S = 0.005                                             # how often the parent looks for the start of the fit
_LOOK_S = 0.1                                               # how often it looks whether a fit has ended without an answer

# Slots of the shared memory. NaN means "not reached".
_START, _END, _SLOTS = 0, 1, 2

# What became of a fit that had started.
COMPLETED = "completed"
FIT_EXCEPTION = "fit_exception"                             # Pipeline.fit raised; the worker is still usable
FIT_CRASH = "fit_crash"                                     # the process ended during the fit
TIMEOUT = "timeout"                                         # the fit took longer than its allowance
INVALID_ANSWER = "invalid_answer"                           # the fit ended; its answer was damaged or did not match
LOST_ANSWER = "lost_answer"                                 # the fit ended; the process crashed or hung before answering

# Why a timeout was one.
STOPPED = "stopped"                                         # terminated while fitting
ENDED_AT_DEADLINE = "ended_at_deadline"                     # the fit ended just before the termination took effect
FINISHED_LATE = "finished_late"                             # the fit ended by itself, after its allowance

EXACT, UPPER_BOUND = "worker_clock", "confirmed_stop_upper_bound"          # basis of ``fit_s``


class WorkerError(RuntimeError):
    """The worker failed outside a fit. ``kind`` says how; no fit had started, so there is nothing to charge."""

    def __init__(self, kind: str, message: str):
        super().__init__(f"{kind}: {message}")
        self.kind = kind


# ---------------------------------------------------------------------------------------------- messages
def _pack(header: dict, *blobs: bytes) -> bytes:
    body = b"".join(blobs)
    head = json.dumps({**header, "blob_bytes": [len(b) for b in blobs], "blob_sha256": hashlib.sha256(body).hexdigest()},
                      sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")
    return len(head).to_bytes(8, "little") + hashlib.sha256(head).digest() + head + body


def _unpack(message: bytes) -> tuple[dict, list[bytes]]:
    """The header and its blobs. Raises ``ValueError`` if anything is damaged."""
    n = int.from_bytes(message[:8], "little")
    head, body = message[40:40 + n], message[40 + n:]
    if len(head) != n or hashlib.sha256(head).digest() != message[8:40]:
        raise ValueError("damaged header")
    header = json.loads(head)
    sizes = header.pop("blob_bytes")
    if len(body) != sum(sizes) or hashlib.sha256(body).hexdigest() != header.pop("blob_sha256"):
        raise ValueError("damaged content")
    blobs, at = [], 0
    for size in sizes:
        blobs.append(body[at:at + size])
        at += size
    return header, blobs


@lru_cache(maxsize=1)
def code_identity() -> dict[str, str]:
    """Which source and which libraries this process uses. Parent and worker must agree."""
    root = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py"), key=lambda p: p.relative_to(root).as_posix()):
        data = normalize_line_endings(path.read_bytes())
        digest.update(f"{path.relative_to(root).as_posix()}\0{len(data)}\0".encode() + data)
    versions = json.dumps(package_versions(), sort_keys=True).encode()
    return {"package_dir": os.path.normcase(root), "source_sha256": digest.hexdigest(), "python": sys.version, "prefix": os.path.normcase(sys.prefix),
            "packages_sha256": hashlib.sha256(versions).hexdigest()}


# ---------------------------------------------------------------------------------------------- child process
class _SlotTimer:
    """Writes the start and the end of ``Pipeline.fit`` into the shared memory."""

    def __init__(self, slots):
        self.slots = slots

    def __enter__(self) -> None:
        self.slots[_START] = time.perf_counter()

    def __exit__(self, *exc) -> None:
        self.slots[_END] = time.perf_counter()


def _fit(header: dict, blobs: list[bytes], slots) -> bytes:
    """Fit one job and return the answer. An exception in the fit is an answer too."""
    idx, X, y = (np.frombuffer(b, dtype=t) for b, t in zip(blobs, ("<i8", "<f8", "<f8"), strict=True))
    rows = TrainingRows(origin_idx=idx.astype(np.int64), X=X.astype(np.float64).reshape(len(y), -1),
                        y=y.astype(np.float64))
    answer = {"type": "answer", "job": header["job"], "family": header["family"], "version": header["version"],
              "source_sha256": code_identity()["source_sha256"]}
    try:
        model = fit_model(ModelSpec(header["family"], header["params"], header["seed"]), rows,
                          stream_id=header["stream_id"], delay=header["delay"], version=header["version"],
                          fit_timer=_SlotTimer(slots))
    except ModelError as e:
        return _pack({**answer, "ok": False, "error": str(e)[:2000]})
    return _pack({**answer, "ok": True, "training_sha256": model.training_sha256, "train_mean": model.train_mean},
                 pickle.dumps(model._pipeline, protocol=pickle.HIGHEST_PROTOCOL))


def worker_main(conn: connection.Connection, slots, token: str) -> None:
    """Loop of the child process: say hello, then fit one job at a time until the parent is gone."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)            # Ctrl+C is for the parent, which then ends this process
    try:
        conn.send_bytes(_pack({"type": "hello", "protocol": PROTOCOL, "token": token, **code_identity()}))
        while True:
            header, blobs = _unpack(conn.recv_bytes())
            if header["type"] == "clock":
                conn.send_bytes(_pack({"type": "clock", "token": token, "at_s": time.perf_counter()}))
            else:
                conn.send_bytes(_fit(header, blobs, slots))
    except (EOFError, OSError):                             # the parent is gone: nobody to answer, nothing to save
        return


# ---------------------------------------------------------------------------------------------- parent process
@dataclass(frozen=True)
class WorkerStart:
    """Start of one process. All of it is overhead, never charged."""
    pid: int
    startup_s: float                                        # process start until its first message was checked
    warm_up_fit_s: float                                    # Pipeline.fit of the warm-up
    warm_up_total_s: float                                  # the whole warm-up job, seen from the parent
    clock_round_trip_s: float                               # longest checked round trip: precision of the comparison


@dataclass(frozen=True, eq=False)
class WorkerFit:
    """One fit that had started. ``fit_s`` is what A-87 charges for a candidate."""
    outcome: str
    model: FittedModel | None                               # only if completed
    error: str | None
    allowance_s: float | None                               # None: no limit
    t_submit: float
    t_start: float
    t_end: float | None                                     # None: the end was never reached
    t_detected: float | None                                # parent noticed the deadline or the lost process
    t_request: float | None                                 # termination requested
    t_stopped: float | None                                 # end of the process confirmed
    t_recorded: float
    timeout_kind: str | None = None

    @property
    def t_deadline(self) -> float | None:
        return None if self.allowance_s is None else self.t_start + self.allowance_s

    @property
    def basis(self) -> str:
        return UPPER_BOUND if self.t_end is None else EXACT

    @property
    def fit_s(self) -> float:
        return (self.t_stopped if self.t_end is None else self.t_end) - self.t_start

    @property
    def uncertainty_s(self) -> float:
        """The fit ended at most this much before the time that is used. 0 for an exact time."""
        if self.t_end is not None:
            return 0.0
        return self.t_stopped - (self.t_start if self.t_request is None else self.t_request)

    @property
    def overrun_s(self) -> float:
        """Part of ``fit_s`` beyond the allowance."""
        return 0.0 if self.allowance_s is None else max(0.0, self.fit_s - self.allowance_s)

    @property
    def before_s(self) -> float:
        return self.t_start - self.t_submit

    @property
    def after_s(self) -> float:
        return self.t_recorded - self.t_start - self.fit_s


class FitWorker:
    """The parent's handle on the worker process. Used by one thread, for one job at a time."""

    _target = staticmethod(worker_main)                     # tests replace it with a faulty worker

    def __init__(self, warm_up: FitJob, stream_id: str, *, guard_s: float = GUARD_S):
        self._warm_up, self._stream_id, self._guard_s = warm_up, stream_id, guard_s
        self._process = self._conn = self._slots = self._token = None
        self._jobs = 0                                      # never reused, also not after a restart

    # ------------------------------------------------------------------ process
    @property
    def alive(self) -> bool:
        return self._process is not None and self._process.is_alive()

    @property
    def pid(self) -> int | None:
        return None if self._process is None else self._process.pid

    def start(self) -> WorkerStart:
        """Start a new process, check its code and its clock, and run the uncharged warm-up fit."""
        if self._process is not None:
            raise WorkerError("already_started", "close or lose the running worker first")
        context, begin = multiprocessing.get_context("spawn"), time.perf_counter()
        self._slots, self._token = context.RawArray("d", [math.nan] * _SLOTS), secrets.token_hex(8)
        self._conn, child = context.Pipe()
        self._process = context.Process(target=self._target, args=(child, self._slots, self._token), daemon=True,
                                        name="bama-fit-worker")
        try:
            try:
                self._process.start()
            except OSError as e:
                raise WorkerError("start_failed", str(e)) from e
            finally:
                child.close()                               # otherwise the parent would never see the child's end
            hello = self._message("start", "hello")
            for name, mine in {"protocol": PROTOCOL, **code_identity()}.items():
                if hello.get(name) != mine:
                    raise WorkerError("code_mismatch", f"{name}: worker has {hello.get(name)!r}, parent has {mine!r}")
            started, trip = time.perf_counter(), 0.0
            for _ in range(5):
                before = time.perf_counter()
                self._send(_pack({"type": "clock"}))
                at_s, after = self._message("clock", "clock")["at_s"], time.perf_counter()
                if type(at_s) is not float or not before <= at_s <= after:
                    raise WorkerError("clock_mismatch", f"worker clock {at_s!r} is outside {before!r} … {after!r}")
                trip = max(trip, after - before)
            warm = self.fit(self._warm_up, None)
            if warm.outcome != COMPLETED:
                raise WorkerError("warm_up_failed", f"{warm.outcome}: {warm.error}")
        except BaseException:
            self.close()
            raise
        return WorkerStart(self._process.pid, started - begin, warm.fit_s, warm.t_recorded - warm.t_submit, trip)

    def close(self) -> None:
        """End the process and forget its channel. Nothing of this worker can be received afterwards."""
        process, conn = self._process, self._conn
        self._process = self._conn = None
        try:
            if process is not None and process.pid is not None:
                self._terminate(process)
                process.close()
        finally:
            if conn is not None:
                conn.close()

    def _terminate(self, process) -> float:
        """Stop ``process`` and return when its end was confirmed."""
        for stop in (process.terminate, process.kill):
            stop()
            process.join(self._guard_s)
            if not process.is_alive():
                return time.perf_counter()
        raise WorkerError("unterminated", f"process {process.pid} is still running after terminate and kill")

    # ------------------------------------------------------------------ channel
    def _send(self, message: bytes) -> None:
        """Send. A worker that does not read is stopped after the guard time, which makes the send fail."""
        watchdog = threading.Timer(self._guard_s, self._process.kill)
        watchdog.daemon = True
        watchdog.start()
        try:
            self._conn.send_bytes(message)
        except OSError as e:
            raise WorkerError("lost_before_fit", "the worker ended or did not read its job") from e
        finally:
            watchdog.cancel()

    def _message(self, stage: str, kind: str) -> dict:
        """The next small message outside a job."""
        try:
            if not self._conn.poll(self._guard_s):
                raise WorkerError("no_answer", f"nothing within {self._guard_s} s at {stage}")
            header, _ = _unpack(self._conn.recv_bytes())
        except (EOFError, OSError) as e:
            raise WorkerError("lost_before_fit", f"the worker ended at {stage}") from e
        except (ValueError, KeyError, TypeError) as e:
            raise WorkerError("invalid_message", f"at {stage}: {e}") from e
        if header.get("type") != kind or header.get("token") != self._token:
            raise WorkerError("invalid_message", f"unexpected message at {stage}")
        return header

    # ------------------------------------------------------------------ one fit
    def fit(self, job: FitJob, allowance_s: float | None) -> WorkerFit:
        """Fit ``job``. ``allowance_s`` limits the time in ``Pipeline.fit``; ``None`` means no limit.

        Invalid input raises ``ModelError`` before anything is sent. ``WorkerError`` means that the fit never started.
        Every other end is a ``WorkerFit``. The process survives a completed fit and an exception in the fit. After anything
        else ``alive`` is false and ``start`` is needed before the next fit."""
        if allowance_s is not None and not (type(allowance_s) in (int, float) and 0 < allowance_s < math.inf):
            raise ValueError(f"allowance_s must be None or a finite number > 0, got {allowance_s!r}")
        if self._process is None:
            raise WorkerError("not_started", "there is no worker")
        spec, rows = job.spec, job.rows
        _require_int("version", job.version, 1)
        _require_int("delay", job.delay, 0)
        _check_rows(rows)
        expected = {"training_sha256": _fingerprint(spec, make_pipeline(spec), rows, self._stream_id, job.delay),
                    "train_mean": _train_mean(rows.y)}
        self._jobs += 1
        number = f"{self._token}-{self._jobs}"
        message = _pack({"type": "fit", "job": number, "family": spec.family, "params": dict(spec.params),
                         "seed": spec.seed, "stream_id": self._stream_id, "delay": job.delay, "version": job.version},
                        rows.origin_idx.astype("<i8").tobytes(), rows.X.astype("<f8").tobytes(order="C"),
                        rows.y.astype("<f8").tobytes())
        self._slots[_START] = self._slots[_END] = math.nan
        t = {"t_submit": time.perf_counter(), "t_detected": None, "t_request": None, "t_stopped": None}
        try:
            self._send(message)
            self._wait_for_start(t["t_submit"])
        except WorkerError:
            self.close()
            raise
        limit = UNLIMITED_FIT_GUARD_S if allowance_s is None else float(allowance_s)
        ended = self._wait_for_end(self._slots[_START] + limit)
        if not ended:                                       # deadline passed, and the fit is still running
            t["t_detected"] = t["t_request"] = time.perf_counter()
            t["t_stopped"] = self._discard()
            if allowance_s is None:
                raise WorkerError("unlimited_fit_guard", f"a fit without a limit was stopped after {limit} s")
            kind = ENDED_AT_DEADLINE if self._reached(_END) else STOPPED
            return self._result(TIMEOUT, None, "stopped at the deadline", allowance_s, t, kind)
        answer, problem = self._answer()
        if answer is None:                                  # the process ended, or it did not answer in time
            t["t_detected"] = time.perf_counter()
            t["t_stopped"] = self._discard()
            result = self._result(LOST_ANSWER if self._reached(_END) else FIT_CRASH, None, problem, allowance_s, t)
        else:
            outcome, model, error = self._check_answer(answer, number, job, expected)
            if outcome == INVALID_ANSWER:
                t["t_stopped"] = self._discard()
            if not self._reached(_END):                     # an answer without the end of its fit is no answer
                if t["t_stopped"] is None:
                    t["t_stopped"] = self._discard()
                outcome, model, error = INVALID_ANSWER, None, "an answer came, but the end of the fit was never noted"
            result = self._result(outcome, model, error, allowance_s, t)
        if allowance_s is not None and result.fit_s > allowance_s:
            if result.t_end is not None:                    # its own time decides, whatever arrived
                return self._result(TIMEOUT, None, "the fit ended after its allowance", allowance_s, t, FINISHED_LATE)
        return result

    def _reached(self, slot: int) -> bool:
        return not math.isnan(self._slots[slot])

    def _discard(self) -> float:
        """End this process for good and return when that was confirmed."""
        process, conn = self._process, self._conn
        self._process = self._conn = None
        try:
            stopped = self._terminate(process)
            process.close()
        finally:
            conn.close()
        return stopped

    def _wait_for_start(self, since: float) -> None:
        while not self._reached(_START):
            ready = connection.wait([self._conn, self._process.sentinel], _POLL_S)
            if self._reached(_START):
                return
            if self._process.sentinel in ready or self._conn in ready:
                raise WorkerError("lost_before_fit", "the worker ended, or refused the job, before the fit started")
            if time.perf_counter() - since > self._guard_s:
                raise WorkerError("hang_before_fit", f"the fit did not start within {self._guard_s} s")

    def _wait_for_end(self, deadline: float) -> bool:
        """True if there is something to read or the fit has ended; False if the deadline passed during the fit."""
        while True:
            left = max(0.0, deadline - time.perf_counter())
            if connection.wait([self._conn, self._process.sentinel], min(left, _LOOK_S)) or self._reached(_END):
                return True                                 # an ended fit has the guard time to answer, not the rest
            if time.perf_counter() >= deadline:
                return self._reached(_END)

    def _answer(self) -> tuple[bytes | None, str | None]:
        try:
            if self._conn.poll(self._guard_s):
                return self._conn.recv_bytes(), None
            return None, f"no answer within {self._guard_s} s after the fit"
        except (EOFError, OSError):
            return None, "the worker process ended"

    def _check_answer(self, message: bytes, number: str, job: FitJob, expected: dict):
        """``(outcome, model, error)``. A model is built only from an answer that agrees with the job in every point."""
        spec = job.spec
        try:
            header, blobs = _unpack(message)
            for name, value in {"type": "answer", "job": number, "family": spec.family, "version": job.version,
                                "source_sha256": code_identity()["source_sha256"]}.items():
                if header.get(name) != value:
                    return INVALID_ANSWER, None, f"{name} does not match the job"
            if header.get("ok") is False and not blobs:
                return FIT_EXCEPTION, None, str(header["error"])
            if header.get("ok") is not True or len(blobs) != 1:
                return INVALID_ANSWER, None, "unexpected structure"
            for name, value in expected.items():
                if header.get(name) != value:
                    return INVALID_ANSWER, None, f"{name} does not match the training rows"
            pipeline = pickle.loads(blobs[0])
            wanted = make_pipeline(spec)
            if type(pipeline) is not Pipeline or [(n, type(s), s.get_params()) for n, s in pipeline.steps] != \
                    [(n, type(s), s.get_params()) for n, s in wanted.steps]:
                return INVALID_ANSWER, None, "the pipeline is not the one that was asked for"
            if not np.isfinite(pipeline.predict(np.zeros((1, len(FEATURES))))).all():
                return INVALID_ANSWER, None, "the pipeline gives no finite forecast"
        except Exception as e:                              # whatever a damaged answer raises, it is not accepted
            return INVALID_ANSWER, None, f"{type(e).__name__}: {e}"[:2000]
        return COMPLETED, FittedModel(
            spec=spec, stream_id=self._stream_id, delay=job.delay, version=job.version, n_rows=len(job.rows.y),
            first_origin=int(job.rows.origin_idx[0]), last_origin=int(job.rows.origin_idx[-1]),
            training_sha256=expected["training_sha256"], train_mean=expected["train_mean"], _pipeline=pipeline), None

    def _result(self, outcome, model, error, allowance_s, t, timeout_kind=None) -> WorkerFit:
        start = self._slots[_START]
        end = self._slots[_END] if self._reached(_END) else None
        now = time.perf_counter()
        last = t["t_stopped"] if end is None else end
        if last is None or not t["t_submit"] <= start <= last <= now:
            if self._process is not None:
                self.close()
            raise WorkerError("implausible_times", f"submit {t['t_submit']}, start {start}, end {end}, now {now}")
        return WorkerFit(outcome, model, error, None if allowance_s is None else float(allowance_s), t_start=start,
                         t_end=end, t_recorded=now, timeout_kind=timeout_kind, **t)
