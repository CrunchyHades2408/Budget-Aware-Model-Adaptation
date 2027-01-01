"""Records of a manager with limits (Phase 4 M4c; A-107, A-108, A-112). They extend those of ``protocol``, which is unchanged.

Code that knows only the Phase 3 records can use these as such. ``next_cost_s`` is how the estimate reaches ``admit``
without a seventh method: the update step passes it on if the state has it, and the manager checks it.
"""
from __future__ import annotations

from dataclasses import dataclass

from .protocol import BudgetEvent, BudgetState, FitResult
from .worker import WorkerFit, WorkerStart

# Further audit events (BUDGET_MANAGER_DESIGN §8).
ADMISSION_BLOCKED, FIT_TIMED_OUT, WORKER_STARTED = "ADMISSION_BLOCKED", "FIT_TIMED_OUT", "WORKER_STARTED"
COUNT_EXHAUSTED, TIME_INSUFFICIENT = "R_BUDGET_COUNT_EXHAUSTED", "R_BUDGET_TIME_INSUFFICIENT"


@dataclass(frozen=True)
class EnforcedState(BudgetState):
    label: str = ""                                         # profile, or custom<label>
    next_cost_s: float | None = None                        # estimate for the next candidate; None before the initial fit
    remaining_deployments: int = 0
    remaining_s: float = 0.0                                # max(0, B - C)
    overrun_s: float = 0.0                                  # sum over the attempts; part of ``charged_s``
    n_timeouts: int = 0                                     # part of ``n_failed``


@dataclass(frozen=True, eq=False)
class CandidateFit(FitResult):
    """``status`` is ``failed`` for everything that gave no model; ``reason_code`` says what it was."""
    reason_code: str | None = None                          # None if completed
    outcome: str = ""                                       # of ``budget.worker``


@dataclass(frozen=True)
class EnforcedEvent(BudgetEvent):
    reason: str | None = None                               # blocked: the binding limit; failed fit: its reason code
    attempt_idx: int | None = None
    supplied_cost_s: float | None = None                    # what the caller of ``admit`` passed, if anything
    charge_basis: str | None = None
    overrun_s: float | None = None
    uncertainty_s: float | None = None


@dataclass(frozen=True, eq=False)
class Start:
    """One worker start and the session at which it was needed."""
    origin_idx: int
    record: WorkerStart


@dataclass(frozen=True, eq=False)
class Attempt:
    """One candidate fit that had started. ``index`` is never reused, unlike the version of a rejected candidate."""
    index: int                                              # 1, 2, … in the run
    origin_idx: int
    version: int
    est_cost_s: float
    remaining_deployments: int                              # before the fit
    allowance_s: float                                      # the remaining time before the fit
    worker_started: bool                                    # a new worker was needed for it
    training_sha256: str
    fit: WorkerFit
    reason_code: str | None
    remaining_after_s: float
