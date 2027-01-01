"""Stored runs with limits, their timing trace, replay, tables and the validation driver (Phase 4 M4e, M4f)."""
from __future__ import annotations

import csv
import json
import math
import shutil
import subprocess
import sys
from collections import Counter

import numpy as np
import pytest

from budget_adaptation.budget import worker as W
from budget_adaptation.evaluation.compliance import ComplianceError, compute_compliance
from budget_adaptation.evaluation.metrics import MetricsError
from budget_adaptation.evaluation.metrics_phase4 import compute_metrics
from budget_adaptation.experiments import phase4_storage as S
from budget_adaptation.experiments import phase4_validation as V
from budget_adaptation.experiments import timing_trace as TT
from budget_adaptation.experiments.phase4_config import CONFIGURATIONS
from budget_adaptation.experiments.storage import run_and_store, rows_of
from budget_adaptation.persistence import runs as R
from budget_adaptation.persistence import runs_phase4 as R4
from budget_adaptation.persistence.jsonio import canonical_json_bytes
from budget_adaptation.policies.base import PHASE4_CODES, REASON_CODES
from budget_adaptation.policies.periodic import PeriodicRetraining
from budget_adaptation.reporting.aggregates import AggregateError
from budget_adaptation.reporting import budget_tables as B
from budget_adaptation.utils.hashing import sha256_bytes
from budget_adaptation.utils.paths import repo_root
from tests.fixtures.baap import RIDGE
from tests.fixtures.baap import W as WINDOW
from tests.fixtures.phase4 import CONFIG, arguments, custom, make_stream, scripted, settings, store
from tests.fixtures.runs import contents, short_folder

COMMIT = "e" * 40


@pytest.fixture(autouse=True)
def committed(monkeypatch):
    for module in (S, V):
        monkeypatch.setattr(module, "git_state", lambda root: {"commit": COMMIT, "branch": "b", "dirty": False})


@pytest.fixture(scope="module")
def data():
    return make_stream(10)


@pytest.fixture
def results():
    with short_folder() as root, R.ResultsFolder(root / "r") as folder:
        yield folder


@pytest.fixture(scope="module")
def stored(data):
    """One BAAP run with accepted and rejected candidates and one failed fit, and what its replay needs."""
    with short_folder() as root, R.ResultsFolder(root / "r") as folder:
        run, s = store(folder, data, seconds=lambda n, job: W.FIT_CRASH if n == 2 else 1.0 + n / 16)
        yield run, s, folder


# ------------------------------------------------------------------ storage
@pytest.mark.parametrize("name", CONFIGURATIONS)
@pytest.mark.parametrize("delay", [0, 5])
def test_every_policy_is_stored_checked_and_replayed(results, data, name, delay):
    run, s = store(results, data, name=name, delay=delay)
    assert contents(run.path).keys() == {"manifest.json", "config.json", "timing_trace.json", "metrics.json", "compliance.json",
                                         "ground_truth_ref.json", *R4.TABLES}
    S.verify_run(run)
    assert TT.replay_run(run, s).identical
    assert {f["name"]: f["version"] for f in run.manifest["files"] if "schema" in f} == {
        "predictions.parquet": 2, "decisions.parquet": 3, "models.parquet": 1, "budget_events.parquet": 2, "timings.parquet": 2,
        "events.parquet": 2, "attempts.parquet": 1}
    assert run.manifest["schema_version"] == run.config["schema_version"] == 2


def test_the_two_readers_refuse_each_other(results, data, stored):
    """No run is read under the rules of the other phase, in either direction."""
    a = arguments(data, "p0_no_retraining")
    old = run_and_store(results, experiment_id="old", stream=data[0], source=data[1], spec=RIDGE, delay=0, window=WINDOW,
                        policy=a["policy"], config_ref="c" * 64)
    assert R.read_run(old.path).manifest["schema_version"] == 1
    with pytest.raises(R.StorageError, match="version 1 is not one of a run with limits"):
        R4.read_enforced_run(old.path)
    with pytest.raises(R.StorageError):
        R.read_run(stored[0].path)


