"""One model update, shared by every policy that can ask for one, and the final check of its accounting (Phase 3 M3e).

``update_model`` is called by the runner after a policy asked for an update at the current session:

1. training rows from the gate; if none is newer than the deployed model's window: WAIT, ``W_NO_NEW_LABELS`` (A-52);
2. ``admit``; if refused: REJECT with the budget's reason code, and no fit;
3. ``run_fit`` of the next version; if the fit fails: REJECT, ``R_FIT_FAILED``. The time is charged by the manager;
4. ``register_deployment``; RETRAIN with the policy's reason code.

Only case 4 returns a model. The caller uses it from the next session on. Refused input, a refused deployment and an
answer that contradicts the interface raise an error; the runner then stops the run.

``admit`` gets the estimate that the budget's state shows (``next_cost_s``, Phase 4), or ``None`` if the state has none, as
without limits. The deadline is the remaining time of the budget, infinite without a limit.

**Acceptance (Phase 4 M4d).** A policy with ``holdout`` and ``accept`` has its candidate trained without the latest ``holdout``
labelled rows and compared with the current model on exactly these, after the fit was charged and before anything is
deployed. If it is not accepted: REJECT, ``R_CANDIDATE_NOT_BETTER``. Every other policy deploys each completed fit, as before.
"""
from __future__ import annotations

import math
import time
from collections.abc import Sequence
from dataclasses import dataclass, replace

from ..budget.protocol import (ADMISSION_GRANTED, CANDIDATE, COMPLETED, DEPLOYMENT_REGISTERED, FAILED, FIT_COMPLETED,
                               FIT_FAILED, FIT_STARTED, BudgetEvent, BudgetManager, BudgetState, FitJob)
from ..budget.records import ADMISSION_BLOCKED, FIT_TIMED_OUT
from ..budget.worker import UPPER_BOUND
from ..models.forecaster import FittedModel, ModelSpec
from ..models.holdout import absolute_errors, mae, split_holdout
from ..policies.baap import HoldoutComparison
from ..policies.base import REJECT, RETRAIN, WAIT, Policy, PolicyDecision
from ..streams.gate import LabelGate
from .decision_log import DecisionRow

BUDGET_CODES = ("R_BUDGET_COUNT_EXHAUSTED", "R_BUDGET_TIME_INSUFFICIENT")
# A candidate fit was started, and nothing was deployed (Phase 4).
ATTEMPT_REJECTIONS = ("R_FIT_FAILED", "R_FIT_TIMEOUT", "R_WORKER_CRASH", "R_INVALID_ANSWER", "R_CANDIDATE_NOT_BETTER")


class UpdateError(RuntimeError):
    """The budget manager broke its interface, or its records contradict the decision log."""


@dataclass(frozen=True)
class Evaluation:
    """The acceptance test of one candidate. ``wall_s`` is measured and not charged (A-87)."""
    result: HoldoutComparison
    accepted: bool
    wall_s: float


@dataclass(frozen=True, eq=False)
class Update:
    decision: PolicyDecision                                # what is logged; keeps the diagnostics of the request
    fit_attempted: bool
    model: FittedModel | None                               # the deployed model, for the next session
    evaluation: Evaluation | None = None                    # only if the policy has an acceptance test and the fit completed


def update_model(gate: LabelGate, budget: BudgetManager, model: FittedModel, request: PolicyDecision, *,
                 spec: ModelSpec, window: int, policy: Policy | None = None) -> Update:
    """Carry out ``request`` (a RETRAIN decision) at the current session of ``gate``. ``policy`` is asked only whether it
    accepts the candidate, and only if it has an acceptance test."""
    def ends(decision: str, code: str, fit_attempted: bool) -> Update:
        return Update(replace(request, decision=decision, reason_code=code), fit_attempted, None)

    sid, s = model.stream_id, gate.clock
    h = getattr(policy, "holdout", 0)                       # rows kept back for the acceptance test, if there is one
    rows, held_back = gate.training_rows(window + h), None
    if h:
        rows, held_back = split_holdout(rows, h)
    if rows.origin_idx[-1] <= model.last_origin:
        return ends(WAIT, "W_NO_NEW_LABELS", False)
    admission = budget.admit(sid, s, getattr(budget.state(sid), "next_cost_s", None))
    if admission.granted is not True:
        if admission.reason not in BUDGET_CODES:
            raise UpdateError(f"admission refused without an approved reason: {admission!r}")
        return ends(REJECT, admission.reason, False)
    state = budget.state(sid)
    limit = math.inf if state.max_charged_seconds is None else state.max_charged_seconds - state.charged_s
    job = FitJob(spec, rows, gate.delay, version=model.version + 1)
    fit = budget.run_fit(sid, s, job, limit)
    if fit.status == FAILED and fit.model is None:
        return ends(REJECT, getattr(fit, "reason_code", None) or "R_FIT_FAILED", True)
    if fit.status != COMPLETED or fit.model is None or fit.model.version != job.version:
        raise UpdateError(f"unexpected fit result: {fit!r}")
    evaluation = None
    if held_back is not None:
        evaluation = evaluate(policy, fit.model, model, held_back)
        if not evaluation.accepted:
            return replace(ends(REJECT, "R_CANDIDATE_NOT_BETTER", True), evaluation=evaluation)
    budget.register_deployment(sid, s, job.version)
    return Update(request, True, fit.model, evaluation)


