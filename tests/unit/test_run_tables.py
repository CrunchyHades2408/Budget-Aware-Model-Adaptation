"""Columns of the tables of a stored run (Phase 3 M3h; DATA_SCHEMA §9.13.3 to §9.13.7). Hand-made values."""
from __future__ import annotations

import datetime as dt
import math
from types import SimpleNamespace

import numpy as np
import pytest

from budget_adaptation.budget.protocol import BudgetEvent
from budget_adaptation.experiments import storage
from budget_adaptation.experiments.descriptor import descriptor_ref
from budget_adaptation.models.forecaster import ModelSpec
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.runs import StorageError
from budget_adaptation.persistence.schemas import BUDGET_EVENTS, EVENTS, MODELS, TIMINGS
from budget_adaptation.policies import ErrorThreshold, NoRetraining, PeriodicRetraining
from budget_adaptation.policies.drift_detector import DriftRetraining

SPEC = ModelSpec("ridge", {"alpha": 1.0}, 42)


def shape(schema):
    return [(c.name, c.type.value, c.nullable, c.column_class.value) for c in schema.columns]


def test_schemas_are_those_of_the_approved_design():
    s, i, f, d, b = "string", "int64", "float64", "date32", "bool"
    det, meas, prov = "deterministic", "measured", "provenance"
    assert shape(MODELS) == [
        ("stream_id", s, False, det), ("model_version", s, False, det), ("version", i, False, det),
        ("family", s, False, det), ("seed", i, False, det), ("fit_kind", s, False, det),
        ("deployed_at_idx", i, False, det), ("deployed_at_date", d, True, det), ("n_rows", i, False, det),
        ("first_origin_idx", i, False, det), ("last_origin_idx", i, False, det), ("y_train_mean", f, False, det),
        ("training_sha256", s, False, prov)]
    assert shape(BUDGET_EVENTS) == [
        ("event_idx", i, False, det), ("stream_id", s, False, det), ("origin_idx", i, False, det),
        ("event", s, False, det), ("fit_kind", s, True, det), ("version", i, True, det),
        ("n_deployed_after", i, False, det), ("est_cost_s", f, True, meas), ("deadline_s", f, True, meas),
        ("deadline_unlimited", b, True, det), ("pipeline_fit_s", f, True, meas), ("wall_s", f, True, meas),
        ("charged_s", f, True, meas), ("charged_after_s", f, False, meas), ("since_first_event_s", f, False, meas)]
    assert shape(TIMINGS) == [
        ("timing_idx", i, False, det), ("stream_id", s, False, det), ("item", s, False, det),
        ("origin_idx", i, True, det), ("model_version", s, True, det), ("status", s, False, det),
        ("pipeline_fit_s", f, True, meas), ("charged_s", f, True, meas), ("wall_s", f, False, meas)]
    assert shape(EVENTS) == [
        ("event_idx", i, False, det), ("stream_id", s, False, det), ("origin_idx", i, False, det),
        ("origin_date", d, True, det), ("kind", s, False, det), ("event", s, False, det),
        ("reason_code", s, True, det), ("model_version", s, True, det), ("fit_kind", s, True, det),
        ("source", s, False, det)]
    assert [x.kind for x in (MODELS, BUDGET_EVENTS, TIMINGS)] == [T.TableKind.MEASUREMENT] * 3
    assert EVENTS.kind is T.TableKind.DETERMINISTIC
    assert {x.version for x in (MODELS, BUDGET_EVENTS, TIMINGS, EVENTS)} == {1}


# ------------------------------------------------------------------ budget events and timings
def event(origin, name, at, **over):
    return BudgetEvent(**{"stream_id": "syn", "origin_idx": origin, "event": name, "at_s": at, "fit_kind": None,
                          "version": None, "est_cost_s": None, "deadline_s": None, "pipeline_fit_s": None,
                          "wall_s": None, "charged_s": None, "n_deployed_after": 0, "charged_after_s": 0.0, **over})


LOG = (
    event(10, "FIT_STARTED", 100.0, fit_kind="initial", version=1),
    event(10, "FIT_COMPLETED", 100.5, fit_kind="initial", version=1, pipeline_fit_s=0.25, wall_s=0.5, charged_s=0.0),
    event(12, "ADMISSION_GRANTED", 101.0, est_cost_s=0.25),
    event(12, "FIT_STARTED", 101.5, fit_kind="candidate", version=2, deadline_s=math.inf),
    event(12, "FIT_FAILED", 102.0, fit_kind="candidate", version=2, pipeline_fit_s=0.125, wall_s=0.5, charged_s=0.125,
          charged_after_s=0.125),
    event(13, "ADMISSION_REFUSED", 103.0, est_cost_s=0.25, charged_after_s=0.125),
    event(14, "FIT_STARTED", 104.0, fit_kind="candidate", version=3, deadline_s=2.5, charged_after_s=0.125),
    event(14, "FIT_COMPLETED", 104.5, fit_kind="candidate", version=3, pipeline_fit_s=0.375, wall_s=0.5,
          charged_s=0.375, charged_after_s=0.5),
    event(14, "DEPLOYMENT_REGISTERED", 105.0, version=3, n_deployed_after=1, charged_after_s=0.5),
)


