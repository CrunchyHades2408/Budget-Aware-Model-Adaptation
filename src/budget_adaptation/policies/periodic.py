"""P1, periodic retraining (Phase 3 M3e; EXPERIMENTAL_PROTOCOL §1).

Requests an update at session s if ``s - s_k >= period``. ``s_k`` is the session in which the deployed model was
deployed; for the initial model it is the first session of the stage. Every session counts, with or without a forecast.

A model deployed at s is first used at s + 1. The policy is asked at every session, so when it first sees a new model
version, the deployment was at the session before. A failed or blocked update changes no version and so no clock: the
request is repeated at the next session.

One instance belongs to one run.
"""
from __future__ import annotations

from .base import RETRAIN, WAIT, Diagnostics, PolicyContext, PolicyDecision, PolicyError


class PeriodicRetraining:
    name = "p1_periodic"

    def __init__(self, period: int):
        if type(period) is not int or period < 1:
            raise PolicyError(f"period must be an int >= 1, got {period!r}")
        self.period = period
        self._last: int | None = None                       # last session seen
        self._version: str | None = None
        self._deployed_at: int | None = None                # s_k

    def decide(self, context: PolicyContext) -> PolicyDecision:
        s = context.session
        if self._last is None:
            self._deployed_at = s
        elif s != self._last + 1:
            raise PolicyError(f"session {s} does not follow {self._last}: a policy object belongs to one run")
        elif context.model_version != self._version:
            self._deployed_at = self._last
        self._last, self._version = s, context.model_version
        elapsed = s - self._deployed_at
        values = Diagnostics(elapsed_sessions=elapsed)
        if elapsed < self.period:
            return PolicyDecision(WAIT, "W_PERIOD_NOT_ELAPSED", values)
        return PolicyDecision(RETRAIN, "T_PERIODIC", values)
