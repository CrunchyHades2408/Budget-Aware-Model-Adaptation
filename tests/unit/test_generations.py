"""Generations of comparison tables: identity, publishing, selection (Phase 3 M3i; DATA_SCHEMA §9.13.14).

The runs are invented (``load_runs`` is replaced); real stored runs are in tests/integration/test_run_metrics.py.
"""
from __future__ import annotations

import contextlib
import copy
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

import budget_adaptation
from budget_adaptation.persistence.jsonio import canonical_json_bytes
from budget_adaptation.persistence.runs import ResultsFolder, StorageError
from budget_adaptation.reporting import aggregates as A
from budget_adaptation.reporting import environment as E
from budget_adaptation.reporting import generations as G
from budget_adaptation.utils.environment import experiment_environment
from tests.fixtures.runs import contents, short_folder
from tests.unit.test_aggregates import CONFIGURATIONS, key, matrix, run

SOURCE = Path(budget_adaptation.__file__).resolve().parents[1]
KEYS = [key(s, c) for s in ("S1", "S2") for c in CONFIGURATIONS]
MATRIX = matrix(KEYS)
CODE = {"commit": "a" * 40, "dirty": False}
DAMAGED = (A.AggregateError, ValueError)


class Bench:
    """A results folder with one session of invented runs."""

    def __init__(self, root: Path, results: ResultsFolder, monkeypatch):
        block = experiment_environment()
        self.runs = [A.Run(f"r{n:02d}", f"{n:064x}", r.config_sha256, r.key, r.window, r.status, r.error, r.metrics,
                           block) for n, r in enumerate(run(k) for k in KEYS)]
        self.root, self.results, self.folder = root, results, root / "r" / "aggregates" / "e"
        monkeypatch.setattr(G, "load_runs", lambda results, m: list(self.runs))
        ids = [r.run_id for r in self.runs]
        monkeypatch.setattr(E, "_run_ids", lambda results, name: listed)
        listed: list = []
        E.write_record(results, "e", "start")
        listed.extend(ids)
        E.write_record(results, "e", "end")

    def build(self, code=CODE):
        return G.build_aggregates(self.results, MATRIX, code=code)

    def change(self, n=0, value=0.5):
        """Another value in one run, as after a repeated experiment."""
        r = self.runs[n]
        metrics = copy.deepcopy(r.metrics)
        metrics["errors"]["mae"]["model"] = value
        self.runs[n] = A.Run(r.run_id, f"{int(value * 1000) + 100:064x}", r.config_sha256, r.key, r.window, r.status,
                             r.error, metrics, r.environment)

    def names(self):
        return sorted(p.name for p in self.folder.iterdir())


@pytest.fixture
def bench(monkeypatch):
    with short_folder() as root, ResultsFolder(root / "r") as results:
        yield Bench(root, results, monkeypatch)


def state(folder: Path) -> dict:
    """Every file below ``folder`` with its bytes and time."""
    return {name: (data, (folder / name).stat().st_mtime_ns) for name, data in contents(folder).items()}


# ------------------------------------------------------------------ one build
def test_a_build_is_one_complete_generation(bench):
    g, status = bench.build()
    assert status == "created" and len(g.id) == 64 and g.path == bench.folder / g.id
    assert bench.names() == sorted([g.id, "CURRENT.json", "records"])
    assert set(contents(g.path)) == {"manifest.json", "expected_matrix.json", "environment.json", "run_metrics.csv",
                                     "model_comparison.csv", "policy_comparison.csv"}
    c, p = g.manifest["content"], g.manifest["provenance"]
    assert c["comparison_unit"] == "policy_detector_configuration" and c["schema_version"] == 1
    assert c["n_runs"] == {"expected": 10, "completed": 10, "failed": 0} and c["timing_conditions_changed"] is False
    assert c["generation_id"] == g.id == G.generation_id(c["identity"]) and set(c["identity"]) == set(G.IDENTITY)
    assert c["builder_environment"] == E.builder_environment()
    assert c["column_roles"] == {t: {n: role for n, _, role in columns} for t, columns in A.TABLES.items()}
    assert {f["name"]: (f.get("rows"), f.get("columns")) for f in c["files"]} == {
        "expected_matrix.json": (None, None), "environment.json": (None, None), "run_metrics.csv": (10, 52),
        "model_comparison.csv": (2, 32), "policy_comparison.csv": (5, 74)}
    assert set(p) == {"created_at", "code", "thread_env", "logical_cores", "power"} and p["code"] == CODE
    assert {r["generation_id"] for t in ("run_metrics", "model_comparison", "policy_comparison")
            for r in g.rows(t)} == {g.id}
    current = json.loads((bench.folder / "CURRENT.json").read_bytes())
    assert current["generation_id"] == g.id and current["previous_generation_id"] is None
    assert current["manifest_sha256"] == g.manifest_sha256 and set(current) == G.CURRENT_KEYS
    assert G.read_aggregates(bench.results, "e") == g == G.read_aggregates(bench.results, "e", g.id)


