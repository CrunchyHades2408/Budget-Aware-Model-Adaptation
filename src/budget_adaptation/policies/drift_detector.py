"""P3, drift-detector retraining (Phase 3 M3f; EXPERIMENTAL_PROTOCOL §1.2, A-93 to A-96).

One policy, two detector configurations: ``adwin`` or ``page_hinkley``. The detector gets the raw absolute errors of the
deployed model's released forecasts, one by one in release order, and is asked for its answer after every error.

An alarm starts a pending request. While it is pending the policy asks for an update at every session. The request is
state of the policy, not of the detector: River forgets an alarm at its next update. Only a new model version clears it,
so a refused admission, a failed fit and ``W_NO_NEW_LABELS`` leave it as it is. Errors released meanwhile are still
handed over.

Only forecasts made by the deployed model count. Late feedback of an earlier model and missing labels are ignored. A new
model version starts with a new detector, no pending request and an error count of 0.

One instance belongs to one run.
"""
from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from ..drift import ErrorDetector
from ..feedback.tracker import REVEALED
from .base import RETRAIN, WAIT, Diagnostics, PolicyContext, PolicyDecision, PolicyError


class DriftRetraining:
    name = "p3_drift_detector"

    def __init__(self, detector: str, params: Mapping[str, object]):
        self.detector, self.params = detector, MappingProxyType(dict(params))
        self._last_session: int | None = None
        self._last_release = -1
        self._start(None)                                   # refuses invalid parameters; loads River before the run

    def _start(self, version: str | None) -> None:
        self._version = version
        self._n = 0                                         # errors of this model version, not River's own count
        self._pending = False
        self._monitor = ErrorDetector(self.detector, self.params)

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
            self._n += 1
            if self._monitor.update(abs(fb.error)):
                self._pending = True
        values = Diagnostics(n_errors=self._n)
        if self._pending:
            return PolicyDecision(RETRAIN, "T_DRIFT_ALARM", values)
        return PolicyDecision(WAIT, "W_NO_ALARM", values)
