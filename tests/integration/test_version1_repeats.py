"""The repeats of Version 1: a sample of complete experiments (A-124). Short made-up streams and stand-in keys; nothing here is a result."""
import itertools
import shutil
import subprocess
import sys

import pytest

from budget_adaptation.experiments.phase4_storage import run_and_store_enforced
from budget_adaptation.experiments.pilot import PLAN
from budget_adaptation.persistence import runs as R
from budget_adaptation.persistence.runs import ResultsFolder
from budget_adaptation.reporting.aggregates import AggregateError, ExpectedMatrix, ExpectedRun
from budget_adaptation.reporting.environment import experiment_folder
from budget_adaptation.utils.paths import repo_root
from budget_adaptation.version1 import driver as D
from budget_adaptation.version1 import plan as P
from tests.fixtures.phase4 import arguments, make_stream, scripted
from tests.fixtures.runs import contents, enter, short_folder, snapshot

sys.path.insert(0, str(repo_root() / "scripts"))
import version1_repeats as S  # noqa: E402

CONFIG = P.load_v1_config()
FIRST, FIXED = "a" * 40, "b" * 40                           # commit of the experiments, commit of the repeats
VERSION = "0"
INCOMPLETE = "not every stream has every policy configuration"


# ------------------------------------------------------------------ the 24 runs that are really drawn
def planned(run: P.V1Run) -> ExpectedRun:
    """The planned run with stand-in hashes: only the key matters for the grouping."""
    real = run.stream[0] == P.REAL
    policy, _, detector = run.configuration.partition("p3_")
    key = {"stream_id": "_".join(map(str, run.stream)), "data_kind": run.stream[0], "scenario": None if real else run.stream[1],
           "generation_seed": None if real else run.stream[2], "family": run.family, "policy": "p3_drift_detector" if detector else policy,
           "detector": detector or None, "delay": run.delay, "profile": run.budget, "model_seed": 42}
    return ExpectedRun(key, "0" * 64, "x", {})


def drawn():
    with short_folder() as root, ResultsFolder(root / "r") as r:
        D._write(D.decision_folder(r) / D.GATE_FILE, {"passed": True, "correctness_ok": True})
        return D.by_name(CONFIG, D.freeze(r, CONFIG)["repeats"])


def test_the_24_drawn_repeats_are_no_complete_experiment_but_their_parts_are():
    """The failure of 2 January 2027: the draw takes single runs, so the rule for complete experiments cannot hold for it."""
    runs = drawn()
    with pytest.raises(AggregateError, match=INCOMPLETE):
        ExpectedMatrix(D.REPEATS, FIXED, VERSION, tuple(map(planned, runs)))
    for part in {r.part for r in runs}:                     # raises if a group of the experiment itself were incomplete
        assert len(ExpectedMatrix("x", FIRST, VERSION, tuple(map(planned, P.planned_runs(CONFIG, part)))).runs) == P.PART[part].size
    sample = S.RepeatSample(D.REPEATS, FIXED, VERSION, tuple(map(planned, runs)))
    assert {r.id for r in sample.runs} == {planned(r).id for r in runs} and len(sample.runs) == 24
    failing = [r for r in runs if (r.stream[0], r.family, r.delay, r.budget) == (P.REAL, "gradient_boosting", 0, "moderate")]
    assert {(r.stream[1], r.configuration) for r in failing} == {
        ("RELIANCE", "p2_error_threshold"), ("BHARTIARTL", "p2_error_threshold"), ("BHARTIARTL", "p1_periodic")}


def test_the_rule_for_complete_experiments_still_holds_everywhere_else():
    runs = [planned(r) for r in P.planned_runs(CONFIG, "x1_moderate")]
    with pytest.raises(AggregateError, match=INCOMPLETE):
        ExpectedMatrix("x", FIRST, VERSION, tuple(runs[1:]))


def test_the_other_rules_of_a_plan_hold_for_the_sample():
    a, b = map(planned, drawn()[:2])
    with pytest.raises(AggregateError, match="twice"):
        S.RepeatSample(D.REPEATS, FIXED, VERSION, (a, a, b))
    with pytest.raises(AggregateError, match="empty"):
        S.RepeatSample(D.REPEATS, FIXED, VERSION, ())
    with pytest.raises(AggregateError, match="exactly P3 has a detector"):
        S.RepeatSample(D.REPEATS, FIXED, VERSION, (ExpectedRun(a.key | {"detector": "adwin"}, a.config_sha256, "x", {}),))


# ------------------------------------------------------------------ the whole step, with stored runs
STREAMS = {(P.SYNTHETIC, "none", 1000 + i): make_stream(7 + i) for i in range(2)}
RUNS = [P.V1Run("x2_core", s, "ridge", 0, "moderate", p) for s, p in itertools.product(STREAMS, ("p1_periodic", "p2_error_threshold"))]
SAMPLE = [RUNS[0], RUNS[3]]                                 # P1 of one stream and P2 of the other: an incomplete group


