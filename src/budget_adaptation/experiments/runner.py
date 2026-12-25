"""Run one stream with one model family, delay and policy (Phase 3 M3d).

``run_stream`` is one pass over the validation stage. ``LabelGate`` owns the clock. At every session:

1. forecast and record it, if all 18 features exist;
2. take the feedback released at this session;
3. show it to the policy and log one decision;
4. advance.

The initial model is fitted once, at ``stage_start``, through the budget manager. ``finish`` releases the remaining
labels for scoring only; no policy sees them.

M3d has no way to update a model: a policy that asks for anything but WAIT stops the run. The budget manager is called
only by this module, and only for the initial fit and to read its records.

Any failure stops the run with a ``RunError`` that names the session and the step. No partial result is returned and no
forecast is ever substituted. Results stay in memory; nothing is written.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from ..budget.protocol import BudgetEvent, BudgetManager, BudgetState, FitJob
from ..feedback.tracker import REVEALED
from ..models.forecaster import FittedModel, ModelSpec
from ..policies.base import WAIT, Policy, PolicyContext, PolicyDecision
from ..streams.data import StreamData
from ..streams.gate import LabelGate
from ..streams.predictions import prediction_table_columns
from .decision_log import DecisionRow, decision_table_columns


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
    model: FittedModel                                      # the initial model, used for every forecast
    predictions: dict[str, np.ndarray | np.ma.MaskedArray] = field(repr=False)      # columns of PREDICTIONS
    decisions: dict[str, np.ndarray | np.ma.MaskedArray] = field(repr=False)        # columns of DECISIONS
    budget_state: BudgetState = field(repr=False)
    budget_events: tuple[BudgetEvent, ...] = field(repr=False)


def run_stream(stream: StreamData, *, spec: ModelSpec, delay: int, window: int, policy: Policy, budget: BudgetManager,
               config_ref: str | None = None) -> RunResult:
    """One complete run. ``budget`` must be new and belong to this stream."""
    sid, step, gate = stream.stream_id, "setup", None

    def stopped(message: object) -> RunError:
        return RunError(str(message), stream_id=sid, delay=delay, policy=getattr(policy, "name", repr(policy)),
                        session=gate.clock if gate else None, step=step)

    try:
        if not isinstance(policy, Policy) or not isinstance(budget, BudgetManager):
            raise stopped("policy and budget must implement Policy and BudgetManager")
        if budget.state(sid).initial_fit is not None or budget.events(sid):
            raise stopped("the budget manager was already used")
        gate = LabelGate(stream, delay, config_ref=config_ref)
        step = "initial training rows"
        rows = gate.initial_training_rows(window)
        step = "initial fit"
        initial = budget.run_initial_fit(sid, gate.clock, FitJob(spec, rows, delay, version=1))
        if initial.model is None:
            raise stopped(initial.error) from initial.error
        model, log = initial.model, []
        while True:
            step = "forecast"
            s, x = gate.clock, gate.features()
            if x is not None:
                gate.record(model.predict(x), model.model_version)
            step = "feedback"
            released = tuple(gate.take_feedback())
            step = "policy"
            context = PolicyContext(session=s, model_version=model.model_version, feedback=released)
            start = time.perf_counter()
            made = policy.decide(context)
            policy_us = (time.perf_counter() - start) * 1e6
            if not isinstance(made, PolicyDecision) or made.decision != WAIT:
                raise stopped(f"{made!r}: model updates are not part of M3d")
            n_revealed = sum(fb.label_status == REVEALED for fb in released)
            log.append(DecisionRow(
                origin_idx=s, forecast_made=x is not None, model_version_before=model.model_version,
                n_revealed=n_revealed, n_unavailable=len(released) - n_revealed, decision=made.decision,
                reason_code=made.reason_code, fit_attempted=False, model_version_after=model.model_version,
                policy_us=policy_us))
            step = "advance"
            if not gate.advance():
                break
        step = "finish"
        gate.finish()                                       # scoring only: goes into the prediction table, nowhere else
        step = "tables"
        predictions = prediction_table_columns(gate)
        decisions = decision_table_columns(stream, log, predictions, delay=delay, policy=policy.name,
                                           config_ref=config_ref)
        state, events = budget.state(sid), tuple(budget.events(sid))
        if state.n_attempts or state.n_deployed or state.charged_s:
            raise stopped(f"the budget records candidate activity: {state}")
    except RunError:
        raise
    except Exception as e:
        raise stopped(e) from e
    return RunResult(stream_id=sid, data_kind=stream.data_kind, source_sha256=stream.source_sha256, delay=delay,
                     policy=policy.name, window=window, config_ref=config_ref, spec=spec, model=model,
                     predictions=predictions, decisions=decisions, budget_state=state, budget_events=events)
