"""Budget-manager interface and accounting of the permissive manager (Phase 3 M3d; ADR-004, A-43)."""
from __future__ import annotations

import dataclasses
import inspect
import math
import time

import numpy as np
import pytest

from budget_adaptation.budget import (Admission, BudgetError, BudgetEvent, BudgetManager, BudgetState, FitJob,
                                      PermissiveBudgetManager)
from budget_adaptation.experiments.config import load_budgets_config, load_models_config
from budget_adaptation.features.core import FEATURES
from budget_adaptation.models import ModelError, ModelSpec, forecaster
from budget_adaptation.streams import TrainingRows

SID = "real_AAA"
RIDGE = ModelSpec("ridge", load_models_config().family_params("ridge"), 42)
METHODS = ["run_initial_fit", "admit", "run_fit", "register_deployment", "state", "events"]


def job(version=1, delay=5, n=60) -> FitJob:
    rng = np.random.default_rng(3)
    X = rng.normal(size=(n, len(FEATURES)))
    return FitJob(RIDGE, TrainingRows(np.arange(n), X, 0.01 * X[:, 0] + 0.001 * rng.normal(size=n)), delay, version)


def started() -> PermissiveBudgetManager:
    b = PermissiveBudgetManager(SID)
    b.run_initial_fit(SID, 100, job())
    return b


def counters(b) -> tuple:
    s = b.state(SID)
    return s.n_attempts, s.n_completed, s.n_failed, s.n_deployed, s.n_blocked_count, s.n_blocked_time


def names(b, start=0) -> list:
    return [(e.event, e.fit_kind) for e in b.events(SID)[start:]]


def break_fits(monkeypatch):
    """From now on every fit takes at least 20 ms and then fails."""
    def broken(*a, **k):
        time.sleep(0.02)
        raise ZeroDivisionError("broken")
    monkeypatch.setattr("sklearn.preprocessing.StandardScaler.fit_transform", broken)


# ------------------------------------------------------------------ interface
def test_interface_is_section_10_plus_the_approved_additions():
    public = [n for n, _ in inspect.getmembers(BudgetManager, inspect.isfunction) if not n.startswith("_")]
    assert sorted(public) == sorted(METHODS)                  # no estimate_cost
    parameters = {n: list(inspect.signature(getattr(BudgetManager, n)).parameters)[1:] for n in METHODS}
    assert parameters == {
        "run_initial_fit": ["stream_id", "origin_idx", "job"], "admit": ["stream_id", "origin_idx", "est_cost_s"],
        "run_fit": ["stream_id", "origin_idx", "job", "deadline_s"],
        "register_deployment": ["stream_id", "origin_idx", "new_version"], "state": ["stream_id"],
        "events": ["stream_id"]}
    for n in METHODS:
        assert list(inspect.signature(getattr(PermissiveBudgetManager, n)).parameters)[1:] == parameters[n]
    assert isinstance(PermissiveBudgetManager(SID), BudgetManager)


def test_manager_agrees_with_the_approved_configuration():
    cfg, s = load_budgets_config(), PermissiveBudgetManager(SID).state(SID)
    assert (s.max_deployments, s.max_charged_seconds) == (
        cfg.profiles.permissive.max_deployments, cfg.profiles.permissive.max_charged_seconds) == (None, None)
    a = cfg.accounting
    assert (a.clock, a.charged_interval, a.initial_fit_charged, a.failed_fit_charged, a.threads) == (
        "perf_counter", "pipeline_fit", False, True, 1)


def test_a_new_manager_is_empty():
    b = PermissiveBudgetManager(SID)
    assert b.events(SID) == () and b.state(SID) == BudgetState(SID, None, None, None, 0, 0, 0, 0, 0, 0, 0.0)


