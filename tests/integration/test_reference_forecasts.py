"""Reference forecasts in complete runs of P0 to P3 (Phase 3 M3g; A-45, A-85). Invented data; nothing here is a result.

``check`` recomputes both references from the private labels and the timing rule alone: no gate, no model value, no
``math.fsum``. The tests at the end break the implementation on purpose and require that ``check``, the run or
``assert_no_influence`` notices.
"""
from __future__ import annotations

import dataclasses
import math
from fractions import Fraction

import numpy as np
import pytest

from budget_adaptation.budget import Admission, PermissiveBudgetManager
from budget_adaptation.experiments import runner
from budget_adaptation.experiments.runner import RunError
from budget_adaptation.feedback.tracker import FeedbackTracker
from budget_adaptation.models import ModelError, forecaster
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.schemas import PREDICTIONS, PREDICTIONS_V2
from budget_adaptation.policies import NoRetraining
from budget_adaptation.streams import LabelGate, LabelGateError, StreamError, load_real_streams, synthetic_stream
from budget_adaptation.streams.data import LabelStore
from budget_adaptation.streams.predictions import PredictionTableError
from tests.fixtures.streams import SYMBOLS, small_synthetic
from tests.integration.test_drift_updates import loud, quick
from tests.integration.test_model_prequential import (CONFIG, DELAYS, FAMILIES, VARIANTS, W, run, small_build,
                                                      synthetic)
from tests.integration.test_model_updates import Blocking, Scripted, failing, go, p1, p2, same
from tests.integration.test_run_loop import version_1
from tests.leakage.test_run_loop_no_future import with_labels

POLICIES = {"p0": NoRetraining, "p1": p1, "p2": p2, "p3-adwin": lambda: quick("adwin"),
            "p3-page_hinkley": lambda: quick("page_hinkley")}
each_family = pytest.mark.parametrize("family", FAMILIES)
each_delay = pytest.mark.parametrize("delay", DELAYS)
each_policy = pytest.mark.parametrize("policy", POLICIES)
each_kind = pytest.mark.parametrize("kind", ["real", "synthetic"])


@pytest.fixture(scope="module")
def streams(tmp_path_factory):
    real = load_real_streams(small_build().write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)
    return {"real": loud(real["AAA"]), "synthetic": loud(synthetic())}


@pytest.fixture(scope="module")
def runs(streams):
    """Every combination once: 2 streams, 5 policy configurations, 4 families, 4 delays."""
    return {(k, p, f, d): go(streams[k], POLICIES[p](), f, d)
            for k in streams for p in POLICIES for f in FAMILIES for d in DELAYS}


# ------------------------------------------------------------------ the independent check
def released(stream, s, delay) -> list[int]:
    """Origins whose label may be used at session s."""
    y, ok = stream._labels._y, stream._labels._ok
    return [t for t in range(min(len(y), s - delay)) if ok[t] and (t < stream.stage_start or stream.forecastable[t])]


def exact_mean(stream, origins) -> float:
    return float(sum(Fraction(float(stream._labels._y[t])) for t in origins)) / len(origins)


def expected_means(stream, out, window) -> dict:
    """model_version -> (session of deployment, mean) from the deployment sessions alone."""
    means = {}
    for k, (s, m) in enumerate(out.models):
        origins = released(stream, s, out.delay)
        if k == 0:
            origins = [t for t in origins if stream.partitions[t] == "initial_pool"]
        means[m.model_version] = (s, exact_mean(stream, origins[-window:]))
    return means


def check(stream, out, window=W) -> dict:
    p = out.predictions
    origins = np.flatnonzero(stream.forecastable).tolist()
    assert T.validate_columns(PREDICTIONS_V2, p) == len(origins) and p["origin_idx"].tolist() == origins
    assert p["y_hat_zero"].tobytes() == bytes(8 * len(origins))              # +0.0 everywhere, bit for bit
    means = expected_means(stream, out, window)
    deployed = [(s, version) for version, (s, _) in means.items()]
    for t, version, mean in zip(origins, p["model_version"], p["y_hat_train_mean"].tolist()):
        in_use = [v for s, v in deployed if s < t or s == stream.stage_start][-1]
        assert version == in_use and mean == means[in_use][1], t
    return means


