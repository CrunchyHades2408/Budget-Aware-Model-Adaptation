"""A worker with artificial times for the tests of the budget. Models are real and fitted in this process; the seconds are not.

Times are sums of powers of two, so that every difference and sum in the accounting is exact.
"""
from __future__ import annotations

from collections.abc import Callable

from budget_adaptation.budget import worker as W
from budget_adaptation.budget.enforcing import EnforcingBudgetManager
from budget_adaptation.budget.profiles import ResolvedBudget
from budget_adaptation.models import fit_model

SHA = "a" * 64
BEFORE, AFTER, STOP_LATENCY = 0.0625, 0.125, 0.03125
INITIAL_S, CANDIDATE_S = 1.0, 1.0


def budget(k: int = 3, b: float = 8.0, tau: float = 1.0, label: str = "customtest", length: int = 100) -> ResolvedBudget:
    return ResolvedBudget("custom", label, k, float(b), length, None, None, float(tau), SHA)


class ScriptedWorker:
    """``seconds(n, job)`` gives the fit time of candidate ``n`` (1, 2, …), or the name of a failure of ``budget.worker``;
    ``finished_late`` is a fit that ends by itself a quarter of a second after its allowance."""
    alive = False

    def __init__(self, warm_up, stream_id, seconds: Callable | None = None, initial_s: float = INITIAL_S):
        self.stream_id, self.seconds, self.initial_s = stream_id, seconds or (lambda n, job: CANDIDATE_S), initial_s
        self.now, self.n, self.n_starts, self.jobs, self.closed = 1024.0, 0, 0, [], False

    def start(self) -> W.WorkerStart:
        assert not self.alive
        self.alive, self.n_starts = True, self.n_starts + 1
        return W.WorkerStart(1000 + self.n_starts, 2.0, 0.5, 0.75, 0.001)

    def close(self) -> None:
        self.alive, self.closed = False, True

    def fit(self, job, allowance_s) -> W.WorkerFit:
        assert self.alive, "the manager must start a worker first"
        self.jobs.append((job, allowance_s))
        submit = self.now
        start = submit + BEFORE
        t = {"allowance_s": None if allowance_s is None else float(allowance_s), "t_submit": submit, "t_start": start, "t_detected": None,
             "t_request": None, "t_stopped": None, "t_end": None}
        if allowance_s is None:
            what = self.initial_s
        else:
            self.n += 1
            what = self.seconds(self.n, job)
        outcome, model, error, kind = W.COMPLETED, None, None, None
        if what == W.FINISHED_LATE:
            outcome, error, kind = W.TIMEOUT, "the fit ended after its allowance", W.FINISHED_LATE
            t["t_end"] = start + allowance_s + 0.25
        elif type(what) is str:
            outcome, error = what, "made up"
            if what == W.FIT_CRASH:
                t |= {"t_detected": start + 0.5, "t_stopped": start + 0.5}
            else:
                t["t_end"] = start + 0.5
            self.alive = what == W.FIT_EXCEPTION
        elif allowance_s is not None and what > allowance_s:
            outcome, error, kind, self.alive = W.TIMEOUT, "stopped at the deadline", W.STOPPED, False
            t |= {"t_detected": start + allowance_s, "t_request": start + allowance_s,
                  "t_stopped": start + allowance_s + STOP_LATENCY}
        else:
            t["t_end"] = start + what
            model = fit_model(job.spec, job.rows, stream_id=self.stream_id, delay=job.delay, version=job.version)
        self.now = (t["t_end"] or t["t_stopped"]) + AFTER
        return W.WorkerFit(outcome, model, error, t_recorded=self.now, timeout_kind=kind, **t)


def manager(stream_id: str = "s", b: ResolvedBudget | None = None, seconds: Callable | None = None, **k) -> EnforcingBudgetManager:
    return EnforcingBudgetManager(stream_id, b or budget(), make_worker=lambda job, sid: ScriptedWorker(job, sid, seconds, **k))
