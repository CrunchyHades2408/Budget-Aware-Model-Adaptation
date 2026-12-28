"""The run loop with P0, from stream to finished tables (Phase 3 M3d). Invented data; nothing here is a result."""
from __future__ import annotations

import ast
import dataclasses
import inspect
import os
import pickle
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import budget_adaptation
from budget_adaptation.budget import BudgetError, FitResult, PermissiveBudgetManager
from budget_adaptation.experiments import runner
from budget_adaptation.experiments.runner import RunError, run_stream
from budget_adaptation.models import FittedModel, ModelError, fit_model
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.compare import Outcome, compare_tables
from budget_adaptation.persistence.schemas import DECISIONS, PREDICTIONS, PREDICTIONS_V2
from budget_adaptation.policies import NoRetraining, PolicyDecision
from budget_adaptation.streams import WITHHELD_FINAL_TEST, LabelGate, load_real_streams, synthetic_stream
from tests.fixtures.streams import SYMBOLS, small_synthetic
from tests.integration.test_model_prequential import (CONFIG, DELAYS, FAMILIES, REPO, VARIANTS, W, run, small_build,
                                                      spec, synthetic)

each_family = pytest.mark.parametrize("family", FAMILIES)
each_delay = pytest.mark.parametrize("delay", DELAYS)
CANDIDATE_CALLS = ("admit", "run_fit", "register_deployment")


class StrictBudget(PermissiveBudgetManager):
    """Counts the initial fits; any candidate call is an error."""
    initial_fits = 0

    def run_initial_fit(self, *a):
        self.initial_fits += 1
        return super().run_initial_fit(*a)

    def _refused(self, *a):
        raise AssertionError("candidate call under P0")
    admit = run_fit = register_deployment = _refused


class Watching(NoRetraining):
    """P0 that keeps what it was shown."""

    def __init__(self):
        self.seen = []

    def decide(self, context):
        self.seen.append(context)
        return super().decide(context)


