"""P2, error-threshold retraining (Phase 3 M3e; EXPERIMENTAL_PROTOCOL §1).

Requests an update if the deployed model has at least ``2 * n_e`` revealed errors and

    MAE(last n_e errors) > (1 + tau_e) * MAE(first n_e errors).

The comparison is strict and nothing is rounded. Errors are the ``y_true - y_hat`` of the released forecasts, on
explicit total log returns, in release order. All feedback of a session is taken in before the rule is evaluated once.

Only forecasts made by the deployed model count. Late feedback of an earlier model and missing labels are ignored. A new
model version starts with an empty history. A failed or blocked update changes no version, so the history stays and the
rule is evaluated again at the next session.

One instance belongs to one run.
"""
from __future__ import annotations

import math
from collections import deque

from ..feedback.tracker import REVEALED
from .base import RETRAIN, WAIT, Diagnostics, PolicyContext, PolicyDecision, PolicyError

MIN_NEW_FACTOR = 2                                          # at least 2 * n_e errors, so the windows never overlap


class ErrorThreshold:
    name = "p2_error_threshold"

    def __init__(self, tau_e: float, n_e: int):
        if type(tau_e) is not float or not math.isfinite(tau_e) or tau_e <= 0:
            raise PolicyError(f"tau_e must be a finite float > 0, got {tau_e!r}")
        if type(n_e) is not int or n_e < 1:
            raise PolicyError(f"n_e must be an int >= 1, got {n_e!r}")
        self.tau_e, self.n_e = tau_e, n_e
        self._last_session: int | None = None
        self._last_release = -1
        self._start(None)

    def _start(self, version: str | None) -> None:
        self._version = version
        self._n = 0
        self._first: list[float] = []                       # absolute errors
        self._recent: deque[float] = deque(maxlen=self.n_e)

    def _mae(self, errors) -> float:
        return math.fsum(errors) / self.n_e

    def decide(self, context: PolicyContext) -> PolicyDecision:
        s = context.session
        if self._last_session is not None and s != self._last_session + 1:
            raise PolicyError(f"session {s} does not follow {self._last_session}: a policy object belongs to one run")
        self._last_session = s
        if context.model_version != self._version:
            self._start(context.model_version)
        for fb in context.feedback:
            if fb.release_seq <= self._last_release:
                raise PolicyError(f"feedback {fb.prediction_id!r} was already seen or is out of order")
            self._last_release = fb.release_seq
            if fb.record.model_version != self._version or fb.label_status != REVEALED:
                continue
            error = abs(fb.error)
            self._n += 1
            if self._n <= self.n_e:
                self._first.append(error)
            self._recent.append(error)
        if self._n < MIN_NEW_FACTOR * self.n_e:
            return PolicyDecision(WAIT, "W_INSUFFICIENT_FEEDBACK", Diagnostics(n_errors=self._n))
        reference, recent = self._mae(self._first), self._mae(self._recent)
        values = Diagnostics(n_errors=self._n, mae_reference=reference, mae_recent=recent)
        if recent > (1 + self.tau_e) * reference:
            return PolicyDecision(RETRAIN, "T_ERROR_THRESHOLD", values)
        return PolicyDecision(WAIT, "W_NO_EVIDENCE", values)