def test_repeated_builds_change_no_byte_and_no_time(bench):
    g, _ = bench.build()
    before = state(bench.root / "r" / "aggregates")
    time.sleep(0.05)
    for code in (CODE, {"commit": "b" * 40, "dirty": True}):                 # the commit is not part of the identity
        assert bench.build(code) == (g, "reused")
    G.activate_generation(bench.results, "e", g.id)
    assert state(bench.root / "r" / "aggregates") == before


def test_builds_need_the_open_folder_and_a_complete_description(bench):
    with pytest.raises(A.AggregateError, match="commit and dirty"):
        bench.build({"commit": "a" * 40})
    g, _ = bench.build()
    bench.change()                                                                         # a new generation is due
    before, closed = state(bench.folder), ResultsFolder(bench.root / "r")
    for call in (lambda: G.build_aggregates(closed, MATRIX, code=CODE),
                 lambda: G.activate_generation(closed, "e", g.id),
                 lambda: E.write_record(closed, "e", "start")):
        with pytest.raises(StorageError, match="open the results folder"):
            call()
    assert state(bench.folder) == before
    assert G.read_aggregates(closed, "e") == g                                             # reading needs no lock


# ------------------------------------------------------------------ identity
def test_every_part_of_the_identity_counts(bench):
    identity = bench.build()[0].manifest["content"]["identity"]
    ids = {G.generation_id(identity)}
    for part in G.IDENTITY:
        ids.add(G.generation_id({**identity, part: "other"}))
    assert len(ids) == len(G.IDENTITY) + 1
    for wrong in ({**identity, "more": 1}, {k: v for k, v in identity.items() if k != "tables_version"}):
        with pytest.raises(A.AggregateError):
            G.generation_id(wrong)


def leaf_changes(block, path=()):
    for name, value in block.items():
        if type(value) is dict:
            yield from leaf_changes(value, (*path, name))
        else:
            yield (*path, name), "other" if type(value) is not str else value + "x"


def test_every_item_of_the_builder_environment_gives_another_generation(bench, monkeypatch):
    first, _ = bench.build()
    original = E.builder_environment()
    ids, changes = {first.id}, list(leaf_changes(original))
    for path, value in changes:
        block = copy.deepcopy(original)
        inner = block
        for p in path[:-1]:
            inner = inner[p]
        inner[path[-1]] = value
        monkeypatch.setattr(G, "builder_environment", lambda block=block: block)
        g, status = bench.build()
        assert status == "created", path
        ids.add(g.id)
        out = G.compare_generations(bench.results, "e", first.id, g.id)
        assert out["same_content"] and out["identity_differences"] == ["builder_environment_sha256"]
    assert len(ids) == len(changes) + 1 == len(G.list_generations(bench.results, "e")) and len(changes) >= 25


