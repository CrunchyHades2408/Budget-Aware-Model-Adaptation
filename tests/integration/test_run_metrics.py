"""Metrics and comparison tables of stored runs from the real run loop (Phase 3 M3i). Invented data; nothing here is a
result."""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

import budget_adaptation
from budget_adaptation.evaluation import metrics as M
from budget_adaptation.experiments import storage
from budget_adaptation.experiments.runner import RunError
from budget_adaptation.experiments.storage import SyntheticSource, rows_of, run_and_store
from budget_adaptation.persistence import runs as R
from budget_adaptation.persistence.jsonio import canonical_json_bytes
from budget_adaptation.reporting import aggregates as A
from budget_adaptation.reporting import environment as E
from budget_adaptation.reporting import generations as G
from budget_adaptation.streams import synthetic_stream
from budget_adaptation.utils.hashing import sha256_bytes
from tests.fixtures.runs import contents, short_folder
from tests.fixtures.streams import small_synthetic
from tests.integration.test_drift_updates import loud
from tests.integration.test_model_updates import failing, p1
from tests.integration.test_stored_runs import POLICIES, digests, results, settings  # noqa: F401
from tests.integration.test_stored_runs import data  # noqa: F401
from tests.unit.test_metrics import assert_equals_oracle

COMMIT = "f" * 40
FAMILIES = ("ridge", "linear")
SEEDS = (7, 8)


@pytest.fixture(scope="module", autouse=True)
def clean_commit():
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(storage, "git_state", lambda root: {"commit": COMMIT, "branch": "b", "dirty": False})
        yield


def store_matrix(folder, experiment_id="e"):
    """2 synthetic streams, 2 families, 5 policy configurations; one record at the start and one at the end."""
    out = []
    E.write_record(folder, experiment_id, "start")
    for seed in SEEDS:
        source = small_synthetic(seed=seed, **{"segments.initial_pool": 120})
        stream = loud(synthetic_stream(source))
        for family in FAMILIES:
            for name in POLICIES:
                s = settings({"synthetic": (stream, SyntheticSource(source))}, policy=name, family=family)
                out.append(run_and_store(folder, extension=M.metrics_extension,
                                         **{**s, "experiment_id": experiment_id}))
    E.write_record(folder, experiment_id, "end")
    return out


def expected(runs, experiment_id="e", **over):
    return A.ExpectedMatrix(**{
        "experiment_id": experiment_id, "commit": COMMIT,
        "package_version": runs[0].manifest["code"]["package_version"],
        "runs": tuple(A.ExpectedRun(r.manifest["key"], r.manifest["config_sha256"], r.manifest["config_ref"],
                                    r.manifest["data"]) for r in runs), **over})


@pytest.fixture(scope="module")
def stored(clean_commit):
    """A complete experiment with its tables. The tests here only read it."""
    with short_folder() as root:
        with R.ResultsFolder(root / "r") as folder:
            runs = store_matrix(folder)
            matrix = expected(runs)
            generation, status = G.build_aggregates(folder, matrix, code={"commit": COMMIT, "dirty": False})
            assert status == "created"
        yield folder, runs, matrix, generation


def tables(run) -> dict:
    return {n: rows_of(run.table(n)) for n in ("predictions", "decisions", "models", "budget_events", "timings",
                                               "events")}


# ------------------------------------------------------------------ one run
def test_metrics_of_stored_runs_equal_the_independent_calculation(stored):
    for run in stored[1]:
        assert set(contents(run.path)) == {"manifest.json", "config.json", "metrics.json", "ground_truth_ref.json",
                                           *R.TABLES}
        m = run.json("metrics.json")
        assert_equals_oracle(m, tables(run))
        assert m == M.compute_metrics(run) == M.verify_metrics(R.read_run(run.path))
        assert (run.path / "metrics.json").read_bytes() == canonical_json_bytes(m)
        assert m["updates"]["n_attempts"] == 0 or "p0" not in run.manifest["key"]["policy"]


@pytest.mark.parametrize("kind", ["real", "synthetic"])
@pytest.mark.parametrize("policy", POLICIES)
def test_metrics_have_no_influence_on_the_run(data, results, kind, policy):  # noqa: F811
    """The same tables with and without metrics, and all metrics except the measured times repeat exactly."""
    a = run_and_store(results, **settings(data, kind, policy))
    b, c = (run_and_store(results, extension=M.metrics_extension, **settings(data, kind, policy)) for _ in range(2))
    assert digests(a) == digests(b) == digests(c) and a.manifest["config_sha256"] == b.manifest["config_sha256"]
    x, y = b.json("metrics.json"), c.json("metrics.json")
    assert {k: v for k, v in x.items() if k != "compute"} == {k: v for k, v in y.items() if k != "compute"}
    assert_equals_oracle(x, tables(b))
    assert M.verify_metrics(b) == x
    with pytest.raises(M.MetricsError, match="no metrics.json"):
        M.verify_metrics(a)


