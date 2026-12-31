"""Faulty workers for the tests of ``budget/worker.py``. Each one is the real worker with one thing broken.

A child process imports this module by name, so the functions must be at module level. The first job of a worker is its
warm-up; the faults start with the second job (``SECOND``), except where the name says otherwise.
"""
from __future__ import annotations

import os
import pickle
import sys
import time

import threadpoolctl
from sklearn.pipeline import Pipeline

from budget_adaptation.budget import worker

SECOND = 2
_REAL_FIT, _REAL_ANSWER = Pipeline.fit, worker._fit


def _break_fit(replacement, first=SECOND):
    calls = [0]

    def fit(self, X, y=None):
        calls[0] += 1
        return _REAL_FIT(self, X, y) if calls[0] < first else replacement(self, X, y)
    Pipeline.fit = fit


def _break_answer(change):
    calls = [0]

    def answer(header, blobs, slots):
        calls[0] += 1
        if calls[0] < SECOND:
            return _REAL_ANSWER(header, blobs, slots)
        return change(header, blobs, slots)
    worker._fit = answer


def _raise(self, X, y):
    raise FloatingPointError("the fit broke down")


def _sleep_then_fit(self, X, y):
    time.sleep(0.3)
    return _REAL_FIT(self, X, y)


def _needs_one_thread(self, X, y):
    pools = {p["filepath"]: p["num_threads"] for p in threadpoolctl.threadpool_info()}
    if not pools or set(pools.values()) != {1}:
        raise RuntimeError(f"more than one thread: {pools}")
    return _REAL_FIT(self, X, y)


_WRITES: list[str] = []


def _note_writes(event, args):
    if event == "open":
        _, mode, flags = args
        if any(c in (mode or "") for c in "wax+") or (flags or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND):
            _WRITES.append(str(args[0]))
    elif event in ("os.mkdir", "os.rename", "os.remove", "os.rmdir", "os.link", "os.symlink", "os.truncate", "subprocess.Popen"):
        _WRITES.append(f"{event} {args[0]}")


def _report_writes(header, blobs, slots):
    """The real answer, or an error that names every file that was opened for writing or changed since the start."""
    message = _REAL_ANSWER(header, blobs, slots)
    if not _WRITES:
        return message
    fields, _ = worker._unpack(message)
    return worker._pack({**fields, "ok": False, "error": f"writes: {_WRITES}"})


def _edit(**changes):
    def change(header, blobs, slots):
        fields, content = worker._unpack(_REAL_ANSWER(header, blobs, slots))
        return worker._pack({**fields, **changes}, *content)
    return change


def _flip_last_byte(header, blobs, slots):
    message = bytearray(_REAL_ANSWER(header, blobs, slots))
    message[-1] ^= 1
    return bytes(message)


def _cut(header, blobs, slots):
    return _REAL_ANSWER(header, blobs, slots)[:-20]


def _other_pipeline(header, blobs, slots):
    """A valid model with the right name, but with other parameters than the job asked for."""
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import StandardScaler
    fields, content = worker._unpack(_REAL_ANSWER(header, blobs, slots))
    other = Pipeline([("scale", StandardScaler()), ("model", Ridge(alpha=77.0))])
    _REAL_FIT(other, [[float(i + j) for j in range(18)] for i in range(5)], [0.0, 1.0, 2.0, 1.0, 0.0])
    return worker._pack(fields, pickle.dumps(other))


def _unnoted(header, blobs, slots):
    """An answer of an earlier fit: the end of this fit is never noted."""
    message = _REAL_ANSWER(header, blobs, [0.0] * 2)
    slots[worker._START] = time.perf_counter()
    return message


def _late(header, blobs, slots):
    message = _REAL_ANSWER(header, blobs, slots)
    time.sleep(60)
    return message


def _die(header, blobs, slots):
    _REAL_ANSWER(header, blobs, slots)
    os._exit(9)


def _exit_before_fit(header, blobs, slots):
    os._exit(7)


def _hang(header, blobs, slots):
    time.sleep(60)


ANSWERS = {
    "wrong_job": _edit(job="0-1"), "wrong_family": _edit(family="linear"), "wrong_version": _edit(version=99),
    "wrong_rows": _edit(training_sha256="0" * 64), "wrong_mean": _edit(train_mean=0.5),
    "wrong_code": _edit(source_sha256="0" * 64), "wrong_type": _edit(type="hello"), "no_status": _edit(ok=None),
    "damaged": _flip_last_byte, "cut": _cut, "other_pipeline": _other_pipeline, "unnoted_end": _unnoted,
}
FITS = {"fit_raises": _raise, "crash_in_fit": lambda self, X, y: os._exit(3), "slow_fit": _sleep_then_fit,
        "needs_one_thread": _needs_one_thread}
AROUND = {"late_answer": _late, "crash_after_fit": _die, "crash_before_fit": _exit_before_fit, "hang_before_fit": _hang}


def _run(name, conn, slots, token):
    if name in FITS:
        _break_fit(FITS[name])
    elif name in {**ANSWERS, **AROUND}:
        _break_answer({**ANSWERS, **AROUND}[name])
    elif name == "crash_in_third_fit":
        _break_fit(FITS["crash_in_fit"], first=3)
    elif name == "writes_are_errors":
        sys.addaudithook(_note_writes)
        _break_answer(_report_writes)
    elif name == "warm_up_fails":
        Pipeline.fit = _raise
    elif name == "other_code":
        real = worker.code_identity()
        worker.code_identity = lambda: {**real, "source_sha256": "0" * 64}
    elif name == "other_checkout":
        real = worker.code_identity()
        worker.code_identity = lambda: {**real, "package_dir": "/somewhere/else"}
    elif name == "other_clock":
        clock = time.perf_counter
        worker.time = type("Clock", (), {"perf_counter": staticmethod(lambda: clock() + 5.0)})
    elif name == "silent_start":
        time.sleep(60)
    elif name == "crash_at_start":
        os._exit(5)
    elif name == "deaf":                                    # ready, but never reads its job
        real_recv, seen = conn.recv_bytes, [0]

        class Deaf:
            send_bytes = conn.send_bytes

            def recv_bytes(self):
                seen[0] += 1
                if seen[0] > 6:                             # five clock checks and the warm-up
                    time.sleep(60)
                return real_recv()
        conn = Deaf()
    else:
        raise ValueError(name)
    worker.worker_main(conn, slots, token)


class Fault:
    """Picklable target of the child process."""

    def __init__(self, name):
        self.name = name

    def __call__(self, conn, slots, token):
        _run(self.name, conn, slots, token)