# ------------------------------------------------------------------ initial fit
def test_initial_fit_is_recorded_and_not_charged():
    b = PermissiveBudgetManager(SID)
    r = b.run_initial_fit(SID, 984, job())
    assert r.status == "completed" and r.error is None and r.model.model_version == "ridge-v1"
    assert (r.model.stream_id, r.model.delay) == (SID, 5)
    assert 0 < r.pipeline_fit_s < r.wall_s and r.charged_s == 0.0
    s = b.state(SID)
    assert dataclasses.asdict(s.initial_fit) == {"status": "completed", "origin_idx": 984, "model_version": "ridge-v1",
                                                 "pipeline_fit_s": r.pipeline_fit_s, "wall_s": r.wall_s}
    assert counters(b) == (0,) * 6 and s.charged_s == 0.0
    assert names(b) == [("FIT_STARTED", "initial"), ("FIT_COMPLETED", "initial")]
    done = b.events(SID)[1]
    assert (done.origin_idx, done.version, done.pipeline_fit_s, done.wall_s, done.charged_s, done.n_deployed_after,
            done.charged_after_s) == (984, 1, r.pipeline_fit_s, r.wall_s, 0.0, 0, 0.0)


def test_failed_initial_fit(monkeypatch):
    break_fits(monkeypatch)
    b = PermissiveBudgetManager(SID)
    r = b.run_initial_fit(SID, 984, job())
    assert r.status == "failed" and r.model is None and isinstance(r.error, ModelError)
    assert r.pipeline_fit_s >= 0.015 and r.charged_s == 0.0
    assert names(b) == [("FIT_STARTED", "initial"), ("FIT_FAILED", "initial")] and counters(b) == (0,) * 6
    first = b.state(SID).initial_fit
    assert (first.status, first.model_version) == ("failed", None) and b.state(SID).charged_s == 0.0
    with pytest.raises(BudgetError, match="already had"):
        b.run_initial_fit(SID, 984, job())
    with pytest.raises(BudgetError, match="completed initial fit"):
        b.admit(SID, 985, 0.0)


def test_second_initial_fit_is_refused():
    b = started()
    with pytest.raises(BudgetError, match="already had"):
        b.run_initial_fit(SID, 100, job())
    assert len(b.events(SID)) == 2


@pytest.mark.parametrize("bad", [job(delay=-1), dataclasses.replace(job(), rows=None)])
def test_refused_input_is_not_a_fit(bad):
    b = PermissiveBudgetManager(SID)
    with pytest.raises(ModelError):
        b.run_initial_fit(SID, 100, bad)
    assert b.events(SID) == () and b.state(SID).initial_fit is None
    b = started()
    b.admit(SID, 120, 0.0)
    before = b.state(SID), b.events(SID)
    with pytest.raises(ModelError):
        b.run_fit(SID, 120, dataclasses.replace(bad, version=2), 1.0)
    assert (b.state(SID), b.events(SID)) == before            # neither an attempt nor a failed fit


def test_initial_model_has_version_1():
    with pytest.raises(BudgetError, match="version 1"):
        PermissiveBudgetManager(SID).run_initial_fit(SID, 100, job(version=2))
    with pytest.raises(BudgetError, match="FitJob"):
        PermissiveBudgetManager(SID).run_initial_fit(SID, 100, None)


# ------------------------------------------------------------------ candidates (used from M3e on)
def test_candidate_accounting():
    b = started()
    assert b.admit(SID, 120, 0.5) == Admission(True, None)
    r = b.run_fit(SID, 120, job(version=2), 9.0)
    assert counters(b) == (1, 1, 0, 0, 0, 0)                  # completed, not deployed yet
    b.register_deployment(SID, 120, 2)
    assert counters(b) == (1, 1, 0, 1, 0, 0)
    assert r.charged_s == r.pipeline_fit_s == b.state(SID).charged_s and 0 < r.pipeline_fit_s < r.wall_s
    assert names(b, 2) == [("ADMISSION_GRANTED", None), ("FIT_STARTED", "candidate"), ("FIT_COMPLETED", "candidate"),
                           ("DEPLOYMENT_REGISTERED", None)]
    grant, start, done, deployed = b.events(SID)[2:]
    assert grant.est_cost_s == 0.5 and start.deadline_s == done.deadline_s == 9.0
    assert done.charged_after_s == r.charged_s and done.n_deployed_after == 0
    assert (deployed.version, deployed.n_deployed_after, deployed.charged_after_s) == (2, 1, r.charged_s)
    times = [e.at_s for e in b.events(SID)]
    assert times == sorted(times) and done.at_s - start.at_s == r.pipeline_fit_s


