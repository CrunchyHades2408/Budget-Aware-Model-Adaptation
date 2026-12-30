"""One model update, shared by every policy that can ask for one, and the final check of its accounting (Phase 3 M3e).

``update_model`` is called by the runner after a policy asked for an update at the current session:

1. training rows from the gate; if none is newer than the deployed model's window: WAIT, ``W_NO_NEW_LABELS`` (A-52);
2. ``admit``; if refused: REJECT with the budget's reason code, and no fit;
3. ``run_fit`` of the next version; if the fit fails: REJECT, ``R_FIT_FAILED``. The time is charged by the manager;
4. ``register_deployment``; RETRAIN with the policy's reason code.

Only case 4 returns a model. The caller uses it from the next session on. Refused input, a refused deployment and an
answer that contradicts the interface raise an error; the runner then stops the run.

No cost estimate exists (D-07 is open), so ``admit`` gets ``est_cost_s = None``. The deadline is the remaining time of
the budget, infinite without a limit.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ..budget.protocol import (ADMISSION_GRANTED, CANDIDATE, COMPLETED, DEPLOYMENT_REGISTERED, FAILED, FIT_COMPLETED,
                               FIT_FAILED, FIT_STARTED, BudgetEvent, BudgetManager, BudgetState, FitJob)
from ..models.forecaster import FittedModel, ModelSpec
from ..policies.base import REJECT, RETRAIN, WAIT, PolicyDecision
from ..streams.gate import LabelGate
from .decision_log import DecisionRow

BUDGET_CODES = ("R_BUDGET_COUNT_EXHAUSTED", "R_BUDGET_TIME_INSUFFICIENT")


class UpdateError(RuntimeError):
    """The budget manager broke its interface, or its records contradict the decision log."""


@dataclass(frozen=True, eq=False)
class Update:
    decision: PolicyDecision                                # what is logged; keeps the diagnostics of the request
    fit_attempted: bool
    model: FittedModel | None                               # the deployed model, for the next session


def update_model(gate: LabelGate, budget: BudgetManager, model: FittedModel, request: PolicyDecision, *,
                 spec: ModelSpec, window: int) -> Update:
    """Carry out ``request`` (a RETRAIN decision) at the current session of ``gate``."""
    def ends(decision: str, code: str, fit_attempted: bool) -> Update:
        return Update(replace(request, decision=decision, reason_code=code), fit_attempted, None)

    sid, s = model.stream_id, gate.clock
    rows = gate.training_rows(window)
    if rows.origin_idx[-1] <= model.last_origin:
        return ends(WAIT, "W_NO_NEW_LABELS", False)
    admission = budget.admit(sid, s, None)
    if admission.granted is not True:
        if admission.reason not in BUDGET_CODES:
            raise UpdateError(f"admission refused without an approved reason: {admission!r}")
        return ends(REJECT, admission.reason, False)
    state = budget.state(sid)
    limit = math.inf if state.max_charged_seconds is None else state.max_charged_seconds - state.charged_s
    job = FitJob(spec, rows, gate.delay, version=model.version + 1)
    fit = budget.run_fit(sid, s, job, limit)
    if fit.status == FAILED and fit.model is None:
        return ends(REJECT, "R_FIT_FAILED", True)
    if fit.status != COMPLETED or fit.model is None or fit.model.version != job.version:
        raise UpdateError(f"unexpected fit result: {fit!r}")
    budget.register_deployment(sid, s, job.version)
    return Update(request, True, fit.model)


def check_accounting(rows: Sequence[DecisionRow], state: BudgetState, events: Sequence[BudgetEvent]) -> None:
    """The decision log, the counters and the events of a finished run tell the same story, exactly."""
    attempted = [r.origin_idx for r in rows if r.fit_attempted]
    deployed = [r.origin_idx for r in rows if r.decision == RETRAIN]
    failed = [r.origin_idx for r in rows if r.reason_code == "R_FIT_FAILED"]
    blocked = [sum(r.reason_code == code for r in rows) for code in BUDGET_CODES]

    def at(event: str, kind: str | None = None) -> list[int]:
        return [e.origin_idx for e in events if e.event == event and e.fit_kind == kind]
    fits = [e for e in events if e.fit_kind == CANDIDATE and e.event in (FIT_COMPLETED, FIT_FAILED)]
    charged = 0.0
    for e in fits:                                          # in order, as the manager added them up
        charged += e.charged_s
    rules = {
        "attempts": len(attempted) == state.n_attempts and attempted == at(FIT_STARTED, CANDIDATE)
        and attempted == [e.origin_idx for e in fits],
        "admissions": attempted == at(ADMISSION_GRANTED),
        "completed fits": len(deployed) == state.n_completed and deployed == at(FIT_COMPLETED, CANDIDATE),
        "failed fits": len(failed) == state.n_failed and failed == at(FIT_FAILED, CANDIDATE),
        "deployments": len(deployed) == state.n_deployed and deployed == at(DEPLOYMENT_REGISTERED)
        and [e.version for e in events if e.event == DEPLOYMENT_REGISTERED] == list(range(2, len(deployed) + 2)),
        "blocked requests": blocked == [state.n_blocked_count, state.n_blocked_time],
        "charged time": charged == state.charged_s and all(e.charged_s == e.pipeline_fit_s for e in fits),
    }
    broken = [name for name, ok in rules.items() if not ok]
    if broken:
        raise UpdateError("candidate activity in the budget differs from the decision log: " + ", ".join(broken))