def test_changed_code_gives_another_fingerprint(tmp_path):
    package = tmp_path / "budget_adaptation"
    shutil.copytree(SOURCE / "budget_adaptation", package, ignore=shutil.ignore_patterns("__pycache__"))
    original = G.code_fingerprint(package)
    assert original == G.code_fingerprint()
    for name in G.CODE:
        data = (package / name).read_bytes()
        (package / name).write_bytes(data + b"# one line\n")
        assert G.code_fingerprint(package) != original, name
        (package / name).write_bytes(data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        assert G.code_fingerprint(package) == original, name                               # line endings do not count
        (package / name).write_bytes(data)
    (package / "budget" / "__init__.py").write_bytes(b"")
    assert G.code_fingerprint(package) == original


def test_fingerprint_covers_exactly_the_loaded_modules():
    code = ("import sys, budget_adaptation.reporting.generations; from pathlib import Path; "
            "print('\\n'.join(sorted(Path(m.__file__).as_posix() for n, m in sys.modules.items() "
            "if n.split('.')[0] == 'budget_adaptation')))")
    p = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(SOURCE)})
    assert p.returncode == 0, p.stderr
    loaded = {Path(f).resolve().relative_to(SOURCE / "budget_adaptation").as_posix() for f in p.stdout.split("\n") if f}
    assert loaded == set(G.CODE) and len(G.CODE) == len(set(G.CODE))


def test_changed_code_builds_a_new_generation_and_keeps_the_old_one(bench, monkeypatch):
    first, _ = bench.build()
    before = state(first.path)
    monkeypatch.setattr(G, "code_fingerprint", lambda: "0" * 64)
    second, status = bench.build()
    assert status == "created" and second.id != first.id and state(first.path) == before
    assert G.read_aggregates(bench.results, "e").id == second.id
    out = G.verify_aggregates(bench.results, "e", first.id)
    assert out["content_reproduced"] and not out["same_code"] and out["same_builder_environment"]
    assert out["identity_differences"] == ["code_fingerprint"] and out["commit_of_generation"] == "a" * 40


# ------------------------------------------------------------------ interruptions
class Stop(BaseException):
    """The process ends here."""


def steps(monkeypatch, action):
    """Call ``action(step)`` before each step of publishing."""
    write, rename, replace, read, calculate = G.write_once_bytes, os.rename, os.replace, G._read, G._calculate
    count = []

    def at(step):
        count.append(step)
        action(step, count)
    monkeypatch.setattr(G, "_calculate", lambda *a, **k: (at("calculate"), calculate(*a, **k))[1])
    monkeypatch.setattr(G, "write_once_bytes", lambda path, data: (at(f"write {path.name}"), write(path, data))[1])
    monkeypatch.setattr(G.os, "rename", lambda a, b: (at("rename"), rename(a, b))[1])
    monkeypatch.setattr(G, "_read", lambda folder: (at("read back"), read(folder))[1])
    monkeypatch.setattr(G.os, "replace", lambda a, b: (at("replace"), replace(a, b))[1])
    return count


STEPS = ["calculate", "write expected_matrix.json", "write environment.json", "write run_metrics.csv",
         "write model_comparison.csv", "write policy_comparison.csv", "write manifest.json", "rename", "read back",
         "replace"]


def test_the_steps_are_complete_and_in_order(bench, monkeypatch):
    count = steps(monkeypatch, lambda step, count: None)
    bench.build()
    assert count == STEPS


@pytest.mark.parametrize("earlier", [False, True])
@pytest.mark.parametrize("stop", STEPS)
def test_a_stopped_build_never_becomes_active(bench, stop, earlier):
    if earlier:
        old, _ = bench.build()
        bench.change()
    before = state(bench.folder)
    with pytest.MonkeyPatch.context() as mp:
        def end(step, count):
            if step == stop:
                raise Stop
        steps(mp, end)
        with pytest.raises(Stop):
            bench.build()
    after = state(bench.folder)
    assert {k: after[k] for k in before} == before                                        # nothing old has changed
    if earlier:
        assert G.read_aggregates(bench.results, "e") == old
    else:
        with pytest.raises(A.AggregateError, match="no active generation"):
            G.read_aggregates(bench.results, "e")
    n = STEPS.index(stop)
    finished = n > STEPS.index("rename")
    assert len(G.list_generations(bench.results, "e")) == earlier + finished
    assert not any(g["active"] and finished and not earlier for g in G.list_generations(bench.results, "e"))
    left = G.leftovers(bench.results, "e")
    assert len(left) == (0 < n and not finished)
    for name in left:
        with pytest.raises(A.AggregateError):
            G.read_aggregates(bench.results, "e", name)
        with pytest.raises(A.AggregateError):
            G._read(bench.folder / name)
    kept = {k: v for k, v in state(bench.folder).items() if k.split("/")[0] in left}
    if left:
        with pytest.warns(RuntimeWarning, match="unfinished"):
            g, status = bench.build()
    else:
        g, status = bench.build()                                                          # the same call completes it
    assert status == ("reused" if finished else "created") and G.read_aggregates(bench.results, "e") == g
    assert G.leftovers(bench.results, "e") == left                                         # left as it is
    assert {k: v for k, v in state(bench.folder).items() if k.split("/")[0] in left} == kept