def test_failed_candidate_is_charged_and_never_deployed(monkeypatch):
    b = started()
    b.admit(SID, 120, 0.0)
    break_fits(monkeypatch)
    r = b.run_fit(SID, 120, job(version=2), 1.0)
    assert r.status == "failed" and r.model is None and r.charged_s == r.pipeline_fit_s >= 0.015
    assert names(b, 3) == [("FIT_STARTED", "candidate"), ("FIT_FAILED", "candidate")]
    assert counters(b) == (1, 0, 1, 0, 0, 0)
    assert b.state(SID).charged_s == r.pipeline_fit_s
    with pytest.raises(BudgetError, match="not a completed candidate"):
        b.register_deployment(SID, 120, 2)


def test_failed_then_successful_candidate(monkeypatch):
    """The failed attempt uses no version number, and both attempts are charged."""
    b = started()
    b.admit(SID, 120, 0.0)
    with monkeypatch.context() as m:
        m.setattr("sklearn.preprocessing.StandardScaler.fit_transform", lambda *a, **k: 1 / 0)
        bad = b.run_fit(SID, 120, job(version=2), 1.0)
    b.admit(SID, 121, 0.0)
    good = b.run_fit(SID, 121, job(version=2), 1.0)
    b.register_deployment(SID, 121, 2)
    assert counters(b) == (2, 1, 1, 1, 0, 0) and good.model.version == 2
    assert b.state(SID).charged_s == bad.pipeline_fit_s + good.pipeline_fit_s
    b.admit(SID, 122, 0.0)
    with pytest.raises(BudgetError, match="version 3"):
        b.run_fit(SID, 122, job(version=2), 1.0)


def test_only_the_pipeline_fit_is_charged(monkeypatch):
    b, fingerprint = started(), forecaster._fingerprint

    def slow(*a, **k):
        time.sleep(0.05)
        return fingerprint(*a, **k)
    monkeypatch.setattr(forecaster, "_fingerprint", slow)
    b.admit(SID, 120, 0.0)
    r = b.run_fit(SID, 120, job(version=2), 1.0)
    assert r.wall_s >= 0.045 and r.wall_s - r.pipeline_fit_s >= 0.045 and r.charged_s == r.pipeline_fit_s


def test_it_never_blocks_and_does_not_enforce_the_deadline():
    b = started()
    for k in range(200):
        assert b.admit(SID, 101 + k, 1e12) == Admission(True, None)
    r = b.run_fit(SID, 300, job(version=2), 0.0)              # the deadline has already passed
    assert r.status == "completed" and b.events(SID)[-1].deadline_s == 0.0
    b.admit(SID, 301, 0.0)
    b.run_fit(SID, 301, job(version=2), math.inf)
    s = b.state(SID)
    assert (s.n_blocked_count, s.n_blocked_time, s.max_deployments, s.max_charged_seconds) == (0, 0, None, None)


# ------------------------------------------------------------------ refused calls
@pytest.mark.parametrize("value", [-1.0, math.nan, None, "1", True, np.float64(1)])
def test_invalid_seconds(value):
    b = started()
    if value is not None:                                     # None is an unknown estimate (M3e), tested below
        with pytest.raises(BudgetError, match="est_cost_s"):
            b.admit(SID, 120, value)
    b.admit(SID, 120, 1.0)
    with pytest.raises(BudgetError, match="deadline_s"):
        b.run_fit(SID, 120, job(version=2), value)
    with pytest.raises(BudgetError, match="est_cost_s"):
        b.admit(SID, 120, math.inf)
    assert counters(b) == (0,) * 6


