"""Budget manager without limits (Phase 3 M3d; A-04, A-43): admits every request, measures and records everything.

One manager holds the budget of one stream in one run; a call for any other stream is refused. Fits run in this
process. ``deadline_s`` is recorded and not enforced.

Order of calls: one ``run_initial_fit``; then, per candidate, ``admit`` -> ``run_fit`` -> ``register_deployment``. A
candidate has the deployed version + 1 (A-86), needs an admission at its own session, and can be deployed only if its
fit completed.
"""
from __future__ import annotations

import math
import time

from ..models.forecaster import ModelError, fit_model
from .protocol import (ADMISSION_GRANTED, CANDIDATE, COMPLETED, DEPLOYMENT_REGISTERED, FAILED, FIT_COMPLETED,
                       FIT_FAILED, FIT_STARTED, INITIAL, Admission, BudgetError, BudgetEvent, BudgetState, FitJob,
                       FitResult, InitialFit)


class _Timer:
    """Measures the ``pipeline_fit`` interval. ``start`` stays None if the fit never started."""
    start: float | None = None
    end: float | None = None

    def __enter__(self) -> None:
        self.start = time.perf_counter()

    def __exit__(self, *exc) -> None:
        self.end = time.perf_counter()


def _seconds(name: str, value: object, *, unlimited: bool = False) -> float:
    if type(value) not in (int, float) or math.isnan(value) or value < 0 or (math.isinf(value) and not unlimited):
        raise BudgetError(f"{name} must be a number of seconds >= 0, got {value!r}")
    return float(value)


class PermissiveBudgetManager:
    def __init__(self, stream_id: str):
        if not isinstance(stream_id, str) or not stream_id:
            raise BudgetError("stream_id must be a non-empty string")
        self._stream_id = stream_id
        self._events: list[BudgetEvent] = []
        self._initial: InitialFit | None = None
        self._attempts = self._completed = self._failed = self._deployed = 0
        self._charged_s = 0.0
        self._version: int | None = None                    # deployed version
        self._admitted_at: int | None = None                # session of an admission that is not used yet
        self._candidate: int | None = None                  # completed candidate that is not deployed yet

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
        self._events.append(BudgetEvent(self._stream_id, origin_idx, event, at_s, n_deployed_after=self._deployed,
                                        charged_after_s=self._charged_s, **values))

    def _fit(self, origin_idx: int, job: FitJob, kind: str, deadline_s: float | None) -> FitResult:
        if not isinstance(job, FitJob):
            raise BudgetError(f"job must be a FitJob, got {type(job).__name__}")
        timer, model, error, start = _Timer(), None, None, time.perf_counter()
        try:
            model = fit_model(job.spec, job.rows, stream_id=self._stream_id, delay=job.delay, version=job.version,
                              fit_timer=timer)
        except ModelError as e:
            if timer.start is None:                         # refused input: no fit was started
                raise
            error = e
        wall_s, fit_s = time.perf_counter() - start, timer.end - timer.start
        charged_s = fit_s if kind == CANDIDATE else 0.0
        self._log(origin_idx, FIT_STARTED, timer.start, fit_kind=kind, version=job.version, deadline_s=deadline_s)
        if kind == CANDIDATE:
            self._attempts += 1
            self._completed += error is None
            self._failed += error is not None
            self._charged_s += charged_s
        self._log(origin_idx, FIT_COMPLETED if error is None else FIT_FAILED, timer.end, fit_kind=kind,
                  version=job.version, deadline_s=deadline_s, pipeline_fit_s=fit_s, wall_s=wall_s, charged_s=charged_s)
        return FitResult(status=COMPLETED if error is None else FAILED, model=model, error=error,
                         pipeline_fit_s=fit_s, wall_s=wall_s, charged_s=charged_s)

    # ------------------------------------------------------------------ interface
    def run_initial_fit(self, stream_id: str, origin_idx: int, job: FitJob) -> FitResult:
        """The one fit before the stream starts: recorded, not charged."""
        self._check(stream_id, origin_idx)
        if self._initial is not None:
            raise BudgetError(f"{stream_id!r} already had its initial fit")
        if isinstance(job, FitJob) and job.version != 1:
            raise BudgetError(f"the initial model must have version 1, got {job.version!r}")
        result = self._fit(origin_idx, job, INITIAL, None)
        self._initial = InitialFit(result.status, origin_idx, result.model.model_version if result.model else None,
                                   result.pipeline_fit_s, result.wall_s)
        self._version = job.version if result.model else None
        return result

    def admit(self, stream_id: str, origin_idx: int, est_cost_s: float | None) -> Admission:
        """Always granted. ``None`` means that no estimate is available, and is recorded as such."""
        self._check(stream_id, origin_idx)
        if est_cost_s is not None:
            est_cost_s = _seconds("est_cost_s", est_cost_s)
        if self._version is None:
            raise BudgetError("no candidate can be admitted before a completed initial fit")
        self._admitted_at = origin_idx
        self._log(origin_idx, ADMISSION_GRANTED, time.perf_counter(), est_cost_s=est_cost_s)
        return Admission(True, None)

    def run_fit(self, stream_id: str, origin_idx: int, job: FitJob, deadline_s: float) -> FitResult:
        """Fit one candidate. The time in ``Pipeline.fit`` is charged, also if the fit fails."""
        self._check(stream_id, origin_idx)
        deadline_s = _seconds("deadline_s", deadline_s, unlimited=True)
        if self._admitted_at != origin_idx:
            raise BudgetError(f"no admission for a fit at session {origin_idx}")
        if isinstance(job, FitJob) and job.version != self._version + 1:
            raise BudgetError(f"a candidate must have version {self._version + 1}, got {job.version!r}")
        result = self._fit(origin_idx, job, CANDIDATE, deadline_s)
        self._admitted_at = None
        self._candidate = job.version if result.model else None
        return result

    def register_deployment(self, stream_id: str, origin_idx: int, new_version: int) -> None:
        """Count the deployment of the last completed candidate."""
        self._check(stream_id, origin_idx)
        if self._candidate is None or new_version != self._candidate:
            raise BudgetError(f"version {new_version!r} is not a completed candidate waiting for deployment")
        self._version, self._candidate = new_version, None
        self._deployed += 1
        self._log(origin_idx, DEPLOYMENT_REGISTERED, time.perf_counter(), version=new_version)

    def state(self, stream_id: str) -> BudgetState:
        self._check(stream_id)
        return BudgetState(stream_id=stream_id, max_deployments=None, max_charged_seconds=None,
                           initial_fit=self._initial, n_attempts=self._attempts, n_completed=self._completed,
                           n_failed=self._failed, n_deployed=self._deployed, n_blocked_count=0, n_blocked_time=0,
                           charged_s=self._charged_s)

    def events(self, stream_id: str) -> tuple[BudgetEvent, ...]:
        self._check(stream_id)
        return tuple(self._events)
