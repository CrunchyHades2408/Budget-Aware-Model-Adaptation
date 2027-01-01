"""Budget manager with limits (Phase 4 M4c; D-05 to D-07, A-87, A-106 to A-108). Same six methods as ``protocol``.

One manager holds the budget of one stream in one run. It alone decides about admission, charged time and the number of
deployments, and it owns the worker process that fits. It never judges a forecast: a completed candidate that nobody
registers at its own session simply lapses. Its time stays charged, and it costs no deployment.

* **Estimate.** ``1.25 * max(initial fit, tau_ref)`` until a candidate fit has completed, then ``1.25 *`` the largest of the
  last five charged candidate fits. ``state().next_cost_s`` shows it. What a caller passes to ``admit`` is recorded; it
  never replaces the manager's own value.
* **Admission.** At least one deployment is left and the remaining time is at least the estimate.
* **Allowance.** All of the remaining time. A longer fit is stopped, charged for what it used, and discarded.
* **Limits that hold exactly:** never more than K deployments, no fit without admission, no model that broke its allowance.
  **Not exact:** the charged time can exceed B by the overrun of one stopped fit, which is recorded.

Order of calls: as in ``permissive``. ``close`` ends the worker; use the manager as a context manager.
"""
from __future__ import annotations

import math
import time
from collections.abc import Callable

from ..models.forecaster import _fingerprint, make_pipeline
from . import worker as W
from .profiles import HISTORY, SAFETY_FACTOR, ResolvedBudget
from .protocol import (ADMISSION_GRANTED, CANDIDATE, COMPLETED, DEPLOYMENT_REGISTERED, FAILED, FIT_COMPLETED, FIT_FAILED,
                       FIT_STARTED, INITIAL, Admission, BudgetError, FitJob, InitialFit)
from .records import (ADMISSION_BLOCKED, COUNT_EXHAUSTED, FIT_TIMED_OUT, TIME_INSUFFICIENT, WORKER_STARTED, Attempt,
                      CandidateFit, EnforcedEvent, EnforcedState, Start)

# What the decision log calls a fit that gave no model.
FAILURE_CODES = {W.FIT_EXCEPTION: "R_FIT_FAILED", W.TIMEOUT: "R_FIT_TIMEOUT", W.FIT_CRASH: "R_WORKER_CRASH",
                 W.LOST_ANSWER: "R_WORKER_CRASH", W.INVALID_ANSWER: "R_INVALID_ANSWER"}

MakeWorker = Callable[[FitJob, str], W.FitWorker]