def p0(stream, family="ridge", delay=5, **over):
    return run_stream(stream, **{"spec": spec(family), "delay": delay, "window": W, "policy": NoRetraining(),
                                 "budget": StrictBudget(stream.stream_id), "config_ref": "cfg", **over})


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    return load_real_streams(small_build().write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


@pytest.fixture(scope="module")
def synth():
    return synthetic()


def version_1(predictions) -> dict:
    """The columns of prediction schema version 1. A run returns version 2, which adds the reference forecasts (M3g)."""
    return {name: predictions[name] for name in PREDICTIONS.names()}


def stream_of(kind, real, synth):
    return real["AAA"] if kind == "real" else synth


# ------------------------------------------------------------------ complete runs
@each_delay
@pytest.mark.parametrize("kind", ["real", "synthetic"])
@each_family
def test_p0_run(real, synth, family, kind, delay, monkeypatch):
    stream, fits = stream_of(kind, real, synth), []
    monkeypatch.setattr("budget_adaptation.budget.permissive.fit_model",
                        lambda *a, **k: fits.append(k["version"]) or fit_model(*a, **k))
    monkeypatch.setattr(LabelGate, "training_rows", lambda *a: pytest.fail("training rows for an update"))
    policy, budget = Watching(), StrictBudget(stream.stream_id)
    out = p0(stream, family, delay, policy=policy, budget=budget)
    monkeypatch.undo()
    n, v1, d, p = stream.stage_end - stream.stage_start, f"{family}-v1", out.decisions, out.predictions

    # one initial fit, at the start of the stage, on initial-pool rows only
    assert fits == [1] and budget.initial_fits == 1
    assert (out.model.model_version, out.model.n_rows, out.model.last_origin) == (v1, W, stream.stage_start - 1 - delay)

    # one decision per session, always WAIT, one version
    assert T.validate_columns(DECISIONS, d) == n == len(policy.seen)
    assert d["origin_idx"].tolist() == list(range(stream.stage_start, stream.stage_end))
    assert set(zip(d["decision"], d["reason_code"])) == {("WAIT", "W_NO_RETRAINING_POLICY")}
    assert set(d["model_version_before"]) == set(d["model_version_after"]) == set(p["model_version"]) == {v1}
    assert not d["fit_attempted"].any() and set(d["policy"]) == {"p0_no_retraining"}
    assert (d["policy_us"] >= 0).all()

    # a forecast at every forecastable session, a row at the others too
    eligible = stream.forecastable[stream.stage_start:]
    assert d["forecast_made"].tolist() == eligible.tolist()
    assert T.validate_columns(PREDICTIONS_V2, p) == int(eligible.sum())
    assert eligible.all() if kind == "synthetic" else (~eligible).sum() == 2

    # feedback of each session, counted independently from the private labels
    for i, s in enumerate(range(stream.stage_start, stream.stage_end)):
        t = s - 1 - delay
        due = t >= stream.stage_start and stream.forecastable[t]
        ok = due and stream._labels.ok(t)
        assert (d["n_revealed"][i], d["n_unavailable"][i]) == (int(ok), int(due and not ok)), s
        assert [fb.record.origin_idx for fb in policy.seen[i].feedback] == ([t] if due else [])

    # accounting
    state, events = out.budget_state, out.budget_events
    assert (state.n_attempts, state.n_completed, state.n_failed, state.n_deployed, state.charged_s) == (0, 0, 0, 0, 0.0)
    assert [(e.event, e.fit_kind, e.origin_idx) for e in events] == [
        ("FIT_STARTED", "initial", stream.stage_start), ("FIT_COMPLETED", "initial", stream.stage_start)]
    first = state.initial_fit
    assert (first.status, first.model_version, first.origin_idx) == ("completed", v1, stream.stage_start)
    assert 0 < first.pipeline_fit_s < first.wall_s and events[1].charged_s == 0.0

    # the same forecasts, bit for bit, as the M3c test driver without refits
    driver = run(stream, family, delay)
    assert out.model.training_sha256 == driver["models"][0][1].training_sha256
    assert p["y_hat"].tobytes() == driver["table"]["y_hat"].tobytes()
    assert T.table_bytes(PREDICTIONS, version_1(p), variant=VARIANTS[1]) == T.table_bytes(
        PREDICTIONS, driver["table"], variant=VARIANTS[1])


@each_family
def test_the_model_is_not_changed_by_a_run(synth, family):
    out = p0(synth, family, 0)
    rows = LabelGate(synth, 0).initial_training_rows(W)
    fresh = fit_model(spec(family), rows, stream_id=synth.stream_id, delay=0, version=1)
    assert pickle.dumps(out.model._pipeline) == pickle.dumps(fresh._pipeline)


@each_delay
def test_the_approved_window_at_full_synthetic_size(delay):
    stream = synthetic_stream(small_synthetic(**{"segments.initial_pool": 960, "segments.validation": 745,
                                                 "segments.test": 60}))
    out = p0(stream, "ridge", delay, window=CONFIG.training_window.size)
    d = out.decisions
    assert (out.model.n_rows, len(d["origin_idx"]), d["origin_idx"][0]) == (750, 745, 990)
    assert d["n_revealed"].sum() == 745 - 1 - delay


def test_run_result_describes_the_run(real):
    out, s = p0(real["CCC"], delay=1), real["CCC"]
    assert (out.stream_id, out.data_kind, out.source_sha256, out.delay, out.policy, out.window, out.config_ref) == (
        "real_CCC", "real", s.source_sha256, 1, "p0_no_retraining", W, "cfg")
    assert out.spec is out.model.spec and out.spec.seed == 42
    assert set(p0(s, config_ref=None).decisions["config_ref"].mask) == {True}


# ------------------------------------------------------------------ order and feedback
@each_delay
def test_order_of_calls(real, monkeypatch, delay):
    log, stream = [], real["AAA"]
    for name in ("initial_training_rows", "features", "record", "take_feedback", "advance", "finish"):
        def noted(self, *a, _f=getattr(LabelGate, name), _n=name):
            log.append((_n, self.clock))
            return _f(self, *a)
        monkeypatch.setattr(LabelGate, name, noted)

    class Noting(NoRetraining):
        def decide(self, context):
            log.append(("decide", context.session))
            return super().decide(context)
    p0(stream, delay=delay, policy=Noting())
    expected = [("initial_training_rows", 150)]
    for s in range(150, 190):
        steps = ["features", *(["record"] if stream.forecastable[s] else []), "take_feedback", "decide", "advance"]
        expected += [(step, s) for step in steps]
    assert log == [*expected, ("finish", 189)]


@each_delay
def test_labels_released_by_finish_never_reach_the_policy(real, delay):
    for stream in real.values():
        policy = Watching()
        out = p0(stream, delay=delay, policy=policy)
        seen = [fb.record.origin_idx for c in policy.seen for fb in c.feedback]
        p = out.predictions
        late = p["revealed_at_idx"] >= stream.stage_end
        assert seen == p["origin_idx"][~late].tolist() and late.sum() == delay + 1
        assert max(seen, default=0) <= stream.stage_end - 2 - delay
        reasons = p["unavailable_reason"]
        assert reasons[late][-1] == WITHHELD_FINAL_TEST and WITHHELD_FINAL_TEST not in reasons[~late].compressed()
        d = out.decisions
        assert d["n_revealed"].sum() + d["n_unavailable"].sum() == len(seen)


def test_missing_labels_do_not_stop_a_run(tmp_path):
    b = small_build()
    b.y["CCC"][155:175] = np.nan                              # twenty sessions without a label
    stream = load_real_streams(b.write(tmp_path / "b"), SYMBOLS)["CCC"]
    d = p0(stream, delay=1).decisions
    assert np.flatnonzero(d["n_unavailable"]).tolist() == list(range(7, 27))
    assert d["n_unavailable"].sum() == 20 and d["n_revealed"].sum() == 40 - 20 - 2


def test_all_labels_missing(real):
    s = real["CCC"]
    ok = s._labels._ok.copy()
    ok[150:] = False
    none = dataclasses.replace(s, _labels=type(s._labels)(s._labels._y, ok))
    out = p0(none, delay=0)
    assert out.decisions["n_revealed"].sum() == 0 and out.decisions["n_unavailable"].sum() == 39
    assert out.predictions["y_hat"].tobytes() == p0(s, delay=0).predictions["y_hat"].tobytes()


# ------------------------------------------------------------------ no path to an update
@pytest.mark.parametrize("answer", [PolicyDecision("RETRAIN", "T_PERIODIC"), PolicyDecision("REJECT", "R_FIT_FAILED"),
                                    None, "WAIT"])
def test_anything_but_wait_stops_the_run(synth, answer):
    class Asking(NoRetraining):
        def decide(self, context):
            return answer if context.session == 160 else super().decide(context)
    budget = StrictBudget(synth.stream_id)
    with pytest.raises(RunError, match="not part of M3d") as e:
        p0(synth, policy=Asking(), budget=budget)
    assert (e.value.step, e.value.session) == ("policy", 160)
    assert budget.state(synth.stream_id).n_attempts == 0


def test_the_runner_contains_no_candidate_call_and_one_initial_fit():
    tree = ast.parse(inspect.getsource(runner))
    calls = [n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "") for n in ast.walk(tree)
             if isinstance(n, ast.Call)]
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} | {
        a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    assert calls.count("run_initial_fit") == 1 and calls.count("initial_training_rows") == 1
    assert not names & {*CANDIDATE_CALLS, "fit_model", "make_pipeline", "training_rows", "fit",
                        "PermissiveBudgetManager"}


def test_the_runner_uses_public_interfaces_only():
    """In particular never the gate's tracker or the stream's labels, whose early use need not change any output."""
    tree = ast.parse(inspect.getsource(runner))
    private = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr.startswith("_")}
    assert private == {"__init__"}                            # super().__init__ of RunError
    on_gate = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
               and n.value.id == "gate"}
    assert on_gate == {"clock", "initial_training_rows", "features", "record", "take_feedback", "advance", "finish"}


