"""Experiment records, material differences and the builder environment (Phase 3 M3i; EXPERIMENTAL_PROTOCOL §3.2.5)."""
from __future__ import annotations

import copy
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

import pytest

import budget_adaptation
from budget_adaptation.persistence.jsonio import canonical_json_bytes
from budget_adaptation.persistence.runs import ResultsFolder, StorageError
from budget_adaptation.reporting import environment as E
from budget_adaptation.utils.environment import experiment_environment
from budget_adaptation.utils.hashing import sha256_bytes
from tests.fixtures.runs import short_folder

WINDOWS = {"full_version": "10.0.26300.1", "ucrtbase_sha256": "u", "edition": "Core", "display_version": "26H2"}
POWER = {"plan": "p", "mode": "m", "source": "ac", "battery_saver": False, "battery_percent": 80}


@pytest.fixture(scope="module")
def block():
    return experiment_environment()


def record(number, kind, runs, block, windows=(), power=()):
    return {"schema_version": 1, "experiment_id": "e", "number": number, "kind": kind, "captured_at": "t",
            "run_ids": list(runs), "environment": copy.deepcopy(block), "windows": {**WINDOWS, **dict(windows)},
            "power": {**POWER, **dict(power)}}


def session(block, **last):
    return [record(1, "start", [], block), record(2, "end", ["a", "b"], block, **last)]


# ------------------------------------------------------------------ which runs a record covers
def test_runs_belong_to_sessions(block):
    r = [record(1, "start", [], block), record(2, "end", ["a"], block), record(3, "start", ["a"], block),
         record(4, "end", ["a", "b"], block), record(5, "start", ["a", "b"], block)]
    assert E.covering_records(r, {"a", "b"}) == r[:4]                  # later records are ignored
    assert E.covering_records(r, {"a"}) == r[:2]
    interrupted = [record(1, "start", [], block), record(2, "start", ["a"], block), record(3, "end", ["a", "b"], block)]
    assert E.covering_records(interrupted, {"a", "b"}) == interrupted


@pytest.mark.parametrize("kinds, runs, message", [
    ([], [], "before the first run"), (["start"], [[]], "after the last run"),
    (["start", "end"], [["a"], ["a", "b"]], "before the first run"),
    (["start", "end"], [[], ["a"]], "after the last run"),
    (["start", "end", "start", "end"], [[], ["a"], ["a", "b"], ["a", "b"]], "outside a session"),
    (["end"], [[]], "does not follow"), (["start", "end", "end"], [[], ["a"], ["a", "b"]], "does not follow"),
    (["start", "stop"], [[], ["a", "b"]], "does not follow"),
    (["start", "end", "start"], [[], ["a"], []], "are gone")])
def test_incomplete_records_are_refused(block, kinds, runs, message):
    records = [record(n, k, r, block) for n, (k, r) in enumerate(zip(kinds, runs), 1)]
    with pytest.raises(E.EnvironmentMismatch, match=message):
        E.covering_records(records, {"a", "b"})


# ------------------------------------------------------------------ material differences
def put(path, value):
    def apply(block):
        *parents, last = path.split("/")
        for p in parents:
            block = block[int(p) if p.isdigit() else p]
        block[last] = value
    return apply


MATERIAL = [*(f"numerical_environment/{n}" for n in (
    "os", "os_release", "os_version", "machine", "byteorder", "python", "python_implementation", "python_compiler",
    "numpy_blas")), *(f"packages/{n}" for n in (
        "numpy", "scipy", "pandas", "pydantic", "pyyaml", "scikit-learn", "river", "pyarrow", "joblib",
        "threadpoolctl")), "pyarrow/version", "cpu/model", "cpu/logical_cores", "thread_env/OMP_NUM_THREADS"]


@pytest.mark.parametrize("where", ["run", "record"])
@pytest.mark.parametrize("path", MATERIAL)
def test_material_items_refuse_the_tables(block, path, where):
    for value in ("other", None):
        if value is None and path.startswith("thread_env"):
            continue                                                    # not set is a known value
        other = copy.deepcopy(block)
        put(path, value)(other)
        records = session(block)
        runs = {"a": block, "b": other if where == "run" else block}
        if where == "record":
            records[1]["environment"] = other
        with pytest.raises(E.EnvironmentMismatch, match="not comparable"):
            E.check_environments(runs, records)


