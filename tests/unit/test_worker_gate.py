"""The M4b gate itself: it never waits forever, leaves no process behind and recognises every breach of A-111 (J4)."""
from __future__ import annotations

import importlib.util
import json
import multiprocessing
import sys
import textwrap
import time
from pathlib import Path

import pytest

from budget_adaptation.budget import worker as w
from budget_adaptation.persistence.runs import ResultsFolder, StorageError
from budget_adaptation.utils.paths import is_onedrive_path

REPO = Path(w.__file__).resolve().parents[3]
SCRIPT = REPO / "scripts" / "phase4_worker_gate.py"
_spec = importlib.util.spec_from_file_location("phase4_worker_gate", SCRIPT)
gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gate)

PARENT = """
    import importlib.util, os, subprocess, sys, time
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("phase4_worker_gate", {script!r})
    gate = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gate)
    if __name__ == "__main__":
        folder, journal = Path({folder!r}), Path({journal!r})
        {body}
"""


@pytest.fixture
def trial(tmp_path):
    """Runs one orphan trial with a parent of the test's own."""
    watches = []

    def run(body: str, state="idle", **options) -> dict:
        folder, journal = tmp_path / "trial", tmp_path / "journal.jsonl"
        script = tmp_path / "parent.py"
        script.write_text(textwrap.dedent(PARENT).format(script=str(SCRIPT), folder=str(folder), journal=str(journal),
                                                         body=body), encoding="utf-8")
        real = gate.Watch

        class Recorded(real):                               # a second view, to ask after the trial has closed its own
            def __init__(self, pid):
                super().__init__(pid)
                watches.append(real(pid))
        gate.Watch = Recorded
        try:
            result = gate.orphan_trial(state, folder, journal, options.pop("fit_s", 20.0),
                                       command=[sys.executable, "-B", str(script)], **options)
        finally:
            gate.Watch = real
        json.dumps(result)                                  # it can be stored
        assert all(x.gone() for x in watches), "a process of the trial is still running"
        with ResultsFolder(folder / "results"):             # and nobody holds the lock
            pass
        return {**result, "processes": len(watches)}
    yield run
    for x in watches:
        x.end()
        x.close()


def orphan(state="idle", fault=None) -> str:
    return f"gate.parent_process({state!r}, folder, journal, {fault!r})"


# ---------------------------------------------------------------------------------------------- what J4 permits
def test_worker_may_finish_its_current_fit(trial):
    r = trial(orphan("fitting"), "fitting")
    assert (r["faults"], r["behaviour"], r["forced_cleanup"]) == ([], "finished_its_current_fit", [])
    assert r["executed"] and r["observed_state"] == "fitting" and r["stopped"]
    assert r["jobs"] == 2 and r["writes"] == [] and r["lived_s"] > 0.3        # the warm-up and the fit that was running


def test_idle_worker_ends_at_once(trial):
    r = trial(orphan())
    assert (r["faults"], r["behaviour"], r["forced_cleanup"], r["jobs"]) == ([], "ended_without_another_fit", [], 1)


# ---------------------------------------------------------------------------------------------- what J4 forbids
@pytest.mark.parametrize("state", ["idle", "fitting"])
def test_worker_that_refuses_to_exit_is_a_fault_and_is_ended(trial, state):
    r = trial(orphan(state, "stays"), state, wait_s=3.0 if state == "idle" else 40.0)
    assert r["faults"] == ["refused_to_exit"] and r["behaviour"] == "fault"
    assert r["executed"] and r["stopped"]                   # it was carried out, and it failed
    (forced,) = r["forced_cleanup"]
    assert forced["confirmed"] is True and forced["pid"] > 0


@pytest.mark.parametrize("fault, expected", [("another_job", {"accepted_another_job"}), ("writes_result", {"wrote_files"}),
                                             ("saves_candidate", {"wrote_files", "persisted_candidate"})])
def test_forbidden_act_after_the_parents_end_is_recognised(trial, fault, expected):
    r = trial(orphan(fault=fault))
    assert set(r["faults"]) == expected and r["forced_cleanup"] == [] and r["executed"]


def test_worker_that_outlives_its_step_is_a_fault(trial, monkeypatch):
    monkeypatch.setattr(gate, "orphan_limit_s", lambda state, fit_s: 0.0)
    assert trial(orphan())["faults"] == ["outlived_its_step"]


# ---------------------------------------------------------------------------------------------- handshake
@pytest.mark.parametrize("body, processes, reason", [
    ("time.sleep(600)", 0, "no line 'parent' within"),
    ("sys.exit(3)", 0, "ended with code 3|got None"),
    ("print('hello', flush=True); time.sleep(600)", 0, "expected a line 'parent'"),
    ("print('parent x7', flush=True); time.sleep(600)", 0, "no process number"),
    ("print('parent', os.getpid(), flush=True); time.sleep(600)", 1, "no line 'worker' within"),
    ("print('parent', os.getpid(), flush=True); os._exit(4)", None, "ended with code 4|got None|cannot be opened|No such"),
])
def test_bad_handshake_fails_in_time_and_leaves_nothing(trial, body, processes, reason):
    begin = time.perf_counter()
    r = trial(body, handshake_s=20.0 if "exit" in body else 8.0)
    assert (r["executed"], r["behaviour"], r["stopped"]) == (False, "not_executed", True)
    assert r["faults"] == ["handshake_failed"] and any(x in r["detail"] for x in reason.split("|")), r["detail"]
    assert processes is None or r["processes"] == processes
    assert time.perf_counter() - begin < 40


