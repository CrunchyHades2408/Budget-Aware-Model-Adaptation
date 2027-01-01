"""Schemas of the Phase 3 run tables, as ``TableSchema`` definitions (A-47, A-57; EXPERIMENTAL_PROTOCOL §2, §8).

``PREDICTIONS`` is the prediction store of one finished run: one row per forecast, in origin order, holding the
forecast and its outcome.

* Nulls: the two dates are null for synthetic streams, ``target_date`` also where the target belongs to the final
  test; ``config_ref`` where none was given; ``y_true`` and ``error`` where the label is unavailable;
  ``unavailable_reason`` where it was revealed.
* ``features_ref`` is the logical identity of the feature row. ``features_sha256`` is the hash of its exact values. It
  is a provenance column because synthetic features may differ in their last bits across platforms (A-40): a
  difference is reported by the comparator and never decides equivalence.

``PREDICTIONS_V2`` is version 2 of the same table (M3g; A-45, A-85, A-99): every column of version 1, unchanged, and
then the two reference forecasts. ``y_hat_zero`` is 0.0. ``y_hat_train_mean`` is the mean target of the training rows of
the model named in ``model_version``, fixed at its fit. Both are for evaluation only; no policy sees them. A run
returns version 2.

``TableSchema`` checks types and nulls per column. Rules between columns are checked where the table is built
(``streams.predictions``).

``DECISIONS`` is the decision log of one finished run: one row per stage session, with or without a forecast.

* ``origin_idx`` is the session. ``n_revealed`` and ``n_unavailable`` count the labels newly released at that session;
  labels released after the last session are in neither.
* ``fit_attempted`` refers to a candidate fit, never to the initial fit. ``model_version_before`` is the model in use at
  the session, ``model_version_after`` the model for the next forecast.
* ``policy_us`` is a measured time: recorded, and outside byte identity and equivalence (A-49).
* Actual values and errors are only in ``PREDICTIONS``. Rules between columns: ``experiments.decision_log``.

``DECISIONS_V2`` is version 2 of the same table, for policies that can update the model (P1, P2; M3e). It has every
column of version 1, unchanged, and then the supporting values of the decision, null where they do not apply. P0 keeps
version 1.

``MODELS``, ``BUDGET_EVENTS``, ``TIMINGS`` and ``EVENTS`` complete the tables of a stored run (M3h; A-99, DATA_SCHEMA
§9.13.3 to §9.13.6). Their columns are built and cross-checked in ``experiments.storage``.
"""
from __future__ import annotations

from .tables import ColumnClass, ColumnSpec, ColumnType, TableKind, TableSchema

_DET, _PROV = ColumnClass.DETERMINISTIC, ColumnClass.PROVENANCE
_INT, _FLOAT, _STR, _DATE = ColumnType.INT64, ColumnType.FLOAT64, ColumnType.STRING, ColumnType.DATE32

PREDICTIONS = TableSchema("predictions", 1, TableKind.MEASUREMENT, (
    ColumnSpec("prediction_id", _STR, False, _DET),             # <stream_id>:<origin_idx>
    ColumnSpec("stream_id", _STR, False, _DET),
    ColumnSpec("origin_idx", _INT, False, _DET),
    ColumnSpec("origin_date", _DATE, True, _DET),
    ColumnSpec("target_idx", _INT, False, _DET),                # origin_idx + 1
    ColumnSpec("target_date", _DATE, True, _DET),
    ColumnSpec("partition", _STR, False, _DET),                 # of the origin
    ColumnSpec("delay", _INT, False, _DET),
    ColumnSpec("reveal_idx", _INT, False, _DET),                # target_idx + delay
    ColumnSpec("model_version", _STR, False, _DET),
    ColumnSpec("features_ref", _STR, False, _DET),
    ColumnSpec("config_ref", _STR, True, _DET),
    ColumnSpec("y_hat", _FLOAT, False, _DET),
    ColumnSpec("label_status", _STR, False, _DET),              # revealed | unavailable
    ColumnSpec("unavailable_reason", _STR, True, _DET),         # MISSING_LABEL | WITHHELD_FINAL_TEST
    ColumnSpec("y_true", _FLOAT, True, _DET),
    ColumnSpec("error", _FLOAT, True, _DET),                    # y_true - y_hat
    ColumnSpec("revealed_at_idx", _INT, False, _DET),
    ColumnSpec("features_sha256", _STR, False, _PROV),
))

PREDICTIONS_V2 = TableSchema("predictions", 2, TableKind.MEASUREMENT, (
    *PREDICTIONS.columns,
    ColumnSpec("y_hat_zero", _FLOAT, False, _DET),              # 0.0
    ColumnSpec("y_hat_train_mean", _FLOAT, False, _DET),        # mean training target of model_version
))

DECISIONS = TableSchema("decisions", 1, TableKind.MEASUREMENT, (
    ColumnSpec("stream_id", _STR, False, _DET),
    ColumnSpec("origin_idx", _INT, False, _DET),
    ColumnSpec("origin_date", _DATE, True, _DET),
    ColumnSpec("delay", _INT, False, _DET),
    ColumnSpec("policy", _STR, False, _DET),
    ColumnSpec("config_ref", _STR, True, _DET),
    ColumnSpec("forecast_made", ColumnType.BOOL, False, _DET),
    ColumnSpec("model_version_before", _STR, False, _DET),
    ColumnSpec("n_revealed", _INT, False, _DET),
    ColumnSpec("n_unavailable", _INT, False, _DET),
    ColumnSpec("decision", _STR, False, _DET),                  # WAIT | RETRAIN | REJECT
    ColumnSpec("reason_code", _STR, False, _DET),               # approved codes only (A-52)
    ColumnSpec("fit_attempted", ColumnType.BOOL, False, _DET),
    ColumnSpec("model_version_after", _STR, False, _DET),
    ColumnSpec("policy_us", _FLOAT, False, ColumnClass.MEASURED),
))