# ------------------------------------------------------------------ values
def test_every_run(streams, runs):
    changed = set()
    for (k, policy, _, _), out in runs.items():
        means = check(streams[k], out)
        if len({m for _, m in means.values()}) > 1:
            changed.add((k, policy))
    assert changed == {(k, p) for k in streams for p in POLICIES if p != "p0"}       # P0 never changes its window


def test_zero_forecast_is_the_same_in_every_run(streams, runs):
    for k in streams:
        assert len({out.predictions["y_hat_zero"].tobytes() for key, out in runs.items() if key[0] == k}) == 1


def test_the_mean_belongs_to_the_window_and_not_to_the_family(streams, runs):
    """P0 and P1 update at sessions that do not depend on the forecasts, so all families have the same windows."""
    for k in streams:
        for policy in ("p0", "p1"):
            by_delay = [{runs[k, policy, f, d].predictions["y_hat_train_mean"].tobytes() for f in FAMILIES}
                        for d in DELAYS]
            assert [len(x) for x in by_delay] == [1] * 4
            assert len(set.union(*by_delay)) == 4                            # another delay, another window


def test_policies_differ_only_after_an_update(streams, runs):
    for (k, policy, f, d), out in runs.items():
        base, p = runs[k, "p0", f, d].predictions, out.predictions
        first = p["model_version"] == f"{f}-v1"
        assert first.any() and (p["y_hat_train_mean"][first] == base["y_hat_train_mean"][first]).all()
        assert first.all() == (policy == "p0")


def test_scored_origins_are_the_same_in_every_run(streams, runs):
    """A-21, A-80: one evaluation set per stream, whatever the policy, the family and the delay."""
    for k, stream in streams.items():
        got = {tuple(out.predictions["origin_idx"][out.predictions["label_status"] == "revealed"].tolist())
               for key, out in runs.items() if key[0] == k}
        want = tuple(t for t in np.flatnonzero(stream.forecastable).tolist()
                     if t < stream.stage_end - 1 and stream._labels.ok(t))
        assert got == {want}


@each_policy
def test_the_approved_window_at_full_synthetic_size(policy):
    """W = 750 over 745 sessions."""
    stream = loud(synthetic_stream(small_synthetic(**{"segments.initial_pool": 960, "segments.validation": 745,
                                                      "segments.test": 60})), block=50)
    w = CONFIG.training_window.size
    for delay in (0, 20):
        out = go(stream, POLICIES[policy](), delay=delay, window=w)
        assert len(check(stream, out, w)) == len(out.models) and all(m.n_rows == 750 for _, m in out.models)


# ------------------------------------------------------------------ order, failures and isolation
def test_noted_after_the_forecast_and_before_any_feedback(streams, monkeypatch):
    order = []

    def note(target, name, label):
        original = getattr(target, name)
        monkeypatch.setattr(target, name, lambda *a, **k: order.append(label) or original(*a, **k))
    note(FeedbackTracker, "record", "forecast")
    note(runner, "ReferenceRow", "reference")
    note(LabelGate, "take_feedback", "feedback")
    note(LabelGate, "finish", "finish")
    go(streams["synthetic"], p1(), delay=0)
    assert order == ["forecast", "reference", "feedback"] * 45 + ["finish"]


@each_kind
def test_a_failed_or_refused_update_keeps_the_mean(streams, monkeypatch, kind):
    stream, ask = streams[kind], (160, 175)
    with monkeypatch.context() as m:
        failing(m, 2)                                                        # the first candidate fails
        out = go(stream, Scripted(*ask))
    means = check(stream, out)
    assert [s for s, _ in means.values()] == [150, 175]
    refused = Blocking(stream.stream_id, Admission(False, "R_BUDGET_COUNT_EXHAUSTED"))
    out = go(stream, Scripted(*ask), budget=refused)
    assert len(check(stream, out)) == 1 and len(set(out.predictions["y_hat_train_mean"])) == 1


