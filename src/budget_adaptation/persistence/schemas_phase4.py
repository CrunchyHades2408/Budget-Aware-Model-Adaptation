"""Schemas of the tables of a run with limits (Phase 4 M4d, M4e; A-112, DATA_SCHEMA §9.14).

They are in a module of their own because ``schemas.py`` belongs to the code that identifies the Phase 3 comparison tables
(``reporting.generations.CODE``) and must not change. The Phase 3 versions are neither changed nor converted.

Values that come from measured times are ``measured``: outside A-49 identity, inside the replay digest (A-110).
``PREDICTIONS_V2`` and ``MODELS`` are used as they are.
"""
from __future__ import annotations

from .schemas import _BOOL, _DATE, _DET, _FLOAT, _INT, _MEAS, _PROV, _STR, BUDGET_EVENTS, DECISIONS_V2, EVENTS, TIMINGS
from .tables import ColumnSpec, TableKind, TableSchema

DECISIONS_V3 = TableSchema("decisions", 3, TableKind.MEASUREMENT, (
    *DECISIONS_V2.columns,
    ColumnSpec("trigger", _STR, True, _DET),                    # the policy's request, whatever became of it
    ColumnSpec("attempt_idx", _INT, True, _DET),                # the candidate fit of this session
    ColumnSpec("remaining_deployments", _INT, False, _DET),     # before the decision
    ColumnSpec("remaining_s", _FLOAT, False, _MEAS),
    ColumnSpec("next_cost_s", _FLOAT, False, _MEAS),
    ColumnSpec("sessions_since_attempt", _INT, True, _DET),     # BAAP-v1 from here on
    ColumnSpec("skill_recent", _FLOAT, True, _DET),
    ColumnSpec("skill_reference", _FLOAT, True, _DET),
    ColumnSpec("deterioration", _FLOAT, True, _DET),
    ColumnSpec("cost_fraction", _FLOAT, True, _MEAS),
    ColumnSpec("threshold", _FLOAT, True, _MEAS),
    ColumnSpec("alarm", _BOOL, True, _DET),
    ColumnSpec("no_evidence_cause", _STR, True, _DET),
))

BUDGET_EVENTS_V2 = TableSchema("budget_events", 2, TableKind.MEASUREMENT, (
    *BUDGET_EVENTS.columns,
    ColumnSpec("reason", _STR, True, _DET),                     # the binding limit, or the code of a failed fit
    ColumnSpec("attempt_idx", _INT, True, _DET),
    ColumnSpec("supplied_cost_s", _FLOAT, True, _MEAS),
    ColumnSpec("charge_basis", _STR, True, _DET),
    ColumnSpec("overrun_s", _FLOAT, True, _MEAS),
    ColumnSpec("uncertainty_s", _FLOAT, True, _MEAS),
))

TIMINGS_V2 = TableSchema("timings", 2, TableKind.MEASUREMENT, (  # also worker starts, warm-ups and evaluations
    *TIMINGS.columns,
    ColumnSpec("attempt_idx", _INT, True, _DET),
))

EVENTS_V2 = TableSchema("events", 2, TableKind.DETERMINISTIC, (  # also rejected candidates
    *EVENTS.columns,
    ColumnSpec("attempt_idx", _INT, True, _DET),
))

ATTEMPTS = TableSchema("attempts", 1, TableKind.MEASUREMENT, (   # one row per candidate fit that was started
    ColumnSpec("attempt_id", _STR, False, _DET),                # <stream_id>:a<attempt_idx>
    ColumnSpec("attempt_idx", _INT, False, _DET),
    ColumnSpec("stream_id", _STR, False, _DET),
    ColumnSpec("symbol", _STR, True, _DET),
    ColumnSpec("family", _STR, False, _DET),
    ColumnSpec("policy", _STR, False, _DET),
    ColumnSpec("profile", _STR, False, _DET),
    ColumnSpec("delay", _INT, False, _DET),
    ColumnSpec("origin_idx", _INT, False, _DET),
    ColumnSpec("origin_date", _DATE, True, _DET),
    ColumnSpec("trigger", _STR, False, _DET),
    ColumnSpec("current_version", _STR, False, _DET),
    ColumnSpec("candidate_version", _STR, False, _DET),
    ColumnSpec("training_sha256", _STR, False, _PROV),
    ColumnSpec("admitted", _BOOL, False, _DET),                 # always true: a refused request is no attempt
    ColumnSpec("est_cost_s", _FLOAT, False, _MEAS),
    ColumnSpec("remaining_deployments_before", _INT, False, _DET),
    ColumnSpec("remaining_s_before", _FLOAT, False, _MEAS),     # the allowance
    ColumnSpec("worker_started", _BOOL, False, _DET),
    ColumnSpec("outcome", _STR, False, _DET),                   # of the fit
    ColumnSpec("timeout_kind", _STR, True, _DET),
    ColumnSpec("error", _STR, True, _PROV),
    ColumnSpec("charged_s", _FLOAT, False, _MEAS),
    ColumnSpec("charge_basis", _STR, False, _DET),
    ColumnSpec("uncertainty_s", _FLOAT, False, _MEAS),
    ColumnSpec("overrun_s", _FLOAT, False, _MEAS),
    ColumnSpec("before_fit_s", _FLOAT, False, _MEAS),
    ColumnSpec("after_fit_s", _FLOAT, False, _MEAS),
    ColumnSpec("detected_after_deadline_s", _FLOAT, True, _MEAS),
    ColumnSpec("stop_latency_s", _FLOAT, True, _MEAS),
    ColumnSpec("holdout_first_origin_idx", _INT, True, _DET),   # only with an acceptance test
    ColumnSpec("holdout_last_origin_idx", _INT, True, _DET),
    ColumnSpec("holdout_n", _INT, True, _DET),
    ColumnSpec("holdout_mae_candidate", _FLOAT, True, _DET),
    ColumnSpec("holdout_mae_current", _FLOAT, True, _DET),
    ColumnSpec("holdout_skill_candidate", _FLOAT, True, _DET),
    ColumnSpec("evaluation_s", _FLOAT, True, _MEAS),
    ColumnSpec("accepted", _BOOL, True, _DET),                  # null without an acceptance test
    ColumnSpec("deployed", _BOOL, False, _DET),
    ColumnSpec("result", _STR, False, _DET),                    # DEPLOYED, or the reason code of the rejection
    ColumnSpec("remaining_deployments_after", _INT, False, _DET),
    ColumnSpec("remaining_s_after", _FLOAT, False, _MEAS),
))
