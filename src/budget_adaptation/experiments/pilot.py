"""The validation-only pilot of Phase 3 (M3j; A-50, A-53, A-101, A-102; EXPERIMENTAL_PROTOCOL §4.1).

``pilot_runs`` derives the 720 runs from the approved configuration and checks their number and partial sums.
``prepare`` turns them into an expected matrix, which is written **before** the first run and never replaced.
``carry_out`` stores every planned run that is not stored yet, between two experiment records; an interrupted pilot is
continued by the same call with the same commit. A failed run is stored as failed, counted, and not repeated.

**Repeats (A-49).** ``repeated_runs`` is fixed here, before any result exists, by a rule that looks at the order of the
configuration only: every model family, policy configuration and delay once per data kind, on the first listed stock
and, for synthetic data, on the first generation seed with the first scenario that has a drift (the smoke check: its
own stream). That is 80 runs. They are stored under an experiment ID of their own and are not part of the 720.

Nothing here selects, ranks or changes a setting. Progress messages name runs and counts, never a metric.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import sys
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..evaluation.metrics import FILE as METRICS, metrics_extension, verify_metrics
from ..models import ModelSpec
from ..persistence.jsonio import canonical_json_bytes
from ..persistence.runs import COMPLETED, KEY_FIELDS, ResultsFolder, StorageError, StoredRun, read_run
from ..policies import ErrorThreshold, NoRetraining, PeriodicRetraining
from ..policies.base import Policy
from ..reporting.aggregates import ExpectedMatrix, ExpectedRun
from ..reporting.environment import END, START, experiment_folder, write_record
from ..streams.data import StreamData, load_real_streams, synthetic_stream
from ..synthetic import generate, load_synthetic_config
from ..utils.env import git_state
from ..utils.hashing import sha256_bytes
from ..utils.io import write_once_bytes
from ..utils.paths import repo_root
from .config import Phase3Config, load_phase3_config
from .descriptor import descriptor_ref, p3_policy
from .runner import RunError
from .storage import PROFILE, RealSource, SyntheticSource, _origin, run_and_store, run_config

REAL, SYNTHETIC, SMOKE = "real", "synthetic", "smoke"
APPROVED_SIZE = {REAL: 400, SYNTHETIC: 300, SMOKE: 20}      # A-102
APPROVED_CONFIGURATIONS = 5                                 # A-101: P3 once with each detector
REPEAT_SUFFIX = "_repeat"
PLAN = "planned_runs.json"


class PilotError(ValueError):
    """The pilot is not the approved one, or cannot be continued."""


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise PilotError(message)


@dataclass(frozen=True)
class PlannedRun:
    """One run of the pilot. ``stream``: ("real", stock) or ("synthetic", scenario, generation seed)."""
    part: str
    stream: tuple
    family: str
    delay: int
    policy: str
    detector: str | None


# ------------------------------------------------------------------ the plan
def policy_configurations(config: Phase3Config) -> list[tuple[str, str | None]]:
    """The five policy configurations in the order of the configuration."""
    out: list[tuple[str, str | None]] = []
    for name in config.pilot.policies:
        p3 = name == "p3_drift_detector"
        detectors = type(config.policies.p3_drift_detector.pilot).model_fields if p3 else (None,)
        out += [(name, d) for d in detectors]
    return out


def make_policy(config: Phase3Config, name: str, detector: str | None) -> tuple[Policy, str]:
    """A new policy object with the approved pilot setting, and its ``config_ref`` (A-94)."""
    p = config.policies
    if name == "p3_drift_detector":
        policy = p3_policy(p.p3_drift_detector, detector)
        return policy, descriptor_ref(policy)
    if name == "p0_no_retraining":
        return NoRetraining(), config.sha256()
    if name == "p1_periodic":
        return PeriodicRetraining(p.p1_periodic.pilot_period_sessions), config.sha256()
    _need(name == "p2_error_threshold", f"{name} is not a policy of Phase 3")
    return ErrorThreshold(p.p2_error_threshold.pilot.tau_e, p.p2_error_threshold.pilot.n_e), config.sha256()


def _combine(config: Phase3Config, part: str, streams: Sequence[tuple],
             families: Sequence[str]) -> Iterator[PlannedRun]:
    """The runs to be compared with each other follow one another."""
    for stream in streams:
        for family in families:
            for delay in config.pilot.delays:
                for name, detector in policy_configurations(config):
                    yield PlannedRun(part, stream, family, delay, name, detector)


def pilot_runs(config: Phase3Config) -> tuple[PlannedRun, ...]:
    """The run matrix. Raises if it is not the approved one of 720 runs."""
    config.assert_ready_to_run()
    real, syn, smoke = config.pilot.real, config.pilot.synthetic, config.pilot.synthetic.smoke_check
    runs = (*_combine(config, REAL, [(REAL, s) for s in real.stocks], real.families),
            *_combine(config, SYNTHETIC, [(SYNTHETIC, c.name, s) for c in syn.scenarios for s in syn.seeds],
                      syn.families),
            *_combine(config, SMOKE, [(SYNTHETIC, c, s) for c in smoke.scenarios for s in smoke.seeds],
                      smoke.families))
    size = dict(Counter(r.part for r in runs))
    _need(size == APPROVED_SIZE, f"the run matrix has the parts {size}, approved are {APPROVED_SIZE} (A-102)")
    different = {(r.stream, r.family, r.delay, r.policy, r.detector) for r in runs}
    _need(len(different) == len(runs), "the run matrix names a run twice")
    per_policy = Counter((r.policy, r.detector) for r in runs)
    _need(len(per_policy) == APPROVED_CONFIGURATIONS and len(set(per_policy.values())) == 1,
          "the policy configurations do not have the same number of runs")
    return runs


def repeated_runs(config: Phase3Config) -> tuple[PlannedRun, ...]:
    """The runs that are carried out a second time. The rule is in the module description."""
    syn = config.pilot.synthetic
    drift = next(c.name for c in syn.scenarios if c.mechanism != "none")
    first = {REAL: (REAL, config.pilot.real.stocks[0]), SYNTHETIC: (SYNTHETIC, drift, syn.seeds[0]),
             SMOKE: (SYNTHETIC, syn.smoke_check.scenarios[0], syn.smoke_check.seeds[0])}
    return tuple(r for r in pilot_runs(config) if r.stream == first[r.part])


# ------------------------------------------------------------------ streams and expected matrix
Streams = dict[tuple, tuple[StreamData, "RealSource | SyntheticSource"]]


def load_streams(config: Phase3Config, build_dir: str | Path, runs: Sequence[PlannedRun]) -> Streams:
    """Validation-stage streams of these runs. The real test period and test seeds are never read (A-50)."""
    out: Streams = {}
    if any(r.stream[0] == REAL for r in runs):
        stocks = config.pilot.real.stocks       # the reader needs every stock of the build, also for runs of one stock
        found = json.loads((Path(build_dir) / "build_manifest.json").read_bytes()).get("build_id")
        _need(found == config.pilot.real.build_id, f"the build is {found}, approved is {config.pilot.real.build_id}")
        streams = load_real_streams(build_dir, stocks)
        out |= {(REAL, s): (streams[s], RealSource(Path(build_dir))) for s in stocks}
    base, _ = load_synthetic_config(repo_root() / config.pilot.configs.synthetic)
    cases = {c.name: c for c in config.pilot.synthetic.scenarios}
    for name, seed in dict.fromkeys(r.stream[1:] for r in runs if r.stream[0] == SYNTHETIC):
        c = cases[name]
        made = generate(base.with_overrides(**{
            "seed": seed, "drift.mechanism": c.mechanism, "drift.pattern": c.pattern, "drift.severity": c.severity,
            "drift.placement.segment": config.pilot.synthetic.placement_segment}))
        out[(SYNTHETIC, name, seed)] = synthetic_stream(made), SyntheticSource(made)
    return out


def _settings(config: Phase3Config, streams: Streams, run: PlannedRun) -> dict:
    """Arguments of ``run_and_store`` except the experiment."""
    stream, source = streams[run.stream]
    policy, reference = make_policy(config, run.policy, run.detector)
    seed = getattr(config.pilot.model_seeds, stream.data_kind)
    return {"stream": stream, "source": source, "delay": run.delay, "window": config.models.training_window.size,
            "spec": ModelSpec(run.family, config.models.family_params(run.family), seed), "policy": policy,
            "config_ref": reference}


def _expected(experiment_id: str, s: dict) -> ExpectedRun:
    origin, data, case = _origin(s["stream"], s["source"])
    stored = run_config(experiment_id=experiment_id, stream=origin, spec=s["spec"], window=s["window"],
                        delay=s["delay"], policy=s["policy"])
    key = {"stream_id": s["stream"].stream_id, "data_kind": s["stream"].data_kind, **case, "family": s["spec"].family,
           "policy": s["policy"].name, "detector": getattr(s["policy"], "detector", None), "delay": s["delay"],
           "profile": PROFILE, "model_seed": s["spec"].seed}
    return ExpectedRun(key, sha256_bytes(canonical_json_bytes(stored)), s["config_ref"], data)


def expected_matrix(config: Phase3Config, streams: Streams, runs: Sequence[PlannedRun], *, experiment_id: str,
                    commit: str) -> ExpectedMatrix:
    planned = [_expected(experiment_id, _settings(config, streams, r)) for r in runs]
    for r, e in zip(runs, planned):
        scenario = None if r.stream[0] == REAL else r.stream[1]
        _need(e.key["scenario"] == scenario, f"{r.stream}: the stream has the scenario {e.key['scenario']}")
    return ExpectedMatrix(experiment_id, commit, importlib.metadata.version("budget-adaptation"), tuple(planned))


def _write_plan(results: ResultsFolder, matrix: ExpectedMatrix) -> None:
    """Write the matrix before the first run. Later sessions must have exactly the same one, commit included."""
    path, data = experiment_folder(results, matrix.experiment_id) / PLAN, canonical_json_bytes(matrix.to_json())
    if path.exists():
        _need(path.read_bytes() == data, f"{path} holds another plan (configuration, data or commit); it stays")
        return
    _need(not experiment_runs(results, matrix.experiment_id), f"{matrix.experiment_id} has runs but no plan")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_once_bytes(path, data)


def read_plan(results: ResultsFolder, experiment_id: str) -> ExpectedMatrix:
    return ExpectedMatrix.from_bytes((experiment_folder(results, experiment_id) / PLAN).read_bytes())


# ------------------------------------------------------------------ carrying out
def _id(key: dict) -> tuple:
    return tuple(key[k] for k in KEY_FIELDS)


def experiment_runs(results: ResultsFolder, experiment_id: str) -> dict[tuple, StoredRun]:
    """Stored runs of one experiment by key. Each is verified; two runs with one key are an error."""
    out: dict[tuple, StoredRun] = {}
    for folder in sorted(results.root.iterdir()) if results.root.is_dir() else []:
        if folder.is_dir() and not folder.name.startswith(".") and folder.name != "aggregates":
            run = read_run(folder)
            if run.manifest["experiment_id"] == experiment_id:
                _need(_id(run.manifest["key"]) not in out, f"{run.run_id}: a second run with the same key")
                out[_id(run.manifest["key"])] = run
    return out


def carry_out(results: ResultsFolder, config: Phase3Config, streams: Streams, runs: Sequence[PlannedRun], *,
              experiment_id: str, say: Callable[[str], None] = lambda text: None) -> dict[str, int]:
    """Store every planned run that is not stored yet. Returns the number of completed and failed runs of the plan."""
    results.require_lock()
    code = git_state(repo_root())
    _need(code["dirty"] is False, "the working tree is not clean: runs of record need a committed state")
    matrix = expected_matrix(config, streams, runs, experiment_id=experiment_id, commit=code["commit"])
    _write_plan(results, matrix)
    planned = {_expected(experiment_id, _settings(config, streams, r)).id: r for r in runs}
    stored = experiment_runs(results, experiment_id)
    _need(set(stored) <= set(planned), "the results folder holds runs that are not in the plan")
    todo = [(i, r) for i, r in planned.items() if i not in stored]
    say(f"{experiment_id}: {len(planned)} runs planned, {len(stored)} stored, {len(todo)} to do")
    if todo:
        write_record(results, experiment_id, START)
        for n, (_, r) in enumerate(todo, len(stored) + 1):
            try:
                status = run_and_store(results, experiment_id=experiment_id, extension=metrics_extension,
                                       **_settings(config, streams, r)).status
            except RunError as e:
                if not getattr(e, "__notes__", None):       # not stored: the cause is not the run itself
                    raise
                status = "failed"
            say(f"{n}/{len(planned)} {' '.join(map(str, r.stream[1:]))} {r.family} D={r.delay} {r.policy} "
                f"{r.detector or '-'}: {status}")
        write_record(results, experiment_id, END)
    stored = experiment_runs(results, experiment_id)
    _need(set(stored) == set(planned), "not every planned run is stored")
    count = Counter(r.status for r in stored.values())
    return {"planned": len(planned), "completed": count[COMPLETED], "failed": len(planned) - count[COMPLETED]}


# ------------------------------------------------------------------ repeats
def _deterministic(run: StoredRun) -> dict:
    """What must be identical in a repetition (A-49): everything except measured times."""
    metrics = verify_metrics(run) if run.status == COMPLETED else None
    if metrics is not None:
        metrics = {**metrics, "compute": None}
    return {"status": run.status, "error": run.manifest["error"], "config_ref": run.manifest["config_ref"],
            "data": run.manifest["data"], METRICS: metrics,
            **{f["name"]: f["deterministic_digest"] for f in run.manifest["files"] if "schema" in f}}


def compare_repeats(results: ResultsFolder, experiment_id: str) -> dict:
    """Compare every repeated run with the run of the pilot. Differences are listed, never hidden (A-49)."""
    first, again = (experiment_runs(results, i) for i in (experiment_id, experiment_id + REPEAT_SUFFIX))
    _need(len(again) > 0 and set(again) <= set(first), "the repeated runs do not belong to the pilot")
    different = []
    for key, run in sorted(again.items(), key=lambda x: x[1].run_id):
        a, b = _deterministic(first[key]), _deterministic(run)
        items = sorted(n for n in a.keys() | b.keys() if a.get(n) != b.get(n))
        if items:
            different.append({"run": first[key].run_id, "repeated_run": run.run_id, "items": items})
    return {"schema_version": 1, "experiment_id": experiment_id, "n_repeated": len(again),
            "n_identical": len(again) - len(different), "different": different}


# ------------------------------------------------------------------ command line
def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m budget_adaptation.experiments.pilot", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["plan", "run", "repeat"])
    parser.add_argument("--build", type=Path, help="Phase 1 build of record")
    parser.add_argument("--results", type=Path, help="results folder, outside OneDrive")
    a = parser.parse_args(argv)

    def say(text: str) -> None:
        print(text, flush=True)
    config = load_phase3_config()
    runs, repeats = pilot_runs(config), repeated_runs(config)
    if a.action == "plan":
        say(f"{len(runs)} runs {dict(Counter(r.part for r in runs))}; {len(repeats)} repeated "
            f"{dict(Counter(r.part for r in repeats))}")
        return 0
    if a.build is None or a.results is None:
        parser.error("--build and --results are needed")
    chosen, experiment_id = (runs, config.pilot.experiment_id) if a.action == "run" else (
        repeats, config.pilot.experiment_id + REPEAT_SUFFIX)
    streams = load_streams(config, a.build, chosen)
    from ..reporting.generations import build_aggregates
    with ResultsFolder(a.results) as results:
        if a.action == "repeat":
            _need(len(experiment_runs(results, config.pilot.experiment_id)) == len(runs), "the pilot is not complete")
        count = carry_out(results, config, streams, chosen, experiment_id=experiment_id, say=say)
        say(f"PILOT-COUNTS {json.dumps(count)}")
        if a.action == "run":
            code = git_state(repo_root())
            g, status = build_aggregates(results, read_plan(results, experiment_id),
                                         code={"commit": code["commit"], "dirty": code["dirty"]})
            say(f"PILOT-GENERATION {g.id} {status}")
            return 0
        out = compare_repeats(results, config.pilot.experiment_id)
        say(f"PILOT-REPEATS {json.dumps(out)}")
        return 1 if out["different"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (PilotError, StorageError) as error:
        sys.exit(f"stopped: {error}")
