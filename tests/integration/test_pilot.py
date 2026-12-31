"""The pilot code on a small invented experiment (Phase 3 M3j): plan, execution, continuation, repeats, report tables.

Development seeds and a mini build with invented numbers; nothing here is a result.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

import pytest

from budget_adaptation.experiments import pilot as P
from budget_adaptation.experiments import storage
from budget_adaptation.experiments.config import load_phase3_config
from budget_adaptation.experiments.storage import RealSource, SyntheticSource
from budget_adaptation.models.forecaster import FittedModel
from budget_adaptation.persistence import runs as R
from budget_adaptation.reporting import environment as E
from budget_adaptation.reporting import generations as G
from budget_adaptation.reporting import summary as S
from budget_adaptation.streams import load_real_streams, synthetic_stream
from tests.fixtures.runs import contents, short_folder
from tests.fixtures.streams import SYMBOLS, small_synthetic
from tests.integration.test_drift_updates import loud
from tests.integration.test_model_updates import failing
from tests.integration.test_stored_runs import W, write_build

COMMIT = "e" * 40
CODE = {"commit": COMMIT, "branch": "b", "dirty": False}


def small(config):
    """The approved configuration with the small training window of the fixtures."""
    window = config.models.training_window.model_copy(update={"size": W})
    return config.model_copy(update={"models": config.models.model_copy(update={"training_window": window})})


CONFIG = small(load_phase3_config())
REAL = [("real", s) for s in SYMBOLS[:2]]
SYN = [("synthetic", "none", s) for s in (7, 8)]
RUNS = tuple(P.PlannedRun("real" if s[0] == "real" else "synthetic", s, f, 5, *c) for s in (*REAL, *SYN)
             for f in ("linear", "ridge") for c in P.policy_configurations(CONFIG))


@pytest.fixture(autouse=True)
def committed(monkeypatch):
    for module in (storage, P):
        monkeypatch.setattr(module, "git_state", lambda root: dict(CODE))


@pytest.fixture(scope="module")
def streams(tmp_path_factory):
    build = write_build(tmp_path_factory.mktemp("b") / "build")
    real = load_real_streams(build, SYMBOLS)
    out = {("real", s): (loud(real[s]), RealSource(build)) for s in SYMBOLS[:2]}
    for _, name, seed in SYN:
        source = small_synthetic(seed=seed, **{"segments.initial_pool": 120})
        out["synthetic", name, seed] = loud(synthetic_stream(source)), SyntheticSource(source)
    return out


@pytest.fixture
def results():
    with short_folder() as root, R.ResultsFolder(root / "r") as folder:
        yield folder


def go(results, streams, runs=RUNS, experiment_id="pilot", **k):
    return P.carry_out(results, CONFIG, streams, runs, experiment_id=experiment_id, **k)


def snapshot(results) -> dict[str, bytes | int]:
    """Every file of an open results folder with its bytes; for ``.lock`` of the folder itself its size and file time.

    The fixture holds the lock of the results folder during the whole test. Windows locks a byte of ``.lock`` against
    every other handle, this process included, so its bytes cannot be read then. Only this one path is treated
    differently; it is not left out, and any other file that cannot be read is an error. The file is always empty, so
    size and time describe it completely. That the lock itself works is tested separately below.
    """
    lock = results.root / R._LOCK
    results.require_lock()
    out: dict[str, bytes | int] = {
        p.relative_to(results.root).as_posix(): p.read_bytes()
        for p in sorted(results.root.rglob("*")) if p.is_file() and p != lock}
    state = lock.stat()
    assert state.st_size == 0
    return {**out, ".lock": state.st_mtime_ns}


def test_a_complete_experiment(results, streams):
    """Plan first, every run once, tables, repeats, report tables; a second call changes nothing."""
    said = []
    assert go(results, streams, say=said.append) == {"planned": 40, "completed": 40, "failed": 0}
    assert said[0] == "pilot: 40 runs planned, 0 stored, 40 to do" and len(said) == 41
    assert said[1] == "1/40 AAA linear D=5 p0_no_retraining -: completed"
    plan = P.read_plan(results, "pilot")
    stored = P.experiment_runs(results, "pilot")
    assert {r.id for r in plan.runs} == set(stored) and plan.commit == COMMIT
    for r in plan.runs:
        m = stored[r.id].manifest
        assert (m["config_sha256"], m["config_ref"], m["data"]) == (r.config_sha256, r.config_ref, r.data)
    assert [r["kind"] for r in E.read_records(results, "pilot")] == ["start", "end"]
    code = {"commit": COMMIT, "dirty": False}
    g, status = G.build_aggregates(results, plan, code=code)
    assert status == "created"
    before = snapshot(results)
    assert go(results, streams) == {"planned": 40, "completed": 40, "failed": 0}
    assert G.build_aggregates(results, plan, code=code) == (g, "reused") and snapshot(results) == before

    again = [r for r in RUNS if r.stream in (REAL[0], SYN[0])]
    assert go(results, streams, again, "pilot_repeat")["completed"] == 20
    assert P.compare_repeats(results, "pilot") == {"schema_version": 1, "experiment_id": "pilot", "n_repeated": 20,
                                                   "n_identical": 20, "different": []}
    assert G.build_aggregates(results, plan, code=code) == (g, "reused")   # the repeats are not part of the pilot

    text = S.pilot_tables(g)
    assert text == S.pilot_tables(G.read_aggregates(results, "pilot")) and g.id in text and COMMIT in text
    assert "| **all** |  | 40 | 40 | 0 |" in text and text.count("### Table ") == 5
    rows = g.rows("policy_comparison")
    assert text.count("| P3 with ADWIN |") == text.count("| P3 with Page–Hinkley |") == 2 * len(rows) // 5 + 1
    r = next(r for r in rows if (r["data_kind"], r["family"], r["policy"]) == ("real", "ridge", "p1_periodic"))
    line = next(x for x in text.split("\n") if x.startswith("| real | Ridge | 5 | P1 | 2 |"))
    assert f"{r['mae_model_mean']:.6f} ({r['mae_model_sd']:.6f})" in line and f"{r['rmse_vs_zero_mean']:.4f}" in line
    line = next(x for x in text.split("\n") if x.startswith("| real | Ridge | 5 | P1 | 2 / 2 |"))
    assert f"| {r['n_requests_sum']} | {r['n_blocked_W_NO_NEW_LABELS_sum']} | {r['n_attempts_sum']} |" in line
    assert "| P0 | 8 | 8 | 8 |" in text and "policy_dependent" not in text
    out = results.root.parent / "t.md"
    assert S.main([str(results.root), "pilot", "--generation", g.id, "--output", str(out)]) == 0
    assert out.read_bytes() == text.encode()
    with pytest.raises(FileExistsError):
        S.main([str(results.root), "pilot", "--output", str(out)])


def test_every_column_of_the_report_shows_its_own_value():
    """Every value is a different number, so a wrong column is visible."""
    key = {"data_kind": "synthetic", "scenario": "none", "family": "ridge", "delay": 5, "policy": "p3_drift_detector",
           "detector": "adwin"}
    metrics = ("mae_model", "rmse_model", "mae_vs_zero", "rmse_vs_zero")
    names = [f"{n}_{part}" for n in metrics for part in ("mean", "sd")]
    row = {**key, **{n: k / 8 for k, n in enumerate(names, 1)}, "mae_vs_zero_n": 4}
    assert S._errors([row]).split("\n")[2] == (
        "| synthetic, none | Ridge | 5 | P3 with ADWIN | 4 | 0.125000 (0.250000) | 0.375000 (0.500000) | "
        "0.6250 (0.7500) | 0.8750 (1.0000) |")
    counts = ["n_runs_used", "n_runs_expected", "n_requests_sum", "n_blocked_W_NO_NEW_LABELS_sum", "n_attempts_sum",
              "n_failed_sum", "n_deployed_sum"]
    row = {**key, **{n: k for k, n in enumerate(counts, 11)}, "charged_s_mean_per_run": 0.5}
    assert S._updates([row]).split("\n")[2] == (
        "| synthetic, none | Ridge | 5 | P3 with ADWIN | 11 / 12 | 13 | 14 | 15 | 16 | 17 | 0.500 |")
    runs = [{**key, "status": "completed", "n_deployed": d, "n_requests": r, "run_wall_s": w}
            for d, r, w in ((0, 0, 60.0), (0, 2, 90.0), (3, 4, 30.0))]
    assert "| P3 with ADWIN | 3 | 2 | 1 |" in S._without_deployment([*runs, {**key, "status": "failed"}])
    assert S._costs(runs).split("\n")[2] == "| synthetic | Ridge | 3 | 30.00 | 60.00 | 90.00 | 3.0 |"


# ------------------------------------------------------------------ the lock during and after a pilot
ENTER = """
import sys
from budget_adaptation.persistence.runs import ResultsFolder, StorageError
try:
    with ResultsFolder(sys.argv[1]):
        print("entered")