@pytest.mark.parametrize("name", ["rename", "replace"])
def test_a_file_in_use_is_repeated_and_then_an_error(bench, monkeypatch, name):
    old, _ = bench.build()
    bench.change()
    original, calls = getattr(os, name), []

    def busy(a, b):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError("in use")
        return original(a, b)
    monkeypatch.setattr(G.os, name, busy)
    new, _ = bench.build()
    assert len(calls) == 3 and G.read_aggregates(bench.results, "e") == new
    bench.change(value=0.25)
    monkeypatch.setattr(G, "_RETRY_S", 0.2)
    monkeypatch.setattr(G.os, name, lambda a, b: (_ for _ in ()).throw(PermissionError("in use")))
    with pytest.raises(A.AggregateError, match="could not be"):
        bench.build()
    assert G.read_aggregates(bench.results, "e") == new and G.read_aggregates(bench.results, "e", old.id) == old


def test_a_wrongly_written_file_is_found_before_the_rename(bench, monkeypatch):
    write = G.write_once_bytes
    for name in (*G.FILES, "manifest.json"):
        monkeypatch.setattr(G, "write_once_bytes", lambda path, data, name=name: write(
            path, data[:-1] if path.name == name else data))
        with pytest.warns(RuntimeWarning) if name != G.FILES[0] else contextlib.nullcontext():
            with pytest.raises(A.AggregateError, match="not written correctly"):
                bench.build()
    assert G.list_generations(bench.results, "e") == [] and len(G.leftovers(bench.results, "e")) == 6


# ------------------------------------------------------------------ damaged or wrong generations
def rewrite(folder: Path, change) -> None:
    """Change the manifest and give the folder a consistent hash of itself."""
    m = json.loads((folder / "manifest.json").read_bytes())
    change(m)
    (folder / "manifest.json").write_bytes(canonical_json_bytes(m))


def test_every_damaged_file_is_found(bench):
    g, _ = bench.build()
    for name in (*G.FILES, "manifest.json"):
        data = (g.path / name).read_bytes()
        for bad in (data[:-1], data.replace(b"1", b"2", 1), b""):
            (g.path / name).write_bytes(bad)
            for call in (lambda: G.read_aggregates(bench.results, "e", g.id), bench.build,
                         lambda: G.read_aggregates(bench.results, "e"),
                         lambda: G.verify_aggregates(bench.results, "e", g.id),
                         lambda: G.list_generations(bench.results, "e"),
                         lambda: G.activate_generation(bench.results, "e", g.id)):
                with pytest.raises(DAMAGED):
                    call()
            assert (g.path / name).read_bytes() == bad                                     # nothing is repaired
        (g.path / name).unlink()
        with pytest.raises(A.AggregateError):
            G.read_aggregates(bench.results, "e", g.id)
        (g.path / name).write_bytes(data)
    (g.path / "more.txt").write_text("x")
    with pytest.raises(A.AggregateError, match="unknown files"):
        G.read_aggregates(bench.results, "e")


def test_files_of_two_generations_cannot_be_mixed(bench):
    """Also if the hashes in the manifest are changed too: the ID stands in every row."""
    a, _ = bench.build()
    bench.change()
    b, _ = bench.build()
    table = "policy_comparison.csv"
    (b.path / table).write_bytes(a.files[table])
    with pytest.raises(A.AggregateError, match="does not match its hash"):
        G.read_aggregates(bench.results, "e", b.id)
    entry = next(f for f in a.manifest["content"]["files"] if f["name"] == table)
    rewrite(b.path, lambda m: next(f for f in m["content"]["files"] if f["name"] == table).update(entry))
    with pytest.raises(A.AggregateError, match="belongs to another generation"):
        G.read_aggregates(bench.results, "e", b.id)
    shutil.copytree(a.path, bench.folder / ("0" * 64))                                    # a copy under another ID
    with pytest.raises(A.AggregateError, match="not that of its parts"):
        G.read_aggregates(bench.results, "e", "0" * 64)