class Case:
    def __init__(self, results, monkeypatch):
        self.results, self.fits, self.commit = results, 0, FIRST
        code = lambda root: {"commit": self.commit, "dirty": False, "changed_entries": 0}  # noqa: E731
        for module in ("version1.driver", "experiments.phase4_storage"):
            monkeypatch.setattr(f"budget_adaptation.{module}.git_state", code)
        monkeypatch.setattr(S, "git_state", code)
        monkeypatch.setattr(D, "settings", self.settings)
        monkeypatch.setattr(D, "_session_record", lambda *a: None)
        monkeypatch.setattr(P, "planned_runs", lambda config, part: RUNS if part == "x2_core" else [])
        monkeypatch.setattr(D, "run_and_store_enforced", self.store)
        D._write(D.decision_folder(results) / D.SET_FILE, {
            "schema_version": 1, "commit": FIRST, "n_runs": 4, "parts": {"x2_core": {"runs": 4, "essential": True}},
            "repeats": [r.name for r in SAMPLE], "replays": []})
        D.carry_out(results, CONFIG, {}, {}, RUNS, experiment="v1_x2_core", say=lambda t: None)
        self.commit, self.fits = FIXED, 0                   # the correction is a later commit

    def settings(self, config, streams, calibrations, run):
        a = arguments(STREAMS[run.stream], name=run.configuration)
        return {k: v for k, v in a.items() if k != "experiment_id"}

    def store(self, results, *, make_worker, **k):
        self.fits += 1
        return run_and_store_enforced(results, make_worker=scripted(), **k)

    def repeats(self):
        return S.repeats(self.results, CONFIG, {}, {}, say=lambda t: None)

    def first(self, n=0):
        return self.results.root / D.runs_of(self.results.root, "v1_x2_core")[n].run_id


@pytest.fixture
def case(monkeypatch):
    with short_folder() as root, ResultsFolder(root / "r") as r:
        yield Case(r, monkeypatch)


def nothing_was_written(case):
    return not experiment_folder(case.results, D.REPEATS).exists() and not D.runs_of(case.results.root, D.REPEATS) and case.fits == 0


def test_repeats_of_an_incomplete_sample_run_and_change_nothing_else(case):
    before = contents(case.results.root / "aggregates" / "v1_x2_core") | contents(case.first()) | contents(D.decision_folder(case.results))
    out = case.repeats()
    assert (out["planned"], out["completed"], out["failed"], out["n_compared"], out["n_same_decisions"]) == (2, 2, 0, 2, 2)
    assert case.fits == 2 and out["commit_first_runs"] == FIRST and out["commit_repeats"] == FIXED
    assert {r.manifest["code"]["commit"] for r in D.runs_of(case.results.root, D.REPEATS)} == {FIXED}
    assert before == contents(case.results.root / "aggregates" / "v1_x2_core") | contents(case.first()) | contents(D.decision_folder(case.results))


def test_an_interrupted_step_continues_without_a_second_copy(case):
    with S.sample_plan():
        done = D.carry_out(case.results, CONFIG, {}, {}, SAMPLE, experiment=D.REPEATS, say=lambda t: None, limit=1)
    assert (done["planned"], done["completed"]) == (2, 1)
    assert case.repeats()["n_compared"] == 2 and case.fits == 2
    assert case.repeats()["n_compared"] == 2 and case.fits == 2 and len(D.runs_of(case.results.root, D.REPEATS)) == 2


def test_a_missing_policy_in_the_experiment_is_refused_and_named(case):
    """Genuinely missing: also when the missing run is not one of those drawn."""
    for n, r in enumerate(D.runs_of(case.results.root, "v1_x2_core")):
        if (r.manifest["key"]["policy"], r.manifest["key"]["generation_seed"]) == ("p2_error_threshold", 7):
            shutil.move(case.first(n), case.results.root.parent / "elsewhere")
            break
    with pytest.raises(D.DriverError, match="x2_core: 1 of 4 planned runs not stored.*p2_error_threshold"):
        case.repeats()
    assert nothing_was_written(case)


def test_an_incomplete_plan_of_the_experiment_is_refused(case):
    path = experiment_folder(case.results, "v1_x2_core") / PLAN
    plan = D._read(path)
    path.unlink()
    D._write(path, plan | {"runs": plan["runs"][1:]})
    with pytest.raises(AggregateError, match=INCOMPLETE):
        case.repeats()
    assert nothing_was_written(case)


def test_a_plan_of_another_commit_or_size_is_refused(case):
    path = D.decision_folder(case.results) / D.SET_FILE
    frozen = D._read(path)
    for change, message in (({"commit": "c" * 40}, "another commit"), ({"parts": {"x2_core": {"runs": 5, "essential": True}}}, "5 runs")):
        path.unlink()
        D._write(path, frozen | change)
        with pytest.raises(D.DriverError, match=message):
            case.repeats()
    assert nothing_was_written(case)


def test_a_repeat_with_another_budget_than_the_first_run_is_refused(case, monkeypatch):
    def other(config, streams, calibrations, run):
        a = arguments(STREAMS[run.stream], name=run.configuration, tau=2.0)
        return {k: v for k, v in a.items() if k != "experiment_id"}
    monkeypatch.setattr(D, "settings", other)
    with pytest.raises(D.DriverError, match="not the planned first run"):
        case.repeats()
    assert nothing_was_written(case)