def test_candidate_activity_recorded_by_the_manager_stops_the_run(synth):
    class Odd(PermissiveBudgetManager):
        def state(self, stream_id):
            s = super().state(stream_id)
            return dataclasses.replace(s, n_attempts=1) if s.initial_fit else s
    with pytest.raises(RunError, match="candidate activity"):
        p0(synth, budget=Odd(synth.stream_id))


# ------------------------------------------------------------------ failures
def fails(stream, step, session, cause=None, **over) -> RunError:
    with pytest.raises(RunError) as e:
        p0(stream, **over)
    err = e.value
    assert (err.stream_id, err.step, err.session) == (stream.stream_id, step, session), str(err)
    assert cause is None or type(err.__cause__) is cause
    return err


def test_setup_failures(synth, real):
    fails(synth, "setup", None, BudgetError, budget=PermissiveBudgetManager("real_AAA"))
    fails(synth, "setup", None, policy=object())
    fails(synth, "setup", None, budget=object())
    fails(synth, "setup", None, delay=3)
    used = PermissiveBudgetManager(synth.stream_id)
    p0(synth, budget=used)
    assert "already used" in str(fails(synth, "setup", None, budget=used))


@pytest.mark.parametrize("window", [121, 10**6, 0, -1, None])
def test_insufficient_or_invalid_window(synth, window):
    budget = StrictBudget(synth.stream_id)
    fails(synth, "initial training rows", 150, window=window, budget=budget)
    assert budget.events(synth.stream_id) == ()               # no fit was started