def test_other_content_under_one_identity_is_refused(bench, monkeypatch):
    """For example by calculation code that is not deterministic."""
    g, _ = bench.build()
    before = state(bench.folder)
    build_rows = A.build_rows
    for table in A.TABLES:
        def other(runs, table=table):
            rows = build_rows(runs)
            rows[table][0]["window"] += 1
            return rows
        monkeypatch.setattr(G, "build_rows", other)
        with pytest.raises(A.AggregateError, match=f"different {table}"):
            bench.build()
        assert G.verify_aggregates(bench.results, "e")["content_reproduced"] is False
    monkeypatch.setattr(G, "build_rows", build_rows)
    monkeypatch.setattr(G, "COMPARISON_UNIT", "x")
    with pytest.raises(A.AggregateError, match="different manifest"):
        bench.build()
    assert state(bench.folder) == before and G.read_aggregates(bench.results, "e") == g


def test_a_changed_run_is_not_reproduced(bench):
    g, _ = bench.build()
    assert G.verify_aggregates(bench.results, "e") == {
        "generation_id": g.id, "content_reproduced": True, "same_code": True, "same_builder_environment": True,
        "identity_differences": [], "commit_of_generation": "a" * 40}
    bench.change()
    out = G.verify_aggregates(bench.results, "e")
    assert not out["content_reproduced"] and out["identity_differences"] == ["source_runs"]


# ------------------------------------------------------------------ selection
def test_going_back_to_an_older_generation(bench):
    a, _ = bench.build()
    bench.change()
    b, _ = bench.build()
    listed = G.list_generations(bench.results, "e")
    assert {x["generation_id"]: x["active"] for x in listed} == {a.id: False, b.id: True}
    assert not G.compare_generations(bench.results, "e", a.id, b.id)["same_content"]
    before = {g.id: state(g.path) for g in (a, b)}
    assert G.activate_generation(bench.results, "e", a.id) == a == G.read_aggregates(bench.results, "e")
    assert json.loads((bench.folder / "CURRENT.json").read_bytes())["previous_generation_id"] == b.id
    assert {g.id: state(g.path) for g in (a, b)} == before


def test_a_generation_is_named_by_its_complete_id(bench):
    g, _ = bench.build()
    for name in (g.id[:12], g.id[:-1], g.id.upper(), g.id + "0", "", "records", "../e/" + g.id):
        with pytest.raises(A.AggregateError, match="complete ID"):
            G.read_aggregates(bench.results, "e", name)
        with pytest.raises(A.AggregateError):
            G.activate_generation(bench.results, "e", name)
    with pytest.raises(A.AggregateError, match="no generation"):
        G.read_aggregates(bench.results, "e", "0" * 64)


def test_a_damaged_pointer_is_an_error_and_nothing_is_guessed(bench):
    g, _ = bench.build()
    pointer = bench.folder / "CURRENT.json"
    good = pointer.read_bytes()
    current = json.loads(good)
    bad = [b"", b"{}\n", good[:-1], canonical_json_bytes({**current, "manifest_sha256": "0" * 64}),
           canonical_json_bytes({**current, "generation_id": "0" * 64}),
           canonical_json_bytes({**current, "generation_id": g.id[:12]}),
           canonical_json_bytes({**current, "experiment_id": "other"})]
    for data in bad:
        pointer.write_bytes(data)
        with pytest.raises(A.AggregateError):
            G.read_aggregates(bench.results, "e")
        assert G.read_aggregates(bench.results, "e", g.id) == g
        assert bench.build()[1] == "reused" and G.read_aggregates(bench.results, "e") == g   # a build sets it again
    pointer.unlink()
    with pytest.raises(A.AggregateError, match="no active generation"):
        G.read_aggregates(bench.results, "e")


def test_records_after_the_last_run_change_nothing(bench):
    g, _ = bench.build()
    E.write_record(bench.results, "e", "start")
    assert bench.build() == (g, "reused")


