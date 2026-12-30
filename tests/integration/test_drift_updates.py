"""P3 in the run loop, with the shared update lifecycle of M3e (Phase 3 M3f). Invented data; nothing here is a result.

The streams are short (40 and 45 sessions) and get invented returns with calm and rough blocks. Most tests use quick
detector settings, so that every family and delay updates its model. The preliminary settings run at full synthetic
size.
"""
from __future__ import annotations

import dataclasses
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import budget_adaptation
from budget_adaptation.budget import Admission, PermissiveBudgetManager
from budget_adaptation.experiments import runner, updates
from budget_adaptation.experiments.config import load_phase3_config
from budget_adaptation.experiments.decision_log import DecisionLogError, decision_table_columns_v2
from budget_adaptation.experiments.descriptor import descriptor_ref, p3_policy
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.compare import Outcome, compare_tables
from budget_adaptation.persistence.schemas import DECISIONS_V2, PREDICTIONS_V2
from budget_adaptation.policies import DriftRetraining
from budget_adaptation.streams import LabelGate, load_real_streams, synthetic_stream
from tests.fixtures.streams import SYMBOLS, small_synthetic
from tests.integration.test_model_prequential import CONFIG, DELAYS, FAMILIES, REPO, VARIANTS, small_build, synthetic
from tests.integration.test_model_updates import (Blocking, check_against_driver, check_records, failing, fails, go,
                                                  newest_label, same, sessions)
from tests.integration.test_run_loop import p0
from tests.leakage.test_run_loop_no_future import with_labels

QUICK = {"adwin": {"delta": 0.9, "clock": 1, "max_buckets": 5, "min_window_length": 1, "grace_period": 3},
         "page_hinkley": {"mode": "up", "threshold": 1.0, "delta": 0.0, "min_instances": 3, "alpha": 1.0}}
P3 = load_phase3_config().policies.p3_drift_detector

each_detector = pytest.mark.parametrize("kind", sorted(QUICK))
each_family = pytest.mark.parametrize("family", FAMILIES)
each_delay = pytest.mark.parametrize("delay", DELAYS)
each_source = pytest.mark.parametrize("source", ["real", "synthetic"])


def quick(kind) -> DriftRetraining:
    return DriftRetraining(kind, QUICK[kind])


