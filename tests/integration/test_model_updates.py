"""P1 and P2 in the run loop: one shared update lifecycle (Phase 3 M3e). Invented data; nothing here is a result.

The streams are short (40 and 45 sessions), so most tests use a period of 7 sessions and windows of 4 errors. The
approved settings run once at full synthetic size.
"""
from __future__ import annotations

import ast
import dataclasses
import inspect
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import budget_adaptation
from budget_adaptation.budget import Admission, BudgetError, PermissiveBudgetManager
from budget_adaptation.experiments import runner, updates
from budget_adaptation.experiments.decision_log import DecisionLogError, decision_table_columns_v2
from budget_adaptation.experiments.runner import RunError, run_stream
from budget_adaptation.experiments.updates import UpdateError, check_accounting
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.compare import Outcome, compare_tables
from budget_adaptation.persistence.schemas import DECISIONS, DECISIONS_V2, PREDICTIONS, PREDICTIONS_V2
from budget_adaptation.policies import Diagnostics, ErrorThreshold, PeriodicRetraining, PolicyDecision
from budget_adaptation.streams import LabelGate, load_real_streams, synthetic_stream
from tests.fixtures.streams import SYMBOLS, small_synthetic
from tests.integration.test_model_prequential import (CONFIG, DELAYS, FAMILIES, REPO, VARIANTS, W, run, small_build,
                                                      spec, synthetic)
from tests.integration.test_run_loop import p0, version_1

each_family = pytest.mark.parametrize("family", FAMILIES)
each_delay = pytest.mark.parametrize("delay", DELAYS)
each_kind = pytest.mark.parametrize("kind", ["real", "synthetic"])
FIT = "sklearn.preprocessing.StandardScaler.fit_transform"
PERIOD, TAU, N_E = 7, 0.05, 4


def p1():
    return PeriodicRetraining(PERIOD)


def p2():
    return ErrorThreshold(TAU, N_E)


class Scripted:
    """Asks for an update at fixed sessions."""
    name = "scripted"

    def __init__(self, *sessions):
        self.sessions = sessions

    def decide(self, context):
        if context.session in self.sessions:
            return PolicyDecision("RETRAIN", "T_PERIODIC")
        return PolicyDecision("WAIT", "W_PERIOD_NOT_ELAPSED")


