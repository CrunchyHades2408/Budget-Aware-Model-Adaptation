"""Run folders: names, lock, write once, extension point, reader and index (Phase 3 M3h). Invented tables."""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import budget_adaptation
from budget_adaptation.persistence import runs as R
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.jsonio import canonical_json_bytes
from budget_adaptation.persistence.schemas import DECISIONS, DECISIONS_V2, PREDICTIONS, PREDICTIONS_V2
from budget_adaptation.utils.hashing import sha256_bytes
from tests.fixtures.runs import contents, short_folder

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 12, 30, 11, 5, 7, 123456, tzinfo=UTC)
VALUES = {"int64": np.array([1, 2], np.int64), "float64": np.array([0.5, -0.0]), "bool": np.array([True, False]),
          "string": np.array(["a", "b"], dtype=object), "date32": np.array(["2020-01-01"] * 2, "datetime64[D]")}
SCHEMAS = [versions[max(versions)] for versions in R.TABLES.values()]
CONFIG = {"a": 1}
SHA = sha256_bytes(canonical_json_bytes(CONFIG))
KEY = {"stream_id": "real_AAA", "data_kind": "real", "scenario": None, "generation_seed": None, "family": "ridge",
       "policy": "p1_periodic", "detector": None, "delay": 5, "profile": "permissive", "model_seed": 42}


@pytest.fixture
def root():
    with short_folder() as path:
        yield path


@pytest.fixture
def results(root):
    with R.ResultsFolder(root / "results") as folder:
        yield folder


def columns(schema):
    return {c.name: np.ma.MaskedArray(VALUES[c.type.value], mask=[False, True]) if c.nullable
            else VALUES[c.type.value] for c in schema.columns}


def make_id(started):
    return R.make_run_id(started, stream_id="real_AAA", family="ridge", policy="p1_periodic", delay=5,
                         profile="permissive", model_seed=42, config_sha256=SHA)


def head(started=T0, status="completed", **over):
    return {"experiment_id": "e", "status": status, "started_at": R.utc_text(started),
            "finished_at": R.utc_text(started), "code": {}, "config_sha256": SHA, "config_ref": "x", "data": {},
            "key": dict(KEY), "environment": {"pyarrow": {"version": T.pa.__version__}}, "load": {},
            "error": None if status == "completed" else {"step": "forecast"}, **over}


def begin(results, at=T0, tables=True):
    writer, _ = results.start(make_id, lambda: at)
    writer.write_json("config.json", CONFIG)
    for schema in SCHEMAS if tables else ():
        writer.write_table(schema, columns(schema))
    return writer


def store(results, at=T0, **over):
    return begin(results, at, tables=over.get("status") != "failed").finish(head(at, **over))


# ------------------------------------------------------------------ names
def test_run_id():
    assert make_id(T0) == f"20261230T110507Z_real_AAA_ridge_p1_periodic_D5_permissive_s42_{SHA[:8]}"
    names = dict(stream_id="syn_covariate_abrupt_large_r2-0p05_seed1000_df898e05", family="random_forest",
                 policy="p3_drift_detector", delay=20, profile="permissive", model_seed=42, config_sha256=SHA)
    assert R.RUN_ID.fullmatch(R.make_run_id(T0, **names))
    for bad in ({"stream_id": "a/b"}, {"family": "a b"}, {"delay": -1}, {"config_sha256": "XYZ"}):
        with pytest.raises(R.StorageError, match="run ID"):
            R.make_run_id(T0, **{**names, **bad})
    for start in (T0.replace(tzinfo=None), T0.astimezone(dt.timezone(dt.timedelta(hours=5.5)))):
        with pytest.raises(R.StorageError, match="UTC"):
            make_id(start)


# ------------------------------------------------------------------ results folder and lock
def test_onedrive_is_refused(root):
    with pytest.raises(R.StorageError, match="OneDrive"):
        R.ResultsFolder(root / "OneDrive" / "results")
    assert list(root.iterdir()) == []


