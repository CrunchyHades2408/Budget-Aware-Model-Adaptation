"""P4, BAAP-v1: budget-aware adaptation (Phase 4 M4d; ADAPTATION_POLICY_DESIGN §3 to §5 and §11, D-09, J2, A-109).

At every session, in this order; the first rule that applies gives the one decision:

1. too few revealed errors of the model in use: WAIT ``W_INSUFFICIENT_FEEDBACK``;
2. a fit attempt less than ``c`` sessions ago: WAIT ``W_COOLDOWN``;
3. deterioration ``D = rho(recent) / rho(reference) - 1`` against the required one, ``tau = tau0 + kappa * phi``. With
   ``D >= tau``, or with an active alarm and ``D >= gamma * tau``: a request. Otherwise WAIT, ``W_NO_EVIDENCE`` or, with an
   alarm, ``W_ALARM_WITHOUT_DETERIORATION``.

``rho`` is the sum of absolute errors over the sum of absolute returns: the model compared with the zero forecast. ``phi`` is
the share of what is left of the budget that one candidate would use.

**Windows.** The first model's reference is its first ``n_r`` revealed errors, and its first decision needs ``2 * n_r``, so
both windows are separate then. A later model's reference is its acceptance holdout, and it needs ``n_min`` new errors. The
reference never changes while the model is in use; the recent window is always the latest ``n_r`` errors.

**Alarm.** Page-Hinkley on ``|e| / max(r_std20, sigma_min)``, r_std20 being the one of the forecast's own session. An alarm
stays until an attempt or a new model; both start a new detector.

**Acceptance.** ``accept`` is asked before a deployment: MAE of the candidate <= (1 - delta_acc) * MAE of the current model, on
the same latest ``h`` labels. The policy never fits, never sees the budget manager and never sees a label before its release.
With ``n_r = h`` the trigger and this test use the same labels. That favours acceptance; Phase 5 examines it (A-109).

One instance belongs to one run.
"""
from __future__ import annotations

import math
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from ..drift import ErrorDetector
from ..feedback.tracker import REVEALED
from .base import RETRAIN, WAIT, Diagnostics, PolicyContext, PolicyDecision, PolicyError

# Why there is no evidence although there are enough errors.
ZERO_RECENT, ZERO_REFERENCE, PERFECT_REFERENCE = "zero_recent_returns", "zero_reference_returns", "zero_reference_error"


# ------------------------------------------------------------------ what the runner shows to this policy only
@dataclass(frozen=True)
class BudgetView:
    """A copy of the numbers. It cannot change the budget."""
    max_deployments: int
    max_charged_seconds: float
    remaining_deployments: int
    remaining_s: float
    next_cost_s: float


@dataclass(frozen=True)
class AttemptView:
    session: int
    reason_code: str


@dataclass(frozen=True)
class BudgetAwareContext(PolicyContext):
    """The three fields every policy gets, and three more."""
    volatility: tuple[float, ...] = ()                      # r_std20 at the origin of each item of ``feedback``
    budget: BudgetView | None = None
    last_attempt: AttemptView | None = None                 # of a candidate fit, whatever became of it


@dataclass(frozen=True)
class HoldoutComparison:
    """Both models on the same holdout rows, forecast by the same batch routine."""
    first_origin: int
    last_origin: int
    n: int
    mae_candidate: float
    mae_current: float
    skill_candidate: float | None                           # rho; None if every return of the holdout is 0


@dataclass(frozen=True)
class BaapDiagnostics(Diagnostics):
    """Supporting values. ``None`` where a rule ended the decision before the value was needed."""
    sessions_since_attempt: int | None = None
    skill_recent: float | None = None
    skill_reference: float | None = None
    deterioration: float | None = None
    cost_fraction: float | None = None
    threshold: float | None = None
    alarm: bool | None = None
    no_evidence_cause: str | None = None


@dataclass(frozen=True)
class BaapParams:
    n_min: int
    n_r: int
    h: int
    c: int
    tau0: float
    kappa: float
    gamma: float
    delta_acc: float
    sigma_min: float
    detector: str
    detector_params: Mapping[str, object] = field(hash=False)

    def __post_init__(self) -> None:
        for name in ("n_min", "n_r", "h", "c"):
            if type(getattr(self, name)) is not int or getattr(self, name) < 1:
                raise PolicyError(f"{name} must be an int >= 1, got {getattr(self, name)!r}")
        for name, low, high in (("tau0", 0, math.inf), ("kappa", 0, math.inf), ("gamma", 0, 1), ("delta_acc", 0, 1),
                                ("sigma_min", 0, math.inf)):
            v = getattr(self, name)
            if type(v) is not float or not math.isfinite(v) or not low <= v <= high:
                raise PolicyError(f"{name} must be a finite float in [{low}, {high}], got {v!r}")
        if self.sigma_min == 0 or self.n_min < self.h:
            raise PolicyError("sigma_min must be > 0, and n_min >= h keeps the holdout out of the current model's training data")
        object.__setattr__(self, "detector_params", MappingProxyType(dict(self.detector_params)))