def resigned(run, tmp, change=None, **files) -> R4.EnforcedRun:
    """A copy of a run with other files and a manifest that fits them, as a careful forger would make it."""
    folder = tmp / run.path.name
    shutil.copytree(run.path, folder)
    m = run.manifest
    for name, obj in files.items():
        name = f"{name}.json"
        data = canonical_json_bytes(obj)
        (folder / name).write_bytes(data)
        next(f for f in m["files"] if f["name"] == name).update(bytes=len(data), sha256=sha256_bytes(data))
    if change:
        change(m)
    (folder / "manifest.json").write_bytes(canonical_json_bytes(m))
    return R4.read_enforced_run(folder)


@pytest.mark.parametrize("change, text", [
    (lambda m: m.update(schema_version=3), "version 3"), (lambda m: m.update(schema_version=1), "version 1"),
    (lambda m: m["files"].pop(), "list of files"), (lambda m: m.update(replay_digest=None), "error"),
    (lambda m: next(f for f in m["files"] if f["name"] == "decisions.parquet").update(version=2), "version 2, expected 3"),
    (lambda m: m["key"].update(profile="strict"), "run ID")])
def test_a_changed_manifest_is_refused(stored, tmp_path, change, text):
    with pytest.raises(R.StorageError, match=text):
        resigned(stored[0], tmp_path, change)


def test_a_changed_byte_is_noticed(stored, tmp_path):
    folder = tmp_path / stored[0].path.name
    shutil.copytree(stored[0].path, folder)
    data = bytearray((folder / "attempts.parquet").read_bytes())
    data[100] ^= 1
    (folder / "attempts.parquet").write_bytes(data)
    with pytest.raises(R.StorageError):
        R4.read_enforced_run(folder)


@pytest.mark.parametrize("name", ["metrics", "compliance"])
def test_stored_reports_are_calculated_again(stored, tmp_path, name):
    run = stored[0]
    obj = run.json(f"{name}.json")
    (obj["updates"] if name == "metrics" else obj["used"]).update({"n_deployed": 0} if name == "metrics" else {"deployments": 0})
    with pytest.raises(R.StorageError, match="is not what its tables give"):
        S.verify_run(resigned(run, tmp_path, **{name: obj}))


# ------------------------------------------------------------------ tables against each other
class Edited:
    """A run with one changed table column."""

    def __init__(self, run, table, column, row, value):
        self.config, self._run, self._at = run.config, run, (table, column, row, value)

    def table(self, name):
        columns = self._run.table(name)
        table, column, row, value = self._at
        if name == table:
            c = columns[column].copy()
            c[row] = value
            columns = {**columns, column: c}
        return columns


@pytest.mark.parametrize("table, column, row, value, check", [
    ("decisions", "reason_code", 0, "X_UNKNOWN", compute_metrics), ("decisions", "remaining_s", 0, 1.0, S.check_tables),
    ("attempts", "charged_s", 0, 9.0, S.check_tables), ("attempts", "overrun_s", 0, 1.0, compute_compliance),
    ("attempts", "remaining_s_before", 0, 1.0, compute_compliance), ("attempts", "deployed", 1, True, compute_compliance),
    ("attempts", "result", 0, "R_FIT_FAILED", compute_metrics), ("budget_events", "charged_after_s", -1, 0.0, compute_metrics),
    ("budget_events", "event", 2, "SOMETHING", compute_metrics), ("events", "event", 0, "SOMETHING", S.check_tables),
    ("predictions", "model_version", 0, "ridge-v9", S.check_tables), ("timings", "charged_s", -2, 77.0, S.check_tables)])