def evaluate(policy: Policy, candidate: FittedModel, current: FittedModel, rows) -> Evaluation:
    """Both models on the same rows, then the policy's answer."""
    start = time.perf_counter()
    of_candidate, of_current = absolute_errors(candidate, rows), absolute_errors(current, rows)
    returns = math.fsum(abs(y) for y in rows.y.tolist())
    result = HoldoutComparison(int(rows.origin_idx[0]), int(rows.origin_idx[-1]), len(rows.y), mae(of_candidate),
                               mae(of_current), None if returns == 0 else math.fsum(of_candidate) / returns)
    accepted = policy.accept(result)
    if type(accepted) is not bool:
        raise UpdateError(f"accept must answer True or False, got {accepted!r}")
    return Evaluation(result, accepted, time.perf_counter() - start)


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


def check_enforced_accounting(rows: Sequence[DecisionRow], state: BudgetState, events: Sequence[BudgetEvent]) -> None:
    """The same for a run with limits (Phase 4 M4d): rejected and timed-out candidates exist, and both limits hold."""
    attempted = [r.origin_idx for r in rows if r.fit_attempted]
    deployed = [r.origin_idx for r in rows if r.decision == RETRAIN]
    by_code = {c: [r.origin_idx for r in rows if r.reason_code == c] for c in (*ATTEMPT_REJECTIONS, *BUDGET_CODES)}
    completed = [s for s in attempted if s in {*deployed, *by_code["R_CANDIDATE_NOT_BETTER"]}]

    def at(event: str, kind: str | None = None, reason: str | None = None) -> list[int]:
        return [e.origin_idx for e in events if e.event == event and e.fit_kind == kind and e.reason == reason]
    ends = [e for e in events if e.fit_kind == CANDIDATE and e.event in (FIT_COMPLETED, FIT_FAILED, FIT_TIMED_OUT)]
    charged = 0.0
    for e in ends:
        charged += e.charged_s
    failed = {c: by_code[c] for c in ATTEMPT_REJECTIONS if c != "R_CANDIDATE_NOT_BETTER"}
    rules = {
        "attempts": len(attempted) == state.n_attempts and attempted == at(FIT_STARTED, CANDIDATE)
        and attempted == [e.origin_idx for e in ends] and [e.attempt_idx for e in ends] == list(range(1, len(ends) + 1)),
        "admissions": attempted == at(ADMISSION_GRANTED),
        "completed fits": len(completed) == state.n_completed and completed == at(FIT_COMPLETED, CANDIDATE),
        "failed fits": sum(map(len, failed.values())) == state.n_failed and all(
            s == [e.origin_idx for e in ends if e.reason == c] for c, s in failed.items()),
        "deployments": len(deployed) == state.n_deployed and deployed == at(DEPLOYMENT_REGISTERED)
        and [e.version for e in events if e.event == DEPLOYMENT_REGISTERED] == list(range(2, len(deployed) + 2)),
        "blocked requests": all(by_code[c] == at(ADMISSION_BLOCKED, reason=c) for c in BUDGET_CODES)
        and [len(by_code[c]) for c in BUDGET_CODES] == [state.n_blocked_count, state.n_blocked_time],
        "charged time": charged == state.charged_s and all(e.charged_s == e.pipeline_fit_s for e in ends),
        "deployment limit": state.n_deployed <= state.max_deployments,
        "time limit": all(e.charged_after_s <= state.max_charged_seconds for e in ends if e.event != FIT_TIMED_OUT
                          and e.charge_basis != UPPER_BOUND),
    }
    broken = [name for name, ok in rules.items() if not ok]
    if broken:
        raise UpdateError("candidate activity in the budget differs from the decision log: " + ", ".join(broken))