def test_nothing_is_written_without_the_lock(root):
    results = R.ResultsFolder(root / "r")
    for call in (lambda: results.start(make_id), results.rebuild_index):
        with pytest.raises(R.StorageError, match="open the results folder"):
            call()
    with results:
        writer = begin(results, tables=True)
    with pytest.raises(R.StorageError, match="open the results folder"):
        writer.finish(head())
    assert not (root / "r" / make_id(T0)).exists()


def test_one_writer_per_folder(results, root):
    with pytest.raises(R.StorageError, match="another process"):
        R.ResultsFolder(root / "results").__enter__()
    with pytest.raises(R.StorageError, match="already open"):
        results.__enter__()
    store(results)                                            # the refused attempts did not release the lock
    with R.ResultsFolder(root / "other"):                     # another folder is independent
        pass


HOLD = """
import sys
sys.path.insert(0, sys.argv[2])
from budget_adaptation.persistence.runs import ResultsFolder
with ResultsFolder(sys.argv[1]):
    print("locked", flush=True)
    sys.stdin.read()
"""


def test_lock_between_processes_and_after_a_kill(root):
    source = Path(budget_adaptation.__file__).resolve().parents[1]
    child = subprocess.Popen([sys.executable, "-c", HOLD, str(root / "r"), str(source)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "locked"
        with pytest.raises(R.StorageError, match="another process"):
            R.ResultsFolder(root / "r").__enter__()
    finally:
        child.kill()
        child.communicate()
    for _ in range(100):                                      # the system may need a moment after the kill
        try:
            with R.ResultsFolder(root / "r") as results:
                store(results)
            break
        except R.StorageError as e:
            assert "another process" in str(e)
            R.time.sleep(0.05)
    else:
        pytest.fail("the lock was not released")


# ------------------------------------------------------------------ start
def test_same_second_gets_the_next_one(results, monkeypatch):
    monkeypatch.setattr(R.time, "sleep", lambda s: None)
    first = store(results)
    before = contents(first.path)
    times = iter([T0, T0 + dt.timedelta(seconds=0.5), T0 + dt.timedelta(seconds=1)])
    writer, started = results.start(make_id, lambda: next(times))
    assert writer.run_id == make_id(T0 + dt.timedelta(seconds=1)) and started == T0 + dt.timedelta(seconds=1)
    with pytest.raises(R.StorageError, match="no free run ID"):
        results.start(make_id, lambda: T0)
    with pytest.raises(R.StorageError, match="no free run ID"):      # an unfinished attempt also keeps its name
        results.start(make_id, lambda: started)
    assert contents(first.path) == before


def test_path_length_is_checked_before_anything_is_written(results, monkeypatch):
    longest = len(str(results.root / (".tmp-" + make_id(T0)) / "ground_truth_ref.json"))
    monkeypatch.setattr(R, "_MAX_PATH", longest - 1)
    with pytest.raises(R.StorageError, match="too long"):
        results.start(make_id, lambda: T0)
    assert results.leftovers() == []
    monkeypatch.setattr(R, "_MAX_PATH", longest)
    begin(results).finish(head())
    assert len(R._LONGEST_NAME) == len("ground_truth_ref.json")


# ------------------------------------------------------------------ writing
def test_a_finished_run(results):
    run = store(results)
    assert run.run_id == make_id(T0) and run.status == "completed" and results.leftovers() == []
    m = run.manifest
    data = contents(run.path)
    assert set(m) == set(R.MANIFEST_KEYS) and data["manifest.json"] == canonical_json_bytes(m)
    assert run.manifest_sha256 == sha256_bytes(data["manifest.json"])
    names = [f["name"] for f in m["files"]]
    assert names == sorted(set(data) - {"manifest.json"}) == sorted(["config.json", *R.TABLES])
    for f in m["files"]:
        assert (f["bytes"], f["sha256"]) == (len(data[f["name"]]), sha256_bytes(data[f["name"]]))
    for schema in SCHEMAS:
        f = next(f for f in m["files"] if f["name"] == f"{schema.name}.parquet")
        assert (f["schema"], f["version"], f["rows"], f["variant"]) == (schema.name, schema.version, 2, "zstd3")
        assert f["deterministic_digest"] == T.deterministic_digest(schema, columns(schema),
                                                                   variant=T.ParquetVariant.ZSTD3)
        assert T.table_bytes(schema, run.table(schema.name)) == data[f["name"]]
    assert run.config == CONFIG
    m["status"] = "x"                                         # a copy
    assert run.status == "completed" and run.manifest["status"] == "completed"


def test_the_manifest_is_written_last(results, monkeypatch):
    names, original = [], R.write_once_bytes
    monkeypatch.setattr(R, "write_once_bytes", lambda p, d: (names.append(p.name), original(p, d)))
    seen = []
    rename = os.rename
    monkeypatch.setattr(R.os, "rename", lambda a, b: (seen.append((a.name, b.name, sorted(contents(a)))), rename(a, b)))
    run = store(results)
    assert names == ["config.json", *(f"{s.name}.parquet" for s in SCHEMAS), "manifest.json"]
    assert seen == [(".tmp-" + run.run_id, run.run_id, sorted(contents(run.path)))]


def test_files_are_written_once_and_only_known_ones(results):
    writer = begin(results)
    with pytest.raises(R.StorageError, match="already written"):
        writer.write_json("config.json", {"a": 2})
    with pytest.raises(R.StorageError, match="already written"):
        writer.write_table(SCHEMAS[0], columns(SCHEMAS[0]))
    for name in ("metrics.json", "manifest.json", "other.json", "../config.json"):
        with pytest.raises(R.StorageError, match="not a JSON file of a run"):
            writer.write_json(name, {})
    with pytest.raises(R.StorageError, match="not a table of a run"):
        writer.write_table(PREDICTIONS, columns(PREDICTIONS))                  # version 1 is not stored (A-99)
    run = writer.finish(head())
    before = contents(run.path)
    for call in (lambda: writer.finish(head()), lambda: writer.write_json("ground_truth_ref.json", {}),
                 lambda: writer.extend(lambda staged: {"metrics.json": {}})):
        with pytest.raises(R.StorageError):
            call()
    assert contents(run.path) == before and results.leftovers() == []


def test_both_versions_of_the_decision_table(results):
    writer, _ = results.start(make_id, lambda: T0)
    writer.write_json("config.json", CONFIG)
    for schema in (PREDICTIONS_V2, DECISIONS, *(s for s in SCHEMAS if s.name not in ("predictions", "decisions"))):
        writer.write_table(schema, columns(schema))
    run = writer.finish(head())
    assert set(run.table("decisions")) == set(DECISIONS.names()) != set(DECISIONS_V2.names())


def test_an_existing_folder_is_never_replaced(results):
    writer = begin(results)
    other = results.root / writer.run_id
    other.mkdir()
    with pytest.raises(R.StorageError, match="never replaced"):
        writer.finish(head())
    assert list(other.iterdir()) == [] and results.leftovers() == [".tmp-" + writer.run_id]


def test_rename_is_repeated_while_a_file_is_in_use(results, monkeypatch):
    left, rename = [3], os.rename

    def busy(a, b):
        if left[0]:
            left[0] -= 1
            raise PermissionError("in use")
        rename(a, b)
    monkeypatch.setattr(R.os, "rename", busy)
    assert store(results).status == "completed" and left == [0]
    monkeypatch.setattr(R, "_RETRY_S", 0.0)
    left[0] = 10
    with pytest.raises(R.StorageError, match="could not be moved"):
        store(results, T0 + dt.timedelta(seconds=5))
    assert len(results.leftovers()) == 1


@pytest.mark.parametrize("change", ["changed", "missing", "unknown"])
def test_files_are_read_back_before_the_manifest(results, change):
    writer = begin(results)
    folder = results.root / (".tmp-" + writer.run_id)
    if change == "changed":
        data = bytearray((folder / "models.parquet").read_bytes())
        data[40] ^= 1
        (folder / "models.parquet").write_bytes(data)
    elif change == "missing":
        (folder / "models.parquet").rename(results.root / "moved")
    else:
        (folder / "note.txt").write_bytes(b"x")
    message = {"changed": "does not match its hash", "missing": "missing files .*models", "unknown": "unknown files .*note"}
    with pytest.raises(R.StorageError, match=message[change]):
        writer.verify()
    with pytest.raises(R.StorageError):
        writer.finish(head())
    assert not (folder / "manifest.json").exists() and not (results.root / writer.run_id).exists()


@pytest.mark.parametrize("over", [
    {"status": "failed"}, {"error": {"step": "x"}}, {"config_sha256": "0" * 64}, {"started_at": "2026-12-30T11:05:08Z"},
    {"key": {**KEY, "delay": 0}}, {"key": {**KEY, "data_kind": "synthetic"}}, {"extra": 1}, {"status": "done"}],
    ids=["failed-with-tables", "error", "hash", "time", "key", "ground-truth", "field", "status"])
def test_an_inconsistent_manifest_is_not_written(results, over):
    writer = begin(results)
    with pytest.raises(R.StorageError):
        writer.finish({**head(), **over})
    assert not (results.root / (".tmp-" + writer.run_id) / "manifest.json").exists()
    assert not (results.root / writer.run_id).exists()


def test_a_completed_run_needs_every_table(results):
    writer = begin(results, tables=False)
    for schema in SCHEMAS[:-1]:
        writer.write_table(schema, columns(schema))
    with pytest.raises(R.StorageError, match="list of files"):
        writer.finish(head())


def test_a_failed_run_has_no_tables(results):
    run = store(results, status="failed")
    assert sorted(contents(run.path)) == ["config.json", "manifest.json"]
    assert run.status == "failed" and run.manifest["error"] == {"step": "forecast"}
    with pytest.raises(R.StorageError, match="has no predictions.parquet"):
        run.table("predictions")


# ------------------------------------------------------------------ extension point
def test_extension_adds_the_metrics_file_before_the_manifest(results):
    writer, seen = begin(results), []

    def extension(staged):
        folder = results.root / (".tmp-" + writer.run_id)
        assert not (folder / "manifest.json").exists() and not (results.root / writer.run_id).exists()
        seen.append(sorted(k for k in vars(staged)))
        assert not any(isinstance(v, (str, Path)) for v in vars(staged).values())           # no path
        staged.config["a"] = 5                                                              # copies only
        staged.table("predictions")["y_hat"][:] = 9.0
        assert staged.config == CONFIG and staged.table("predictions")["y_hat"].tolist() == [0.5, -0.0]
        return {"metrics.json": {"b": 1, "a": 0.5}}
    writer.extend(extension)
    run = writer.finish(head())
    assert len(seen) == 1 and run.json("metrics.json") == {"a": 0.5, "b": 1}
    assert (run.path / "metrics.json").read_bytes() == canonical_json_bytes({"a": 0.5, "b": 1})
    assert "metrics.json" in [f["name"] for f in run.manifest["files"]]
    assert R.read_run(run.path).config == CONFIG


@pytest.mark.parametrize("answer", [
    None, [], {"other.json": {}}, {"config.json": {}}, {"manifest.json": {}}, {"../metrics.json": {}},
    {"metrics.json": {}, "x": {}}, {"metrics.json": [1]}, {"metrics.json": {"a": float("nan")}},
    {"metrics.json": {"a": np.float64(1)}}], ids=str)
def test_other_answers_of_the_extension_are_refused(results, answer):
    writer = begin(results)
    with pytest.raises((R.StorageError, ValueError)):
        writer.extend(lambda staged: answer)
    with pytest.raises(R.StorageError):                                # a failed extension ends the attempt
        writer.finish(head())
    assert list(results.root.glob("2*")) == [] and results.leftovers() == [".tmp-" + writer.run_id]
    left = contents(results.root / results.leftovers()[0])
    assert left["config.json"] == canonical_json_bytes(CONFIG) and "metrics.json" not in left


def test_extension_runs_once_and_only_with_tables(results):
    writer = begin(results)
    writer.extend(lambda staged: {})
    with pytest.raises(R.StorageError, match="already used"):
        writer.extend(lambda staged: {"metrics.json": {}})
    assert "metrics.json" not in contents(writer.finish(head()).path)
    writer = begin(results, T0 + dt.timedelta(seconds=1), tables=False)
    with pytest.raises(R.StorageError, match="needs the tables"):
        writer.extend(lambda staged: pytest.fail("called"))


@pytest.mark.parametrize("damage", ["change", "remove", "add", "add-metrics", "raise"])
def test_an_extension_cannot_change_the_run(results, damage):
    """Even an extension that finds the folder by itself cannot get a changed file into a finished run."""
    writer = begin(results)
    folder = results.root / (".tmp-" + writer.run_id)

    def extension(staged):
        if damage == "change":
            (folder / "config.json").write_bytes(canonical_json_bytes({"a": 2}))
        elif damage == "remove":
            (folder / "events.parquet").rename(results.root / "moved")
        elif damage == "add":
            (folder / "note.txt").write_bytes(b"x")
        elif damage == "add-metrics":
            (folder / "metrics.json").write_bytes(b"{}\n")
        else:
            raise ZeroDivisionError
        return {"metrics.json": {}}
    with pytest.raises((R.StorageError, ZeroDivisionError)):
        writer.extend(extension)
        writer.finish(head())
    assert not (results.root / writer.run_id).exists() and not (folder / "manifest.json").exists()


# ------------------------------------------------------------------ reading
def rewrite(run, change):
    """Write the manifest again after ``change``, as someone who edits it would."""
    m = run.manifest
    change(m)
    (run.path / "manifest.json").write_bytes(canonical_json_bytes(m))


def entry(m, name):
    return next(f for f in m["files"] if f["name"] == name)


def flip(path):
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 1
    path.write_bytes(data)


def replace_table(run):
    """Another valid table, with its hash in the manifest."""
    schema = R.TABLES["models.parquet"][1]
    data = T.table_bytes(schema, {**columns(schema), "n_rows": np.array([3, 4], np.int64)})
    (run.path / "models.parquet").write_bytes(data)
    rewrite(run, lambda m: entry(m, "models.parquet").update(bytes=len(data), sha256=sha256_bytes(data)))


DAMAGE = {
    "table": lambda r: flip(r.path / "decisions.parquet"),
    "config": lambda r: (r.path / "config.json").write_bytes(canonical_json_bytes({"a": 2})),
    "missing": lambda r: (r.path / "events.parquet").unlink(),
    "extra": lambda r: (r.path / "note.txt").write_bytes(b""),
    "no manifest": lambda r: (r.path / "manifest.json").unlink(),
    "manifest format": lambda r: (r.path / "manifest.json").write_bytes(json.dumps(r.manifest).encode()),
    "manifest text": lambda r: (r.path / "manifest.json").write_bytes(b"\xff"),
    "manifest version": lambda r: rewrite(r, lambda m: m.update(schema_version=2)),
    "manifest field": lambda r: rewrite(r, lambda m: m.pop("load")),
    "manifest block": lambda r: rewrite(r, lambda m: m.update(files=None)),
    "run ID": lambda r: rewrite(r, lambda m: m.update(run_id=m["run_id"].replace("D5", "D0"))),
    "key": lambda r: rewrite(r, lambda m: m["key"].update(family="ols")),
    "config hash": lambda r: rewrite(r, lambda m: m.update(config_sha256="0" * 64)),
    "status": lambda r: rewrite(r, lambda m: m.update(status="failed", error={})),
    "rows": lambda r: rewrite(r, lambda m: entry(m, "events.parquet").update(rows=3)),
    "table version": lambda r: rewrite(r, lambda m: entry(m, "models.parquet").update(version=9)),
    "digest": lambda r: rewrite(r, lambda m: entry(m, "events.parquet").update(deterministic_digest="0" * 64)),
    "another table": replace_table,
    "file twice": lambda r: rewrite(r, lambda m: m["files"].append(entry(m, "config.json"))),
}


@pytest.mark.parametrize("kind", DAMAGE)
def test_a_damaged_run_is_refused_and_stops_the_index(results, kind):
    good = store(results, T0 + dt.timedelta(seconds=1))
    index = results.rebuild_index().read_bytes()
    run = store(results)
    DAMAGE[kind](run)
    with pytest.raises(R.StorageError):
        R.read_run(run.path)
    with pytest.raises(R.StorageError):
        results.rebuild_index()
    assert (results.root / "index.csv").read_bytes() == index
    assert R.read_run(good.path).status == "completed"


def test_files_are_checked_again_at_each_use(results):
    run = store(results)
    flip(run.path / "models.parquet")
    with pytest.raises(R.StorageError, match="does not match its hash"):
        run.table("models")


def test_a_run_of_another_pyarrow_version_can_be_read(results):
    """Its digest cannot be recalculated here, everything else is checked."""
    environment = {"pyarrow": {"version": "99.0"}}
    run = store(results, environment=environment)
    rewrite(run, lambda m: entry(m, "events.parquet").update(deterministic_digest="0" * 64))
    assert R.read_run(run.path).status == "completed"
    rewrite(run, lambda m: entry(m, "events.parquet").update(rows=3))
    with pytest.raises(R.StorageError):
        R.read_run(run.path)


def test_a_temporary_folder_is_never_a_run(results):
    writer = begin(results)
    folder = results.root / (".tmp-" + writer.run_id)
    (folder / "manifest.json").write_bytes(b"{}\n")
    with pytest.raises(R.StorageError, match="not a finished run"):
        R.read_run(folder)
    assert results.rebuild_index().read_bytes() == (",".join(R.INDEX_COLUMNS) + "\n").encode()


# ------------------------------------------------------------------ index
def test_index(results):
    late = store(results, T0 + dt.timedelta(seconds=9), status="failed")
    early = store(results)
    (results.root / "aggregates").mkdir()
    begin(results, T0 + dt.timedelta(seconds=3))
    text = results.rebuild_index().read_bytes()
    lines = text.decode().split("\n")
    assert b"\r" not in text and lines[0] == ",".join(R.INDEX_COLUMNS) and lines[-1] == "" and len(lines) == 4
    for line, run, status in ((lines[1], early, "completed"), (lines[2], late, "failed")):
        assert dict(zip(R.INDEX_COLUMNS, line.split(","))) == {
            "run_id": run.run_id, "experiment_id": "e", "stream_id": "real_AAA", "data_kind": "real", "scenario": "",
            "generation_seed": "", "family": "ridge", "policy": "p1_periodic", "detector": "", "delay": "5",
            "profile": "permissive", "model_seed": "42", "status": status, "started_at": run.manifest["started_at"],
            "config_sha256": SHA, "manifest_sha256": run.manifest_sha256, "path": run.run_id}
    assert results.rebuild_index().read_bytes() == text
    assert sorted(p.name for p in results.root.iterdir() if p.name.startswith(".")) == [
        ".lock", results.leftovers()[0]]


def test_index_names_an_unknown_folder_and_a_locked_file(results, monkeypatch):
    store(results)
    monkeypatch.setattr(R, "_RETRY_S", 0.0)
    monkeypatch.setattr(R.os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError()))
    with pytest.raises(R.StorageError, match="in use by another program"):
        results.rebuild_index()
    (results.root / "my notes").mkdir()
    with pytest.raises(R.StorageError, match="my notes is not a finished run"):
        results.rebuild_index()