def test_exit_of_the_parent_is_noticed_although_its_pipe_stays_open(trial):
    """Another process that holds the pipe must not hide that the parent has ended."""
    helper = "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(12)'], stdout=sys.stdout); os._exit(3)"
    r = trial(helper, handshake_s=60.0)
    assert r["faults"] == ["handshake_failed"] and "the parent ended with code 3" in r["detail"]


@pytest.mark.parametrize("fault", [None, "stays"])
def test_parent_that_never_reaches_its_state_is_ended_with_its_worker(trial, fault):
    """It holds the results lock and has a worker, perhaps one that would stay. Both must be gone afterwards, and the lock free."""
    body = "gate.threading.Thread.start = lambda self: None; " + orphan("fitting", fault)
    r = trial(body, "fitting", handshake_s=20.0, fit_s=0.0)
    assert r["faults"] == ["handshake_failed"] and "no line 'state'" in r["detail"] and r["processes"] == 2
    assert all(f["confirmed"] for f in r["forced_cleanup"]) and (fault is None or len(r["forced_cleanup"]) == 1)


def test_claimed_state_must_be_shown_by_the_journal(trial):
    """The parent says "fitting", but its worker is idle."""
    body = ("import builtins; real = print; builtins.print = lambda *a, **k: "
            "real(*('fitting' if x == 'idle' else x for x in a), **k); ") + orphan("idle")
    r = trial(body, "fitting")
    assert (r["executed"], r["faults"], r["observed_state"]) == (False, ["state_not_exercised"], "idle")


def test_announced_worker_must_be_the_one_of_the_journal(trial):
    """The parent names another process as its worker. That process is ended, and the trial shows nothing."""
    body = ("import builtins; real = print; other = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)']); "
            "builtins.print = lambda *a, **k: real(*((a[0], other.pid) if a[0] == 'worker' else a), **k); ") + orphan("idle")
    r = trial(body, wait_s=3.0)
    assert r["executed"] is False and "worker_not_confirmed" in r["faults"] and r["worker_pid"] in [f["pid"] for f in r["forced_cleanup"]]


def test_state_from_the_journal():
    def e(event, at_s, **values):
        return {"event": event, "at_s": at_s, **values}
    warm = [e("started", 0), e("sent", 1), e("job", 2), e("job_ended", 4.1, fit_end_s=4.0)]
    idle = [*warm, e("sent", 4.2)]
    second = [*idle, e("job", 5), e("job_ended", 8.5, fit_end_s=8.0), e("parent_lost", 8.6)]
    for events, killed, state in [([], 1, "starting"), (warm, 1.5, "starting"), (warm, 3, "warm_up"), (idle, 4.5, "idle"),
                                  (second, 6, "fitting"), (second, 8.2, "sending"), (second[:-2], 6, "fitting")]:
        assert gate.observed_state(events, killed) == state, (killed, state)


# ---------------------------------------------------------------------------------------------- where the trials run (A-03)
def outcome(state, **changes) -> dict:
    return {"state": state, "executed": True, "faults": [], "detail": None, "behaviour": "x", "forced_cleanup": [],
            "stopped": True, "lived_s": 0.1, **changes}


@pytest.fixture
def orphan_gate(tmp_path, monkeypatch):
    """A gate whose output is in a OneDrive folder, as on the official laptop, and whose working area the test can find."""
    out, areas, real = tmp_path / "OneDrive" / "Desktop" / "gate", [], gate.working_area
    out.mkdir(parents=True)
    monkeypatch.setattr(gate, "working_area", lambda: areas.append(real()) or areas[-1])
    g = gate.Gate(out, dict(gate.QUICK, kills=1))
    yield g, areas
    g.trials.close()
    for area in areas:
        gate.shutil.rmtree(area, ignore_errors=True)


