"""Stored runs from the real run loop (Phase 3 M3h). Invented data; nothing here is a result."""
from __future__ import annotations

import dataclasses
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import budget_adaptation
from budget_adaptation.budget import Admission, PermissiveBudgetManager
from budget_adaptation.experiments import runner, storage
from budget_adaptation.experiments.descriptor import descriptor_bytes, descriptor_ref
from budget_adaptation.experiments.runner import RunError, run_stream
from budget_adaptation.experiments.storage import RealSource, SyntheticSource, check_tables, rows_of, run_and_store
from budget_adaptation.persistence import runs as R
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.jsonio import canonical_json_bytes
from budget_adaptation.persistence.schemas import PREDICTIONS_V2
from budget_adaptation.policies import NoRetraining
from budget_adaptation.streams import load_real_streams, synthetic_stream
from budget_adaptation.synthetic.io import serialise
from budget_adaptation.utils.hashing import sha256_bytes
from tests.fixtures.runs import contents, short_folder
from tests.fixtures.streams import SYMBOLS, small_synthetic
from tests.integration.test_drift_updates import loud, quick
from tests.integration.test_model_prequential import FAMILIES, W, small_build, spec
from tests.integration.test_model_updates import Blocking, Scripted, failing, p1, p2, same

POLICIES = {"p0": NoRetraining, "p1": p1, "p2": p2, "p3-adwin": lambda: quick("adwin"),
            "p3-page_hinkley": lambda: quick("page_hinkley")}
each_policy = pytest.mark.parametrize("policy", POLICIES)
each_kind = pytest.mark.parametrize("kind", ["real", "synthetic"])
CFG = "c" * 64


@pytest.fixture
def results():
    with short_folder() as root, R.ResultsFolder(root / "r") as folder:
        yield folder


def write_build(path: Path) -> Path:
    small_build().write(path)
    manifest = json.loads((path / "build_manifest.json").read_text())
    (path / "build_manifest.json").write_text(json.dumps({"build_id": "build-test", **manifest}))
    return path


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    """(stream, source) for both kinds."""
    build = write_build(tmp_path_factory.mktemp("b") / "build")
    source = small_synthetic(**{"segments.initial_pool": 120})
    return {"real": (loud(load_real_streams(build, SYMBOLS)["AAA"]), RealSource(build)),
            "synthetic": (loud(synthetic_stream(source)), SyntheticSource(source))}


def ref(policy) -> str:
    return descriptor_ref(policy) if policy.name.startswith("p3") else CFG


def settings(data, kind="synthetic", policy="p1", family="ridge", delay=5, **over):
    stream, source = data[kind]
    policy = POLICIES[policy]() if type(policy) is str else policy
    return {"experiment_id": "test", "stream": stream, "source": source, "spec": spec(family), "delay": delay,
            "window": W, "policy": policy, "config_ref": ref(policy), **over}


def plain(s):
    """The same run without storage."""
    return run_stream(s["stream"], spec=s["spec"], delay=s["delay"], window=s["window"], policy=s["policy"],
                      budget=PermissiveBudgetManager(s["stream"].stream_id), config_ref=s["config_ref"])


def digests(run) -> dict:
    return {f["name"]: f["deterministic_digest"] for f in run.manifest["files"] if "schema" in f}