def test_power_changes_are_in_the_manifest(bench, monkeypatch):
    path = bench.folder / "records" / "0002_end.json"
    record = json.loads(path.read_bytes())
    record["power"]["source"] = "battery"
    path.write_bytes(canonical_json_bytes(record))
    c = bench.build()[0].manifest["content"]
    assert c["timing_conditions_changed"] is True and c["timing_conditions_changed_at_records"] == [2]


def test_a_changed_windows_revision_leaves_the_active_generation(bench):
    g, _ = bench.build()
    path = bench.folder / "records" / "0002_end.json"
    record = json.loads(path.read_bytes())
    record["windows"]["full_version"] = "10.0.26300.99999"
    path.write_bytes(canonical_json_bytes(record))
    with pytest.raises(E.EnvironmentMismatch, match="timing and runtime are not comparable"):
        bench.build()
    assert G.read_aggregates(bench.results, "e") == g and len(G.list_generations(bench.results, "e")) == 1


def test_a_path_that_is_too_long_is_refused(bench, monkeypatch):
    monkeypatch.setattr(G, "_MAX_PATH", len(str(bench.folder)) + 60)
    with pytest.raises(A.AggregateError, match="too long"):
        bench.build()
    assert bench.names() == ["records"]


# ------------------------------------------------------------------ other processes
OTHER = """
import sys
from budget_adaptation.persistence.runs import ResultsFolder, StorageError
from budget_adaptation.reporting.generations import activate_generation, build_aggregates
closed = ResultsFolder(sys.argv[1])
for action in (lambda: closed.start(None, []), lambda: build_aggregates(closed, None, code={}),
               lambda: activate_generation(closed, "e", "0" * 64), lambda: ResultsFolder(sys.argv[1]).__enter__()):
    try:
        action()
    except StorageError as e:
        print(e)
    else:
        print("not refused")
"""


def python(code, *args, **over):
    return subprocess.run([sys.executable, "-B", "-c", code, *map(str, args)], capture_output=True, text=True,
                          env={**os.environ, "PYTHONPATH": str(SOURCE), **over})


def test_a_second_process_is_refused_at_every_step(bench, monkeypatch):
    seen = []

    def other(step, count):
        p = python(OTHER, bench.root / "r")
        lines = p.stdout.splitlines()
        assert len(lines) == 4 and all("open the results folder" in x for x in lines[:3]), p.stdout + p.stderr
        assert "another process writes" in lines[3]
        seen.append(step)
    steps(monkeypatch, other)
    g, _ = bench.build()
    assert seen == STEPS and G.read_aggregates(bench.results, "e") == g


KILLED = """
import json, os, sys
sys.path.insert(0, sys.argv[2])
import pytest
from budget_adaptation.persistence.runs import ResultsFolder
from budget_adaptation.reporting import generations as G
from tests.unit import test_generations as t
from pathlib import Path
mp = pytest.MonkeyPatch()
with ResultsFolder(Path(sys.argv[1]) / "r") as results:
    b = t.Bench(Path(sys.argv[1]), results, mp)
    print(b.build()[0].id, flush=True)
    b.change()
    def end(step, count):
        if step == sys.argv[3]:
            print("stopped", flush=True)
            sys.stdin.read()
    t.steps(mp, end)
    b.build()
"""


@pytest.mark.parametrize("stop", ["write policy_comparison.csv", "replace"])
def test_a_killed_build_frees_the_lock_and_keeps_the_active_generation(stop):
    with short_folder() as root:
        child = subprocess.Popen([sys.executable, "-B", "-c", KILLED, str(root), str(Path(__file__).parents[2]), stop],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                 env={**os.environ, "PYTHONPATH": str(SOURCE)})
        try:
            first = child.stdout.readline().strip()
            assert child.stdout.readline().strip() == "stopped"
            with pytest.raises(StorageError, match="another process"):
                ResultsFolder(root / "r").__enter__()
        finally:
            child.kill()
            child.communicate()
        for _ in range(100):                                      # the system may need a moment after the kill
            try:
                with ResultsFolder(root / "r") as results:
                    assert G.read_aggregates(results, "e").id == first
                    assert len(G.list_generations(results, "e")) == 1 + (stop == "replace")
                break
            except StorageError as e:
                assert "another process" in str(e)
                time.sleep(0.05)
        else:
            pytest.fail("the lock was not released")