def test_labels_that_are_not_scored_cannot_enter(data, results):  # noqa: F811
    run = run_and_store(results, extension=M.metrics_extension, **settings(data, "real"))
    p = tables(run)["predictions"]
    o = run.json("metrics.json")["observations"]
    assert o["n_scored"] == sum(r["y_true"] is not None for r in p) and o["n_forecasts"] == len(p)
    assert o["n_missing_label"] + o["n_withheld"] == sum(r["y_true"] is None for r in p) > 0
    assert o["n_sessions"] == run.table("decisions")["origin_idx"].size


def test_failed_candidate_fits_are_counted(data, results, monkeypatch):  # noqa: F811
    policy = p1()
    failing(monkeypatch, 2)
    run = run_and_store(results, extension=M.metrics_extension, **settings(data, "synthetic", policy))
    u = run.json("metrics.json")["updates"]
    assert u["n_failed"] == 1 and u["n_attempts"] == u["n_completed"] + 1 and u["n_deployed"] == u["n_completed"]
    assert_equals_oracle(run.json("metrics.json"), tables(run))


def test_changed_metrics_are_found_also_with_a_matching_manifest(data, results):  # noqa: F811
    run = run_and_store(results, extension=M.metrics_extension, **settings(data))
    path, manifest = run.path / "metrics.json", run.path / "manifest.json"
    m = json.loads(path.read_bytes())
    m["errors"]["mae"]["model"] *= 2
    new = canonical_json_bytes(m)
    path.write_bytes(new)
    with pytest.raises(R.StorageError, match="does not match its hash"):
        R.read_run(run.path)
    o = json.loads(manifest.read_bytes())
    next(f for f in o["files"] if f["name"] == "metrics.json").update(sha256=sha256_bytes(new), bytes=len(new))
    manifest.write_bytes(canonical_json_bytes(o))
    with pytest.raises(M.MetricsError):
        M.verify_metrics(R.read_run(run.path))


def test_contradicting_tables_leave_no_finished_run(data, results, monkeypatch):  # noqa: F811
    monkeypatch.setitem(M.CODES, "W_NO_RETRAINING_POLICY", ("RETRAIN", True, M.DEPLOYED))
    with pytest.raises(M.MetricsError):
        run_and_store(results, extension=M.metrics_extension, **settings(data, policy="p0"))
    assert len(results.leftovers()) == 1 and [p for p in results.root.iterdir() if not p.name.startswith(".")] == []


# ------------------------------------------------------------------ tables of the experiment
def test_tables_of_an_experiment(stored):
    folder, runs, _, g = stored
    by_id = {r["run_id"]: r for r in g.rows("run_metrics")}
    assert set(by_id) == {r.run_id for r in runs} and {r["cohort"] for r in by_id.values()} == {"used"}
    for run in runs:
        m, row = run.json("metrics.json"), by_id[run.run_id]
        assert row["mae_model"] == m["errors"]["mae"]["model"] and row["charged_s"] == m["compute"]["charged_s"]
        assert row["manifest_sha256"] == sha256_bytes((run.path / "manifest.json").read_bytes())
    policy = g.rows("policy_comparison")
    assert len(policy) == 2 * 5 and len(g.rows("model_comparison")) == 2 * 2
    assert {(r["n_runs_expected"], r["n_runs_used"], r["mae_model_n"]) for r in policy} == {(2, 2, 2)}
    for r in policy:
        mine = [by_id[x.run_id] for x in runs if (x.manifest["key"]["family"], x.manifest["key"]["policy"],
                                                  x.manifest["key"]["detector"]) == (
            r["family"], r["policy"], r["detector"])]
        assert r["mae_model_mean"] == pytest.approx(sum(x["mae_model"] for x in mine) / 2, rel=1e-15)
        assert r["n_attempts_sum"] == sum(x["n_attempts"] for x in mine)
    out = G.verify_aggregates(folder, "e")
    assert out["content_reproduced"] and out["identity_differences"] == []