def go(stream, policy, family="ridge", delay=5, **over):
    return run_stream(stream, **{"spec": spec(family), "delay": delay, "window": W, "policy": policy,
                                 "budget": PermissiveBudgetManager(stream.stream_id), "config_ref": "cfg", **over})


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    return load_real_streams(small_build().write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


@pytest.fixture(scope="module")
def synth():
    return synthetic()


def stream_of(kind, real, synth):
    return real["AAA"] if kind == "real" else synth


def sessions(out, *codes) -> list:
    d = out.decisions
    return [s for s, c in zip(d["origin_idx"].tolist(), d["reason_code"]) if c in codes]


def newest_label(stream, s, delay) -> int:
    """The newest origin whose label may be used for training at session s, from the private labels."""
    return max(t for t in range(s - delay) if stream._labels.ok(t) and t < stream.stage_end - 1)


def same(a, b) -> bool:
    """Deterministic content of both tables and every training fingerprint are identical."""
    return [(s, m.model_version, m.training_sha256) for s, m in a.models] == [
        (s, m.model_version, m.training_sha256) for s, m in b.models] and all(
        T.deterministic_projection_bytes(schema, x, variant=v) == T.deterministic_projection_bytes(schema, y, variant=v)
        for v in VARIANTS for schema, x, y in ((PREDICTIONS_V2, a.predictions, b.predictions),
                                               (a.decisions_schema, a.decisions, b.decisions)))


def check_against_driver(stream, out, family, delay, deployed):
    """The M3c test driver, told when to refit, gives the same models and the same prediction table, bit for bit."""
    driver = run(stream, family, delay, refits=tuple(deployed))
    assert [(s, m.model_version, m.training_sha256) for s, m in out.models] == [
        (s, m.model_version, m.training_sha256) for s, m in driver["models"]]
    assert [s for s, _ in out.models] == [stream.stage_start, *deployed]
    assert T.table_bytes(PREDICTIONS, version_1(out.predictions), variant=VARIANTS[1]) == T.table_bytes(
        PREDICTIONS, driver["table"], variant=VARIANTS[1])
    p, first_use = out.predictions, {}
    for t, v in zip(p["origin_idx"].tolist(), p["model_version"]):
        first_use.setdefault(v, t)
    for k, s in enumerate(deployed, start=2):                 # never in the session of its deployment
        assert first_use.get(f"{family}-v{k}", stream.stage_end) > s
    for s, m in out.models[1:]:
        assert (m.n_rows, m.last_origin) == (W, newest_label(stream, s, delay))


def check_records(out, deployed):
    """Decision log, counters and events agree; written out here independently of check_accounting."""
    d, st, events = out.decisions, out.budget_state, out.budget_events
    retrain = np.flatnonzero(d["decision"] == "RETRAIN")
    assert (d["origin_idx"][retrain]).tolist() == deployed and d["fit_attempted"][retrain].all()
    number = [int(v.rsplit("-v", 1)[1]) for v in d["model_version_after"]]
    assert number == [1 + sum(q <= s for q in deployed) for s in d["origin_idx"].tolist()]
    assert (st.n_completed, st.n_deployed) == (len(deployed),) * 2 and st.n_attempts == d["fit_attempted"].sum()
    candidate = [e for e in events if e.fit_kind == "candidate" and e.event != "FIT_STARTED"]
    assert len(candidate) == st.n_attempts and all(e.charged_s == e.pipeline_fit_s > 0 for e in candidate)
    assert st.charged_s == pytest.approx(sum(e.pipeline_fit_s for e in candidate), rel=1e-12)
    assert all(e.wall_s > e.pipeline_fit_s for e in candidate)
    grants = [e for e in events if e.event == "ADMISSION_GRANTED"]
    assert len(grants) == st.n_attempts and all(e.est_cost_s is None for e in grants)
    assert all(e.deadline_s == math.inf for e in events if e.fit_kind == "candidate")
    assert [e.event for e in events[:2]] == ["FIT_STARTED", "FIT_COMPLETED"] and events[1].charged_s == 0.0


# ------------------------------------------------------------------ P1
@each_delay
@each_kind
@each_family
def test_p1_run(real, synth, family, kind, delay):
    stream = stream_of(kind, real, synth)
    out = go(stream, p1(), family, delay)
    # the rule, written out: s - s_k >= P and a labelled row newer than the deployed model's window
    s_k, window_end, deployed, no_label = stream.stage_start, stream.stage_start - 1 - delay, [], []
    for s in range(stream.stage_start, stream.stage_end):
        if s - s_k >= PERIOD:
            if newest_label(stream, s, delay) > window_end:
                s_k, window_end = s, newest_label(stream, s, delay)
                deployed.append(s)
            else:
                no_label.append(s)
    assert len(deployed) >= 4
    assert sessions(out, "T_PERIODIC") == deployed and sessions(out, "W_NO_NEW_LABELS") == no_label
    waiting = sessions(out, "W_PERIOD_NOT_ELAPSED")
    assert len(deployed) + len(no_label) + len(waiting) == stream.stage_end - stream.stage_start
    check_against_driver(stream, out, family, delay, deployed)
    check_records(out, deployed)
    d = out.decisions
    starts = [stream.stage_start, *deployed]
    assert d["elapsed_sessions"].tolist() == [s - max(q for q in starts if q < s or q == stream.stage_start)
                                              for s in d["origin_idx"].tolist()]
    assert all(d[c].mask.all() for c in ("n_errors", "mae_reference", "mae_recent"))


# ------------------------------------------------------------------ P2
def p2_by_hand(stream, p, tau, n_e) -> tuple[list, dict]:
    """Requests and (n, reference, recent) per session, from the finished prediction table alone."""
    asked, values, start = [], {}, stream.stage_start
    rows = list(zip(p["origin_idx"].tolist(), p["revealed_at_idx"].tolist(), p["label_status"],
                    np.ma.filled(p["error"], np.nan).tolist()))
    for s in range(stream.stage_start, stream.stage_end):
        own = [abs(e) for t, at, status, e in rows if t >= start and at <= s and status == "revealed"]
        values[s] = (len(own), None, None)
        if len(own) >= 2 * n_e:
            ref, recent = math.fsum(own[:n_e]) / n_e, math.fsum(own[-n_e:]) / n_e
            values[s] = (len(own), ref, recent)
            if recent > (1 + tau) * ref:
                asked.append(s)
                start = s + 1                                 # every request succeeds in these runs
    return asked, values


def check_p2(stream, out, family, delay, tau, n_e):
    asked, values = p2_by_hand(stream, out.predictions, tau, n_e)
    d = out.decisions
    assert sessions(out, "T_ERROR_THRESHOLD") == asked
    got = zip(d["n_errors"].tolist(), d["mae_reference"].tolist(), d["mae_recent"].tolist())
    assert dict(zip(d["origin_idx"].tolist(), got)) == values
    assert sessions(out, "W_INSUFFICIENT_FEEDBACK") == [s for s, v in values.items() if v[1] is None]
    assert d["elapsed_sessions"].mask.all() and not sessions(out, "W_NO_NEW_LABELS")
    check_records(out, asked)
    return asked


@each_delay
@each_kind
@each_family
def test_p2_run(real, synth, family, kind, delay):
    asked = []
    for stream in (real.values() if kind == "real" else [synth]):
        out = go(stream, p2(), family, delay)
        got = check_p2(stream, out, family, delay, TAU, N_E)
        check_against_driver(stream, out, family, delay, got)
        asked += got
    assert asked                                              # every combination does update a model


def test_the_approved_settings_at_full_synthetic_size():
    """W = 750, P = 63, tau_e = 0.3, n_e = 40 on 745 sessions."""
    stream = synthetic_stream(small_synthetic(**{"segments.initial_pool": 960, "segments.validation": 745,
                                                 "segments.test": 60, "drift.mechanism": "volatility",
                                                 "drift.pattern": "abrupt", "drift.severity": "high"}))
    assert (stream.stage_start, stream.stage_end) == (990, 1735)
    window = CONFIG.training_window.size
    a = go(stream, PeriodicRetraining(63), delay=5, window=window)
    assert sessions(a, "T_PERIODIC") == list(range(1053, 1735, 63)) and a.budget_state.n_deployed == 11
    assert [(m.n_rows, m.last_origin) for _, m in a.models] == [(750, s - 6) for s, _ in a.models]
    b = go(stream, ErrorThreshold(0.3, 40), delay=5, window=window)
    asked = check_p2(stream, b, "ridge", 5, 0.3, 40)
    assert asked and asked[0] >= 990 + 79 + 1 + 5             # the 80th label at the earliest


# ------------------------------------------------------------------ order, first use, last session
@each_delay
def test_order_of_calls(real, monkeypatch, delay):
    log, stream = [], real["AAA"]

    def note(owner, name, clock):
        original = getattr(owner, name)

        def noted(self, *a, **k):
            log.append((name, clock(self, a)))
            return original(self, *a, **k)
        monkeypatch.setattr(owner, name, noted)
    for name in ("initial_training_rows", "features", "record", "take_feedback", "training_rows", "advance", "finish"):
        note(LabelGate, name, lambda gate, a: gate.clock)
    for name in ("run_initial_fit", "admit", "run_fit", "register_deployment"):
        note(PermissiveBudgetManager, name, lambda budget, a: a[1])
    note(Scripted, "decide", lambda policy, a: a[0].session)
    out = go(stream, Scripted(165, 170), delay=delay)         # 165 has no forecast
    expected = [("initial_training_rows", 150), ("run_initial_fit", 150)]
    for s in range(150, 190):
        steps = ["features", *(["record"] if stream.forecastable[s] else []), "take_feedback", "decide",
                 *(["training_rows", "admit", "run_fit", "register_deployment"] if s in (165, 170) else []), "advance"]
        expected += [(step, s) for step in steps]
    assert log == [*expected, ("finish", 189)]
    check_records(out, [165, 170])


def test_a_new_model_is_used_from_the_next_session_on(synth):
    before, after = p0(synth), go(synth, Scripted(170))
    p, q = before.predictions, after.predictions
    k = 170 - synth.stage_start + 1                           # sessions up to and including the deployment
    assert p["y_hat"][:k].tobytes() == q["y_hat"][:k].tobytes() and (p["y_hat"][k:] != q["y_hat"][k:]).all()
    assert set(q["model_version"][:k]) == {"ridge-v1"} and set(q["model_version"][k:]) == {"ridge-v2"}


@each_delay
def test_update_at_the_last_session(synth, delay):
    """Fitted, charged, deployed and logged, although no forecast can use it."""
    last = synth.stage_end - 1
    out, plain = go(synth, Scripted(last), delay=delay), p0(synth, delay=delay)
    check_records(out, [last])
    d = out.decisions
    assert (d["decision"][-1], d["model_version_before"][-1], d["model_version_after"][-1]) == (
        "RETRAIN", "ridge-v1", "ridge-v2")
    assert out.budget_state.charged_s > 0 and set(out.predictions["model_version"]) == {"ridge-v1"}
    assert out.predictions["y_hat"].tobytes() == plain.predictions["y_hat"].tobytes()
    assert out.models[-1][0] == last and out.models[-1][1].last_origin == last - 1 - delay


# ------------------------------------------------------------------ no newer label
def test_no_newer_label_means_no_admission(tmp_path):
    """Labels of origins 155 to 174 are missing. D = 0: from 156 on the newest label is that of 154 until 175's."""
    b = small_build()
    b.y["CCC"][155:175] = np.nan
    stream = load_real_streams(b.write(tmp_path / "b"), SYMBOLS)["CCC"]
    calls = []

    class Noting(PermissiveBudgetManager):
        def admit(self, sid, s, est):
            calls.append((s, est))
            return super().admit(sid, s, est)
    out = go(stream, p1(), delay=0, budget=Noting(stream.stream_id))
    assert sessions(out, "T_PERIODIC") == [157, 176, 183] == [s for s, _ in calls]
    assert sessions(out, "W_NO_NEW_LABELS") == list(range(164, 176)) and {e for _, e in calls} == {None}
    d = out.decisions
    waiting = d["reason_code"] == "W_NO_NEW_LABELS"
    assert set(d["decision"][waiting]) == {"WAIT"} and not d["fit_attempted"][waiting].any()
    assert d["elapsed_sessions"][waiting].tolist() == list(range(7, 19))      # the diagnostics stay
    check_records(out, [157, 176, 183])


# ------------------------------------------------------------------ refused admission
class Blocking(PermissiveBudgetManager):
    """Refuses the requests of some sessions, as an enforcing manager would."""

    def __init__(self, sid, answer, blocked=range(10**6)):
        super().__init__(sid)
        self.answer, self.blocked, self.count, self.time = answer, blocked, 0, 0

    def admit(self, sid, s, est):
        if s not in self.blocked:
            return super().admit(sid, s, est)
        self.count += self.answer.reason == "R_BUDGET_COUNT_EXHAUSTED"
        self.time += self.answer.reason == "R_BUDGET_TIME_INSUFFICIENT"
        return self.answer

    def state(self, sid):
        return dataclasses.replace(super().state(sid), n_blocked_count=self.count, n_blocked_time=self.time)


@pytest.mark.parametrize("code", ["R_BUDGET_COUNT_EXHAUSTED", "R_BUDGET_TIME_INSUFFICIENT"])
@pytest.mark.parametrize("make", [p1, p2])
def test_refused_admission(synth, make, code):
    out = go(synth, make(), delay=0, budget=Blocking(synth.stream_id, Admission(False, code)))
    d, st, blocked = out.decisions, out.budget_state, sessions(out, code)
    assert blocked and set(d["decision"][d["reason_code"] == code]) == {"REJECT"} and not d["fit_attempted"].any()
    assert (st.n_attempts, st.n_deployed, st.charged_s, len(out.models)) == (0, 0, 0.0, 1)
    assert st.n_blocked_count + st.n_blocked_time == len(blocked) and len(out.budget_events) == 2
    assert out.predictions["y_hat"].tobytes() == p0(synth, delay=0).predictions["y_hat"].tobytes()
    if make is p1:                                            # asks again every session, the clock never moves
        assert blocked == list(range(157, 195)) and d["elapsed_sessions"].tolist() == list(range(45))


def test_update_after_a_refused_admission(synth):
    code = "R_BUDGET_TIME_INSUFFICIENT"
    out = go(synth, p1(), budget=Blocking(synth.stream_id, Admission(False, code), range(157, 160)))
    assert sessions(out, code) == [157, 158, 159] and sessions(out, "T_PERIODIC") == [160, 167, 174, 181, 188]
    check_records(out, [160, 167, 174, 181, 188])


@pytest.mark.parametrize("answer", [Admission(False, None), Admission(False, "W_NO_EVIDENCE"),
                                    Admission(False, "R_FIT_FAILED"), Admission(None, None)])
def test_a_refusal_without_a_budget_code_stops_the_run(synth, answer):
    with pytest.raises(RunError, match="without an approved reason") as e:
        go(synth, p1(), budget=Blocking(synth.stream_id, answer))
    assert (e.value.step, e.value.session) == ("update", 157) and type(e.value.__cause__) is UpdateError


# ------------------------------------------------------------------ failed candidate fits
def failing(monkeypatch, *numbers):
    """The fits with these numbers fail (1 is the initial fit)."""
    from sklearn.preprocessing import StandardScaler
    count, original = [0], StandardScaler.fit_transform

    def fit_transform(self, *a, **k):
        count[0] += 1
        if count[0] in numbers:
            raise ZeroDivisionError("broken")
        return original(self, *a, **k)
    monkeypatch.setattr(FIT, fit_transform)


@each_family
def test_p1_failed_fits(synth, family, monkeypatch):
    """The first two candidates fail: charged, logged, no deployment, asked again the next session."""
    with monkeypatch.context() as m:
        failing(m, 2, 3)
        out = go(synth, p1(), family)
    d, st, deployed = out.decisions, out.budget_state, [159, 166, 173, 180, 187, 194]
    assert sessions(out, "R_FIT_FAILED") == [157, 158] and sessions(out, "T_PERIODIC") == deployed
    failed = d["reason_code"] == "R_FIT_FAILED"
    assert set(d["decision"][failed]) == {"REJECT"} and d["fit_attempted"][failed].all()
    assert d["elapsed_sessions"][failed].tolist() == [7, 8]
    assert set(d["model_version_after"][failed]) == {f"{family}-v1"} == set(d["model_version_before"][failed])
    assert (st.n_attempts, st.n_failed, st.n_completed, st.n_deployed) == (8, 2, 6, 6)
    events = [(e.origin_idx, e.event, e.version) for e in out.budget_events[2:] if e.origin_idx <= 159]
    assert events == [(157, "ADMISSION_GRANTED", None), (157, "FIT_STARTED", 2), (157, "FIT_FAILED", 2),
                      (158, "ADMISSION_GRANTED", None), (158, "FIT_STARTED", 2), (158, "FIT_FAILED", 2),
                      (159, "ADMISSION_GRANTED", None), (159, "FIT_STARTED", 2), (159, "FIT_COMPLETED", 2),
                      (159, "DEPLOYMENT_REGISTERED", 2)]
    check_records(out, deployed)
    check_against_driver(synth, out, family, 5, deployed)


def test_p2_failed_fits(synth, monkeypatch):
    clean = go(synth, p2(), delay=0)
    first = sessions(clean, "T_ERROR_THRESHOLD")[0]
    with monkeypatch.context() as m:
        failing(m, 2)
        out = go(synth, p2(), delay=0)
    d, k = out.decisions, first - synth.stage_start
    assert sessions(out, "R_FIT_FAILED") == [first] and out.budget_state.n_failed == 1
    kept = (d["mae_reference"][k], d["n_errors"][k])
    assert d["mae_reference"][k + 1] == kept[0] and d["n_errors"][k + 1] == kept[1] + 1    # the history goes on
    limit = (1 + TAU) * d["mae_reference"][k + 1]
    assert (d["decision"][k + 1] == "RETRAIN") == (d["mae_recent"][k + 1] > limit)


@pytest.mark.parametrize("make", [p1, p2])
def test_all_candidates_fail(synth, make, monkeypatch):
    """The initial model makes every forecast; nothing is substituted, everything is charged."""
    with monkeypatch.context() as m:
        failing(m, *range(2, 200))
        out = go(synth, make(), delay=0)
    st = out.budget_state
    assert st.n_attempts == st.n_failed == len(sessions(out, "R_FIT_FAILED")) > 0 == st.n_deployed
    assert st.charged_s > 0 and len(out.models) == 1 and not sessions(out, "T_PERIODIC", "T_ERROR_THRESHOLD")
    assert out.predictions["y_hat"].tobytes() == p0(synth, delay=0).predictions["y_hat"].tobytes()


# ------------------------------------------------------------------ errors that stop the run
def fails(stream, step, session, match, cause=None, **over):
    with pytest.raises(RunError, match=match) as e:
        go(stream, over.pop("policy", None) or p1(), **over)
    assert (e.value.step, e.value.session) == (step, session), str(e.value)
    assert cause is None or type(e.value.__cause__) is cause
    assert not hasattr(e.value, "predictions")


@pytest.mark.parametrize("answer", [PolicyDecision("REJECT", "R_FIT_FAILED"), None, "RETRAIN"])
def test_a_policy_may_only_wait_or_ask(synth, answer):
    class Odd(Scripted):
        def decide(self, context):
            return answer if context.session == 160 else super().decide(context)
    fails(synth, "policy", 160, "WAIT or RETRAIN", policy=Odd())


@pytest.mark.parametrize("make", [p1, p2])
def test_a_used_policy_is_refused(synth, make):
    policy = make()
    go(synth, policy)
    fails(synth, "policy", 150, "one run", policy=policy)


def test_refused_deployment_and_odd_fit_results_stop_the_run(synth):
    class NoDeployment(PermissiveBudgetManager):
        def register_deployment(self, *a):
            raise BudgetError("refused")
    fails(synth, "update", 157, "refused", BudgetError, budget=NoDeployment(synth.stream_id))

    class Odd(PermissiveBudgetManager):
        def run_fit(self, *a):
            return dataclasses.replace(super().run_fit(*a), **self.change)
    for change in ({"status": "failed"}, {"model": None}, {"status": "timeout", "model": None}):
        budget = Odd(synth.stream_id)
        budget.change = change
        fails(synth, "update", 157, "unexpected fit result", UpdateError, budget=budget)


def test_refused_input_of_a_candidate_stops_the_run(synth, monkeypatch):
    original = LabelGate.training_rows

    def broken(self, w):
        rows = original(self, w)
        return dataclasses.replace(rows, X=rows.X[:-1])
    monkeypatch.setattr(LabelGate, "training_rows", broken)
    budget = PermissiveBudgetManager(synth.stream_id)
    fails(synth, "update", 157, "X: expected", budget=budget)
    assert budget.state(synth.stream_id).n_attempts == 0


def test_forecast_of_a_new_model_that_is_not_finite_stops_the_run(synth, monkeypatch):
    from budget_adaptation.models import FittedModel
    original = FittedModel.predict
    monkeypatch.setattr(FittedModel, "predict", lambda self, x: math.nan if self.version == 2 else original(self, x))
    fails(synth, "forecast", 158, None)


# ------------------------------------------------------------------ accounting
def test_accounting_check(synth, monkeypatch):
    with monkeypatch.context() as m:
        failing(m, 2)
        out = go(synth, p1())
    rows = [runner.DecisionRow(*r) for r in zip(*(out.decisions[c].tolist() for c in (
        "origin_idx", "forecast_made", "model_version_before", "n_revealed", "n_unavailable", "decision",
        "reason_code", "fit_attempted", "model_version_after", "policy_us")))]
    st, ev = out.budget_state, out.budget_events
    check_accounting(rows, st, ev)
    one = next(k for k, e in enumerate(ev) if e.event == "FIT_FAILED")
    done = next(k for k, e in enumerate(ev) if e.event == "FIT_COMPLETED" and e.fit_kind == "candidate")

    def swap(k, **change):
        return (*ev[:k], dataclasses.replace(ev[k], **change), *ev[k + 1:])
    bad = {
        "attempts": [(rows, dataclasses.replace(st, n_attempts=st.n_attempts + 1), ev),
                     (rows, st, swap(one - 1, origin_idx=3))],
        "admissions": [(rows, st, tuple(e for e in ev if e.event != "ADMISSION_GRANTED"))],
        "completed fits": [(rows, dataclasses.replace(st, n_completed=0), ev)],
        "failed fits": [(rows, dataclasses.replace(st, n_failed=0), ev), (rows, st, swap(one, event="FIT_COMPLETED"))],
        "deployments": [(rows, dataclasses.replace(st, n_deployed=st.n_deployed + 1), ev), (rows, st, ev[:-1])],
        "blocked requests": [(rows, dataclasses.replace(st, n_blocked_count=1), ev)],
        "charged time": [(rows, dataclasses.replace(st, charged_s=math.nextafter(st.charged_s, 9)), ev),
                         (rows, st, swap(one, charged_s=0.0)), (rows, st, swap(done, charged_s=ev[done].wall_s))],
    }
    for name, cases in bad.items():
        for case in cases:
            with pytest.raises(UpdateError, match=name):
                check_accounting(*case)


def test_a_manager_that_contradicts_the_log_stops_the_run(synth):
    class Forgetful(PermissiveBudgetManager):
        def state(self, sid):
            return dataclasses.replace(super().state(sid), charged_s=0.0)
    fails(synth, "accounting", 200, "charged time", UpdateError, budget=Forgetful(synth.stream_id))


# ------------------------------------------------------------------ decision table, version 2
def test_schema_version_2():
    assert (DECISIONS_V2.name, DECISIONS_V2.version, DECISIONS_V2.kind) == ("decisions", 2, DECISIONS.kind)
    assert DECISIONS_V2.columns[:15] == DECISIONS.columns and (DECISIONS.version, len(DECISIONS.columns)) == (1, 15)
    assert [(c.name, c.type.value, c.nullable, c.column_class.value) for c in DECISIONS_V2.columns[15:]] == [
        ("elapsed_sessions", "int64", True, "deterministic"), ("n_errors", "int64", True, "deterministic"),
        ("mae_reference", "float64", True, "deterministic"), ("mae_recent", "float64", True, "deterministic")]
    assert not {"y_true", "y_hat", "error"} & set(DECISIONS_V2.names())


def test_versions_1_and_2_are_different_tables(synth, tmp_path):
    a, b = p0(synth), go(synth, p1())
    assert a.decisions_schema is DECISIONS and b.decisions_schema is DECISIONS_V2
    assert set(b.decisions) - set(a.decisions) == {"elapsed_sessions", "n_errors", "mae_reference", "mae_recent"}
    path = T.write_table(tmp_path / "d.parquet", DECISIONS_V2, b.decisions, variant=VARIANTS[0])
    with pytest.raises(T.TableError):
        T.read_table(path, DECISIONS)


@pytest.mark.parametrize("make, at, change, broken", [
    (p1, 20, {"elapsed_sessions": 3}, "elapsed_sessions"), (p1, 20, {"elapsed_sessions": None}, "elapsed_sessions"),
    (p1, 20, {"n_errors": 1}, "n_errors"), (p1, 20, {"mae_recent": 1.0}, "mae"),
    (p2, 3, {"n_errors": 90}, "n_errors"), (p2, 3, {"n_errors": None}, "n_errors"),
    (p2, 3, {"elapsed_sessions": 3}, "elapsed_sessions"), (p2, 3, {"mae_reference": 1.0}, "mae"),
    (p2, 8, {"mae_reference": None}, "mae"), (p2, 8, {"mae_recent": math.nan}, "mae"),
    (p2, 8, {"mae_recent": -1.0}, "mae")])
def test_contradicting_diagnostics_are_refused(synth, monkeypatch, make, at, change, broken):
    original = decision_table_columns_v2

    def altered(stream, rows, diagnostics, predictions, **k):
        diagnostics = list(diagnostics)
        diagnostics[at] = dataclasses.replace(diagnostics[at], **change)
        return original(stream, rows, diagnostics, predictions, **k)
    monkeypatch.setattr(runner, "decision_table_columns_v2", altered)
    fails(synth, "tables", 200 if make is p1 else 195, f"session {150 + at} are inconsistent: {broken}$",
          DecisionLogError, policy=make(), delay=5 if make is p1 else 0)


def test_one_entry_of_diagnostics_per_row(synth, monkeypatch):
    original = decision_table_columns_v2
    monkeypatch.setattr(runner, "decision_table_columns_v2",
                        lambda s, r, d, p, **k: original(s, r, [*d, Diagnostics()], p, **k))
    fails(synth, "tables", 200, "46 diagnostics for 45 decisions")


# ------------------------------------------------------------------ comparison with P0, structure
@each_delay
@each_family
def test_the_policies_differ_only_after_the_first_update(real, family, delay):
    """Same initial model, origins and outcomes, and the same forecasts until a new model is used (protocol §5)."""
    stream = real["AAA"]
    base = p0(stream, family, delay)
    for policy in (p1(), p2()):
        out = go(stream, policy, family, delay)
        assert out.model.training_sha256 == base.model.training_sha256
        p, q = base.predictions, out.predictions
        assert p["origin_idx"].tolist() == q["origin_idx"].tolist()
        old = q["model_version"] == f"{family}-v1"
        assert old.any() and p["y_hat"][old].tobytes() == q["y_hat"][old].tobytes()
        assert np.ma.filled(p["y_true"], 0).tobytes() == np.ma.filled(q["y_true"], 0).tobytes()


def test_only_the_shared_lifecycle_calls_the_budget_manager():
    """The runner holds one call of update_model; updates.py holds each candidate call once."""
    def calls(module):
        return [n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
                for n in ast.walk(ast.parse(inspect.getsource(module))) if isinstance(n, ast.Call)]
    assert calls(runner).count("update_model") == 1 and calls(runner).count("run_initial_fit") == 1
    got = calls(updates)
    assert [got.count(n) for n in ("training_rows", "admit", "run_fit", "register_deployment")] == [1, 1, 1, 1]
    assert not {"fit_model", "fit", "run_initial_fit", "finish", "advance", "take_feedback"} & set(got)
    private = {n.attr for n in ast.walk(ast.parse(inspect.getsource(updates))) if isinstance(n, ast.Attribute)
               and n.attr.startswith("_")}
    assert private == set()
    root = Path(updates.__file__).resolve().parents[1]
    users = {p.name for p in root.rglob("*.py") if ".register_deployment(" in p.read_text(encoding="utf-8")}
    assert users == {"updates.py"}


def test_p0_never_reaches_the_lifecycle(real, synth, monkeypatch):
    monkeypatch.setattr(runner, "update_model", lambda *a, **k: pytest.fail("update under P0"))
    for stream in (real["AAA"], synth):
        out = p0(stream)
        assert out.decisions_schema is DECISIONS and out.models == ((150, out.model),)


def test_a_run_writes_nothing(synth, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("write_bytes", "write_text", "mkdir"):
        monkeypatch.setattr(Path, name, lambda *a, **k: pytest.fail("a run wrote a file"))
    go(synth, p1()), go(synth, p2())
    assert os.listdir(tmp_path) == []


# ------------------------------------------------------------------ repeatability
@pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.value)
@pytest.mark.parametrize("make", [p1, p2])
@each_family
def test_repeat_and_round_trip(real, tmp_path, family, make, variant):
    a, b = go(real["AAA"], make(), family, 1), go(real["AAA"], make(), family, 1)
    assert same(a, b)
    b.decisions["policy_us"][:] += 1.0                        # timings always differ; make it certain
    for schema, x, y in ((PREDICTIONS_V2, a.predictions, b.predictions), (DECISIONS_V2, a.decisions, b.decisions)):
        path = T.write_table(tmp_path / f"{schema.name}.parquet", schema, x, variant=variant)
        r = compare_tables(schema, T.read_table(path, schema), y)
        assert (r.outcome, r.deterministic_content_identical) == (Outcome.EQUIVALENT, True)
        assert r.measurement_values_differ is (schema is DECISIONS_V2)
        assert T.deterministic_digest(schema, x, variant=variant) == T.deterministic_digest(schema, y, variant=variant)
    assert T.SELECTED_PARQUET_VARIANT is None
    with pytest.raises(T.VariantSelectionPending):
        T.table_bytes(DECISIONS_V2, a.decisions)


def test_last_bit_differences_of_an_mae_are_within_a40(synth):
    """Between environments the MAE columns follow A-40; a changed decision is never equivalent."""
    out = go(synth, p2(), delay=0)
    near = {k: v.copy() for k, v in out.decisions.items()}
    k = int(np.flatnonzero(~near["mae_recent"].mask)[0])
    near["mae_recent"][k] = np.nextafter(near["mae_recent"][k], 1)
    r = compare_tables(DECISIONS_V2, out.decisions, near)
    assert (r.outcome, r.deterministic_content_identical) == (Outcome.EQUIVALENT, False)
    near["n_errors"][k] += 1
    assert compare_tables(DECISIONS_V2, out.decisions, near).outcome is Outcome.NOT_EQUIVALENT


CHILD = """
import sys
from pathlib import Path
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.schemas import PREDICTIONS_V2
from budget_adaptation.streams import load_real_streams
from tests.fixtures.streams import SYMBOLS
from tests.integration.test_model_prequential import FAMILIES, small_build, synthetic
from tests.integration.test_model_updates import go, p1, p2
out = Path(sys.argv[1])
streams = [load_real_streams(small_build().write(out / "build"), SYMBOLS)["AAA"], synthetic()]
lines = []
for stream in streams:
    for f in FAMILIES:
        for make in (p1, p2):
            r = go(stream, make(), f, 1)
            for v in T.ParquetVariant:
                lines += [T.deterministic_digest(s, c, variant=v) for s, c in ((PREDICTIONS_V2, r.predictions),
                                                                               (r.decisions_schema, r.decisions))]
            lines.append("-".join(m.training_sha256 for _, m in r.models))
(out / "digests.txt").write_text(" ".join(lines))
"""


def test_separate_processes_give_identical_runs(tmp_path):
    src = str(Path(budget_adaptation.__file__).resolve().parents[1])
    got = []
    for name, seed, tz, threads in (("p1", "1", "UTC", "1"), ("p2", "4242", "Asia/Kolkata", "2")):
        env = {**os.environ, "PYTHONHASHSEED": seed, "TZ": tz, "OMP_NUM_THREADS": threads,
               "OPENBLAS_NUM_THREADS": threads, "PYTHONPATH": os.pathsep.join([src, str(REPO)])}
        r = subprocess.run([sys.executable, "-B", "-c", CHILD, str(tmp_path / name)], cwd=tmp_path, env=env,
                           capture_output=True, text=True, timeout=900)
        assert r.returncode == 0, r.stderr
        got.append((tmp_path / name / "digests.txt").read_text().split())
    assert got[0] == got[1] and len(got[0]) == 2 * 4 * 2 * 5
