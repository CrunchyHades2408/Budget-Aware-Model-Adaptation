"""Run one stream with one model family, delay and policy (Phase 3 M3d, M3e, M3g).

``run_stream`` is one pass over the validation stage. ``LabelGate`` owns the clock. At every session:

1. forecast and record it, if all 18 features exist; note its two reference forecasts (A-45);
2. take the feedback released at this session;
3. show it to the policy; if it asks for an update, carry it out (``updates.update_model``); log one decision;
4. advance. A new model makes its first forecast after this step.

The initial model is fitted once, at ``stage_start``, through the budget manager. ``finish`` releases the remaining
labels for scoring only; no policy sees them.

P0 can never update its model: under its name, any answer but WAIT stops the run. The other policies may answer WAIT or
RETRAIN, which is a request. The budget manager is called only by this module and by ``updates``.

The reference forecasts are 0.0 and ``train_mean`` of the model that made the forecast. They go into the prediction
table (version 2) and nowhere else: no policy, update or budget call receives them.

The decision table has version 1 for P0 and version 2, with the supporting values, for the other policies.

**With limits (Phase 4 M4d).** If the budget's state is an ``EnforcedState``, every policy, P0 included, gets decision table
version 3, which holds the budget before each decision, and the stricter check of the accounting. A policy that names a
``context_type`` gets that context: volatility of the released forecasts' own sessions, a copy of the budget's numbers and
its last attempt. The others get the same three fields as always. Nothing changes for a budget without limits.

A candidate fit that fails is logged and charged, and the run goes on with the model it has. Any other failure stops
the run with a ``RunError`` that names the session and the step. No partial result is returned and no forecast is ever
substituted. Results stay in memory; nothing is written.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from ..budget.protocol import BudgetEvent, BudgetManager, BudgetState, FitJob
from ..budget.records import EnforcedState
from ..features.core import FEATURES
from ..feedback.tracker import REVEALED
from ..models.forecaster import FittedModel, ModelSpec
from ..persistence.schemas import DECISIONS, DECISIONS_V2
from ..persistence.schemas_phase4 import DECISIONS_V3
from ..persistence.tables import TableSchema
from ..policies.baap import AttemptView, BudgetAwareContext, BudgetView
from ..policies.base import RETRAIN, WAIT, NoRetraining, Policy, PolicyContext, PolicyDecision
from ..streams.data import StreamData
from ..streams.gate import LabelGate
from ..streams.predictions import ReferenceRow, prediction_table_columns_v2
from .decision_log import DecisionRow, decision_table_columns, decision_table_columns_v2
from .decision_log_v3 import BudgetRow, decision_table_columns_v3
from .updates import Evaluation, check_accounting, check_enforced_accounting, update_model

_VOLATILITY = FEATURES.index("r_std20")


class RunError(RuntimeError):
    """The run stopped. The original error, if any, is its ``__cause__``."""

    def __init__(self, message: str, *, stream_id: str, delay: int, policy: str, session: int | None, step: str):
        super().__init__(f"{stream_id}, D={delay}, {policy}, session {session}, {step}: {message}")
        self.stream_id, self.delay, self.policy, self.session, self.step = stream_id, delay, policy, session, step


@dataclass(frozen=True, eq=False)
class RunResult:
    """One finished run, in memory."""
    stream_id: str
    data_kind: str
    source_sha256: str
    delay: int
    policy: str
    window: int
    config_ref: str | None
    spec: ModelSpec
    model: FittedModel                                      # the initial model
    models: tuple[tuple[int, FittedModel], ...]             # (session of deployment, model), the initial one first
    predictions: dict[str, np.ndarray | np.ma.MaskedArray] = field(repr=False)      # columns of PREDICTIONS_V2
    decisions: dict[str, np.ndarray | np.ma.MaskedArray] = field(repr=False)        # columns of decisions_schema
    decisions_schema: TableSchema = field(repr=False)       # DECISIONS (P0), DECISIONS_V2, or V3 with limits
    budget_state: BudgetState = field(repr=False)
    budget_events: tuple[BudgetEvent, ...] = field(repr=False)
    evaluations: tuple[tuple[int, Evaluation], ...] = field(default=(), repr=False)           # (attempt_idx, acceptance test)


def run_stream(stream: StreamData, *, spec: ModelSpec, delay: int, window: int, policy: Policy, budget: BudgetManager,
               config_ref: str | None = None) -> RunResult:
    """One complete run. ``budget`` must be new and belong to this stream; ``policy`` must be new if it keeps state."""
    sid, step, gate = stream.stream_id, "setup", None

    def stopped(message: object) -> RunError:
        return RunError(str(message), stream_id=sid, delay=delay, policy=getattr(policy, "name", repr(policy)),
                        session=gate.clock if gate else None, step=step)

    try:
        if not isinstance(policy, Policy) or not isinstance(budget, BudgetManager):
            raise stopped("policy and budget must implement Policy and BudgetManager")
        if budget.state(sid).initial_fit is not None or budget.events(sid):
            raise stopped("the budget manager was already used")
        never_updates, enforced = policy.name == NoRetraining.name, isinstance(budget.state(sid), EnforcedState)
        aware = getattr(policy, "context_type", PolicyContext) is BudgetAwareContext
        if aware and not enforced:
            raise stopped("this policy needs a budget with limits")
        gate = LabelGate(stream, delay, config_ref=config_ref)
        step = "initial training rows"
        rows = gate.initial_training_rows(window)
        step = "initial fit"
        initial = budget.run_initial_fit(sid, gate.clock, FitJob(spec, rows, delay, version=1))
        if initial.model is None:
            raise stopped(initial.error) from initial.error
        model, models, log, diagnostics, references = initial.model, [(gate.clock, initial.model)], [], [], []
        budget_rows, evaluations, volatility, last_attempt = [], [], {}, None                   # with limits only
        while True:
            step = "forecast"
            s, x = gate.clock, gate.features()
            if x is not None:
                gate.record(model.predict(x), model.model_version)
                references.append(ReferenceRow(s, model.model_version, model.train_mean))
                volatility[s] = float(x[_VOLATILITY])
            step = "feedback"
            released = tuple(gate.take_feedback())
            step = "policy"
            context = PolicyContext(session=s, model_version=model.model_version, feedback=released)
            before = budget.state(sid) if enforced else None
            if aware:
                context = BudgetAwareContext(
                    session=s, model_version=model.model_version, feedback=released,
                    volatility=tuple(volatility[fb.record.origin_idx] for fb in released), last_attempt=last_attempt,
                    budget=BudgetView(before.max_deployments, before.max_charged_seconds, before.remaining_deployments,
                                      before.remaining_s, before.next_cost_s))
            start = time.perf_counter()
            made = policy.decide(context)
            policy_us = (time.perf_counter() - start) * 1e6
            if not isinstance(made, PolicyDecision) or made.decision != WAIT:
                if never_updates:
                    raise stopped(f"{made!r}: model updates are not part of M3d's P0")
                if not isinstance(made, PolicyDecision) or made.decision != RETRAIN:
                    raise stopped(f"{made!r}: a policy answers WAIT or RETRAIN")
            fit_attempted, new, trigger = False, None, made.reason_code if made.decision == RETRAIN else None
            if made.decision == RETRAIN:
                step = "update"
                update = update_model(gate, budget, model, made, spec=spec, window=window, policy=policy)
                made, fit_attempted, new = update.decision, update.fit_attempted, update.model
                if fit_attempted:
                    last_attempt = AttemptView(s, made.reason_code)
                if update.evaluation is not None:
                    evaluations.append((before.n_attempts + 1, update.evaluation))
            if enforced:
                budget_rows.append(BudgetRow(trigger, before.n_attempts + 1 if fit_attempted else None,
                                             before.remaining_deployments, before.remaining_s, before.next_cost_s))
            n_revealed = sum(fb.label_status == REVEALED for fb in released)
            log.append(DecisionRow(
                origin_idx=s, forecast_made=x is not None, model_version_before=model.model_version,
                n_revealed=n_revealed, n_unavailable=len(released) - n_revealed, decision=made.decision,
                reason_code=made.reason_code, fit_attempted=fit_attempted,
                model_version_after=(new or model).model_version, policy_us=policy_us))
            diagnostics.append(made.diagnostics)
            if new is not None:                             # the forecast of this session is already recorded
                model = new
                models.append((s, new))
            step = "advance"
            if not gate.advance():
                break
        step = "finish"
        gate.finish()                                       # scoring only: goes into the prediction table, nowhere else
        step = "tables"
        predictions = prediction_table_columns_v2(gate, references)
        about = {"delay": delay, "policy": policy.name, "config_ref": config_ref}
        if enforced:
            schema = DECISIONS_V3
            decisions = decision_table_columns_v3(stream, log, diagnostics, budget_rows, predictions, **about)
        elif never_updates:
            schema, decisions = DECISIONS, decision_table_columns(stream, log, predictions, **about)
        else:
            schema = DECISIONS_V2
            decisions = decision_table_columns_v2(stream, log, diagnostics, predictions, **about)
        step = "accounting"
        state, events = budget.state(sid), tuple(budget.events(sid))
        (check_enforced_accounting if enforced else check_accounting)(log, state, events)
    except RunError:
        raise
    except Exception as e:
        raise stopped(e) from e
    return RunResult(stream_id=sid, data_kind=stream.data_kind, source_sha256=stream.source_sha256, delay=delay,
                     policy=policy.name, window=window, config_ref=config_ref, spec=spec,
                     model=initial.model, models=tuple(models), predictions=predictions, decisions=decisions,
                     decisions_schema=schema, budget_state=state, budget_events=events,
                     evaluations=tuple(evaluations))