NEW_PROCESS = """
import json, sys
from budget_adaptation.persistence.runs import ResultsFolder
from budget_adaptation.reporting import aggregates as A, generations as G
with ResultsFolder(sys.argv[1]) as results:
    g = G.read_aggregates(results, "e")
    m = A.ExpectedMatrix.from_bytes(g.files["expected_matrix.json"])
    again, status = G.build_aggregates(results, m, code={"commit": "0" * 40, "dirty": True})
    print(json.dumps([g.id, again.id, status, G.verify_aggregates(results, "e")["content_reproduced"]]))
"""


@pytest.mark.parametrize("extra", [{}, {"PYTHONHASHSEED": "7", "TZ": "Asia/Tokyo", "LC_ALL": "C"}])
def test_a_new_process_builds_the_same_generation(stored, extra):
    """Thread variables stay as they are: they belong to the recorded environment of the runs only."""
    folder, _, _, g = stored
    before = contents(folder.root)
    source = Path(budget_adaptation.__file__).resolve().parents[1]
    p = subprocess.run([sys.executable, "-B", "-c", NEW_PROCESS, str(folder.root)], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(source), **extra})
    assert p.returncode == 0, p.stderr
    assert json.loads(p.stdout) == [g.id, g.id, "reused", True]
    assert contents(folder.root) == before


def test_the_index_of_the_runs_ignores_the_tables(stored):
    folder, runs, _, _ = stored
    with folder:
        folder.rebuild_index()
    assert (folder.root / R.INDEX).read_text().count("\n") == len(runs) + 1


# ------------------------------------------------------------------ runs that do not fit the matrix
def test_missing_unexpected_and_duplicate_runs(stored):
    folder, runs, matrix, _ = stored
    fewer = expected([r for r in runs if r.manifest["key"]["generation_seed"] == 7])
    with pytest.raises(A.AggregateError, match="not in the expected matrix"):
        A.load_runs(folder, fewer)
    keys = [copy.deepcopy(r) for r in matrix.runs]
    more = [A.ExpectedRun({**r.key, "delay": 20}, r.config_sha256, r.config_ref, r.data) for r in keys]
    with pytest.raises(A.AggregateError, match="20 expected runs are missing"):
        A.load_runs(folder, A.ExpectedMatrix("e", COMMIT, matrix.package_version, (*keys, *more)))
    with pytest.raises(A.AggregateError, match="20 expected runs are missing"):
        A.load_runs(folder, A.ExpectedMatrix("other", COMMIT, matrix.package_version, matrix.runs))


@pytest.mark.parametrize("field, value", [("config_sha256", "0" * 64), ("config_ref", "0" * 64), ("data", {}),
                                          ("commit", "0" * 40), ("package_version", "9")])
def test_a_run_that_differs_from_the_matrix(stored, field, value):
    folder, _, matrix, _ = stored
    if field in ("commit", "package_version"):
        wrong = A.ExpectedMatrix(**{"experiment_id": "e", "commit": matrix.commit,
                                    "package_version": matrix.package_version, "runs": matrix.runs, field: value})
    else:
        first = matrix.runs[0]
        parts = {n: getattr(first, n) for n in ("key", "config_sha256", "config_ref", "data")}
        wrong = A.ExpectedMatrix("e", matrix.commit, matrix.package_version, (
            A.ExpectedRun(**{**parts, field: value}), *matrix.runs[1:]))
    with pytest.raises(A.AggregateError, match="is not the expected one"):
        A.load_runs(folder, wrong)


def test_repeated_dirty_and_unmeasured_runs(data, results, monkeypatch):  # noqa: F811
    def pair(**over):
        return run_and_store(results, **{**settings(data, policy="p0"), **over})
    a = pair(experiment_id="a", extension=M.metrics_extension)
    pair(experiment_id="a", extension=M.metrics_extension)
    with pytest.raises(A.AggregateError, match="have the same key"):
        A.load_runs(results, expected([a], "a"))
    b = pair(experiment_id="b")
    with pytest.raises(A.AggregateError, match="no metrics.json"):
        A.load_runs(results, expected([b], "b"))
    monkeypatch.setattr(storage, "git_state", lambda root: {"commit": COMMIT, "branch": "b", "dirty": True})
    c = pair(experiment_id="c", extension=M.metrics_extension)
    with pytest.raises(A.AggregateError, match="working tree was changed"):
        A.load_runs(results, expected([c], "c"))