def column(columns, name):
    return columns[name].tolist()


def test_budget_events():
    c = storage.budget_event_columns(LOG)
    assert T.validate_columns(BUDGET_EVENTS, c) == 9
    assert column(c, "event_idx") == list(range(9)) and column(c, "since_first_event_s")[:4] == [0.0, 0.5, 1.0, 1.5]
    assert column(c, "deadline_unlimited") == [None, None, None, True, None, None, False, None, None]
    assert column(c, "deadline_s") == [None] * 6 + [2.5, None, None]                    # never an infinity
    for name in ("origin_idx", "event", "fit_kind", "version", "est_cost_s", "pipeline_fit_s", "wall_s", "charged_s",
                 "n_deployed_after", "charged_after_s"):
        assert column(c, name) == [getattr(e, name) for e in LOG]


def test_timings_hold_every_fit_and_the_run():
    c = storage.timing_columns(SimpleNamespace(stream_id="syn", spec=SPEC, budget_events=LOG), 9.0)
    assert T.validate_columns(TIMINGS, c) == 4
    rows = [tuple(r.values()) for r in storage.rows_of(c)]
    assert rows == [(0, "syn", "initial_fit", 10, "ridge-v1", "completed", 0.25, 0.0, 0.5),
                    (1, "syn", "candidate_fit", 12, "ridge-v2", "failed", 0.125, 0.125, 0.5),
                    (2, "syn", "candidate_fit", 14, "ridge-v3", "completed", 0.375, 0.375, 0.5),
                    (3, "syn", "run_stream", None, None, "completed", None, None, 9.0)]


def test_models():
    def model(v, mean):
        return SimpleNamespace(spec=SPEC, version=v, model_version=f"ridge-v{v}", n_rows=60, first_origin=1,
                               last_origin=60, training_sha256=str(v) * 64, train_mean=mean)
    result = SimpleNamespace(stream_id="syn", models=((1, model(1, 0.5)), (2, model(3, -0.0))))
    dates = [dt.date(2019, 1, k + 1) for k in range(3)]
    c = storage.model_columns(result, SimpleNamespace(session_dates=dates))
    assert T.validate_columns(MODELS, c) == 2
    assert column(c, "fit_kind") == ["initial", "candidate"] and column(c, "version") == [1, 3]
    assert column(c, "deployed_at_date") == dates[1:] and column(c, "deployed_at_idx") == [1, 2]
    assert math.copysign(1, c["y_train_mean"][1]) == -1                                 # the exact value
    c = storage.model_columns(result, SimpleNamespace(session_dates=None))
    assert c["deployed_at_date"].mask.all()


# ------------------------------------------------------------------ timeline
def decisions(*rows, policy="p3_drift_detector"):
    """Rows (session, decision, reason, model in use)."""
    n = len(rows)
    return {"stream_id": np.array(["syn"] * n, dtype=object), "origin_idx": np.array([r[0] for r in rows], np.int64),
            "origin_date": np.ma.MaskedArray(np.zeros(n, "datetime64[D]"), mask=[True] * n),
            "policy": np.array([policy] * n, dtype=object), "decision": np.array([r[1] for r in rows], dtype=object),
            "reason_code": np.array([r[2] for r in rows], dtype=object),
            "model_version_before": np.array([r[3] for r in rows], dtype=object)}


D3 = [(10, "WAIT", "W_NO_ALARM", "ridge-v1"), (11, "WAIT", "W_NO_NEW_LABELS", "ridge-v1"),
      (12, "REJECT", "R_FIT_FAILED", "ridge-v1"), (13, "REJECT", "R_BUDGET_COUNT_EXHAUSTED", "ridge-v1"),
      (14, "RETRAIN", "T_DRIFT_ALARM", "ridge-v1"), (15, "WAIT", "W_NO_ALARM", "ridge-v3"),
      (16, "WAIT", "W_NO_NEW_LABELS", "ridge-v3")]


def timeline(rows, **over):
    c = storage.event_columns(decisions(*rows, **over), storage.budget_event_columns(LOG), "ridge")
    T.validate_columns(EVENTS, c)
    assert column(c, "event_idx") == list(range(len(c["event_idx"])))
    return storage.rows_of(c)