class EnforcingBudgetManager:
    def __init__(self, stream_id: str, budget: ResolvedBudget, *, make_worker: MakeWorker = W.FitWorker):
        if not isinstance(stream_id, str) or not stream_id:
            raise BudgetError("stream_id must be a non-empty string")
        if not isinstance(budget, ResolvedBudget):
            raise BudgetError(f"budget must be a ResolvedBudget, got {type(budget).__name__}")
        self.budget = budget
        self._stream_id, self._make_worker, self._worker = stream_id, make_worker, None
        self._events: list[EnforcedEvent] = []
        self._starts: list[Start] = []
        self._attempts: list[Attempt] = []
        self._initial: InitialFit | None = None
        self._initial_fit: W.WorkerFit | None = None
        self._deployed = self._blocked_count = self._blocked_time = 0
        self._charged_s = 0.0
        self._version: int | None = None                    # deployed version
        self._admitted: tuple[int, float] | None = None     # (session, estimate) of an admission that is not used yet
        self._candidate: tuple[int, int] | None = None      # (session, version) of a completed candidate

    def __enter__(self) -> "EnforcingBudgetManager":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        """End the worker. The records stay readable."""
        if self._worker is not None:
            self._worker.close()

    # ------------------------------------------------------------------ records for storage and replay
    @property
    def starts(self) -> tuple[Start, ...]:
        return tuple(self._starts)

    @property
    def initial_fit(self) -> W.WorkerFit | None:
        return self._initial_fit

    @property
    def attempts(self) -> tuple[Attempt, ...]:
        return tuple(self._attempts)

    # ------------------------------------------------------------------ checks and log
    def _check(self, stream_id: str, origin_idx: int | None = None) -> None:
        if stream_id != self._stream_id:
            raise BudgetError(f"this budget belongs to {self._stream_id!r}, not {stream_id!r}")
        if origin_idx is None:
            return
        if type(origin_idx) is not int or origin_idx < 0:
            raise BudgetError(f"origin_idx must be an int >= 0, got {origin_idx!r}")
        if self._events and origin_idx < self._events[-1].origin_idx:
            raise BudgetError(f"session {origin_idx} is before the last event ({self._events[-1].origin_idx})")

    def _log(self, origin_idx: int, event: str, at_s: float, **values) -> None:
        self._events.append(EnforcedEvent(self._stream_id, origin_idx, event, at_s, n_deployed_after=self._deployed,
                                          charged_after_s=self._charged_s, **values))

    # ------------------------------------------------------------------ the two limits
    @property
    def _remaining_s(self) -> float:
        return max(0.0, self.budget.max_charged_seconds - self._charged_s)

    def _estimate(self) -> float | None:
        if self._initial is None or self._initial.status != COMPLETED:
            return None
        if any(a.reason_code is None for a in self._attempts):
            return SAFETY_FACTOR * max(a.fit.fit_s for a in self._attempts[-HISTORY:])
        return SAFETY_FACTOR * max(self._initial.pipeline_fit_s, self.budget.tau_ref_s)

    def _start_worker(self, origin_idx: int) -> None:
        record = self._worker.start()
        self._starts.append(Start(origin_idx, record))
        self._log(origin_idx, WORKER_STARTED, time.perf_counter(), wall_s=record.startup_s + record.warm_up_total_s,
                  pipeline_fit_s=record.warm_up_fit_s, charged_s=0.0)

    # ------------------------------------------------------------------ interface
    def run_initial_fit(self, stream_id: str, origin_idx: int, job: FitJob) -> CandidateFit:
        """Start the worker, with one warm-up fit, and make the one fit before the stream starts. Nothing is charged."""
        self._check(stream_id, origin_idx)
        if self._initial is not None or self._worker is not None:
            raise BudgetError(f"{stream_id!r} already had its initial fit")
        if not isinstance(job, FitJob) or job.version != 1:
            raise BudgetError("the initial model needs a FitJob with version 1")
        self._worker = self._make_worker(job, stream_id)
        self._start_worker(origin_idx)
        fit = self._worker.fit(job, None)
        self._initial_fit = fit
        ok = fit.outcome == W.COMPLETED
        wall_s = fit.before_s + fit.fit_s + fit.after_s
        self._log(origin_idx, FIT_STARTED, fit.t_start, fit_kind=INITIAL, version=1)
        self._log(origin_idx, FIT_COMPLETED if ok else FIT_FAILED, fit.t_recorded, fit_kind=INITIAL, version=1,
                  pipeline_fit_s=fit.fit_s, wall_s=wall_s, charged_s=0.0, charge_basis=fit.basis,
                  reason=None if ok else FAILURE_CODES[fit.outcome])
        self._initial = InitialFit(COMPLETED if ok else FAILED, origin_idx, fit.model.model_version if ok else None, fit.fit_s,
                                   wall_s)
        self._version = 1 if ok else None
        return self._result(fit, 0.0, wall_s)

    def _result(self, fit: W.WorkerFit, charged_s: float, wall_s: float) -> CandidateFit:
        ok = fit.outcome == W.COMPLETED
        return CandidateFit(status=COMPLETED if ok else FAILED, model=fit.model if ok else None,
                            error=None if ok else RuntimeError(f"{fit.outcome}: {fit.error}"), pipeline_fit_s=fit.fit_s,
                            wall_s=wall_s, charged_s=charged_s, reason_code=None if ok else FAILURE_CODES[fit.outcome],
                            outcome=fit.outcome)

    def admit(self, stream_id: str, origin_idx: int, est_cost_s: float | None) -> Admission:
        """Granted only if a deployment is left and the remaining time covers the manager's own estimate."""
        self._check(stream_id, origin_idx)
        if est_cost_s is not None and not (type(est_cost_s) in (int, float) and math.isfinite(est_cost_s) and est_cost_s >= 0):
            raise BudgetError(f"est_cost_s must be None or a finite number of seconds >= 0, got {est_cost_s!r}")
        if self._version is None:
            raise BudgetError("no candidate can be admitted before a completed initial fit")
        own = self._estimate()
        if own is None or not math.isfinite(own) or own <= 0:
            raise BudgetError(f"no valid cost estimate: {own!r}")
        self._admitted = self._candidate = None             # an unused admission or an unregistered candidate lapses
        reason = (COUNT_EXHAUSTED if self._deployed >= self.budget.max_deployments
                  else TIME_INSUFFICIENT if self._remaining_s < own else None)
        if reason is None:
            self._admitted = origin_idx, own
        self._blocked_count += reason == COUNT_EXHAUSTED
        self._blocked_time += reason == TIME_INSUFFICIENT
        self._log(origin_idx, ADMISSION_GRANTED if reason is None else ADMISSION_BLOCKED, time.perf_counter(), est_cost_s=own,
                  supplied_cost_s=None if est_cost_s is None else float(est_cost_s), reason=reason)
        return Admission(reason is None, reason)

    def run_fit(self, stream_id: str, origin_idx: int, job: FitJob, deadline_s: float) -> CandidateFit:
        """Fit one admitted candidate in the worker. ``deadline_s`` must be the remaining time, which is its allowance."""
        self._check(stream_id, origin_idx)
        if self._admitted is None or self._admitted[0] != origin_idx:
            raise BudgetError(f"no admission for a fit at session {origin_idx}")
        if not isinstance(job, FitJob) or job.version != self._version + 1:
            raise BudgetError(f"a candidate needs a FitJob with version {self._version + 1}")
        allowance_s = self._remaining_s
        if type(deadline_s) not in (int, float) or deadline_s != allowance_s:
            raise BudgetError(f"the deadline must be the remaining time {allowance_s!r}, got {deadline_s!r}")
        estimate, self._admitted = self._admitted[1], None
        fresh = not self._worker.alive
        if fresh:                                           # only now: another candidate has been admitted
            self._worker.close()
            try:
                self._start_worker(origin_idx)
            except W.WorkerError as e:
                raise W.WorkerError("restart_failed", str(e)) from e
        index, left = len(self._attempts) + 1, self.budget.max_deployments - self._deployed
        sha = _fingerprint(job.spec, make_pipeline(job.spec), job.rows, stream_id, job.delay)
        fit = self._worker.fit(job, allowance_s)
        about = {"fit_kind": CANDIDATE, "version": job.version, "deadline_s": allowance_s, "attempt_idx": index}
        self._log(origin_idx, FIT_STARTED, fit.t_start, **about)
        self._charged_s += fit.fit_s
        code = None if fit.outcome == W.COMPLETED else FAILURE_CODES[fit.outcome]
        self._attempts.append(Attempt(index, origin_idx, job.version, estimate, left, allowance_s, fresh, sha, fit, code,
                                      self._remaining_s))
        wall_s = fit.before_s + fit.fit_s + fit.after_s
        event = FIT_COMPLETED if code is None else FIT_TIMED_OUT if fit.outcome == W.TIMEOUT else FIT_FAILED
        self._log(origin_idx, event, fit.t_recorded, **about, pipeline_fit_s=fit.fit_s, wall_s=wall_s, charged_s=fit.fit_s,
                  charge_basis=fit.basis, overrun_s=fit.overrun_s, uncertainty_s=fit.uncertainty_s, reason=code)
        self._candidate = (origin_idx, job.version) if code is None else None
        return self._result(fit, fit.fit_s, wall_s)

    def register_deployment(self, stream_id: str, origin_idx: int, new_version: int) -> None:
        """Count the deployment of the candidate that was completed at this session."""
        self._check(stream_id, origin_idx)
        if self._candidate != (origin_idx, new_version):
            raise BudgetError(f"version {new_version!r} is not a completed candidate of session {origin_idx}")
        if self._deployed >= self.budget.max_deployments:
            raise BudgetError("no deployment is left")
        self._version, self._candidate = new_version, None
        self._deployed += 1
        self._log(origin_idx, DEPLOYMENT_REGISTERED, time.perf_counter(), version=new_version,
                  attempt_idx=self._attempts[-1].index)

    def state(self, stream_id: str) -> EnforcedState:
        self._check(stream_id)
        b, n = self.budget, len(self._attempts)
        completed = sum(a.reason_code is None for a in self._attempts)
        return EnforcedState(
            stream_id=stream_id, max_deployments=b.max_deployments, max_charged_seconds=b.max_charged_seconds,
            initial_fit=self._initial, n_attempts=n, n_completed=completed, n_failed=n - completed, n_deployed=self._deployed,
            n_blocked_count=self._blocked_count, n_blocked_time=self._blocked_time, charged_s=self._charged_s, label=b.label,
            next_cost_s=self._estimate(), remaining_deployments=b.max_deployments - self._deployed,
            remaining_s=self._remaining_s, overrun_s=math.fsum(a.fit.overrun_s for a in self._attempts),
            n_timeouts=sum(a.fit.outcome == W.TIMEOUT for a in self._attempts))

    def events(self, stream_id: str) -> tuple[EnforcedEvent, ...]:
        self._check(stream_id)
        return tuple(self._events)