@each_delay
def test_labels_released_later_have_no_influence(streams, delay):
    """Other returns from origin 170 on, first released at session 171 + D. P1 updates do not depend on them."""
    stream = streams["real"]

    def other(y):
        y[170:] = 5.0 - y[170:]
    a, b = (go(s, p1(), delay=delay).predictions for s in (stream, with_labels(stream, other)))
    early = a["origin_idx"] <= 171 + delay                                  # a model deployed at 171 + D forecasts next
    assert a["y_hat_train_mean"][early].tobytes() == b["y_hat_train_mean"][early].tobytes()
    if delay < 20:
        assert (a["y_hat_train_mean"] != b["y_hat_train_mean"]).any()


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("step, session, method", [("initial fit", 150, "initial_training_rows"),
                                                   ("update", 157, "training_rows")])
def test_an_invalid_training_value_stops_the_run(streams, monkeypatch, value, step, session, method):
    """The label store refuses it. If it came through, the fit is refused, and no mean takes its place."""
    stream, original = streams["real"], getattr(LabelGate, method)
    with pytest.raises(StreamError, match="without a finite label"):
        y = stream._labels._y.copy()
        y[140] = value
        LabelStore(y, stream._labels._ok)

    def spoiled(self, w):
        rows = original(self, w)
        return dataclasses.replace(rows, y=np.array([*rows.y[:-1], value]))
    monkeypatch.setattr(LabelGate, method, spoiled)
    with pytest.raises(RunError, match="training rows must be finite") as e:
        go(stream, p1())
    assert (e.value.step, e.value.session, type(e.value.__cause__)) == (step, session, ModelError)
    assert not hasattr(e.value, "predictions")


def test_too_few_training_rows_stop_the_run(streams):
    with pytest.raises(RunError, match="eligible training rows") as e:
        go(streams["real"], p1(), window=119)
    assert type(e.value.__cause__) is LabelGateError


def outcome(out) -> tuple:
    """Everything a run decides or produces, without the training-window mean and without measured times."""
    p, st = version_1(out.predictions), out.budget_state
    return (T.deterministic_digest(PREDICTIONS, p, variant=VARIANTS[1]),
            T.deterministic_digest(out.decisions_schema, out.decisions, variant=VARIANTS[1]),
            [(s, m.model_version, m.training_sha256) for s, m in out.models],
            (st.n_attempts, st.n_completed, st.n_failed, st.n_deployed, st.n_blocked_count, st.n_blocked_time),
            [(e.event, e.origin_idx, e.fit_kind, e.version) for e in out.budget_events])


def assert_no_influence(make) -> None:
    """Any other mean, however large, gives the same forecasts, decisions, models and budget."""
    base = outcome(make())
    for value in (0.0, 1e6, -1e6):
        with pytest.MonkeyPatch.context() as m:
            m.setattr(forecaster, "_train_mean", lambda y, value=value: value)
            out = make()
        assert set(out.predictions["y_hat_train_mean"]) == {value}
        assert outcome(out) == base


@each_policy
@each_family
@each_kind
def test_the_references_influence_nothing(streams, kind, family, policy):
    assert_no_influence(lambda: go(streams[kind], POLICIES[policy](), family, 1))


@each_policy
def test_a_run_equals_the_m3c_driver_that_has_no_references(streams, runs, policy):
    """The version 1 columns are those of the accepted M3c driver, bit for bit, for every family and delay."""
    for k, stream in streams.items():
        for f in FAMILIES:
            for d in DELAYS:
                out = runs[k, policy, f, d]
                table = run(stream, f, d, refits=tuple(s for s, _ in out.models[1:]))["table"]
                assert T.table_bytes(PREDICTIONS, version_1(out.predictions), variant=VARIANTS[1]) == T.table_bytes(
                    PREDICTIONS, table, variant=VARIANTS[1])


def test_repeated_runs_are_identical(streams, runs):
    for (k, policy, f, d), out in runs.items():
        if f in ("ridge", "random_forest") and d in (0, 20):
            assert same(out, go(streams[k], POLICIES[policy](), f, d))


# ------------------------------------------------------------------ deliberate errors must be noticed
def noticed(stream, delay=5, make=p1) -> None:
    with pytest.raises(AssertionError):
        check(stream, go(stream, make(), delay=delay))