def test_timeline_of_p3():
    """One alarm per model, at its first request, also while the request waits for labels or budget."""
    rows = timeline(D3)
    assert [(r["origin_idx"], r["event"], r["model_version"]) for r in rows] == [
        (10, "FIT_STARTED", "ridge-v1"), (10, "FIT_COMPLETED", "ridge-v1"),
        (11, "DRIFT_ALARM", "ridge-v1"), (11, "UPDATE_REQUEST", "ridge-v1"),
        (12, "UPDATE_REQUEST", "ridge-v1"), (12, "ADMISSION_GRANTED", "ridge-v1"), (12, "FIT_STARTED", "ridge-v2"),
        (12, "FIT_FAILED", "ridge-v2"),
        (13, "UPDATE_REQUEST", "ridge-v1"), (13, "ADMISSION_REFUSED", "ridge-v1"),
        (14, "UPDATE_REQUEST", "ridge-v1"), (14, "FIT_STARTED", "ridge-v3"), (14, "FIT_COMPLETED", "ridge-v3"),
        (14, "DEPLOYMENT_REGISTERED", "ridge-v3"),
        (16, "DRIFT_ALARM", "ridge-v3"), (16, "UPDATE_REQUEST", "ridge-v3")]
    for r in rows:
        assert (r["reason_code"] is not None) == (r["event"] == "UPDATE_REQUEST")
        assert (r["fit_kind"] is not None) == r["event"].startswith("FIT_")
        assert r["source"] == ("budget_events" if r["kind"] == "budget" else "decisions")
    assert {r["event"]: r["kind"] for r in rows if r["kind"] != "budget"} == {"DRIFT_ALARM": "detected",
                                                                           "UPDATE_REQUEST": "request"}


def test_timeline_of_other_policies_has_no_alarm():
    rows = timeline(D3, policy="p1_periodic")
    assert len(rows) == 14 and "DRIFT_ALARM" not in {r["event"] for r in rows}


def test_budget_event_outside_the_stage_is_refused():
    with pytest.raises(StorageError, match="outside the stage"):
        timeline(D3[:4])


# ------------------------------------------------------------------ column builder and configuration
def test_builder_refuses_missing_and_unknown_values():
    with pytest.raises(StorageError, match="timings.wall_s has no value in row 0"):
        storage._columns(TIMINGS, [{"timing_idx": 0, "stream_id": "s", "item": "run_stream", "status": "completed"}])
    with pytest.raises(StorageError, match="no columns"):
        storage._columns(EVENTS, [{**{c.name: "x" for c in EVENTS.columns}, "event_idx": 0, "origin_idx": 0,
                                   "origin_date": None, "note": 1}])
    assert T.validate_columns(EVENTS, storage._columns(EVENTS, [])) == 0


@pytest.mark.parametrize("policy, parameters", [
    (NoRetraining(), {}), (PeriodicRetraining(21), {"period": 21}),
    (ErrorThreshold(0.05, 20), {"tau_e": 0.05, "n_e": 20})], ids=["p0", "p1", "p2"])
def test_configuration(policy, parameters):
    c = storage.run_config(experiment_id="exp_1", stream={"id": "syn"}, spec=SPEC, window=500, delay=5, policy=policy)
    assert c == {"schema_version": 1, "experiment_id": "exp_1", "stage": "validation", "stream": {"id": "syn"},
                 "feature_set": "core18_v1", "model": {"family": "ridge", "params": {"alpha": 1.0}, "seed": 42},
                 "window": 500, "delay": 5,
                 "policy": {"name": policy.name, "parameters": parameters, "descriptor": None,
                            "descriptor_sha256": None},
                 "budget": {"profile": "permissive", "max_deployments": None, "max_charged_seconds": None}}


def test_configuration_of_p3_holds_its_descriptor():
    params = {"delta": 0.002, "clock": 32, "max_buckets": 5, "min_window_length": 5, "grace_period": 10}
    policy = DriftRetraining("adwin", params)
    c = storage.run_config(experiment_id="e", stream={}, spec=SPEC, window=500, delay=0, policy=policy)["policy"]
    assert c["parameters"] == {"detector": "adwin", "params": params}
    assert c["descriptor_sha256"] == descriptor_ref(policy) and c["descriptor"]["params"] == params


def test_other_policies_and_names_are_refused():
    with pytest.raises(StorageError, match="not a policy"):
        storage.run_config(experiment_id="e", stream={}, spec=SPEC, window=5, delay=0, policy=SimpleNamespace(name="x"))
    for name in ("", "A", "a-b", "a/b"):
        with pytest.raises(StorageError, match="experiment ID"):
            storage.run_config(experiment_id=name, stream={}, spec=SPEC, window=5, delay=0, policy=NoRetraining())