def test_empty_initial_pool_labels(synth):
    ok = np.zeros_like(synth._labels._ok)
    empty = dataclasses.replace(synth, _labels=type(synth._labels)(synth._labels._y, ok))
    assert "only 0 eligible" in str(fails(empty, "initial training rows", 150))


def test_failed_initial_fit_stops_the_run(synth, monkeypatch):
    monkeypatch.setattr("sklearn.preprocessing.StandardScaler.fit_transform", lambda *a, **k: 1 / 0)
    budget = StrictBudget(synth.stream_id)
    policy = Watching()
    fails(synth, "initial fit", 150, ModelError, budget=budget, policy=policy)
    assert [e.event for e in budget.events(synth.stream_id)] == ["FIT_STARTED", "FIT_FAILED"] and policy.seen == []
    assert budget.state(synth.stream_id).initial_fit.status == "failed"


@pytest.mark.parametrize("value", [np.nan, np.inf, -np.inf])
def test_forecast_that_is_not_finite_stops_the_run(synth, monkeypatch, value):
    """Checked twice: by the model, and by the feedback store if a model let it through."""
    calls = []

    def predict(self, x):
        calls.append(1)
        return value if len(calls) == 12 else 0.001
    policy = Watching()
    with monkeypatch.context() as m:
        m.setattr(FittedModel, "predict", predict)
        fails(synth, "forecast", 161, policy=policy)
    assert len(calls) == 12 and [c.session for c in policy.seen] == list(range(150, 161))
    with monkeypatch.context() as m:
        m.setattr("sklearn.linear_model.Ridge.predict", lambda self, X: np.array([value]))
        fails(synth, "forecast", 150, ModelError)


@pytest.mark.parametrize("step, target, session", [
    ("forecast", "budget_adaptation.models.forecaster.FittedModel.predict", 150),
    ("feedback", "budget_adaptation.streams.gate.LabelGate.take_feedback", 150),
    ("policy", "budget_adaptation.policies.base.NoRetraining.decide", 150),
    ("advance", "budget_adaptation.streams.gate.LabelGate.advance", 150),
    ("finish", "budget_adaptation.streams.gate.LabelGate.finish", 194),
    ("tables", "budget_adaptation.experiments.runner.prediction_table_columns_v2", 215),
    ("tables", "budget_adaptation.experiments.runner.decision_table_columns", 215)])
def test_a_failure_at_any_step_stops_the_run(synth, monkeypatch, step, target, session):
    def broken(*a, **k):
        raise ZeroDivisionError("broken")
    monkeypatch.setattr(target, broken)
    err = fails(synth, step, session, ZeroDivisionError, delay=20)
    assert "broken" in str(err) and not hasattr(err, "predictions")