def test_contradicting_tables_are_refused(stored, table, column, row, value, check):
    edited = Edited(stored[0], table, column, row, value)
    with pytest.raises((R.StorageError, MetricsError, ComplianceError)):
        check(edited, stored[0].manifest["config_ref"]) if check is S.check_tables else check(edited)


def test_every_reason_code_has_one_meaning():
    from budget_adaptation.evaluation.metrics_phase4 import CODES
    assert set(CODES) == {*REASON_CODES, *PHASE4_CODES} and len(CODES) == 20


def test_compliance_from_the_raw_attempts(stored):
    run = stored[0]
    a, c, t = rows_of(run.table("attempts")), run.json("compliance.json"), rows_of(run.table("timings"))
    assert c["used"] == {"deployments": sum(x["deployed"] for x in a), "charged_s": math.fsum(x["charged_s"] for x in a)}
    assert c["remaining"]["charged_s"] == 1024.0 - c["used"]["charged_s"] and c["counts"]["worker_starts"] == 2
    assert c["uncharged_s"]["worker_start"] == 4.0 and c["uncharged_s"]["warm_up"] == 1.5           # two starts of the scripted worker
    assert c["uncharged_s"]["before_and_after_candidate_fits"] == len(a) * 0.1875
    assert Counter(x["item"] for x in t)["evaluation"] == sum(x["accepted"] is not None for x in a) == len(a) - 1


# ------------------------------------------------------------------ replay
def test_replay_uses_no_worker_process_and_no_measured_time(stored, monkeypatch):
    run, s, _ = stored

    def forbidden(*a, **k):
        raise AssertionError("a replay must not do this")
    monkeypatch.setattr(W.FitWorker, "start", forbidden)
    monkeypatch.setattr(W.multiprocessing, "get_context", forbidden)
    clock = iter(range(10 ** 9))                            # a clock that runs completely differently
    for module in (TT, S):
        assert not hasattr(module, "perf_counter")
    import budget_adaptation.budget.enforcing as E
    monkeypatch.setattr(E.time, "perf_counter", lambda: float(next(clock)) * 1000)
    first = TT.replay_run(run, settings({**s, "policy": s["policy"]}))
    assert first.identical and first.digest == run.manifest["replay_digest"]


def forged(trace, change):
    """A changed trace whose own hash is correct again."""
    change(trace)
    trace.pop("content_sha256")
    return {**trace, "content_sha256": sha256_bytes(canonical_json_bytes(trace))}


@pytest.mark.parametrize("change, text", [
    (lambda t: t["attempts"].pop(), "incomplete|does not have"),
    (lambda t: t["attempts"].append({**t["attempts"][-1], "attempt_idx": len(t["attempts"]) + 1}), "did not need"),
    (lambda t: t["attempts"].pop(0), "incomplete"), (lambda t: t["starts"].pop(), "incomplete"),
    (lambda t: t.update(complete=False), "incomplete"), (lambda t: t.update(schema="bama.timing_trace/2"), "incomplete"),
    (lambda t: t.update(initial_fit=None), "incomplete"), (lambda t: t.update(stream_id="other"), "belongs to"),
    (lambda t: t["attempts"][0].update(training_sha256="0" * 64), "differs from the trace"),
    (lambda t: t["attempts"][0]["fit"].update(t_end=t["attempts"][0]["fit"]["t_end"] + 0.5), "differs from the trace"),
    (lambda t: t["calibration"]["fits"][0].update(fit_s=3.0), "does not follow|median")])
def test_an_inconsistent_trace_stops_the_replay(stored, tmp_path, change, text):
    """Each forged trace has a correct hash of its own."""
    run, s, _ = stored
    bad = resigned(run, tmp_path, timing_trace=forged(run.json("timing_trace.json"), change))
    with pytest.raises(TT.ReplayError, match=text):
        TT.replay_run(bad, settings(s))


