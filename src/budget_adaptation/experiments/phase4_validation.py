"""The Phase 4 validation experiments on validation data only (M4f; A-50, A-113, EXPERIMENTAL_PROTOCOL §3.3).

They check the implementation: limits hold, records agree, replays are identical. They select, rank and tune nothing, and say
nothing about which policy is better. Order of the actions, each of which continues where it was interrupted:

    smoke       eight runs of the first stock, with replay and tables, in a temporary folder that is removed; no evidence
    calibrate   tau_ref of every stream and family, once, before any run
    run a|b     180 and 240 runs; the plan is written before the first one
    replay      every completed run of both sets is calculated again from its timing trace
    repeat      24 runs, chosen in the configuration beforehand, are carried out a second time with the same budgets
    tables a|b  every stored run is verified again, then the compliance and budget tables are written
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.metadata
import json
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..budget import worker as W
from ..budget.calibration import Calibration, CalibrationError, calibrate
from ..budget.profiles import ResolvedBudget, parse_request, resolve_budget
from ..budget.protocol import FitJob
from ..models import ModelSpec
from ..persistence.jsonio import canonical_json_bytes, loads_strict
from ..persistence.runs import COMPLETED, KEY_FIELDS, ResultsFolder, StorageError, utc_text
from ..persistence.runs_phase4 import EnforcedRun, list_runs
from ..reporting.aggregates import AggregateError, ExpectedMatrix, ExpectedRun
from ..reporting.budget_tables import build_tables, match_runs
from ..reporting.environment import experiment_folder, power_items, windows_items
from ..streams import LabelGate
from ..utils.env import git_state
from ..utils.environment import experiment_environment
from ..utils.hashing import sha256_bytes
from ..utils.io import write_once_bytes
from ..utils.paths import repo_root
from .config import ConfigError
from .phase4_config import Phase4Config, load_phase4_config, make_policy
from .phase4_storage import _origin, run_and_store_enforced, run_config, run_key, verify_run
from .pilot import PLAN, Streams, load_streams
from .runner import RunError
from .timing_trace import ReplayError, compare_repeats, replay_run

CALIBRATION = "phase4_calibration"
APPROVED_SIZE = {"a": 180, "b": 240, "c": 24}               # A-113
Say = Callable[[str], None]


class ValidationError(ValueError):
    """The experiment is not the approved one, or cannot be continued."""


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise ValidationError(message)


@dataclass(frozen=True)
class PlannedRun:
    """``stream``: ("real", stock) or ("synthetic", scenario, generation seed), as in ``pilot``."""
    stream: tuple
    family: str
    delay: int
    profile: str
    configuration: str


# ------------------------------------------------------------------ the plan
def planned_runs(config: Phase4Config, which: str, *, size: Mapping[str, int] = APPROVED_SIZE) -> tuple[PlannedRun, ...]:
    """The runs of set ``a``, ``b`` or of the repeats ``c``. The runs to be compared with each other follow one another."""
    v = config.validation
    if which == "a":
        a = v.set_a
        blocks = [(("real", s), f, d, p) for s in a.real.stocks for f in a.real.families for d in a.delays for p in a.profiles]
        blocks += [(("synthetic", c, s), f, d, p) for c in a.synthetic.scenarios for s in a.synthetic.seeds
                   for f in a.synthetic.families for d in a.delays for p in a.profiles]
    else:
        stocks = v.set_b.real.stocks if which == "b" else v.set_c.repeat_stocks
        blocks = [(("real", s), f, d, p) for s in stocks for f, profiles in v.set_b.real.profiles.items() for p in profiles
                  for d in v.set_b.delays]
    runs = tuple(PlannedRun(*b, name) for b in blocks for name in v.configurations)
    _need(len(runs) == size[which], f"set {which} has {len(runs)} runs, approved are {size[which]} (A-113)")
    _need(len(set(runs)) == len(runs), f"set {which} names a run twice")
    return runs


def experiment_id(config: Phase4Config, which: str) -> str:
    v = config.validation
    return {"a": v.set_a, "b": v.set_b, "c": v.set_c}[which].experiment_id


def _spec(config: Phase4Config, stream, family: str) -> ModelSpec:
    p = config.phase3
    return ModelSpec(family, p.models.family_params(family), getattr(p.pilot.model_seeds, stream.data_kind))


# ------------------------------------------------------------------ calibration
def _calibration_path(results: ResultsFolder, stream_id: str, family: str) -> Path:
    return results.root / "aggregates" / CALIBRATION / f"{sha256_bytes(f'{stream_id}|{family}'.encode())[:16]}.json"


def read_calibration(results: ResultsFolder, config: Phase4Config, stream, family: str) -> Calibration:
    """The stored calibration, if it belongs to this stream, model, code and environment. Another one is never used."""
    path, spec = _calibration_path(results, stream.stream_id, family), _spec(config, stream, family)
    _need(path.is_file(), f"{stream.stream_id}, {family}: no calibration; run 'calibrate' first")
    c = Calibration.from_json(loads_strict(path.read_bytes().decode("utf-8")))
    identity = W.code_identity()
    here = {"stream_id": stream.stream_id, "family": family, "params": dict(spec.params), "seed": spec.seed,
            "n_rows": config.phase3.models.training_window.size,
            "environment": {k: identity[k] for k in ("python", "packages_sha256", "source_sha256")}}
    different = [k for k, x in here.items() if c.record[k] != x]
    _need(not different, f"{stream.stream_id}, {family}: the calibration was made with another {', '.join(different)}")
    return c


def calibrate_all(results: ResultsFolder, config: Phase4Config, streams: Streams, runs: Sequence[PlannedRun], *, say: Say = lambda text: None,
                  make_worker: Callable = W.FitWorker) -> dict[tuple, Calibration]:
    """One calibration per stream and family, on the initial training rows with delay 0. A stored one is used again."""
    results.require_lock()
    pairs = list(dict.fromkeys((r.stream, r.family) for r in runs))
    out = {}
    for n, (name, family) in enumerate(pairs, 1):
        stream, window = streams[name][0], config.phase3.models.training_window.size
        path = _calibration_path(results, stream.stream_id, family)
        if not path.is_file():
            job = FitJob(_spec(config, stream, family), LabelGate(stream, 0).initial_training_rows(window), 0, 1)
            made = calibrate(job, stream.stream_id, make_worker=make_worker)
            path.parent.mkdir(parents=True, exist_ok=True)
            write_once_bytes(path, canonical_json_bytes(made.record))
        out[name, family] = c = read_calibration(results, config, stream, family)
        say(f"calibration {n}/{len(pairs)} {' '.join(map(str, name[1:]))} {family}: tau_ref {c.tau_ref_s:.6f} s")
    return out


def budget_of(config: Phase4Config, calibration: Calibration, stream, profile: str) -> ResolvedBudget:
    return resolve_budget(parse_request({"profile": profile}), stream_length=stream.stage_end - stream.stage_start,
                          tau_ref_s=calibration.tau_ref_s, calibration_sha256=calibration.sha256)


# ------------------------------------------------------------------ one planned run
def settings(config: Phase4Config, streams: Streams, calibrations: Mapping, run: PlannedRun) -> dict:
    """Arguments of ``run_and_store_enforced`` except the experiment."""
    stream, source = streams[run.stream]
    policy, reference = make_policy(config, run.configuration, run.profile)
    c = calibrations[run.stream, run.family]
    return {"stream": stream, "source": source, "spec": _spec(config, stream, run.family), "delay": run.delay,
            "window": config.phase3.models.training_window.size, "policy": policy, "config_ref": reference,
            "budget": budget_of(config, c, stream, run.profile), "calibration": c}


def _expected(experiment: str, s: dict) -> ExpectedRun:
    origin, data, case = _origin(s["stream"], s["source"])
    stored = run_config(experiment_id=experiment, stream=origin, spec=s["spec"], window=s["window"], delay=s["delay"], policy=s["policy"],
                        budget=s["budget"])
    key = run_key(s["stream"], case, s["spec"], s["policy"], s["delay"], s["budget"])
    return ExpectedRun(key, sha256_bytes(canonical_json_bytes(stored)), s["config_ref"], data)


def _write_plan(results: ResultsFolder, matrix: ExpectedMatrix) -> None:
    path, data = experiment_folder(results, matrix.experiment_id) / PLAN, canonical_json_bytes(matrix.to_json())
    if path.exists():
        _need(path.read_bytes() == data, f"{path} holds another plan (configuration, data, budget or commit); it stays")
        return
    _need(not list_runs(results, matrix.experiment_id), f"{matrix.experiment_id} has runs but no plan")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_once_bytes(path, data)


def read_plan(results: ResultsFolder, experiment: str) -> ExpectedMatrix:
    path = experiment_folder(results, experiment) / PLAN
    _need(path.is_file(), f"{experiment} has no plan; it was not run")
    return ExpectedMatrix.from_bytes(path.read_bytes())


def _session_record(results: ResultsFolder, experiment: str, kind: str) -> None:
    """Environment and power state around the runs (one file each, never replaced)."""
    folder = experiment_folder(results, experiment) / "records"
    folder.mkdir(parents=True, exist_ok=True)
    record = {"schema_version": 2, "experiment_id": experiment, "kind": kind, "captured_at": utc_text(dt.datetime.now(dt.timezone.utc)),
              "environment": experiment_environment(), "windows": windows_items(), "power": power_items()}
    write_once_bytes(folder / f"{len(list(folder.iterdir())) + 1:04d}_{kind}.json", canonical_json_bytes(record))


def carry_out(results: ResultsFolder, config: Phase4Config, streams: Streams, calibrations: Mapping, runs: Sequence[PlannedRun], *,
              experiment: str, say: Say = lambda text: None, make_worker: Callable = W.FitWorker) -> dict[str, int]:
    """Store every planned run that is not stored yet. A failed run is stored as failed, counted and not repeated."""
    results.require_lock()
    code = git_state(repo_root())
    _need(code["dirty"] is False, "the working tree is not clean: runs of record need a committed state")
    planned = {}
    for r in runs:
        e = _expected(experiment, settings(config, streams, calibrations, r))
        _need(e.id not in planned, f"{r}: a second run with the same key")
        planned[e.id] = (r, e)
    matrix = ExpectedMatrix(experiment, code["commit"], importlib.metadata.version("budget-adaptation"), tuple(e for _, e in planned.values()))
    _write_plan(results, matrix)
    done = {e.id for e, run in match_runs(matrix, list_runs(results, experiment)) if run is not None}
    say(f"{experiment}: {len(planned)} runs planned, {len(done)} stored, {len(planned) - len(done)} to do")
    if len(done) < len(planned):
        _session_record(results, experiment, "start")
        for n, r in enumerate((r for i, (r, _) in planned.items() if i not in done), len(done) + 1):
            try:
                status = run_and_store_enforced(results, experiment_id=experiment, make_worker=make_worker,
                                                **settings(config, streams, calibrations, r)).status
            except RunError as e:
                if not getattr(e, "__notes__", None):       # not stored: the cause is not the run itself
                    raise
                status = "failed"
            say(f"{n}/{len(planned)} {' '.join(map(str, r.stream[1:]))} {r.family} D={r.delay} {r.profile} {r.configuration}: {status}")
        _session_record(results, experiment, "end")
    count = Counter("missing" if run is None else run.status for _, run in match_runs(matrix, list_runs(results, experiment)))
    _need(count["missing"] == 0, "not every planned run is stored")
    return {"planned": len(planned), "completed": count[COMPLETED], "failed": count["failed"]}


def _by_key(results: ResultsFolder, experiment: str) -> dict[tuple, EnforcedRun]:
    return {tuple(r.manifest["key"][k] for k in KEY_FIELDS): r for r in list_runs(results, experiment)}


# ------------------------------------------------------------------ replay
def replay_all(results: ResultsFolder, config: Phase4Config, streams: Streams, calibrations: Mapping, runs: Sequence[PlannedRun], *,
               experiment: str, say: Say = lambda text: None) -> dict:
    """Replay every completed run of one set. One small file per run, so that an interrupted replay continues."""
    stored, folder = _by_key(results, experiment), experiment_folder(results, experiment) / "replay"
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for n, r in enumerate(runs, 1):
        s = settings(config, streams, calibrations, r)
        run = stored[_expected(experiment, s).id]
        if run.status != COMPLETED:
            continue
        path = folder / f"{sha256_bytes(run.run_id.encode())[:16]}.json"
        if not path.is_file():
            x = replay_run(run, s)
            write_once_bytes(path, canonical_json_bytes({
                "run_id": run.run_id, "manifest_sha256": run.manifest_sha256, "stored_digest": x.stored_digest, "replay_digest": x.digest,
                "different": list(x.different), "identical": x.identical}))
        row = loads_strict(path.read_bytes().decode("utf-8"))
        _need((row["run_id"], row["manifest_sha256"]) == (run.run_id, run.manifest_sha256), f"{path} is not the replay of {run.run_id}")
        out.append(row)
        say(f"replay {n}/{len(runs)} {run.run_id}: {'identical' if row['identical'] else 'DIFFERENT ' + ','.join(row['different'])}")
    return {"experiment_id": experiment, "stored": len(stored), "replayed": len(out), "identical": sum(x["identical"] for x in out),
            "different": [x["run_id"] for x in out if not x["identical"]]}


def compare_all(results: ResultsFolder, config: Phase4Config) -> dict:
    """The independent repeats next to the runs of Set B."""
    first, again = _by_key(results, experiment_id(config, "b")), _by_key(results, experiment_id(config, "c"))
    _need(len(again) > 0 and set(again) <= set(first), "the repeated runs do not belong to set b")
    pairs = [compare_repeats(first[k], r) for k, r in again.items() if r.status == first[k].status == COMPLETED]
    return {"schema_version": 1, "n_repeated": len(again), "n_compared": len(pairs), "n_same_decisions": sum(p["same_decisions"] for p in pairs),
            "n_same_forecasts": sum(p["same_forecasts"] for p in pairs), "pairs": pairs}


def smoke(config: Phase4Config, build: Path, *, say: Say) -> bool:
    """Does the whole chain work here? Takes a few minutes, so that an error does not show up after hours."""
    first = ("real", config.validation.set_b.real.stocks[0])
    runs = tuple(r for r in planned_runs(config, "a") if r.stream == first and r.delay == 0
                 and (r.family == "ridge" or (r.family == "random_forest" and r.configuration in ("p1_periodic", "p4_baap_v1"))))
    streams = load_streams(config.phase3, build, runs)
    with tempfile.TemporaryDirectory(prefix="p4") as folder, ResultsFolder(Path(folder) / "r") as results:
        calibrations = calibrate_all(results, config, streams, runs, say=say)
        count = carry_out(results, config, streams, calibrations, runs, experiment="phase4_smoke", say=say)
        out = replay_all(results, config, streams, calibrations, runs, experiment="phase4_smoke", say=say)
        stored = list_runs(results, "phase4_smoke")
        for r in stored:
            verify_run(r)
        _, summary = build_tables(results, read_plan(results, "phase4_smoke"), stored)
    ok = count["completed"] == len(runs) == out["identical"] == summary["completed"]
    say(f"P4-SMOKE {'ok' if ok else 'NOT OK'} {json.dumps(count)} replays identical {out['identical']}")
    return ok


# ------------------------------------------------------------------ command line
def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m budget_adaptation.experiments.phase4_validation", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["plan", "smoke", "calibrate", "run", "replay", "repeat", "tables"])
    parser.add_argument("set", nargs="?", choices=["a", "b"], help="for run and tables")
    parser.add_argument("--build", type=Path, help="Phase 1 build of record")
    parser.add_argument("--results", type=Path, help="results folder for Phase 4, outside OneDrive")
    a = parser.parse_args(argv)

    def say(text: str) -> None:
        print(f"{dt.datetime.now():%H:%M:%S} {text}", flush=True)
    config = load_phase4_config()
    sets = {w: planned_runs(config, w) for w in "abc"}
    pairs = {(r.stream, r.family) for w in "ab" for r in sets[w]}
    if a.action == "plan":
        say(f"set a {len(sets['a'])}, set b {len(sets['b'])}, repeats {len(sets['c'])} runs; {len(pairs)} calibrations")
        return 0
    if a.action == "smoke" and a.build is not None:
        return 0 if smoke(config, a.build, say=say) else 1
    if a.build is None or a.results is None or (a.action in ("run", "tables")) != (a.set is not None):
        parser.error("--build and --results are needed; 'run' and 'tables' need a or b, the others take no set")
    everything = sets["a"] + sets["b"]
    streams = load_streams(config.phase3, a.build, everything)
    with ResultsFolder(a.results) as results:
        if a.action == "calibrate":
            say(f"P4-CALIBRATIONS {len(calibrate_all(results, config, streams, everything, say=say))}")
            return 0
        calibrations = {(r.stream, r.family): None for r in everything}
        calibrations = {k: read_calibration(results, config, streams[k[0]][0], k[1]) for k in calibrations}
        if a.action == "run":
            count = carry_out(results, config, streams, calibrations, sets[a.set], experiment=experiment_id(config, a.set), say=say)
            say(f"P4-COUNTS {a.set} {json.dumps(count)}")
            return 0
        if a.action == "replay":
            out = [replay_all(results, config, streams, calibrations, sets[w], experiment=experiment_id(config, w), say=say) for w in "ab"]
            say(f"P4-REPLAY {json.dumps(out)}")
            return 0 if all(x["identical"] == x["replayed"] for x in out) else 1
        if a.action == "repeat":
            count = carry_out(results, config, streams, calibrations, sets["c"], experiment=experiment_id(config, "c"), say=say)
            out = compare_all(results, config)
            path = experiment_folder(results, experiment_id(config, "c")) / "comparison.json"
            if not path.exists():
                write_once_bytes(path, canonical_json_bytes(out))
            say(f"P4-REPEATS {json.dumps({**count, **{k: v for k, v in out.items() if k != 'pairs'}})}")
            return 0
        experiment = experiment_id(config, a.set)
        runs = list_runs(results, experiment)
        for r in runs:
            if r.status == COMPLETED:
                verify_run(r)
        folder, summary = build_tables(results, read_plan(results, experiment), runs)
        say(f"P4-TABLES {a.set} {folder} {json.dumps({k: v for k, v in summary.items() if k != 'runs'})}")
        return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValidationError, StorageError, AggregateError, ConfigError, CalibrationError, ReplayError) as error:
        sys.exit(f"stopped: {error}")