def test_an_unknown_item_is_never_equal(block):
    """Also if it is unknown everywhere."""
    unknown = copy.deepcopy(block)
    unknown["cpu"]["model"] = None
    with pytest.raises(E.EnvironmentMismatch, match="CPU model"):
        E.check_environments({"a": unknown, "b": unknown}, session(unknown))


def test_thread_pools(block):
    pool = {"user_api": "blas", "internal_api": "openblas", "prefix": "lib", "version": "1", "num_threads": 12}
    other = {**pool, "user_api": "openmp", "prefix": "vcomp", "version": None}

    def check(a, b):
        x, y = ({**block, "thread_pools": pools} for pools in (a, b))
        return E.check_environments({"a": x, "b": y}, session(x))
    assert check([pool], [pool])["other_differences"] == []
    second = {**pool, "version": "2"}                                   # NumPy and SciPy load two versions
    for a, b in (([pool], [pool, other]), ([pool, other], [other]), ([pool, second], [pool]), ([], [pool])):
        assert check(a, b)["other_differences"] == ["loaded thread pools"]
    for changed in ({"version": "2"}, {"num_threads": 1}):
        with pytest.raises(E.EnvironmentMismatch, match="threads or version of lib"):
            check([pool, other], [{**pool, **changed}, other])
        states = {n: {**block, "thread_pools": p} for n, p in (("a", []), ("b", [pool]), ("c", [{**pool, **changed}]))}
        with pytest.raises(E.EnvironmentMismatch, match="run b and run c are not comparable: threads"):
            E.check_environments(states, session(states["a"]))          # also if the first run had not loaded it


@pytest.mark.parametrize("item, value", [("full_version", "10.0.26300.2"), ("full_version", None),
                                         ("ucrtbase_sha256", "v"), ("ucrtbase_sha256", None)])
def test_windows_revision_is_material(block, item, value):
    """Any change, also with an identical ucrtbase.dll, within a session and between two."""
    message = "timing and runtime are not comparable"
    with pytest.raises(E.EnvironmentMismatch, match=message):
        E.check_environments({"a": block}, session(block, windows={item: value}))
    between = [*session(block), record(3, "start", ["a", "b"], block, windows={item: value}),
               record(4, "end", ["a", "b", "c"], block, windows={item: value})]
    with pytest.raises(E.EnvironmentMismatch, match=message):
        E.check_environments({"a": block}, between)
    if value is None:
        with pytest.raises(E.EnvironmentMismatch, match=message):
            E.check_environments({"a": block}, [record(1, "start", [], block, windows={item: None})])


@pytest.mark.parametrize("item, value", [("plan", "q"), ("mode", "n"), ("source", "battery"), ("battery_saver", True),
                                         ("plan", None)])
def test_power_changes_are_flagged_but_do_not_refuse(block, item, value):
    out = E.check_environments({"a": block}, session(block, power={item: value}))
    assert out == {"timing_conditions_changed": True, "timing_conditions_changed_at_records": [2],
                   "other_differences": []}


def test_items_that_are_not_material(block):
    records = session(block, power={"battery_percent": 5}, windows={"edition": "Pro", "display_version": "27H1"})
    other = copy.deepcopy(block)
    other["numerical_environment"]["platform"] = "x"
    other["cpu"]["model_source"] = "x"
    other["pyarrow"].update(cpu_count=1, io_thread_count=1)
    out = E.check_environments({"a": block, "b": other}, records)
    assert out["timing_conditions_changed"] is False and out["timing_conditions_changed_at_records"] == []
    assert out["other_differences"] == ["PyArrow thread counts", "Windows edition or display version"]