@pytest.mark.parametrize("delay", [1, 5, 20])
@each_kind
def test_an_unreleased_label_in_the_mean_is_noticed(streams, monkeypatch, kind, delay):
    """The next label, not released yet, enters the mean only; model, window and fingerprint stay right."""
    stream, original = streams[kind], forecaster.fit_model

    def leaking(spec, rows, **k):
        model, t = original(spec, rows, **k), int(rows.origin_idx[-1]) + 1
        while not stream._labels.ok(t):
            t += 1
        y = [*rows.y[1:].tolist(), stream._labels.value(t)]
        return dataclasses.replace(model, train_mean=math.fsum(y) / len(y))
    monkeypatch.setattr("budget_adaptation.budget.permissive.fit_model", leaking)
    noticed(stream, delay)


@pytest.mark.parametrize("wrong", [lambda y: y[1:], lambda y: y[:-1], lambda y: y[-20:], np.sort],
                         ids=["oldest row missing", "newest row missing", "short window", "control"])
@each_kind
def test_a_wrong_window_is_noticed(streams, monkeypatch, kind, wrong):
    original = forecaster._train_mean
    monkeypatch.setattr(forecaster, "_train_mean", lambda y: original(wrong(y)))
    if wrong is np.sort:                                                     # the same rows in another order
        check(streams[kind], go(streams[kind], p1()))
    else:
        noticed(streams[kind])


@pytest.mark.parametrize("which", ["initial model", "one session early", "running mean"])
def test_a_wrong_snapshot_is_noticed(streams, monkeypatch, which):
    """The mean of another model, or one that follows the released labels between deployments."""
    stream, original, first = streams["synthetic"], runner.ReferenceRow, []

    def row(t, version, mean):
        first.append(mean)
        if which == "initial model":
            mean = first[0]
        elif which == "one session early" and (t + 1 - 150) % 7 == 0:        # origins before a P1 deployment
            mean = exact_mean(stream, released(stream, t + 1, 5)[-W:])
        elif which == "running mean":
            mean = exact_mean(stream, released(stream, t, 5)[-W:])
        return original(t, version, mean)
    monkeypatch.setattr(runner, "ReferenceRow", row)
    if which == "initial model":
        noticed(stream)
    else:                                                                    # refused when the table is built
        with pytest.raises(RunError, match="tables: .* changed") as e:
            go(stream, p1())
        assert type(e.value.__cause__) is PredictionTableError


@pytest.mark.parametrize("shift", [1, -1])
def test_an_origin_mismatch_stops_the_run(streams, monkeypatch, shift):
    original = runner.ReferenceRow
    monkeypatch.setattr(runner, "ReferenceRow", lambda t, *a: original(t + shift, *a))
    with pytest.raises(RunError, match="tables: the reference forecasts do not match") as e:
        go(streams["real"], p1())
    assert type(e.value.__cause__) is PredictionTableError


@pytest.mark.parametrize("policy", ["p2", "p3-adwin", "p3-page_hinkley"])
def test_influence_on_a_policy_is_noticed(streams, monkeypatch, policy):
    """The errors of the reference forecast, instead of the model's, reach the policy."""
    original, take, latest = runner.ReferenceRow, LabelGate.take_feedback, {}

    def row(t, version, mean):
        latest["mean"] = mean
        return original(t, version, mean)

    def leaking(self):
        return [fb if fb.error is None else dataclasses.replace(
            fb, error=fb.y_true - latest["mean"] * (fb.release_seq % 3)) for fb in take(self)]
    monkeypatch.setattr(runner, "ReferenceRow", row)
    monkeypatch.setattr(LabelGate, "take_feedback", leaking)
    with pytest.raises(AssertionError):
        assert_no_influence(lambda: go(streams["synthetic"], POLICIES[policy](), delay=0))


def test_influence_on_the_budget_is_noticed(streams, monkeypatch):
    """A request that is refused when the mean is large."""
    class Peeking(PermissiveBudgetManager):
        def _fit(self, *a):
            result = super()._fit(*a)
            self.mean = result.model.train_mean
            return result

        def admit(self, *a):
            return super().admit(*a) if abs(self.mean) < 1e3 else Admission(False, "R_BUDGET_COUNT_EXHAUSTED")
    stream = streams["synthetic"]
    with pytest.raises((AssertionError, RunError)):
        assert_no_influence(lambda: go(stream, p1(), budget=Peeking(stream.stream_id)))