def test_all_five_states_run_with_an_output_folder_in_onedrive(orphan_gate):
    """The failure of the Windows rehearsal of 2027-01-01, with real processes."""
    g, areas = orphan_gate
    g.orphans()
    assert [c["met"] for c in g.criteria] == [True] * 7, g.criteria
    assert all("5 of 5 trials executed" in c["detail"] for c in g.criteria)
    g.trials.flush()
    trials = [json.loads(x) for x in (g.out / "trials.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [(x["state"], x["observed_state"], x["executed"], x["stopped"]) for x in trials] == [(s, s, True, True) for s in gate.STATES]
    assert sorted(p.name for p in g.out.iterdir()) == ["orphan_journals", "trials.jsonl"]
    assert len(areas) == 1 and not areas[0].exists() and g.measured["orphan_area"] == "removed"


@pytest.mark.parametrize("fault", gate.NOT_EXECUTED)
def test_no_orphan_criterion_is_met_if_one_trial_was_not_executed(orphan_gate, fault):
    g, _ = orphan_gate
    g.orphan_criteria([outcome(s) for s in gate.STATES])
    assert [c["met"] for c in g.criteria] == [True] * 7
    g.criteria.clear()
    g.orphan_criteria([outcome(s, **({"executed": False, "faults": [fault]} if s == "sending" else {})) for s in gate.STATES])
    assert [c["met"] for c in g.criteria] == [False] * 7
    assert all("4 of 5 trials executed" in c["detail"] and "sending 0/1" in c["detail"] for c in g.criteria)


@pytest.mark.parametrize("states", [(), gate.STATES[:4], ("idle",) * 5, (*gate.STATES, "idle")])
def test_no_orphan_criterion_is_met_with_missing_or_surplus_trials(orphan_gate, states):
    g, _ = orphan_gate
    g.orphan_criteria([outcome(s) for s in states])
    assert [c["met"] for c in g.criteria] == [False] * 7


@pytest.mark.parametrize("changes", [{"stopped": False, "faults": ["process_left"]}, {"executed": False, "faults": ["handshake_failed"]}])
def test_working_area_is_kept_as_evidence_if_a_trial_went_wrong(orphan_gate, monkeypatch, changes):
    g, areas = orphan_gate
    monkeypatch.setattr(gate, "orphan_trial", lambda state, *a: outcome(state, **(changes if state == "fitting" else {})))
    g.orphans()
    assert areas[0].is_dir() and g.measured["orphan_area"] == f"kept as evidence: {areas[0]}"
    assert g.criteria[0]["met"] is False


def test_working_area_is_outside_onedrive_or_not_created(tmp_path, monkeypatch):
    area = gate.working_area()
    try:
        assert area.is_absolute() and area.is_dir() and not is_onedrive_path(area) and area != gate.working_area(tmp_path)
    finally:
        area.rmdir()
    for name in ("OneDrive", "OneDrive - University"):
        base = tmp_path / name
        base.mkdir()
        with pytest.raises(StorageError, match="A-03"):
            gate.working_area(base)
        assert list(base.iterdir()) == []
    renamed = tmp_path / "Cloud"
    renamed.mkdir()
    monkeypatch.setenv("OneDrive", str(renamed))
    with pytest.raises(StorageError, match="A-03"):
        gate.working_area(renamed)


def test_storage_still_refuses_onedrive(tmp_path):
    with pytest.raises(StorageError, match="A-03"):
        ResultsFolder(tmp_path / "OneDrive" / "results")


# ---------------------------------------------------------------------------------------------- cleanup of the other tests
@pytest.fixture
def small(tmp_path):
    g = gate.Gate(tmp_path, dict(gate.QUICK, timeouts=1, replacements=1, answers=1, boundary=1))
    yield g
    g.trials.close()
    g.sweep("end of test")


@pytest.mark.parametrize("name", ["timeouts", "replacements", "boundary", "answers", "hangs"])
def test_error_in_a_test_leaves_no_worker(small, monkeypatch, name):
    real = w.FitWorker.fit

    def fit(self, job, allowance_s):
        if allowance_s is None:                             # the warm-up works, so a live worker is there
            return real(self, job, allowance_s)
        raise RuntimeError("the harness broke down")
    monkeypatch.setattr(w.FitWorker, "fit", fit)
    with pytest.raises(RuntimeError, match="broke down"):
        getattr(small, name)()
    assert multiprocessing.active_children() == [] and small.forced == []


def test_forgotten_worker_is_ended_and_fails_the_gate(small):
    worker = gate.new_worker()
    worker.start()
    pid = worker.pid
    small.sweep("timeouts")
    assert small.forced == [{"test": "timeouts", "pid": pid, "confirmed": True}]
    assert [c["met"] for c in small.criteria] == [False] and multiprocessing.active_children() == []


def test_surviving_worker_is_ended_by_its_number(small):
    worker = gate.new_worker()
    worker.start()
    with gate.Watch(worker.pid) as watch:
        assert small.survived("answers", watch) is True and watch.gone()
        assert small.survived("answers", watch) is False
    assert [f["pid"] for f in small.forced] == [worker.pid]
    worker.close()


# ---------------------------------------------------------------------------------------------- the approved size
def test_counts_and_limits_of_the_official_gate():
    assert gate.FULL == dict(starts=20, fits=30, timeouts=200, replacements=100, boundary=10, answers=2, leak_fits=500,
                             cycles=50, kills=5)
    assert (gate.OVERSHOOT_LIMIT_S, gate.HANDLE_GROWTH, gate.MEMORY_GROWTH_MB) == (0.250, 5, 20.0)
    assert gate.STATES == ("idle", "starting", "warm_up", "fitting", "sending")
    assert {s: gate.orphan_limit_s(s, 10.0) for s in gate.STATES} == {
        "idle": 10.0, "starting": 45.0, "warm_up": 35.0, "fitting": 35.0, "sending": 15.0}