# ------------------------------------------------------------------ records on disk
def test_records_are_written_once_in_order():
    with short_folder() as root:
        results = ResultsFolder(root / "r")
        with pytest.raises(StorageError, match="open the results folder"):
            E.write_record(results, "e", "start")
        with results:
            with pytest.raises(E.EnvironmentMismatch, match="does not follow"):
                E.write_record(results, "e", "end")
            for name in ("E", "a/b", ""):
                with pytest.raises(E.EnvironmentMismatch, match="invalid experiment ID"):
                    E.write_record(results, name, "start")
            paths = [E.write_record(results, "e", k) for k in ("start", "end", "start")]
            assert [p.name for p in paths] == ["0001_start.json", "0002_end.json", "0003_start.json"]
            folder = paths[0].parent
            assert folder == root / "r" / "aggregates" / "e" / "records"
            records = E.read_records(results, "e")
            assert [r["number"] for r in records] == [1, 2, 3] and records[0]["run_ids"] == []
            assert paths[0].read_bytes() == canonical_json_bytes(records[0])
            assert records[0]["environment"] == experiment_environment()
            results.rebuild_index()                                     # the index of M3h is not disturbed
            assert E.read_records(results, "other") == []
            good = paths[1].read_bytes()
            for bad in (b"{}\n", good.replace(b'"number": 2', b'"number": 5'), good + b" ", b"\xff",
                        json.dumps(records[1]).encode()):
                paths[1].write_bytes(bad)
                with pytest.raises(E.EnvironmentMismatch):
                    E.read_records(results, "e")
            paths[1].write_bytes(good)
            paths[1].rename(root / "moved")
            with pytest.raises(E.EnvironmentMismatch):
                E.read_records(results, "e")


# ------------------------------------------------------------------ Windows items
def test_windows_items_are_read_on_windows_only():
    w, p = E.windows_items(), E.power_items()
    assert set(w) == set(E.WINDOWS_ITEMS) and set(p) == set(E.POWER_ITEMS)
    if platform.system() != "Windows":
        assert set(w.values()) | set(p.values()) == {E.NOT_APPLICABLE}
        return
    assert re.fullmatch(r"\d+\.\d+\.\d+\.\d+", w["full_version"]) and w["full_version"].startswith(platform.version())
    dll = Path(os.environ["SystemRoot"]) / "System32" / "ucrtbase.dll"
    assert w["ucrtbase_sha256"] == sha256_bytes(dll.read_bytes()) and w["edition"]
    guid = r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"
    assert re.fullmatch(guid, p["plan"]) and (p["mode"] is None or re.fullmatch(guid, p["mode"]))
    assert p["source"] in ("ac", "battery") and type(p["battery_saver"]) is bool
    assert p["battery_percent"] is None or 0 <= p["battery_percent"] <= 100
    shown = subprocess.run(["powercfg", "/getactivescheme"], capture_output=True, text=True, errors="replace")
    assert p["plan"] in shown.stdout.lower()                            # the same plan as Windows' own tool reports


# ------------------------------------------------------------------ builder environment
def test_builder_environment_holds_what_can_influence_the_tables():
    b = E.builder_environment()
    assert b["python"]["version"] == platform.python_version() and b["python"]["float_info"]["mant_dig"] == 53
    assert set(b["python"]) == {"version", "implementation", "compiler", "optimize", "float_repr_style", "float_info"}
    assert set(b["os"]) == {"system", "release", "version", "full_version", "ucrtbase_sha256", "machine", "byteorder"}
    assert set(b["packages"]) == {"numpy", "scipy", "pandas", "pydantic", "pyyaml", "scikit-learn", "river", "pyarrow",
                                  "joblib", "threadpoolctl"} and b["cpu_model"]
    canonical_json_bytes(b)


def test_an_incomplete_builder_environment_is_refused(monkeypatch):
    monkeypatch.setattr(E, "windows_items", lambda: {**WINDOWS, "ucrtbase_sha256": None})
    with pytest.raises(E.EnvironmentMismatch, match="incomplete: ucrtbase_sha256"):
        E.builder_environment()


def test_builder_environment_ignores_locale_time_zone_and_hash_seed():
    source = Path(budget_adaptation.__file__).resolve().parents[1]
    code = ("from budget_adaptation.reporting.environment import builder_environment as b; import json; "
            "print(json.dumps(b(), sort_keys=True))")
    seen = set()
    for extra in ({}, {"TZ": "Asia/Tokyo", "PYTHONHASHSEED": "7", "LC_ALL": "C", "OMP_NUM_THREADS": "1"}):
        p = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True,
                           env={**os.environ, "PYTHONPATH": str(source), **extra})
        assert p.returncode == 0, p.stderr
        seen.add(p.stdout)
    assert len(seen) == 1 and json.loads(seen.pop()) == E.builder_environment()