def test_a_failed_run_is_in_the_tables(data, results, monkeypatch):  # noqa: F811
    E.write_record(results, "f", "start")
    runs = [run_and_store(results, extension=M.metrics_extension, **{**settings(data, policy="p0"),
                                                                     "experiment_id": "f"})]
    failing(monkeypatch, 1)
    with pytest.raises(RunError):
        run_and_store(results, extension=M.metrics_extension, **{**settings(data, policy="p1"), "experiment_id": "f"})
    failed = next(r for r in (R.read_run(p) for p in results.root.iterdir() if p.is_dir() and p.name[0] != "."
                              and p.name != "aggregates") if r.status == "failed")
    assert "metrics.json" not in contents(failed.path)
    E.write_record(results, "f", "end")
    g, _ = G.build_aggregates(results, expected([*runs, failed], "f"), code={"commit": COMMIT, "dirty": False})
    rows = {r["policy"]: r for r in g.rows("run_metrics")}
    assert rows["p1_periodic"]["status"] == rows["p1_periodic"]["cohort"] == "failed"
    assert rows["p0_no_retraining"]["cohort"] == "excluded" and rows["p1_periodic"]["mae_model"] is None
    assert g.manifest["content"]["n_runs"] == {"expected": 2, "completed": 1, "failed": 1}


# ------------------------------------------------------------------ matching levels
class Changed:
    """A stored run with other content in memory."""

    def __init__(self, run):
        self.run_id, self.status = run.run_id, run.status
        self.manifest, self.config = copy.deepcopy(run.manifest), copy.deepcopy(run.config)
        self.metrics = copy.deepcopy(run.json("metrics.json"))
        self.tables = {n: {c: v.copy() for c, v in run.table(n).items()} for n in ("predictions", "models")}

    def table(self, name):
        return self.tables[name]


def config(*path, value="other"):
    def apply(r):
        o = r.config
        for p in path[:-1]:
            o = o[p]
        o[path[-1]] = value
    return apply


def manifest(*path, value="other"):
    def apply(r):
        o = r.manifest
        for p in path[:-1]:
            o = o[p]
        o[path[-1]] = value
    return apply


def cell(table, column, value):
    def apply(r):
        r.tables[table][column][0] = value
    return apply


def zero_error(metric):
    def apply(r):
        r.metrics["errors"][metric]["zero"] *= 2
    return apply


LEVELS = {
    "stage": config("stage", value="test"), "feature_set": config("feature_set"), "window": config("window", value=61),
    "budget": config("budget"), "manifest version": manifest("schema_version", value=2),
    "load start": manifest("load", "start", value=2), "load end": manifest("load", "end", value=2),
    "load method": manifest("load", "method"), "table version": manifest("files", 0, "version", value=9),
    "source": manifest("data", "source_sha256"), "first session": manifest("data", "period", "first_idx", value=1),
    "last session": manifest("data", "period", "last_idx", value=1),
    "scored origin": cell("predictions", "origin_idx", 0), "label": cell("predictions", "y_true", 9.0),
    "label status": cell("predictions", "label_status", "pending"),
    "label reason": cell("predictions", "unavailable_reason", "X"),
    "zero MAE": zero_error("mae"), "zero RMSE": zero_error("rmse"),
    "model parameters": config("model", "params"), "model seed": config("model", "seed", value=43),
    "policy parameters": config("policy"), "config_ref": manifest("config_ref"),
    "first origin": cell("models", "first_origin_idx", 0), "last origin": cell("models", "last_origin_idx", 0),
    "rows": cell("models", "n_rows", 1), "training mean": cell("models", "y_train_mean", 9.0),
    "training data": cell("models", "training_sha256", "x")}


@pytest.mark.parametrize("last", [False, True])
@pytest.mark.parametrize("name", LEVELS)
def test_one_different_value_refuses_the_tables(stored, name, last):
    runs = [Changed(r) for r in stored[1]]
    A._check_levels(runs, {r.run_id: r.metrics for r in runs})
    LEVELS[name](runs[-1 if last else 0])
    with pytest.raises(A.AggregateError):
        A._check_levels(runs, {r.run_id: r.metrics for r in runs})


@pytest.mark.parametrize("name", ["build_id", "features_sha256", "partitions_sha256"])
def test_all_real_runs_use_one_build(data, results, name):  # noqa: F811
    """Two stocks: the difference is not within one stream."""
    run = run_and_store(results, extension=M.metrics_extension, **settings(data, "real", "p0"))
    a, b = Changed(run), Changed(run)
    b.run_id = "other"
    b.manifest["key"]["stream_id"] = "real_BBB"
    A._check_levels([a, b], {r.run_id: r.metrics for r in (a, b)})
    b.manifest["data"][name] = "other"
    with pytest.raises(A.AggregateError, match="the build differs"):
        A._check_levels([a, b], {r.run_id: r.metrics for r in (a, b)})