# ------------------------------------------------------------------ stored equals calculated
@each_kind
@each_policy
@pytest.mark.parametrize("family", FAMILIES)
def test_stored_run_is_the_calculated_run(data, results, monkeypatch, kind, policy, family):
    kept = []

    def keep(*a, **k):
        kept.append(run_stream(*a, **k))
        return kept[-1]
    monkeypatch.setattr(storage, "run_stream", keep)
    s = settings(data, kind, policy, family)
    run, (out,) = run_and_store(results, **s), kept
    assert same(out, plain(settings(data, kind, policy, family)))                       # storage has no influence
    for schema, columns in ((PREDICTIONS_V2, out.predictions), (out.decisions_schema, out.decisions)):
        assert T.table_bytes(schema, run.table(schema.name)) == T.table_bytes(schema, columns)
        assert digests(run)[f"{schema.name}.parquet"] == T.deterministic_digest(schema, columns)
    assert [(m["deployed_at_idx"], m["model_version"], m["n_rows"], m["first_origin_idx"], m["last_origin_idx"],
             m["y_train_mean"], m["training_sha256"]) for m in rows_of(run.table("models"))] == [
        (at, m.model_version, m.n_rows, m.first_origin, m.last_origin, m.train_mean, m.training_sha256)
        for at, m in out.models]
    events = rows_of(run.table("budget_events"))
    assert [(e["origin_idx"], e["event"], e["version"], e["wall_s"], e["charged_after_s"]) for e in events] == [
        (e.origin_idx, e.event, e.version, e.wall_s, e.charged_after_s) for e in out.budget_events]
    timeline = [e["event"] for e in rows_of(run.table("events"))]
    n = out.budget_state.n_deployed
    assert timeline.count("DEPLOYMENT_REGISTERED") == n == len(out.models) - 1 and (n > 0) == (policy != "p0")
    if policy.startswith("p3"):
        assert n <= timeline.count("DRIFT_ALARM") <= n + 1
    else:
        assert "DRIFT_ALARM" not in timeline
    check_tables(run, s["config_ref"])
    assert run.status == "completed" and run.manifest["error"] is None
    assert set(contents(run.path)) == {"manifest.json", "config.json", *R.TABLES} | (
        {"ground_truth_ref.json"} if kind == "synthetic" else set())


def test_manifest_and_configuration_of_a_real_run(data, results):
    stream, source = data["real"]
    run = run_and_store(results, **settings(data, "real", "p3-adwin", delay=20))
    m, c = run.manifest, run.config
    files = json.loads((source.build_dir / "build_manifest.json").read_text())["files"]
    first, last = stream.session_dates[stream.stage_start], stream.session_dates[-1]
    assert m["data"] == {"kind": "real", "build_id": "build-test", "features_sha256": files["features.csv"],
                         "partitions_sha256": files["partitions.json"], "source_sha256": stream.source_sha256,
                         "period": {"first_idx": 150, "last_idx": 189, "first_date": first.isoformat(),
                                    "last_date": last.isoformat()}}
    assert m["key"] == {"stream_id": "real_AAA", "data_kind": "real", "scenario": None, "generation_seed": None,
                        "family": "ridge", "policy": "p3_drift_detector", "detector": "adwin", "delay": 20,
                        "profile": "permissive", "model_seed": 42}
    assert m["load"] == {"start": 1, "end": 1, "method": "exclusive_lock"}
    assert set(m["code"]) == {"commit", "dirty", "package_version"} and m["code"]["package_version"] == "0.2.0"
    assert m["started_at"] <= m["finished_at"] and m["experiment_id"] == "test"
    assert c["stream"] == {"id": "real_AAA", "kind": "real", "build_id": "build-test", "symbol": "AAA"}
    policy = quick("adwin")
    assert c["policy"]["descriptor"] == json.loads(descriptor_bytes(policy))
    assert m["config_ref"] == c["policy"]["descriptor_sha256"] == descriptor_ref(policy)
    assert set(run.table("predictions")["config_ref"]) == {m["config_ref"]}
    assert run.run_id.endswith("_real_AAA_ridge_p3_drift_detector_D20_permissive_s42_" + m["config_sha256"][:8])


def test_synthetic_run_names_its_ground_truth(results):
    source = small_synthetic(**{"drift.mechanism": "covariate", "drift.pattern": "abrupt", "drift.severity": "high",
                                "segments.initial_pool": 120})
    run = run_and_store(results, **settings({"synthetic": (synthetic_stream(source), SyntheticSource(source))}))
    truth = serialise(source)["ground_truth.json"]
    g = run.json("ground_truth_ref.json")
    assert g == {"schema_version": 1, "stream_id": source.stream_id, "scenario": "covariate_abrupt_high",
                 "generation_seed": 7, "generator_config_sha256": source.meta["config_sha256"],
                 "ground_truth_sha256": sha256_bytes(truth),
                 "change_points": json.loads(truth)["change_points"]}
    assert g["change_points"]
    assert run.config["stream"] == {"id": source.stream_id, "kind": "synthetic", "scenario": "covariate_abrupt_high",
                                    "generation_seed": 7, "generator_config_sha256": source.meta["config_sha256"]}
    assert (run.manifest["key"]["scenario"], run.manifest["key"]["generation_seed"]) == ("covariate_abrupt_high", 7)