def test_a_changed_last_time_gives_another_digest(stored, tmp_path):
    run, s, _ = stored

    def change(t):
        t["attempts"][-1]["fit"]["t_end"] += 0.25
        t["attempts"][-1]["fit"]["t_recorded"] += 0.25
    x = TT.replay_run(resigned(run, tmp_path, timing_trace=forged(run.json("timing_trace.json"), change)), settings(s))
    assert not x.identical and {"attempts", "budget_events", "compliance"} <= set(x.different)
    with pytest.raises(R.StorageError, match="replay digest"):
        S.verify_run(R4.read_enforced_run(tmp_path / run.path.name))


def test_a_damaged_trace_and_other_settings_are_refused(stored, tmp_path, data):
    run, s, _ = stored
    trace = run.json("timing_trace.json")
    trace["attempts"][0]["est_cost_s"] = 7.0
    with pytest.raises(TT.ReplayError, match="does not match its hash"):
        TT.replay_run(resigned(run, tmp_path, timing_trace=trace), settings(s))
    for other in ({"delay": 5}, {"window": WINDOW - 1}, {"policy": PeriodicRetraining(20)}, {"config_ref": "0" * 64},
                  {"stream": make_stream(8)[0]}):
        with pytest.raises(TT.ReplayError, match="not the data and settings|differs from the trace"):
            TT.replay_run(run, {**settings(s), **other})


def test_independent_repeats_are_compared_and_not_judged(results, data):
    """The same seconds give the same run; other seconds may give other decisions, and the first one is named."""
    runs = [store(results, data, experiment=f"x{i}", name="p1_periodic", policy=PeriodicRetraining(20), request=custom(50, 8.0),
                  seconds=lambda n, job, i=i: (1.0, 1.0, 2.0)[i])[0] for i in range(3)]
    same, other = TT.compare_repeats(runs[0], runs[1]), TT.compare_repeats(runs[0], runs[2])
    assert same["same_decisions"] and same["same_forecasts"] and same["charged_ratio"] == 1.0
    a, b = (r.table("decisions")["reason_code"].tolist() for r in (runs[0], runs[2]))
    first = next(i for i, (x, y) in enumerate(zip(a, b)) if x != y)
    assert other["first_different_session"] == data[0].stage_start + first and not other["same_decisions"]


# ------------------------------------------------------------------ the driver and the aggregate tables
@pytest.fixture(scope="module")
def experiment():
    """Two streams, one family, two profiles: the approved configuration, made small."""
    window = CONFIG.phase3.models.training_window.model_copy(update={"size": WINDOW})
    phase3 = CONFIG.phase3.model_copy(update={"models": CONFIG.phase3.models.model_copy(update={"training_window": window})})
    import dataclasses
    config = dataclasses.replace(CONFIG, phase3=phase3)
    streams = {("synthetic", "none", s): make_stream(s) for s in (10, 11)}
    runs = tuple(V.PlannedRun(s, "ridge", 0, p, c) for s in streams for p in ("moderate", "relaxed") for c in CONFIGURATIONS)
    return config, streams, runs


def test_the_plan_is_the_approved_one():
    sizes = {w: len(V.planned_runs(CONFIG, w)) for w in "abc"}
    assert sizes == {"a": 180, "b": 240, "c": 24}
    a, b, c = (V.planned_runs(CONFIG, w) for w in "abc")
    assert set(c) <= set(b) and len({r.stream for r in b}) == 10 and {r.stream for r in c} == {("real", "ICICIBANK")}
    assert len({(r.stream, r.family) for r in a + b}) == 29
    with pytest.raises(V.ValidationError, match="approved are 179"):
        V.planned_runs(CONFIG, "a", size={"a": 179})


def go(results, experiment, seconds=None, runs=None, name="phase4_set_b"):
    config, streams, planned = experiment
    calibrations = V.calibrate_all(results, config, streams, planned, make_worker=scripted())
    said = []
    count = V.carry_out(results, config, streams, calibrations, runs or planned, experiment=name, say=said.append,
                        make_worker=scripted(seconds))
    return calibrations, count, said