except StorageError as e:
    print(e)
"""


def enter(root) -> str:
    """What a second process gets when it opens the results folder."""
    source = Path(P.__file__).resolve().parents[2]
    p = subprocess.run([sys.executable, "-B", "-c", ENTER, str(root)], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(source)})
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


def test_the_lock_is_held_during_a_pilot_and_released_after_it(streams, monkeypatch):
    """``snapshot`` does not read ``.lock``; this test shows that nothing is hidden by that."""
    seen, original = [], P.run_and_store
    with short_folder() as root:
        folder = root / "r"
        refused = f"another process writes to {folder}"

        def watched(*a, **k):
            seen.append(enter(folder))
            return original(*a, **k)
        with R.ResultsFolder(folder) as results:
            monkeypatch.setattr(P, "run_and_store", watched)
            go(results, streams, RUNS[:2])
            monkeypatch.setattr(P, "run_and_store", original)
            seen.append(enter(folder))                      # still held after the runs, until the folder is closed
            held = snapshot(results)
        assert seen == [refused] * 3 and enter(folder) == "entered"
        after = contents(folder)                            # released: every file is readable, .lock included
        assert after.pop(".lock") == b"" and held.pop(".lock") == (folder / ".lock").stat().st_mtime_ns
        assert after == held


def test_the_lock_is_released_after_an_interruption(streams, monkeypatch):
    def stop(*a, **k):
        raise Stop
    monkeypatch.setattr(P, "run_and_store", stop)
    with short_folder() as root:
        with pytest.raises(Stop), R.ResultsFolder(root / "r") as results:
            go(results, streams, RUNS[:5])
        assert enter(root / "r") == "entered" and contents(root / "r")[".lock"] == b""


def test_the_snapshot_treats_only_the_lock_of_the_folder_differently(results):
    (results.root / "x").mkdir()
    other = results.root / "x" / ".lock"
    other.write_bytes(b"1")
    assert snapshot(results) == {"x/.lock": b"1", ".lock": (results.root / ".lock").stat().st_mtime_ns}
    before = snapshot(results)
    other.write_bytes(b"2")
    assert snapshot(results) != before                      # content, a new file and the lock file are all noticed
    other.write_bytes(b"1")
    (results.root / "new").write_bytes(b"")
    assert snapshot(results) != before
    (results.root / "new").unlink()
    assert snapshot(results) == before
    os.utime(results.root / ".lock", ns=(0, 0))
    assert snapshot(results) != before
    if os.name == "nt":                                     # Windows: exactly this lock, and no blanket exception
        with pytest.raises(PermissionError):
            (results.root / ".lock").read_bytes()
        with other.open("ab") as f:
            f.seek(0)
            R._lock(f.fileno())
            try:
                with pytest.raises(PermissionError):
                    snapshot(results)
            finally:
                f.seek(0)
                R._unlock(f.fileno())


class Stop(BaseException):
    """The process ends here."""


def test_an_interrupted_pilot_is_continued(results, streams, monkeypatch):
    runs, count, original = RUNS[:5], [], P.run_and_store

    def stopping(*a, **k):
        if len(count) == 2:
            raise Stop
        count.append(1)
        return original(*a, **k)
    monkeypatch.setattr(P, "run_and_store", stopping)
    with pytest.raises(Stop):
        go(results, streams, runs)
    kept = snapshot(results)
    assert len(P.experiment_runs(results, "pilot")) == 2
    monkeypatch.setattr(P, "run_and_store", original)
    said = []
    assert go(results, streams, runs, say=said.append)["completed"] == 5
    assert said[0] == "pilot: 5 runs planned, 2 stored, 3 to do" and said[1].startswith("3/5 ")
    now = snapshot(results)
    assert {k: now[k] for k in kept} == kept
    assert [r["kind"] for r in E.read_records(results, "pilot")] == ["start", "start", "end"]
    g, _ = G.build_aggregates(results, P.read_plan(results, "pilot"), code={"commit": COMMIT, "dirty": False})
    assert g.manifest["content"]["n_runs"] == {"expected": 5, "completed": 5, "failed": 0}


def test_a_failed_run_is_kept_and_not_repeated(results, streams):
    runs, said, count = RUNS[:5], [], {"planned": 5, "completed": 4, "failed": 1}
    with pytest.MonkeyPatch.context() as mp:
        failing(mp, 1)                                      # the first fit of the first run
        assert go(results, streams, runs, say=said.append) == count
    assert [x.split(": ")[-1] for x in said[1:]] == ["failed"] + ["completed"] * 4
    before = snapshot(results)
    assert go(results, streams, runs) == count and snapshot(results) == before
    g, _ = G.build_aggregates(results, P.read_plan(results, "pilot"), code={"commit": COMMIT, "dirty": False})
    text = S.pilot_tables(g)
    assert "| **all** |  | 5 | 4 | 1 |" in text and "| – (–) |" in text and "| 0 / 1 |" in text


def test_an_error_outside_a_run_stops_the_pilot(results, streams, monkeypatch):
    def broken(*a, **k):
        raise P.RunError("not stored", stream_id="s", delay=0, policy="p", session=None, step="x")
    monkeypatch.setattr(P, "run_and_store", broken)
    with pytest.raises(P.RunError, match="not stored"):
        go(results, streams, RUNS[:5])
    assert P.experiment_runs(results, "pilot") == {}


def test_another_plan_or_state_is_refused(results, streams, monkeypatch):
    runs = RUNS[:5]
    monkeypatch.setattr(P, "git_state", lambda root: {**CODE, "dirty": True})
    with pytest.raises(P.PilotError, match="not clean"):
        go(results, streams, runs)
    assert not (results.root / "aggregates").exists()
    monkeypatch.setattr(P, "git_state", lambda root: dict(CODE))
    go(results, streams, runs)
    before = snapshot(results)
    with pytest.raises(P.PilotError, match="another plan"):
        go(results, streams, RUNS[:10])
    monkeypatch.setattr(P, "git_state", lambda root: {**CODE, "commit": "d" * 40})
    with pytest.raises(P.PilotError, match="another plan"):
        go(results, streams, runs)
    assert snapshot(results) == before
    (results.root / "aggregates" / "pilot" / P.PLAN).unlink()
    monkeypatch.setattr(P, "git_state", lambda root: dict(CODE))
    with pytest.raises(P.PilotError, match="has runs but no plan"):
        go(results, streams, runs)


def test_a_repetition_with_another_result_is_listed(results, streams, monkeypatch):
    """Also a difference in the last bit of a forecast (A-49)."""
    runs, predict = RUNS[:5], FittedModel.predict
    go(results, streams, runs)
    monkeypatch.setattr(FittedModel, "predict", lambda self, x: math.nextafter(predict(self, x), 1.0))
    go(results, streams, runs, "pilot_repeat")
    out = P.compare_repeats(results, "pilot")
    assert (out["n_repeated"], out["n_identical"], len(out["different"])) == (5, 0, 5)
    assert all("predictions.parquet" in d["items"] for d in out["different"])
    with pytest.raises(P.PilotError, match="do not belong"):
        P.compare_repeats(results, "other")


def test_real_streams_need_the_build_of_record(tmp_path):
    with pytest.raises(P.PilotError, match="approved is build-20261219T135331Z-b39f2445"):
        P.load_streams(CONFIG, write_build(tmp_path / "build"), [P.PlannedRun("real", ("real", "INFY"), "ridge", 0,
                                                                              "p0_no_retraining", None)])


def test_runs_of_one_stock_are_loaded_from_a_build_with_all_stocks(tmp_path):
    """The repeats use one stock only, but the reader of the build needs the names of all its stocks."""
    build = write_build(tmp_path / "build")
    real = CONFIG.pilot.real.model_copy(update={"stocks": tuple(SYMBOLS), "build_id": "build-test"})
    config = CONFIG.model_copy(update={"pilot": CONFIG.pilot.model_copy(update={"real": real})})
    every = load_real_streams(build, SYMBOLS)
    for symbol in SYMBOLS:
        run = P.PlannedRun("real", ("real", symbol), "ridge", 0, "p0_no_retraining", None)
        stream, source = P.load_streams(config, build, [run])["real", symbol]
        assert stream.stream_id == f"real_{symbol}" and source == RealSource(build)
        assert repr(stream) == repr(every[symbol]) and stream._X.tobytes() == every[symbol]._X.tobytes()


def test_synthetic_streams_have_the_configured_drift(monkeypatch):
    """The generator gets seed, scenario and segment; the test uses development seed 9 and replaces the generation."""
    asked = []
    monkeypatch.setattr(P, "generate", lambda cfg: asked.append(cfg) or small_synthetic(seed=9))
    P.load_streams(CONFIG, "none", [P.PlannedRun("synthetic", ("synthetic", "concept_abrupt_medium", 9), "ridge", 0,
                                                 "p0_no_retraining", None)])
    (cfg,), d = asked, asked[0].drift
    assert (cfg.seed, d.mechanism, d.pattern, d.severity, d.placement.segment) == (9, "concept", "abrupt", "medium",
                                                                                  "validation")


def test_the_command_carries_out_pilot_tables_and_repeats(streams, monkeypatch, capsys):
    """The command line on a replaced small plan."""
    runs = RUNS[:10]
    monkeypatch.setattr(P, "load_phase3_config", lambda: CONFIG)
    monkeypatch.setattr(P, "pilot_runs", lambda config: runs)
    monkeypatch.setattr(P, "repeated_runs", lambda config: runs[:5])
    monkeypatch.setattr(P, "load_streams", lambda config, build, chosen: streams)
    with short_folder() as root:
        args = ["--build", "b", "--results", str(root / "r")]
        with pytest.raises(P.PilotError, match="not complete"):
            P.main(["repeat", *args])
        assert P.main(["run", *args]) == 0
        out = capsys.readouterr().out
        assert 'PILOT-COUNTS {"planned": 10, "completed": 10, "failed": 0}' in out and out.rstrip().endswith("created")
        assert P.main(["run", *args]) == 0 and capsys.readouterr().out.rstrip().endswith("reused")
        assert P.main(["repeat", *args]) == 0
        line = next(x for x in capsys.readouterr().out.split("\n") if x.startswith("PILOT-REPEATS "))
        assert json.loads(line.removeprefix("PILOT-REPEATS "))["n_identical"] == 5
        assert {p.name for p in (root / "r" / "aggregates").iterdir()} == {"phase3_pilot", "phase3_pilot_repeat"}
        monkeypatch.setattr(P, "compare_repeats", lambda *a: {"different": [1]})
        assert P.main(["repeat", *args]) == 1               # a difference is an exit code of its own


def test_progress_names_no_metric(results, streams):
    said = []
    go(results, streams, RUNS[:5], say=said.append)
    assert all(x.count(":") == 1 and x.endswith(": completed") for x in said[1:]) and "." not in "".join(said)