# ------------------------------------------------------------------ repeatability
CHILD = """
import sys
sys.path[:0] = sys.argv[2:4]
from tests.integration.test_stored_runs import *
source = small_synthetic(**{"segments.initial_pool": 120})
data = {"synthetic": (loud(synthetic_stream(source)), SyntheticSource(source))}
with R.ResultsFolder(sys.argv[1]) as results:
    run = run_and_store(results, **settings(data, policy="p3-adwin"))
    print(json.dumps([digests(run), run.manifest["config_sha256"]]))
"""


def test_repeat_gives_the_same_content_under_another_name(data, results):
    a, b = (run_and_store(results, **settings(data, policy="p3-adwin")) for _ in range(2))
    assert a.run_id != b.run_id and digests(a) == digests(b)
    for name in ("config.json", "events.parquet", "ground_truth_ref.json"):
        assert (a.path / name).read_bytes() == (b.path / name).read_bytes()
    source = Path(budget_adaptation.__file__).resolve().parents[1]
    p = subprocess.run([sys.executable, "-B", "-c", CHILD, str(results.root.parent / "c"), str(source),
                        str(Path(__file__).resolve().parents[2])], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == [digests(a), a.manifest["config_sha256"]]
    assert len(results.rebuild_index().read_text().splitlines()) == 3


# ------------------------------------------------------------------ refused, failed and interrupted runs
def test_wrong_input_stops_before_anything_is_stored(data, results, tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "run_stream", lambda *a, **k: pytest.fail("started"))
    stream, source = data["synthetic"]
    other = small_synthetic(seed=8, **{"segments.initial_pool": 120})
    build = write_build(tmp_path / "build")
    manifest = json.loads((build / "build_manifest.json").read_text())
    manifest["files"]["features.csv"] = "0" * 64
    (build / "build_manifest.json").write_text(json.dumps(manifest))
    for over, message in (({"policy": Scripted(160)}, "not a policy"), ({"source": SyntheticSource(other)}, "not read"),
                          ({"source": data["real"][1]}, "does not come from"), ({"experiment_id": "A b"}, "experiment"),
                          ({"config_ref": None}, "config_ref"), ({"budget": object()}, "permissive")):
        with pytest.raises(R.StorageError, match=message):
            run_and_store(results, **{**settings(data), **over})
    with pytest.raises(R.StorageError, match="not read from this build"):
        run_and_store(results, **settings(data, "real", source=RealSource(build)))
    with pytest.raises(R.StorageError, match="descriptor"):
        run_and_store(results, **settings(data, policy="p3-adwin", config_ref=CFG))
    assert [p.name for p in results.root.iterdir()] == [".lock"]


def broken_forecast(monkeypatch):
    original, count = runner.FittedModel.predict, [0]

    def predict(self, x):
        count[0] += 1
        if count[0] == 12:
            raise ValueError("broken forecast")
        return original(self, x)
    monkeypatch.setattr(runner.FittedModel, "predict", predict)


def test_a_failed_run_is_stored_without_tables(data, results, monkeypatch):
    called = []
    with monkeypatch.context() as m:
        failing(m, 1)                                         # the initial fit
        with pytest.raises(RunError) as first:
            run_and_store(results, **settings(data, extension=lambda staged: called.append(1)))
    with monkeypatch.context() as m:
        broken_forecast(m)
        with pytest.raises(RunError) as second:
            run_and_store(results, **settings(data, extension=lambda staged: called.append(1)))
    runs = [R.read_run(p) for p in sorted(results.root.glob("2*"))]
    assert len(runs) == 2 and called == [] and results.leftovers() == []
    for run, e, text in zip(runs, (first.value, second.value), ("the ridge fit failed: broken", "broken forecast")):
        assert sorted(contents(run.path)) == ["config.json", "manifest.json"] and run.status == "failed"
        assert run.manifest["error"] == {"session": e.session, "step": e.step, "message": text}
        assert e.__notes__ == [f"stored as failed run {run.run_id}"]
    index = results.rebuild_index().read_text().splitlines()
    assert len(index) == 3 and all(",failed," in line for line in index[1:])


def test_failed_candidate_fits_belong_to_a_completed_run(data, results, monkeypatch):
    failing(monkeypatch, 2, 3)
    run = run_and_store(results, **settings(data, delay=0))
    t = rows_of(run.table("timings"))
    assert run.status == "completed" and [x["status"] for x in t[:4]] == ["completed", "failed", "failed", "completed"]
    assert [x["model_version"] for x in t[:4]] == ["ridge-v1", "ridge-v2", "ridge-v2", "ridge-v2"]
    assert [x["event"] for x in rows_of(run.table("events"))].count("FIT_FAILED") == 2


def test_refused_requests_are_in_the_timeline(data, results):
    stream = data["synthetic"][0]
    budget = Blocking(stream.stream_id, Admission(False, "R_BUDGET_COUNT_EXHAUSTED"))
    run = run_and_store(results, **settings(data, delay=0, budget=budget))
    requests = [e for e in rows_of(run.table("events")) if e["event"] == "UPDATE_REQUEST"]
    assert requests and {e["reason_code"] for e in requests} == {"R_BUDGET_COUNT_EXHAUSTED"}
    assert len(run.table("models")["version"]) == 1


STEPS = {"config": (R.RunWriter, "write_json"), "run": (storage, "run_stream"), "table": (R.RunWriter, "write_table"),
         "verify": (R.RunWriter, "verify"), "check": (storage, "check_tables"), "extension": (R.RunWriter, "extend"),
         "manifest": (R, "_check_manifest"), "rename": (R.os, "rename")}


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("error", [KeyboardInterrupt, OSError])
def test_an_interrupted_attempt_leaves_only_its_temporary_folder(data, results, monkeypatch, step, error):
    done = run_and_store(results, **settings(data))
    before = contents(done.path)

    def stop(*a, **k):
        raise error("stopped")
    with monkeypatch.context() as m:
        m.setattr(*STEPS[step], stop)
        with pytest.raises((error, R.StorageError)):
            run_and_store(results, **settings(data, extension=lambda staged: {"metrics.json": {}}))
    assert [p.name for p in results.root.glob("2*")] == [done.run_id] and len(results.leftovers()) == 1
    assert contents(done.path) == before
    assert len(results.rebuild_index().read_text().splitlines()) == 2
    assert run_and_store(results, **settings(data)).status == "completed"               # nothing is resumed
    assert len(results.leftovers()) == 1                                                # and nothing removed


# ------------------------------------------------------------------ checks between the tables
class Changed:
    """A stored run with other values in one table."""

    def __init__(self, run, table, change):
        self.config, self._run, self._table, self._change = run.config, run, table, change

    def table(self, name):
        columns = self._run.table(name)
        if name == self._table:
            self._change(columns)
        return columns


def put(column, row, value):
    def change(columns):
        columns[column][row] = value
    return change


@pytest.mark.parametrize("table, change, rule", [
    ("predictions", put("stream_id", 0, "x"), "stream"), ("predictions", put("delay", 0, 0), "delay"),
    ("decisions", put("policy", 3, "x"), "policy"), ("predictions", put("config_ref", 1, "x"), "policy"),
    ("predictions", put("origin_idx", 1, 0), "forecasts"), ("models", put("model_version", 1, "ridge-v9"), "models"),
    ("models", put("seed", 0, 1), "models"), ("models", put("n_rows", 1, 59), "models"),
    ("models", put("deployed_at_idx", 1, 0), "deployments"), ("budget_events", put("version", -1, 1), "deployments"),
    ("models", put("y_train_mean", 0, 0.1), "training-window means"), ("timings", put("wall_s", 1, 9.0), "timings"),
    ("timings", put("status", 1, "failed"), "timings"), ("timings", put("item", -1, "x"), "timings"),
    ("decisions", put("fit_attempted", 0, True), "attempted fits"), ("events", put("event", 2, "x"), "timeline"),
    ("events", put("origin_idx", 2, 0), "timeline")])
def test_tables_that_contradict_each_other_are_refused(data, results, table, change, rule):
    run = run_and_store(results, **settings(data, policy="p3-adwin"))
    with pytest.raises(R.StorageError, match=f"contradict each other: .*{rule}"):
        check_tables(Changed(run, table, change), run.manifest["config_ref"])
    with pytest.raises(R.StorageError, match="policy"):
        check_tables(run, "other")


# ------------------------------------------------------------------ extension point
def test_extension_point_of_a_whole_run(data, results):
    seen = []

    def extension(staged):
        assert list(results.root.glob("2*")) == [] and not isinstance(staged, R.StoredRun)
        seen.append(staged.config["policy"]["name"])
        return {"metrics.json": {"n": len(staged.table("predictions")["y_hat"])}}
    run = run_and_store(results, **settings(data, extension=extension))
    assert seen == ["p1_periodic"] and run.json("metrics.json") == {"n": 45}
    with pytest.raises(ZeroDivisionError):
        run_and_store(results, **settings(data, extension=lambda staged: 1 // 0))
    assert len(list(results.root.glob("2*"))) == 1 == len(results.leftovers())


def test_no_metric_is_stored_without_an_extension(data, results):
    assert "metrics.json" not in contents(run_and_store(results, **settings(data)).path)


# ------------------------------------------------------------------ leakage and local facts
class Watched(dict):
    """Metadata that records when ground truth is read."""
    log: list = []

    def __getitem__(self, key):
        if key in ("change_points", "ground_truth", "drift"):
            self.log.append((key, bool(STATE["ended"])))
        return super().__getitem__(key)


STATE = {"ended": False}


def test_ground_truth_is_not_read_before_the_run_has_ended(data, results, monkeypatch):
    stream, source = data["synthetic"]
    original_serialise, log = storage.serialise, []
    STATE["ended"], Watched.log = False, []

    def run(*a, **k):
        assert not any(isinstance(x, SyntheticSource) for x in (*a, *k.values()))
        out = run_stream(*a, **k)
        STATE["ended"] = True
        return out
    monkeypatch.setattr(storage, "run_stream", run)
    monkeypatch.setattr(storage, "serialise", lambda s: (log.append(STATE["ended"]), original_serialise(s))[1])
    watched = dataclasses.replace(source.stream, meta=Watched(source.stream.meta))
    run_and_store(results, **settings(data, source=SyntheticSource(watched)))
    assert log == [True] and Watched.log and all(ended for _, ended in Watched.log)


@each_kind
def test_no_local_path_and_no_final_test_value(data, results, kind):
    run = run_and_store(results, **settings(data, kind))
    text = b"\n".join(contents(run.path).values())
    places = [str(results.root), str(Path(__file__).resolve().parents[2]), str(Path.home())]
    if kind == "real":
        places.append(str(data[kind][1].build_dir))
    for place in places:
        for form in {place, place.replace("\\", "/"), json.dumps(place)[1:-1]}:
            assert form.encode() not in text
    stream = data[kind][0]
    for name in ("predictions", "decisions", "events"):
        assert int(run.table(name)["origin_idx"].max()) < stream.stage_end
    dates = [d for name in ("predictions", "decisions", "models", "events") for r in rows_of(run.table(name))
             for d in r.values() if hasattr(d, "isoformat")]
    assert all(d.isoformat() < "2022-01-01" for d in dates) and bool(dates) == (kind == "real")


def test_a_dirty_working_tree_is_recorded(data, results, monkeypatch):
    monkeypatch.setattr(storage, "git_state", lambda root: {"commit": "f" * 40, "branch": "b", "dirty": True})
    assert run_and_store(results, **settings(data)).manifest["code"] == {"commit": "f" * 40, "dirty": True,
                                                                         "package_version": "0.2.0"}


def test_canonical_configuration(data, results):
    run = run_and_store(results, **settings(data))
    assert (run.path / "config.json").read_bytes() == canonical_json_bytes(run.config)
    assert np.isfinite(run.table("timings")["wall_s"]).all()