def test_a_failed_run_does_not_affect_others(real, monkeypatch):
    before = p0(real["AAA"])
    with monkeypatch.context() as m:
        m.setattr(FittedModel, "predict", lambda self, x: 1 / 0)
        fails(real["AAA"], "forecast", 150)
    assert same(before, p0(real["AAA"]))


# ------------------------------------------------------------------ repeatability and isolation
def same(a, b) -> bool:
    """Deterministic content of both tables, and the fingerprint, are identical."""
    return a.model.training_sha256 == b.model.training_sha256 and all(
        T.deterministic_projection_bytes(s, x, variant=v) == T.deterministic_projection_bytes(s, y, variant=v)
        for v in VARIANTS for s, x, y in ((PREDICTIONS_V2, a.predictions, b.predictions),
                                          (DECISIONS, a.decisions, b.decisions)))


@pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.value)
@each_family
def test_repeat_and_round_trip(real, tmp_path, family, variant):
    a, b = p0(real["AAA"], family), p0(real["AAA"], family)
    assert same(a, b)
    b.decisions["policy_us"][:] += 1.0                        # timings always differ; make it certain
    for schema, x, y in ((PREDICTIONS_V2, a.predictions, b.predictions), (DECISIONS, a.decisions, b.decisions)):
        path = T.write_table(tmp_path / f"{schema.name}.parquet", schema, x, variant=variant)
        r = compare_tables(schema, T.read_table(path, schema), y)
        assert (r.outcome, r.deterministic_content_identical) == (Outcome.EQUIVALENT, True)
        assert r.measurement_values_differ is (schema is DECISIONS)
        assert T.deterministic_digest(schema, x, variant=variant) == T.deterministic_digest(schema, y, variant=variant)
        with pytest.raises(FileExistsError):
            T.write_table(path, schema, x, variant=variant)
    assert T.SELECTED_PARQUET_VARIANT is None
    with pytest.raises(T.VariantSelectionPending):
        T.table_bytes(DECISIONS, a.decisions)


CHILD = """
import sys
from pathlib import Path
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.schemas import DECISIONS, PREDICTIONS_V2
from budget_adaptation.streams import load_real_streams
from tests.fixtures.streams import SYMBOLS
from tests.integration.test_model_prequential import FAMILIES, small_build, synthetic
from tests.integration.test_run_loop import p0
out = Path(sys.argv[1])
streams = [load_real_streams(small_build().write(out / "build"), SYMBOLS)["AAA"], synthetic()]
lines = []
for k, stream in enumerate(streams):
    for f in FAMILIES:
        r = p0(stream, f)
        for v in T.ParquetVariant:
            lines += [T.deterministic_digest(s, c, variant=v) for s, c in ((PREDICTIONS_V2, r.predictions),
                                                                           (DECISIONS, r.decisions))]
        lines.append(r.model.training_sha256)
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
    assert got[0] == got[1] and len(got[0]) == 2 * 4 * 5


def test_runs_do_not_influence_each_other(real, synth):
    alone = {(k, d): p0(s, delay=d) for k, s in (("A", real["AAA"]), ("C", real["CCC"]), ("S", synth))
             for d in (0, 20)}
    again = {(k, d): p0(s, delay=d) for d in (20, 0)
             for k, s in (("S", synth), ("C", real["CCC"]), ("A", real["AAA"]))}
    assert all(same(alone[key], again[key]) for key in alone)
    assert len({r.budget_state.stream_id for r in alone.values()}) == 3


def test_a_run_writes_nothing(synth, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name in ("write_bytes", "write_text", "mkdir"):
        monkeypatch.setattr(Path, name, lambda *a, **k: pytest.fail("a run wrote a file"))
    p0(synth)
    assert os.listdir(tmp_path) == []
    fields = {f.name for f in dataclasses.fields(runner.RunResult)}
    assert not fields & {"run_id", "manifest", "metrics", "path"}
    assert "charged_s" in {f.name for f in dataclasses.fields(FitResult)}