def test_the_command_of_the_package_still_refuses_the_sample_and_writes_nothing(case):
    """The package is unchanged, so that the stored calibrations stay valid. Its own 'repeats' stops before the first file."""
    with pytest.raises(AggregateError, match=INCOMPLETE):
        D.repeats(case.results, CONFIG, {}, {}, say=lambda t: None)
    assert nothing_was_written(case)


# ------------------------------------------------------------------ the read-only check before and after
def check(case, *more, total=4):
    x = subprocess.run([sys.executable, str(repo_root() / "scripts" / "version1_resume_check.py"), str(case.results.root), "--total", str(total),
                        *map(str, more)], capture_output=True, text=True)
    assert not x.stderr, x.stderr
    return x.returncode, x.stdout


def test_the_check_before_and_after_the_repeats(case, tmp_path):
    before = snapshot(case.results)                         # the folder is open: every file, and size and time of the held .lock
    assert ".lock" in before and sum(n.endswith("/manifest.json") for n in before) == 4
    code, text = check(case, "--snapshot", tmp_path / "s.json")
    assert code == 0 and "0 problems" in text and "stored    4" in text and snapshot(case.results) == before
    first = case.repeats()
    after, new = snapshot(case.results), {r.run_id for r in D.runs_of(case.results.root, D.REPEATS)}
    assert {n: after.get(n) for n in before} == before and first["completed"] == len(new) == 2
    assert all(n.split("/")[0] in new or n.startswith(f"aggregates/{D.REPEATS}/") for n in after.keys() - before.keys())
    code, text = check(case, "--against", tmp_path / "s.json")
    assert code == 0 and "changed or missing now: 0" in text and "'repeat runs': 2" in text
    code, text = check(case)                                # as a check before the repeats, remains are a problem
    assert code == 1 and "remains" in text
    (D.decision_folder(case.results) / D.SET_FILE).write_bytes((D.decision_folder(case.results) / D.SET_FILE).read_bytes() + b"\n")
    assert "changed since the snapshot: aggregates/version1/execution_set.json" in check(case, "--against", tmp_path / "s.json")[1]


def test_the_check_notices_a_missing_and_a_damaged_run(case, tmp_path):
    assert check(case, total=5)[0] == 1
    moved = case.first(3)
    shutil.move(moved, case.results.root.parent / "elsewhere")
    code, text = check(case, "--snapshot", tmp_path / "s.json")
    assert code == 1 and "missing 1" in text and "configurations missing" in text and not (tmp_path / "s.json").exists()
    shutil.move(case.results.root.parent / "elsewhere", moved)
    assert check(case)[0] == 0
    path = case.first() / "metrics.json"
    path.write_bytes(path.read_bytes() + b" ")
    assert "damaged" in check(case)[1]


# ------------------------------------------------------------------ the lock, apart from the contents
def refused(case):
    return f"another process writes to {case.results.root}"


def test_the_lock_is_held_during_the_repeats_and_released_after_them(monkeypatch):
    seen = []
    with short_folder() as root:
        with ResultsFolder(root / "r") as results:
            case = Case(results, monkeypatch)
            store = D.run_and_store_enforced

            def watched(*a, **k):
                seen.append(enter(results.root))
                return store(*a, **k)
            monkeypatch.setattr(D, "run_and_store_enforced", watched)
            case.repeats()
            seen.append(enter(results.root))                # still held after the repeats, until the folder is closed
            held = snapshot(results)
        assert seen == [refused(case)] * 3 and enter(results.root) == "entered"
        after = contents(results.root)                      # released: every file is readable, .lock included
        assert after.pop(".lock") == b"" and held.pop(".lock") == (results.root / ".lock").stat().st_mtime_ns and after == held


def test_the_lock_is_released_after_refused_repeats(monkeypatch):
    with short_folder() as root:
        with pytest.raises(D.DriverError, match="not stored"), ResultsFolder(root / "r") as results:
            case = Case(results, monkeypatch)
            shutil.move(case.first(), root / "elsewhere")
            case.repeats()
        assert enter(root / "r") == "entered" and contents(root / "r")[".lock"] == b""


def test_a_held_lock_cannot_be_read_on_any_system_and_nothing_else_is_excused(case):
    """The failure of 2 January 2027 on Windows: ``contents`` of an open results folder. Linux alone would have allowed it."""
    with pytest.raises(PermissionError) as e:
        contents(case.results.root)
    assert e.value.errno == 13 and (e.value.filename is None or e.value.filename.endswith(".lock"))
    before = snapshot(case.results)
    other = case.first() / ".lock"                          # any other held file is an error also for the snapshot
    with other.open("ab") as f:
        f.seek(0)
        R._lock(f.fileno())
        try:
            with pytest.raises(PermissionError):
                snapshot(case.results)
        finally:
            f.seek(0)
            R._unlock(f.fileno())
    assert snapshot(case.results) != before                 # the new file is noticed
    other.unlink()
    assert snapshot(case.results) == before