DECISIONS_V2 = TableSchema("decisions", 2, TableKind.MEASUREMENT, (
    *DECISIONS.columns,
    ColumnSpec("elapsed_sessions", _INT, True, _DET),           # P1: sessions since the deployment
    ColumnSpec("n_errors", _INT, True, _DET),                   # P2: revealed errors of the current model
    ColumnSpec("mae_reference", _FLOAT, True, _DET),            # P2: MAE of its first n_e errors
    ColumnSpec("mae_recent", _FLOAT, True, _DET),               # P2: MAE of its last n_e errors
))

# ------------------------------------------------------------------ further tables of a stored run (M3h; A-99)
_BOOL, _MEAS = ColumnType.BOOL, ColumnClass.MEASURED

MODELS = TableSchema("models", 1, TableKind.MEASUREMENT, (      # one row per deployed model, in order
    ColumnSpec("stream_id", _STR, False, _DET),
    ColumnSpec("model_version", _STR, False, _DET),
    ColumnSpec("version", _INT, False, _DET),
    ColumnSpec("family", _STR, False, _DET),
    ColumnSpec("seed", _INT, False, _DET),
    ColumnSpec("fit_kind", _STR, False, _DET),                  # initial | candidate
    ColumnSpec("deployed_at_idx", _INT, False, _DET),
    ColumnSpec("deployed_at_date", _DATE, True, _DET),
    ColumnSpec("n_rows", _INT, False, _DET),
    ColumnSpec("first_origin_idx", _INT, False, _DET),
    ColumnSpec("last_origin_idx", _INT, False, _DET),
    ColumnSpec("y_train_mean", _FLOAT, False, _DET),
    ColumnSpec("training_sha256", _STR, False, _PROV),
))

BUDGET_EVENTS = TableSchema("budget_events", 1, TableKind.MEASUREMENT, (       # one row per ``BudgetEvent``
    ColumnSpec("event_idx", _INT, False, _DET),
    ColumnSpec("stream_id", _STR, False, _DET),
    ColumnSpec("origin_idx", _INT, False, _DET),
    ColumnSpec("event", _STR, False, _DET),
    ColumnSpec("fit_kind", _STR, True, _DET),
    ColumnSpec("version", _INT, True, _DET),
    ColumnSpec("n_deployed_after", _INT, False, _DET),
    ColumnSpec("est_cost_s", _FLOAT, True, _MEAS),
    ColumnSpec("deadline_s", _FLOAT, True, _MEAS),              # null if there is none or it is unlimited
    ColumnSpec("deadline_unlimited", _BOOL, True, _DET),        # null if the event has no deadline
    ColumnSpec("pipeline_fit_s", _FLOAT, True, _MEAS),
    ColumnSpec("wall_s", _FLOAT, True, _MEAS),
    ColumnSpec("charged_s", _FLOAT, True, _MEAS),
    ColumnSpec("charged_after_s", _FLOAT, False, _MEAS),
    ColumnSpec("since_first_event_s", _FLOAT, False, _MEAS),
))

TIMINGS = TableSchema("timings", 1, TableKind.MEASUREMENT, (    # one row per fit, then one for the run
    ColumnSpec("timing_idx", _INT, False, _DET),
    ColumnSpec("stream_id", _STR, False, _DET),
    ColumnSpec("item", _STR, False, _DET),                      # initial_fit | candidate_fit | run_stream
    ColumnSpec("origin_idx", _INT, True, _DET),
    ColumnSpec("model_version", _STR, True, _DET),
    ColumnSpec("status", _STR, False, _DET),                    # completed | failed
    ColumnSpec("pipeline_fit_s", _FLOAT, True, _MEAS),
    ColumnSpec("charged_s", _FLOAT, True, _MEAS),
    ColumnSpec("wall_s", _FLOAT, False, _MEAS),
))

EVENTS = TableSchema("events", 1, TableKind.DETERMINISTIC, (    # derived from decisions and budget_events only
    ColumnSpec("event_idx", _INT, False, _DET),
    ColumnSpec("stream_id", _STR, False, _DET),
    ColumnSpec("origin_idx", _INT, False, _DET),
    ColumnSpec("origin_date", _DATE, True, _DET),
    ColumnSpec("kind", _STR, False, _DET),                      # detected | request | budget
    ColumnSpec("event", _STR, False, _DET),                     # DRIFT_ALARM | UPDATE_REQUEST | event of budget_events
    ColumnSpec("reason_code", _STR, True, _DET),
    ColumnSpec("model_version", _STR, True, _DET),
    ColumnSpec("fit_kind", _STR, True, _DET),
    ColumnSpec("source", _STR, False, _DET),                    # decisions | budget_events
))


# ------------------------------------------------------------------ Phase 4 (M4d, M4e; A-112, DATA_SCHEMA §9.14)
# Runs with limits. The Phase 3 versions above are not changed and not converted. Values that come from measured times are
# ``measured``: they are outside A-49 identity and inside the replay digest (A-110).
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