def test_a_complete_experiment(results, experiment):
    """Calibration, plan, runs, continuation, replay, repeats, tables and the independent check of the tables."""
    config, streams, runs = experiment
    calibrations, count, said = go(results, experiment)
    assert count == {"planned": 24, "completed": 24, "failed": 0} and len(said) == 25
    before = contents(results.root / "aggregates")
    assert go(results, experiment)[1:] == (count, ["phase4_set_b: 24 runs planned, 24 stored, 0 to do"])
    assert contents(results.root / "aggregates") == before
    out = V.replay_all(results, config, streams, calibrations, runs, experiment="phase4_set_b")
    assert (out["replayed"], out["identical"], out["different"]) == (24, 24, [])
    repeats = tuple(r for r in runs if r.stream[2] == 10)
    assert go(results, experiment, runs=repeats, name="phase4_set_c")[1]["completed"] == 12
    compared = V.compare_all(results, config)
    assert compared["n_repeated"] == compared["n_compared"] == compared["n_same_decisions"] == compared["n_same_forecasts"] == 12

    stored = R4.list_runs(results, "phase4_set_b")
    folder, summary = B.build_tables(results, V.read_plan(results, "phase4_set_b"), stored)
    assert (summary["planned"], summary["completed"], summary["missing"], summary["groups"]) == (24, 24, 0, 12)
    assert B.build_tables(results, V.read_plan(results, "phase4_set_b"), stored) == (folder, summary)
    script = repo_root() / "scripts" / "phase4_check_tables.py"

    def check():
        return subprocess.run([sys.executable, str(script), str(results.root), "phase4_set_b", "--streams", "2"], capture_output=True, text=True)
    p = check()
    assert p.returncode == 0 and '"problems": 0' in p.stdout, p.stdout + p.stderr
    text = (folder / "groups.csv").read_text()
    rows = list(csv.DictReader(text.splitlines()))
    i = next(i for i, r in enumerate(rows) if r["policy"] == "p1_periodic")
    lines = text.split("\n")
    lines[i + 1] = lines[i + 1].replace(rows[i]["charged_s_sum"], "1.5", 1)
    (folder / "groups.csv").write_text("\n".join(lines))
    assert check().returncode == 1                          # the check notices one wrong sum
    with pytest.raises(AggregateError, match="was changed"):
        B.build_tables(results, V.read_plan(results, "phase4_set_b"), stored)


def test_an_interrupted_experiment_continues_and_a_failure_is_counted(results, experiment, monkeypatch):
    config, streams, runs = experiment
    original, n = V.run_and_store_enforced, []

    def stop_at_the_fifth(*a, **k):
        n.append(1)
        if len(n) == 5:
            raise KeyboardInterrupt
        if len(n) == 2:
            k["make_worker"] = scripted(initial_s=W.FIT_EXCEPTION)
        return original(*a, **k)
    monkeypatch.setattr(V, "run_and_store_enforced", stop_at_the_fifth)
    with pytest.raises(KeyboardInterrupt):
        go(results, experiment)
    monkeypatch.setattr(V, "run_and_store_enforced", original)
    half = B.group_rows(B.run_rows(B.match_runs(V.read_plan(results, "phase4_set_b"), R4.list_runs(results, "phase4_set_b"))))
    assert sum(g["n_missing"] for g in half) == 20 and sum(g["n_failed"] for g in half) == 1
    _, count, said = go(results, experiment)
    assert count == {"planned": 24, "completed": 23, "failed": 1} and said[0].endswith("4 stored, 20 to do")
    folder, summary = B.build_tables(results, V.read_plan(results, "phase4_set_b"), R4.list_runs(results, "phase4_set_b"))
    assert (summary["completed"], summary["failed"], summary["missing"]) == (23, 1, 0)
    rows = list(csv.DictReader((folder / "groups.csv").read_text().splitlines()))
    (g,) = [r for r in rows if r["n_failed"] == "1"]
    assert (g["n_expected"], g["n_completed"]) == ("2", "1") and g["missing_streams"]


