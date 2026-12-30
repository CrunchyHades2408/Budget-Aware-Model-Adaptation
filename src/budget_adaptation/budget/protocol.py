"""The budget-manager interface (BUDGET_MANAGER_DESIGN §10, ADR-004) and its records (Phase 3 M3d).

§10 plus the approved M3d additions: ``run_initial_fit``; ``origin_idx`` on every call that writes an event;
``fit_kind`` on events; and an initial-fit record kept apart from the candidate counters. There is no ``estimate_cost``
(D-07 is open). Until it is decided, ``admit`` takes ``est_cost_s = None`` for "no estimate available" (M3e).

Accounting (``configs/budgets.yaml``):

* ``pipeline_fit_s``: time inside ``Pipeline.fit``, also when it fails. This is the charged interval of a candidate.
* ``wall_s``: time of the whole ``fit_model`` call. Recorded, never charged.
* Initial fit: both times recorded, 0 charged, no attempt and no deployment.
* Input that is refused before a fit starts raises an error and is not an attempt.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from ..models.forecaster import FittedModel, ModelError, ModelSpec
from ..streams.gate import TrainingRows

INITIAL, CANDIDATE = "initial", "candidate"                 # fit_kind
COMPLETED, FAILED = "completed", "failed"                   # status of a fit

# Audit events (BUDGET_MANAGER_DESIGN §8) that a manager without limits can produce.
ADMISSION_GRANTED, DEPLOYMENT_REGISTERED = "ADMISSION_GRANTED", "DEPLOYMENT_REGISTERED"
FIT_STARTED, FIT_COMPLETED, FIT_FAILED = "FIT_STARTED", "FIT_COMPLETED", "FIT_FAILED"


class BudgetError(ValueError):
    """An invalid value, another stream, or a call out of order."""


@dataclass(frozen=True, eq=False)
class FitJob:
    """The inputs of ``fit_model`` except the stream."""
    spec: ModelSpec
    rows: TrainingRows
    delay: int
    version: int


@dataclass(frozen=True)
class Admission:
    granted: bool
    reason: str | None                                      # the binding constraint if blocked


@dataclass(frozen=True, eq=False)
class FitResult:
    status: str                                             # completed | failed
    model: FittedModel | None                               # None if the fit failed
    error: ModelError | None
    pipeline_fit_s: float
    wall_s: float
    charged_s: float


@dataclass(frozen=True)
class InitialFit:
    """The one fit before the stream starts. It is neither an attempt nor a deployment."""
    status: str
    origin_idx: int
    model_version: str | None                               # None if the fit failed
    pipeline_fit_s: float
    wall_s: float


@dataclass(frozen=True)
class BudgetState:
    """Budget of one stream. Every ``n_`` counter and ``charged_s`` counts candidates only."""
    stream_id: str
    max_deployments: int | None                             # None = unlimited
    max_charged_seconds: float | None
    initial_fit: InitialFit | None
    n_attempts: int
    n_completed: int
    n_failed: int
    n_deployed: int
    n_blocked_count: int
    n_blocked_time: int
    charged_s: float


@dataclass(frozen=True)
class BudgetEvent:
    """One row of the audit log. ``at_s`` is a ``time.perf_counter`` reading: only differences have a meaning."""
    stream_id: str
    origin_idx: int
    event: str
    at_s: float
    fit_kind: str | None = None                             # initial | candidate, for the FIT_* events
    version: int | None = None                              # version being fitted or deployed
    est_cost_s: float | None = None                         # None on an admission: no estimate was available
    deadline_s: float | None = None
    pipeline_fit_s: float | None = None
    wall_s: float | None = None
    charged_s: float | None = None
    n_deployed_after: int = 0
    charged_after_s: float = 0.0


@runtime_checkable
class BudgetManager(Protocol):
    def run_initial_fit(self, stream_id: str, origin_idx: int, job: FitJob) -> FitResult: ...

    def admit(self, stream_id: str, origin_idx: int, est_cost_s: float | None) -> Admission: ...

    def run_fit(self, stream_id: str, origin_idx: int, job: FitJob, deadline_s: float) -> FitResult: ...

    def register_deployment(self, stream_id: str, origin_idx: int, new_version: int) -> None: ...

    def state(self, stream_id: str) -> BudgetState: ...

    def events(self, stream_id: str) -> Sequence[BudgetEvent]: ...