def test_unknown_estimate_is_admitted_and_recorded_as_unknown():
    """Not as zero: an estimate of 0.0 stays distinguishable."""
    b = started()
    assert b.admit(SID, 120, None) == b.admit(SID, 121, 0.0) == Admission(True, None)
    unknown, zero = b.events(SID)[-2:]
    assert (unknown.event, unknown.est_cost_s, zero.est_cost_s) == ("ADMISSION_GRANTED", None, 0.0)
    b.admit(SID, 122, None)
    r = b.run_fit(SID, 122, job(version=2), math.inf)
    assert r.status == "completed" and b.state(SID).charged_s == r.pipeline_fit_s and counters(b) == (1, 1, 0, 0, 0, 0)


@pytest.mark.parametrize("session", [-1, 99, 1.0, None, True, "120"])
def test_invalid_or_earlier_sessions(session):
    b = started()
    if session is None:                                       # state and events take no session; the others need one
        session = np.int64(120)
    with pytest.raises(BudgetError):
        b.admit(SID, session, 0.0)
    assert len(b.events(SID)) == 2


def test_another_stream_is_refused_everywhere():
    b = started()
    calls = {"run_initial_fit": (100, job()), "admit": (120, 0.0), "run_fit": (120, job(2), 1.0),
             "register_deployment": (120, 2), "state": (), "events": ()}
    assert list(calls) == METHODS
    for name, args in calls.items():
        with pytest.raises(BudgetError, match="belongs to"):
            getattr(b, name)("real_BBB", *args)
    for bad in ("", None, 3):
        with pytest.raises(BudgetError):
            PermissiveBudgetManager(bad)


def test_calls_out_of_order():
    with pytest.raises(BudgetError, match="completed initial fit"):
        PermissiveBudgetManager(SID).admit(SID, 100, 0.0)
    b = started()
    with pytest.raises(BudgetError, match="no admission"):
        b.run_fit(SID, 120, job(version=2), 1.0)
    b.admit(SID, 120, 0.0)
    with pytest.raises(BudgetError, match="no admission"):
        b.run_fit(SID, 121, job(version=2), 1.0)              # an admission is for its own session
    with pytest.raises(BudgetError, match="not a completed candidate"):
        b.register_deployment(SID, 121, 2)
    b.admit(SID, 121, 0.0)
    b.run_fit(SID, 121, job(version=2), 1.0)
    with pytest.raises(BudgetError, match="no admission"):
        b.run_fit(SID, 121, job(version=2), 1.0)              # and for one fit
    with pytest.raises(BudgetError, match="not a completed candidate"):
        b.register_deployment(SID, 121, 3)
    b.register_deployment(SID, 121, 2)
    with pytest.raises(BudgetError, match="not a completed candidate"):
        b.register_deployment(SID, 121, 2)
    assert counters(b) == (1, 1, 0, 1, 0, 0)


def test_streams_have_separate_budgets():
    a, b = started(), PermissiveBudgetManager("real_BBB")
    b.run_initial_fit("real_BBB", 100, job())
    a.admit(SID, 120, 0.0)
    a.run_fit(SID, 120, job(version=2), 1.0)
    s = b.state("real_BBB")
    assert (s.n_attempts, s.charged_s, len(b.events("real_BBB"))) == (0, 0.0, 2)


def test_records_are_immutable_snapshots():
    b = started()
    s, e = b.state(SID), b.events(SID)
    b.admit(SID, 120, 0.0)
    assert len(e) == 2 and type(e) is tuple and isinstance(e[0], BudgetEvent)
    with pytest.raises(dataclasses.FrozenInstanceError):
        s.n_attempts = 1