def test_another_plan_or_environment_is_refused(results, experiment, monkeypatch):
    config, streams, runs = experiment
    go(results, experiment, runs=runs[:2])
    with pytest.raises(V.ValidationError, match="holds another plan"):
        go(results, experiment, runs=runs[:3])
    identity = W.code_identity()
    monkeypatch.setattr(V.W, "code_identity", lambda: {**identity, "source_sha256": "0" * 64})
    with pytest.raises(V.ValidationError, match="another environment"):
        go(results, experiment, runs=runs[:2])


def row(stream, **over):
    key = {"stream_id": stream, "data_kind": "real", "scenario": None, "generation_seed": None, "family": "ridge", "policy": "p1_periodic",
           "detector": None, "delay": 0, "profile": "moderate", "model_seed": 42}
    values = {n: 0 for n in B.VALUES} | {"allocated_deployments": 12, "allocated_s": 8.0, "remaining_deployments": 12, "remaining_s": 8.0,
                                         "within_deployments": 1, "within_time": 1, "compliant": 1, "status": "completed"}
    return dict.fromkeys(B.RUN_COLUMNS) | key | values | over


def test_group_sums_by_hand():
    """Ten streams with different budgets: sums, means, minima and affected streams, worked out by hand."""
    rows = [row(f"s{i}", allocated_s=float(i), charged_s=i / 2, remaining_s=i / 2, allocated_deployments=i, used_deployments=1,
                remaining_deployments=i - 1) for i in range(1, 9)]
    rows += [row("s9", allocated_s=9.0, charged_s=9.5, remaining_s=0.0, overrun_s=0.5, max_overrun_s=0.5, timeouts=1, compliant=0),
             dict.fromkeys(B.RUN_COLUMNS) | {k: v for k, v in row("s10").items() if k in R.KEY_FIELDS} | {"status": "missing"},
             row("s1", profile="customlab", allocated_s=100.0, charged_s=1.0)]
    g, own = B.group_rows(rows)
    assert (g["n_expected"], g["n_completed"], g["n_failed"], g["n_missing"], g["missing_streams"]) == (10, 9, 0, 1, "s10")
    assert (g["allocated_s_sum"], g["charged_s_sum"], g["charged_of_allocated"]) == (45.0, 27.5, 27.5 / 45.0)
    assert (g["charged_s_mean"], g["remaining_s_min"], g["remaining_s_mean"]) == (27.5 / 9, 0.0, 2.0)
    assert (g["allocated_deployments_sum"], g["used_deployments_sum"], g["remaining_deployments_min"]) == (48, 8, 0)
    assert (g["timeouts_sum"], g["n_streams_with_timeout"], g["overrun_s_sum"], g["n_streams_with_overrun"]) == (1, 1, 0.5, 1)
    assert g["n_compliant"] == 8
    assert (own["profile"], own["n_expected"], own["allocated_s_sum"]) == ("customlab", 1, 100.0)   # never mixed with a profile


def test_surplus_and_different_runs_are_refused(results, experiment):
    config, streams, runs = experiment
    go(results, experiment, runs=runs[:3])
    plan, stored = V.read_plan(results, "phase4_set_b"), R4.list_runs(results, "phase4_set_b")
    import dataclasses
    short = dataclasses.replace(plan, runs=plan.runs[:2])
    with pytest.raises(AggregateError, match="not in the plan|does not have every"):
        B.match_runs(short, stored)
    with pytest.raises(AggregateError, match="a second run with the same key"):
        B.match_runs(plan, [*stored, stored[0]])
    with pytest.raises(AggregateError, match="commit is not the planned one"):
        B.match_runs(dataclasses.replace(plan, commit="f" * 40), stored)