def loud(stream, block=5):
    """The same stream with invented returns from session 150 on: calm and rough blocks, alternating."""
    def change(y):
        size = np.where(np.arange(len(y)) // block % 2 == 0, 1.0, 300.0)
        y[150:] = (y + size * np.random.default_rng(8).choice([-1.0, 1.0], size=len(y)))[150:]
    return with_labels(stream, change)


def quiet(stream):
    return with_labels(stream, lambda y: y.__imul__(0.0))


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    streams = load_real_streams(small_build().write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)
    return {k: loud(s) for k, s in streams.items()}


@pytest.fixture(scope="module")
def synth():
    return loud(synthetic())


def by_hand(stream, predictions, kind, params, *, refused=()) -> tuple[list, list]:
    """Sessions with a request and the error count of every session, from the finished prediction table and bare River
    detectors. A request succeeds unless its session is in ``refused``."""
    from river.drift import ADWIN, PageHinkley

    def new():
        return {"adwin": ADWIN, "page_hinkley": PageHinkley}[kind](**params)
    p = predictions
    rows = list(zip(p["origin_idx"].tolist(), p["revealed_at_idx"].tolist(), p["label_status"],
                    np.ma.filled(p["error"], np.nan).tolist()))
    asked, counts = [], []
    detector, start, n, pending = new(), stream.stage_start, 0, False
    for s in range(stream.stage_start, stream.stage_end):
        for t, at, status, e in rows:
            if at == s and t >= start and status == "revealed":
                detector.update(abs(e))
                n += 1
                pending = pending or detector.drift_detected
        counts.append(n)
        if pending:
            asked.append(s)
            if s not in refused:
                detector, start, n, pending = new(), s + 1, 0, False
    return asked, counts


def check(stream, out, kind, params, family, delay) -> list:
    asked, counts = by_hand(stream, out.predictions, kind, params)
    d = out.decisions
    assert out.decisions_schema is DECISIONS_V2 and out.policy == "p3_drift_detector"
    assert sessions(out, "T_DRIFT_ALARM") == asked and d["n_errors"].tolist() == counts
    assert len(asked) + len(sessions(out, "W_NO_ALARM")) == stream.stage_end - stream.stage_start
    assert not d["n_errors"].mask.any()
    assert all(d[c].mask.all() for c in ("elapsed_sessions", "mae_reference", "mae_recent"))
    check_records(out, asked)
    check_against_driver(stream, out, family, delay, asked)
    return asked


# ------------------------------------------------------------------ the rule, over families, delays and streams
@each_delay
@each_source
@each_family
@each_detector
def test_p3_run(real, synth, kind, family, source, delay):
    asked = []
    for stream in (real.values() if source == "real" else [synth]):
        asked += check(stream, go(stream, quick(kind), family, delay), kind, QUICK[kind], family, delay)
    assert asked                                              # every combination does update a model


@each_detector
def test_the_preliminary_settings_at_full_synthetic_size(kind):
    """745 sessions and W = 750. The invented returns are large: at the size of daily returns there may be no alarm."""
    stream = synthetic_stream(small_synthetic(**{"segments.initial_pool": 960, "segments.validation": 745,
                                                 "segments.test": 60}))
    stream = with_labels(stream, lambda y: y.__imul__(np.where(np.arange(len(y)) // 150 % 2 == 0, 100.0, 2000.0)))
    for delay in (0, 20):
        policy = p3_policy(P3, kind)
        out = go(stream, policy, delay=delay, window=CONFIG.training_window.size, config_ref=descriptor_ref(policy))
        asked = check_preliminary(stream, out, kind)
        assert len(asked) >= 2 and asked[0] >= stream.stage_start + 30 + delay
        assert set(out.decisions["config_ref"]) == set(out.predictions["config_ref"]) == {descriptor_ref(policy)}


def check_preliminary(stream, out, kind):
    asked, counts = by_hand(stream, out.predictions, kind, P3.pilot.model_dump()[kind])
    assert sessions(out, "T_DRIFT_ALARM") == asked and out.decisions["n_errors"].tolist() == counts
    check_records(out, asked)
    return asked


@each_delay
@each_family
@each_detector
def test_without_an_alarm_p3_is_p0(real, kind, family, delay):
    """No alarm: the forecasts of P0, W_NO_ALARM throughout, nothing charged."""
    stream = quiet(real["CCC"])
    out, base = go(stream, quick(kind), family, delay), p0(stream, family, delay)
    assert set(out.decisions["reason_code"]) == {"W_NO_ALARM"} and len(out.models) == 1
    assert (out.budget_state.n_attempts, out.budget_state.charged_s, len(out.budget_events)) == (0, 0.0, 2)
    assert out.predictions["y_hat"].tobytes() == base.predictions["y_hat"].tobytes()


@each_delay
@each_detector
def test_forecasts_do_not_depend_on_missing_labels(real, kind, delay):
    """Origins 165 and 166 have no features; 170 has no label but a forecast, and its error never counts."""
    stream = real["AAA"]
    out = go(stream, quick(kind), delay=delay)
    p = out.predictions
    assert p["origin_idx"].tolist() == [t for t in range(150, 190) if t not in (165, 166)]
    k = p["origin_idx"].tolist().index(170)
    assert (p["label_status"][k], p["unavailable_reason"][k]) == ("unavailable", "MISSING_LABEL")


# ------------------------------------------------------------------ an alarm that is not followed by a deployment
@pytest.mark.parametrize("code", ["R_BUDGET_COUNT_EXHAUSTED", "R_BUDGET_TIME_INSUFFICIENT"])
@each_detector
def test_a_refused_admission_leaves_the_alarm_pending(synth, kind, code):
    out = go(synth, quick(kind), delay=0, budget=Blocking(synth.stream_id, Admission(False, code)))
    first = by_hand(synth, out.predictions, kind, QUICK[kind])[0][0]
    every = list(range(first, synth.stage_end))
    assert sessions(out, code) == every                       # from the alarm on at every session, the last included
    counts = out.decisions["n_errors"].tolist()
    assert by_hand(synth, out.predictions, kind, QUICK[kind], refused=every) == (every, counts)
    d, st = out.decisions, out.budget_state
    assert not d["fit_attempted"].any() and (st.n_attempts, st.n_deployed, st.charged_s) == (0, 0, 0.0)
    assert st.n_blocked_count + st.n_blocked_time == len(every)
    assert out.predictions["y_hat"].tobytes() == p0(synth, delay=0).predictions["y_hat"].tobytes()


@each_detector
def test_deployment_after_refused_admissions(synth, kind):
    code, free = "R_BUDGET_TIME_INSUFFICIENT", go(synth, quick(kind), delay=1)
    first = sessions(free, "T_DRIFT_ALARM")[0]
    out = go(synth, quick(kind), delay=1,
             budget=Blocking(synth.stream_id, Admission(False, code), range(first, first + 4)))
    refused = list(range(first, first + 4))
    asked, counts = by_hand(synth, out.predictions, kind, QUICK[kind], refused=refused)
    assert asked[:5] == [*refused, first + 4] and sessions(out, code) == refused
    assert sessions(out, "T_DRIFT_ALARM") == asked[4:] and out.decisions["n_errors"].tolist() == counts
    check_records(out, asked[4:])


@each_family
@each_detector
def test_failed_fits_leave_the_alarm_pending(synth, kind, family, monkeypatch):
    """Two candidates fail: charged, logged, the old model goes on, and P3 asks again the next session."""
    first = sessions(go(synth, quick(kind), family, 1), "T_DRIFT_ALARM")[0]
    with monkeypatch.context() as m:
        failing(m, 2, 3)
        out = go(synth, quick(kind), family, 1)
    refused = [first, first + 1]
    asked, counts = by_hand(synth, out.predictions, kind, QUICK[kind], refused=refused)
    d, st = out.decisions, out.budget_state
    assert asked[:3] == [*refused, first + 2] and sessions(out, "R_FIT_FAILED") == refused
    assert sessions(out, "T_DRIFT_ALARM") == asked[2:] and d["n_errors"].tolist() == counts
    failed = d["reason_code"] == "R_FIT_FAILED"
    assert d["fit_attempted"][failed].all() and set(d["model_version_after"][failed]) == {f"{family}-v1"}
    assert (st.n_failed, st.n_attempts) == (2, len(asked)) and st.charged_s > 0
    check_records(out, asked[2:])
    check_against_driver(synth, out, family, 1, asked[2:])


@each_detector
def test_all_candidates_fail(synth, kind, monkeypatch):
    with monkeypatch.context() as m:
        failing(m, *range(2, 200))
        out = go(synth, quick(kind), delay=0)
    tried = sessions(out, "R_FIT_FAILED")
    assert tried == list(range(tried[0], synth.stage_end)) and len(out.models) == 1
    assert out.budget_state.n_attempts == out.budget_state.n_failed == len(tried)
    assert out.predictions["y_hat"].tobytes() == p0(synth, delay=0).predictions["y_hat"].tobytes()


@each_detector
def test_no_newer_label_leaves_the_alarm_pending(synth, kind, monkeypatch):
    """A correct P3 cannot reach this case (its alarm needs a newer label), so the gate is made to offer the rows of the
    current model for three sessions. No admission, no fit, and the lifecycle checks again at the next session."""
    first = sessions(go(synth, quick(kind), delay=1), "T_DRIFT_ALARM")[0]
    held, admitted = range(first, first + 3), []
    original, start = LabelGate.training_rows, {}
    initial = LabelGate.initial_training_rows
    monkeypatch.setattr(LabelGate, "initial_training_rows", lambda g, w: start.setdefault(id(g), initial(g, w)))
    monkeypatch.setattr(LabelGate, "training_rows",
                        lambda g, w: start[id(g)] if g.clock in held else original(g, w))

    class Noting(PermissiveBudgetManager):
        def admit(self, sid, s, est):
            admitted.append((s, est))
            return super().admit(sid, s, est)
    out = go(synth, quick(kind), delay=1, budget=Noting(synth.stream_id))
    asked, counts = by_hand(synth, out.predictions, kind, QUICK[kind], refused=held)
    d = out.decisions
    assert sessions(out, "W_NO_NEW_LABELS") == list(held) == asked[:3] and asked[3] == first + 3
    waiting = d["reason_code"] == "W_NO_NEW_LABELS"
    assert set(d["decision"][waiting]) == {"WAIT"} and not d["fit_attempted"][waiting].any()
    assert sessions(out, "T_DRIFT_ALARM") == asked[3:] == [s for s, _ in admitted]
    assert {e for _, e in admitted} == {None}
    assert d["n_errors"].tolist() == counts
    check_records(out, asked[3:])


@each_delay
@each_detector
def test_a_correct_p3_never_lacks_a_newer_label(real, synth, kind, delay):
    for stream in (*real.values(), synth):
        out = go(stream, quick(kind), delay=delay)
        assert not sessions(out, "W_NO_NEW_LABELS")
        for (_, a), (s, b) in zip(out.models, out.models[1:]):
            assert b.last_origin == newest_label(stream, s, delay) > a.last_origin


# ------------------------------------------------------------------ last session
def alarm_at_the_end(stream, kind, delay):
    """Calm returns, then one rough label: the one released at the last session."""
    def change(y):
        y[150:] = np.where(np.arange(len(y)) % 2 == 0, 1.0, 1.0 + 1e-9)[150:]
        y[stream.stage_end - 2 - delay] = 1e6
    return with_labels(stream, change)


@each_delay
def test_alarm_at_the_last_session(synth, delay, monkeypatch):
    """Deployed, failed or refused: logged and accounted for, although no forecast can use it."""
    stream, last = alarm_at_the_end(quiet(synth), "page_hinkley", delay), synth.stage_end - 1
    params = {**QUICK["page_hinkley"], "threshold": 1000.0}

    def run(**over):
        return go(stream, DriftRetraining("page_hinkley", params), delay=delay, **over)
    out, plain = run(), p0(stream, delay=delay)
    assert sessions(out, "T_DRIFT_ALARM") == [last] and out.models[-1][0] == last
    check_records(out, [last])
    d = out.decisions
    assert (d["model_version_before"][-1], d["model_version_after"][-1]) == ("ridge-v1", "ridge-v2")
    with monkeypatch.context() as m:
        failing(m, 2)
        failed = run()
    refused = run(budget=Blocking(stream.stream_id, Admission(False, "R_BUDGET_COUNT_EXHAUSTED")))
    for r, code, attempts in ((failed, "R_FIT_FAILED", 1), (refused, "R_BUDGET_COUNT_EXHAUSTED", 0)):
        assert sessions(r, code) == [last] and r.decisions["model_version_after"][-1] == "ridge-v1"
        assert (r.budget_state.n_attempts, r.budget_state.n_deployed, len(r.models)) == (attempts, 0, 1)
    for r in (out, failed, refused):
        assert r.predictions["y_hat"].tobytes() == plain.predictions["y_hat"].tobytes()


# ------------------------------------------------------------------ order, state, decision table
@each_detector
def test_a_deployment_creates_one_new_detector(synth, kind, monkeypatch):
    from budget_adaptation.policies import drift_detector
    made, original = [], drift_detector.ErrorDetector

    def noted(*a):
        made.append(a)
        return original(*a)
    monkeypatch.setattr(drift_detector, "ErrorDetector", noted)
    policy = quick(kind)
    before = len(made)
    out = go(synth, policy, delay=0)
    used_after = [s for s in sessions(out, "T_DRIFT_ALARM") if s < synth.stage_end - 1]
    assert used_after and len(made) - before == 1 + len(used_after)


def test_the_update_lifecycle_is_the_shared_one(synth, monkeypatch):
    calls, original = [], updates.update_model

    def noted(gate, budget, model, request, **k):
        calls.append((gate.clock, request.decision, request.reason_code, model.version))
        return original(gate, budget, model, request, **k)
    monkeypatch.setattr(runner, "update_model", noted)
    out = go(synth, quick("adwin"), delay=0)
    asked = sessions(out, "T_DRIFT_ALARM")
    assert calls == [(s, "RETRAIN", "T_DRIFT_ALARM", k) for k, s in enumerate(asked, start=1)]


@each_detector
def test_a_used_policy_is_refused(synth, kind):
    policy = quick(kind)
    go(synth, policy)
    fails(synth, "policy", 150, "one run", policy=policy)


@pytest.mark.parametrize("change, broken", [
    ({"n_errors": 90}, "n_errors"), ({"n_errors": None}, "n_errors"), ({"elapsed_sessions": 3}, "elapsed_sessions"),
    ({"mae_reference": 1.0}, "mae"), ({"mae_recent": 1.0}, "mae")])
def test_contradicting_diagnostics_are_refused(synth, monkeypatch, change, broken):
    original = decision_table_columns_v2

    def altered(stream, rows, diagnostics, predictions, **k):
        diagnostics = list(diagnostics)
        diagnostics[8] = dataclasses.replace(diagnostics[8], **change)
        return original(stream, rows, diagnostics, predictions, **k)
    monkeypatch.setattr(runner, "decision_table_columns_v2", altered)
    fails(synth, "tables", 195, f"session 158 are inconsistent: {broken}$", DecisionLogError, policy=quick("adwin"),
          delay=0)


@each_detector
def test_a_run_writes_nothing(synth, tmp_path, monkeypatch, kind):
    monkeypatch.chdir(tmp_path)
    for name in ("write_bytes", "write_text", "mkdir"):
        monkeypatch.setattr(Path, name, lambda *a, **k: pytest.fail("a run wrote a file"))
    policy = quick(kind)
    go(synth, policy, config_ref=descriptor_ref(policy))
    assert os.listdir(tmp_path) == []


@each_delay
@each_family
@each_detector
def test_p3_differs_from_p0_only_after_the_first_update(real, kind, family, delay):
    base, out = p0(real["AAA"], family, delay), go(real["AAA"], quick(kind), family, delay)
    assert out.model.training_sha256 == base.model.training_sha256
    p, q = base.predictions, out.predictions
    old = q["model_version"] == f"{family}-v1"
    assert p["origin_idx"].tolist() == q["origin_idx"].tolist() and old.any()
    assert p["y_hat"][old].tobytes() == q["y_hat"][old].tobytes()


# ------------------------------------------------------------------ repeatability, within one detector configuration
@pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.value)
@each_family
@each_detector
def test_repeat_and_round_trip(real, tmp_path, kind, family, variant):
    ref = descriptor_ref(quick(kind))
    a, b = (go(real["AAA"], quick(kind), family, 1, config_ref=ref) for _ in range(2))
    assert same(a, b)
    b.decisions["policy_us"][:] += 1.0
    for schema, x, y in ((PREDICTIONS_V2, a.predictions, b.predictions), (DECISIONS_V2, a.decisions, b.decisions)):
        path = T.write_table(tmp_path / f"{schema.name}.parquet", schema, x, variant=variant)
        r = compare_tables(schema, T.read_table(path, schema), y)
        assert (r.outcome, r.deterministic_content_identical) == (Outcome.EQUIVALENT, True)
        assert T.deterministic_digest(schema, x, variant=variant) == T.deterministic_digest(schema, y, variant=variant)


def test_digests_of_two_detectors_differ_by_config_ref_alone(real):
    """Without any alarm both configurations decide alike; only config_ref differs, and so do the digests."""
    stream = quiet(real["CCC"])
    a, b = (go(stream, quick(k), config_ref=descriptor_ref(quick(k))) for k in sorted(QUICK))
    for schema, x, y in ((PREDICTIONS_V2, a.predictions, b.predictions), (DECISIONS_V2, a.decisions, b.decisions)):
        da, db = (T.deterministic_digest(schema, t, variant=VARIANTS[0]) for t in (x, y))
        assert da != db
        assert [n for n in schema.projection().names() if x[n].tolist() != y[n].tolist()] == ["config_ref"]


CHILD = """
import sys
from pathlib import Path
from budget_adaptation.experiments.descriptor import descriptor_ref
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.schemas import PREDICTIONS_V2
from budget_adaptation.streams import load_real_streams
from tests.fixtures.streams import SYMBOLS
from tests.integration.test_drift_updates import QUICK, go, loud, quick
from tests.integration.test_model_prequential import FAMILIES, small_build, synthetic
out = Path(sys.argv[1])
streams = [loud(load_real_streams(small_build().write(out / "build"), SYMBOLS)["AAA"]), loud(synthetic())]
lines = []
for kind in sorted(QUICK):
    for stream in streams:
        for f in FAMILIES:
            ref = descriptor_ref(quick(kind))
            r = go(stream, quick(kind), f, 1, config_ref=ref)
            for v in T.ParquetVariant:
                lines += [T.deterministic_digest(s, c, variant=v) for s, c in ((PREDICTIONS_V2, r.predictions),
                                                                               (r.decisions_schema, r.decisions))]
            lines += ["-".join(m.training_sha256 for _, m in r.models), ref]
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
    assert got[0] == got[1] and len(got[0]) == 2 * 2 * 4 * 6