def cost_fraction(remaining_deployments: int, remaining_s: float, next_cost_s: float) -> float:
    """``phi``: 1 if nothing is left, otherwise the larger share of one more candidate, at most 1."""
    if remaining_deployments <= 0 or remaining_s <= 0:
        return 1.0
    return min(1.0, max(1 / remaining_deployments, next_cost_s / remaining_s))


def _ratio(errors, returns) -> float | None:
    total = math.fsum(returns)
    return None if total == 0 else math.fsum(errors) / total


class BaapPolicy:
    name = "p4_baap_v1"
    context_type = BudgetAwareContext                       # tells the runner which context to build

    def __init__(self, params: BaapParams):
        if not isinstance(params, BaapParams):
            raise PolicyError("BAAP-v1 needs BaapParams")
        self.params = params
        self._last_session: int | None = None
        self._last_release = -1
        self._next_reference: float | None = None           # of an accepted candidate, until it is in use
        self._seen_attempt: int | None = None
        self._first = True
        self._version: str | None = None
        self._start(None, None)

    @property
    def holdout(self) -> int:
        """Rows that the update step keeps back from the candidate's training data."""
        return self.params.h

    def _start(self, version: str | None, reference: float | None) -> None:
        self._first = self._version is None
        self._version, self._reference, self._n = version, reference, 0
        self._reference_rows: list[tuple[float, float]] = []                   # first model: |error|, |return|
        self._recent: deque[tuple[float, float]] = deque(maxlen=self.params.n_r)
        self._reset_alarm()

    def _reset_alarm(self) -> None:
        self._alarm = False
        self._monitor = ErrorDetector(self.params.detector, self.params.detector_params)

    def _take(self, context: BudgetAwareContext) -> None:
        if len(context.volatility) != len(context.feedback):
            raise PolicyError("every released forecast needs the volatility of its own session")
        for fb, volatility in zip(context.feedback, context.volatility):
            if fb.release_seq <= self._last_release:
                raise PolicyError(f"feedback {fb.prediction_id!r} was already seen or is out of order")
            self._last_release = fb.release_seq
            if fb.record.model_version != self._version or fb.label_status != REVEALED:
                continue
            row = abs(fb.error), abs(fb.y_true)
            self._n += 1
            if self._first and self._n <= self.params.n_r:
                self._reference_rows.append(row)
                if self._n == self.params.n_r:              # fixed now, for as long as this model is used
                    self._reference = _ratio(*zip(*self._reference_rows))
            self._recent.append(row)
            self._alarm |= self._monitor.update(row[0] / max(volatility, self.params.sigma_min))

    def decide(self, context: PolicyContext) -> PolicyDecision:
        s, p = context.session, self.params
        if not isinstance(context, BudgetAwareContext) or context.budget is None:
            raise PolicyError("BAAP-v1 needs the budget-aware context of a run with limits")
        if self._last_session is not None and s != self._last_session + 1:
            raise PolicyError(f"session {s} does not follow {self._last_session}: a policy object belongs to one run")
        self._last_session = s
        attempt = context.last_attempt
        if context.model_version != self._version:
            self._start(context.model_version, self._next_reference)
            self._next_reference = None
        elif attempt is not None and attempt.session != self._seen_attempt:    # an attempt that changed no model
            self._reset_alarm()
        self._seen_attempt = None if attempt is None else attempt.session
        self._take(context)

        since = None if attempt is None else s - attempt.session
        about = {"n_errors": self._n, "sessions_since_attempt": since, "alarm": self._alarm}

        def wait(code: str, **more) -> PolicyDecision:
            return PolicyDecision(WAIT, code, BaapDiagnostics(**about, **more))
        if self._n < (2 * p.n_r if self._first else p.n_min):
            return wait("W_INSUFFICIENT_FEEDBACK")
        if since is not None and since < p.c:
            return wait("W_COOLDOWN")
        recent, reference, b = _ratio(*zip(*self._recent)), self._reference, context.budget
        phi = cost_fraction(b.remaining_deployments, b.remaining_s, b.next_cost_s)
        tau = p.tau0 + p.kappa * phi
        values = {"skill_recent": recent, "skill_reference": reference, "cost_fraction": phi, "threshold": tau}
        cause = (ZERO_REFERENCE if reference is None else ZERO_RECENT if recent is None
                 else PERFECT_REFERENCE if reference == 0 else None)
        if cause is not None:
            return wait("W_NO_EVIDENCE", **values, no_evidence_cause=cause)
        values["deterioration"] = change = recent / reference - 1
        if change >= tau:
            return PolicyDecision(RETRAIN, "T_DETERIORATION", BaapDiagnostics(**about, **values))
        if self._alarm and change >= p.gamma * tau:
            return PolicyDecision(RETRAIN, "T_DETERIORATION_WITH_ALARM", BaapDiagnostics(**about, **values))
        return wait("W_ALARM_WITHOUT_DETERIORATION" if self._alarm else "W_NO_EVIDENCE", **values)

    def accept(self, result: HoldoutComparison) -> bool:
        """Whether the candidate may be deployed. If so, its holdout skill becomes its reference."""
        if result.n != self.params.h:
            raise PolicyError(f"the holdout has {result.n} rows, not {self.params.h}")
        accepted = result.mae_candidate <= (1 - self.params.delta_acc) * result.mae_current
        self._next_reference = result.skill_candidate if accepted else None
        return accepted
