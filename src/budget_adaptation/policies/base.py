"""Policy interface, decision vocabulary (A-52) and P0, the no-retraining baseline (Phase 3 M3d).

A policy looks at a ``PolicyContext`` and returns a ``PolicyDecision``. It never fits a model, never calls a budget
manager and never sees the gate, the stream or a label that has not been released: the runner owns all of that.

The vocabulary holds every approved baseline code. Only P0 is implemented here; P1 is in ``periodic`` and P2 in
``error_threshold`` (M3e), P3 in ``drift_detector`` (M3f).
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Protocol, runtime_checkable

from ..feedback.tracker import Feedback

WAIT, RETRAIN, REJECT = "WAIT", "RETRAIN", "REJECT"

# Approved baseline reason codes (B-12, A-52): code -> decision.
REASON_CODES = MappingProxyType({
    "W_NO_RETRAINING_POLICY": WAIT, "W_PERIOD_NOT_ELAPSED": WAIT, "W_INSUFFICIENT_FEEDBACK": WAIT,
    "W_NO_EVIDENCE": WAIT, "W_NO_ALARM": WAIT, "W_NO_NEW_LABELS": WAIT,
    "T_PERIODIC": RETRAIN, "T_ERROR_THRESHOLD": RETRAIN, "T_DRIFT_ALARM": RETRAIN,
    "R_BUDGET_COUNT_EXHAUSTED": REJECT, "R_BUDGET_TIME_INSUFFICIENT": REJECT, "R_FIT_FAILED": REJECT,
})


class PolicyError(ValueError):
    """A decision outside the approved vocabulary."""


@dataclass(frozen=True)
class Diagnostics:
    """Supporting values of one decision (M3e). None where a value does not apply."""
    elapsed_sessions: int | None = None                     # P1: sessions since the deployment
    n_errors: int | None = None                             # P2, P3: revealed errors of the current model
    mae_reference: float | None = None                      # P2: both windows, once they can be compared
    mae_recent: float | None = None


@dataclass(frozen=True)
class PolicyDecision:
    """RETRAIN from a policy is a request; the runner decides what becomes of it."""
    decision: str
    reason_code: str
    diagnostics: Diagnostics | None = None

    def __post_init__(self) -> None:
        if REASON_CODES.get(self.reason_code) is None:
            raise PolicyError(f"unknown reason code {self.reason_code!r}")
        if self.decision != REASON_CODES[self.reason_code]:
            raise PolicyError(f"{self.reason_code} belongs to {REASON_CODES[self.reason_code]}, not {self.decision!r}")


@dataclass(frozen=True)
class PolicyContext:
    """Everything a policy may know at one session."""
    session: int
    model_version: str                                      # the model in use at this session
    feedback: tuple[Feedback, ...]                          # released at this session, in release order


@runtime_checkable
class Policy(Protocol):
    name: str

    def decide(self, context: PolicyContext) -> PolicyDecision: ...


class NoRetraining:
    """P0: keep the initial model for the whole run, whatever the feedback says."""
    name = "p0_no_retraining"

    def decide(self, context: PolicyContext) -> PolicyDecision:
        return PolicyDecision(WAIT, "W_NO_RETRAINING_POLICY")
