"""Carrying out Version 1: calibrations, Gate S, the frozen execution set, runs, repeats and replays (A-119 to A-123).

Order, enforced here: ``gate`` -> ``freeze`` -> the parts of the execution set -> ``repeats`` and ``replays``. Every action continues
where it was interrupted. Files of a decision are written once and never replaced:

    aggregates/version1/gate_s.json           values and answer of every criterion of Gate S
    aggregates/version1/execution_set.json    the parts, the 24 repeats and the 170 replays, drawn before the first run
    aggregates/version1/omitted_<part>.json   an optional part that is left out, before its first run, with the reason

``decide_gate`` only compares stored numbers with the fixed limits. Nothing in this module can change a limit, a seed or a setting.
"""
from __future__ import annotations

import datetime as dt
import importlib.metadata
import json
import math
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from ..budget import worker as W
from ..experiments.phase4_storage import _origin, run_and_store_enforced, run_config, run_key, verify_run
from ..experiments.phase4_validation import _session_record, _spec, _write_plan, read_plan
from ..experiments.pilot import PLAN, Streams
from ..experiments.runner import RunError
from ..experiments.timing_trace import compare_repeats, replay_run
from ..persistence.jsonio import canonical_json_bytes, loads_strict
from ..persistence.runs import COMPLETED, KEY_FIELDS, MANIFEST, ResultsFolder, utc_text
from ..persistence.runs_phase4 import EnforcedRun, read_enforced_run
from ..reporting.aggregates import ExpectedMatrix, ExpectedRun
from ..reporting.budget_tables import match_runs
from ..reporting.environment import experiment_folder
from ..utils.env import git_state
from ..utils.hashing import sha256_bytes
from ..utils.io import write_once_bytes
from ..utils.paths import repo_root
from . import plan as P
from .measures import run_measures

GATE_FILE, SET_FILE = "gate_s.json", "execution_set.json"
REPEATS = "v1_repeats"
N_REPEATS_PER_FAMILY, REPLAYS = 8, {"X1": 50, "X2": 80, "X3": 20, "X4": 20}
N_GATE_REPLAYS = 24
CAN_DIFFER = ("p1_periodic", "p2_error_threshold", "p4_baap_v1")         # a repeat of a policy that never fits would show nothing
# Limits of Gate S, fixed on 2 January 2027 before its seeds were used (A-120)
LIMITS = {"s2_seeds_better": 8, "s2_mean_gain": 0.02, "s3_mean_difference": 0.01, "s4_seeds_with_cycle": 5}
Say = Callable[[str], None]


class DriverError(ValueError):
    """An action is out of order, or the stored records do not belong to this plan."""


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise DriverError(message)


def decision_folder(results: ResultsFolder) -> Path:
    return results.root / "aggregates" / "version1"


def _read(path: Path) -> dict | None:
    return loads_strict(path.read_bytes().decode("utf-8")) if path.is_file() else None


def _write(path: Path, content: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    write_once_bytes(path, canonical_json_bytes(content))


def _now() -> str:
    return utc_text(dt.datetime.now(dt.timezone.utc))


# ------------------------------------------------------------------ stored runs
def runs_of(root: str | Path, experiment: str) -> list[EnforcedRun]:
    """The runs of one experiment, verified. Folders of other experiments are recognised by their manifest and skipped."""
    out, root = [], Path(root)
    for p in sorted(root.iterdir()) if root.is_dir() else []:
        if p.is_dir() and not p.name.startswith(".") and p.name != "aggregates":
            if json.loads((p / MANIFEST).read_bytes())["experiment_id"] == experiment:
                out.append(read_enforced_run(p))
    return out


def experiment_of(part: str) -> str:
    return P.EXPERIMENT.format(part)


# ------------------------------------------------------------------ one planned run
def settings(config: P.V1Config, streams: Streams, calibrations: Mapping, run: P.V1Run) -> dict:
    stream, source = streams[run.stream]
    policy, reference = P.make_v1_policy(config, run)
    c = calibrations[run.stream, run.family]
    return {"stream": stream, "source": source, "spec": _spec(config.phase4, stream, run.family), "delay": run.delay,
            "window": config.phase3.models.training_window.size, "policy": policy, "config_ref": reference,
            "budget": P.budget_for(config, c, stream, run.budget), "calibration": c}


def expected(experiment: str, s: dict) -> ExpectedRun:
    origin, data, case = _origin(s["stream"], s["source"])
    stored = run_config(experiment_id=experiment, stream=origin, spec=s["spec"], window=s["window"], delay=s["delay"], policy=s["policy"],
                        budget=s["budget"])
    return ExpectedRun(run_key(s["stream"], case, s["spec"], s["policy"], s["delay"], s["budget"]),
                       sha256_bytes(canonical_json_bytes(stored)), s["config_ref"], data)


def carry_out(results: ResultsFolder, config: P.V1Config, streams: Streams, calibrations: Mapping, runs: Sequence[P.V1Run], *,
              experiment: str, say: Say, make_worker: Callable = W.FitWorker, limit: int | None = None) -> dict[str, int]:
    """Store every planned run that is not stored yet. A failed run is stored as failed, counted and not repeated."""
    results.require_lock()
    P.check_roles(runs)
    code = git_state(repo_root())
    _need(code["dirty"] is False, "the working tree is not clean: runs of record need a committed state")
    planned = {}
    for r in runs:
        e = expected(experiment, settings(config, streams, calibrations, r))
        _need(e.id not in planned, f"{r.name}: a second run with the same key")
        planned[e.id] = (r, e)
    matrix = ExpectedMatrix(experiment, code["commit"], importlib.metadata.version("budget-adaptation"), tuple(e for _, e in planned.values()))
    if read := _read(experiment_folder(results, experiment) / PLAN):
        _need(read == matrix.to_json(), f"{experiment} holds another plan (configuration, data, budget or commit); it stays")
    else:
        _need(not runs_of(results.root, experiment), f"{experiment} has runs but no plan")
        _write_plan(results, matrix)
    done = {e.id for e, run in match_runs(matrix, runs_of(results.root, experiment)) if run is not None}
    left = [r for i, (r, _) in planned.items() if i not in done][:limit]
    say(f"{experiment}: {len(planned)} runs planned, {len(done)} stored, {len(left)} to do now")
    begin = dt.datetime.now()
    if left:
        _session_record(results, experiment, "start")
        for n, r in enumerate(left, 1):
            try:
                status = run_and_store_enforced(results, experiment_id=experiment, make_worker=make_worker,
                                                **settings(config, streams, calibrations, r)).status
            except RunError as e:
                if not getattr(e, "__notes__", None):       # not stored: the cause is not the run itself
                    raise
                status = "failed"
            pace = (dt.datetime.now() - begin).total_seconds() / n
            say(f"{len(done) + n}/{len(planned)} {r.name}: {status}; {pace:.1f} s per run, about {pace * (len(left) - n) / 60:.0f} min left")
        _session_record(results, experiment, "end")
    counted = Counter("missing" if run is None else run.status for _, run in match_runs(matrix, runs_of(results.root, experiment)))
    _need(limit is not None or counted["missing"] == 0, "not every planned run is stored")
    return {"planned": len(planned), "completed": counted[COMPLETED], "failed": counted["failed"]}


def replay_runs(results: ResultsFolder, config: P.V1Config, streams: Streams, calibrations: Mapping, runs: Sequence[P.V1Run], *,
                experiment: str, say: Say) -> list[dict]:
    """Replay these runs. One small file per run, so that an interrupted replay continues."""
    stored = {tuple(r.manifest["key"][k] for k in KEY_FIELDS): r for r in runs_of(results.root, experiment)}
    folder, out = experiment_folder(results, experiment) / "replay", []
    folder.mkdir(parents=True, exist_ok=True)
    for n, r in enumerate(runs, 1):
        s = settings(config, streams, calibrations, r)
        run = stored[expected(experiment, s).id]
        if run.status != COMPLETED:
            out.append({"run_id": run.run_id, "identical": False, "different": ["failed run"]})
            continue
        path = folder / f"{sha256_bytes(run.run_id.encode())[:16]}.json"
        if not path.is_file():
            x = replay_run(run, s)
            _write(path, {"run_id": run.run_id, "manifest_sha256": run.manifest_sha256, "stored_digest": x.stored_digest,
                          "replay_digest": x.digest, "different": list(x.different), "identical": x.identical})
        row = _read(path)
        _need((row["run_id"], row["manifest_sha256"]) == (run.run_id, run.manifest_sha256), f"{path} is not the replay of {run.run_id}")
        out.append(row)
        say(f"replay {n}/{len(runs)} {run.run_id}: {'identical' if row['identical'] else 'DIFFERENT ' + ','.join(row['different'])}")
    return out


def draw(runs: Sequence[P.V1Run], n: int) -> tuple[P.V1Run, ...]:
    """The ``n`` runs with the smallest SHA-256 of their name: fixed before any result, and the same on every computer."""
    _need(len(runs) >= n, f"only {len(runs)} runs for {n} draws")
    return tuple(sorted(runs, key=lambda r: sha256_bytes(r.name.encode()))[:n])


# ------------------------------------------------------------------ Gate S
def _mean(values: Sequence[float]) -> float:
    return math.fsum(values) / len(values)


def decide_gate(rows: Sequence[dict], *, replays: Sequence[dict], n_expected: int = P.GATE.size) -> dict:
    """The five criteria of Gate S from the measures of its runs. ``rows``: see ``measures.run_measures``."""
    def value(scenario: str, family: str, policy: str, name: str) -> dict[int, float]:
        return {r["generation_seed"]: r[name] for r in rows if (r["scenario"], r["family"], r["policy"]) == (scenario, family, policy)}

    def gain(scenario: str, family: str, name: str) -> dict[int, float]:
        """Relative RMSE of P1 to P0 minus 1, per seed."""
        a, b = (value(scenario, family, p, name) for p in ("p1_periodic", "p0_no_retraining"))
        return {s: a[s] / b[s] - 1 for s in sorted(a)}
    seeds, families, complete = set(P.SEEDS[P.GATE_ROLE]), {}, len(rows) == n_expected
    for f in P.LINEAR_AND_FOREST:
        before, after = (value(P.STRONG, f, "p0_no_retraining", n) for n in ("rmse_vs_zero_before", "rmse_vs_zero_after"))
        strong, none = gain(P.STRONG, f, "rmse_after"), gain(P.STRONG_NONE, f, "rmse_model")
        cycle = value(P.STRONG, f, "p4_baap_v1", "first_deployment_delay")
        complete &= set(before) == set(strong) == set(none) == set(cycle) == seeds
        if not complete:
            continue
        better, with_cycle = sum(x < 0 for x in strong.values()), sum(x is not None for x in cycle.values())
        families[f] = {
            "p0_vs_zero_before": _mean(list(before.values())), "p0_vs_zero_after": _mean(list(after.values())),
            "p1_seeds_better": better, "p1_mean_change_after": _mean(list(strong.values())), "p1_change_after_by_seed": list(strong.values()),
            "p1_mean_change_without_drift": _mean(list(none.values())), "baap_seeds_with_cycle": with_cycle,
            "S1": _mean(list(before.values())) < 1 < _mean(list(after.values())),
            "S2": better >= LIMITS["s2_seeds_better"] and _mean(list(strong.values())) <= -LIMITS["s2_mean_gain"],
            "S3": abs(_mean(list(none.values()))) < LIMITS["s3_mean_difference"], "S4": with_cycle >= LIMITS["s4_seeds_with_cycle"]}
    rules = all(r["status"] == COMPLETED and r["within_deployments"] == 1 and r["deployed_after_overrun"] == 0 for r in rows)
    same = len(replays) > 0 and all(x["identical"] for x in replays)
    criteria = {k: complete and all(f[k] for f in families.values()) for k in ("S1", "S2", "S3", "S4")} | {"S5": complete and rules and same}
    return {"schema_version": 1, "gate": "S", "limits": dict(LIMITS), "seeds": sorted(seeds), "n_runs": len(rows), "complete": complete,
            "n_replays": len(replays), "n_replays_identical": sum(x["identical"] for x in replays),
            "n_overruns": sum(r["overrun_s"] > 0 for r in rows), "families": families, "criteria": criteria, "passed": all(criteria.values()),
            "correctness_ok": criteria["S5"]}


def gate(results: ResultsFolder, config: P.V1Config, streams: Streams, calibrations: Mapping, *, say: Say) -> dict:
    """Carry out Gate S and write its decision once."""
    runs, experiment = P.planned_runs(config, P.GATE.name), experiment_of(P.GATE.name)
    carry_out(results, config, streams, calibrations, runs, experiment=experiment, say=say)
    replays = replay_runs(results, config, streams, calibrations, draw([r for r in runs if r.configuration in CAN_DIFFER], N_GATE_REPLAYS),
                          experiment=experiment, say=say)
    stored = runs_of(results.root, experiment)
    for r in stored:
        if r.status == COMPLETED:
            verify_run(r)
    decided = decide_gate([run_measures(r) for r in stored], replays=replays) | {"commit": git_state(repo_root())["commit"]}
    path = decision_folder(results) / GATE_FILE
    if (old := _read(path)) is None:
        _write(path, decided | {"decided_at": _now()})
    else:
        _need({k: v for k, v in old.items() if k != "decided_at"} == loads_strict(canonical_json_bytes(decided).decode()),
              "the stored decision of Gate S does not follow from its runs")
    return decided


# ------------------------------------------------------------------ the execution set
def freeze(results: ResultsFolder, config: P.V1Config, *, strong_omitted_reason: str | None = None) -> dict:
    """Write the execution set once. Without a passed gate the strong parts are left out, and only with a documented reason."""
    results.require_lock()
    if (old := _read(decision_folder(results) / SET_FILE)) is not None:
        return old
    decided = _read(decision_folder(results) / GATE_FILE)
    _need(decided is not None, "Gate S has not been decided")
    _need(decided["correctness_ok"], "Gate S found a violated rule (S5): no experiment may start")
    _need(decided["passed"] or bool(strong_omitted_reason),
          "Gate S did not pass: examine the implementation first; the strong parts can only be left out with a documented reason")
    _need(not decided["passed"] or strong_omitted_reason is None, "Gate S passed: the strong parts belong to the execution set")
    _need(not any(runs_of(results.root, experiment_of(p.name)) for p in P.PARTS), "an experiment already has runs")
    kept = [p for p in P.PARTS if decided["passed"] or not p.strong]
    essential = [r for p in kept if p.essential for r in P.planned_runs(config, p.name)]
    repeats = [r for f in P.THREE for r in draw([r for r in essential if r.family == f and r.configuration in CAN_DIFFER], N_REPEATS_PER_FAMILY)]
    replays = [r for g, n in REPLAYS.items() for r in draw([r for r in essential if P.PART[r.part].group == g], n)]
    content = {"schema_version": 1, "frozen_at": _now(), "commit": git_state(repo_root())["commit"], "gate_s_passed": decided["passed"],
               "parts": {p.name: {"runs": p.size, "essential": p.essential} for p in kept},
               "omitted_by_gate": {p.name: {"runs": p.size, "reason": strong_omitted_reason} for p in P.PARTS if p not in kept},
               "n_runs": sum(p.size for p in kept), "repeats": [r.name for r in repeats], "replays": [r.name for r in replays]}
    _write(decision_folder(results) / SET_FILE, content)
    return content


def omit(results: ResultsFolder, part: str, reason: str) -> dict:
    """Leave out one optional part for lack of time, in the approved order and before its first run."""
    results.require_lock()
    _need(execution_set(results) is not None, "the execution set is not frozen yet")
    _need(part in P.CUT_ORDER, f"{part} may not be left out; optional are {list(P.CUT_ORDER)}")
    _need(len(reason.strip()) >= 10, "a reason is needed")
    _need(not runs_of(results.root, experiment_of(part)), f"{part} already has runs")
    now = execution_set(results)["parts"]
    _need(part in now, f"{part} is not in the execution set")
    earlier = [p for p in P.CUT_ORDER[:P.CUT_ORDER.index(part)] if p in now and not runs_of(results.root, experiment_of(p))]
    _need(not earlier, f"first in the approved order: {earlier}")
    content = {"schema_version": 1, "part": part, "runs": P.PART[part].size, "reason": reason.strip(), "omitted_at": _now()}
    _write(decision_folder(results) / f"omitted_{part}.json", content)
    return content


def execution_set(results: ResultsFolder | Path) -> dict | None:
    """The final execution set: what was frozen, less the parts that were left out afterwards."""
    folder = Path(results if isinstance(results, Path) else results.root) / "aggregates" / "version1"
    frozen = _read(folder / SET_FILE)
    if frozen is None:
        return None
    omitted = {p: c for p in P.CUT_ORDER if (c := _read(folder / f"omitted_{p}.json")) is not None}
    parts = {n: v for n, v in frozen["parts"].items() if n not in omitted}
    return {**frozen, "parts": parts, "omitted_for_time": omitted, "n_runs": sum(v["runs"] for v in parts.values())}


def by_name(config: P.V1Config, names: Sequence[str]) -> list[P.V1Run]:
    everything = {r.name: r for p in P.PARTS for r in P.planned_runs(config, p.name)}
    return [everything[n] for n in names]


def run_part(results: ResultsFolder, config: P.V1Config, streams: Streams, calibrations: Mapping, part: str, *, say: Say,
             limit: int | None = None) -> dict:
    final = execution_set(results)
    _need(final is not None, "the execution set is not frozen: gate and freeze come first")
    _need(part in final["parts"], f"{part} does not belong to the final execution set")
    _need(final["commit"] == git_state(repo_root())["commit"], "the execution set was frozen with another commit")
    return carry_out(results, config, streams, calibrations, P.planned_runs(config, part), experiment=experiment_of(part), say=say, limit=limit)


def repeats(results: ResultsFolder, config: P.V1Config, streams: Streams, calibrations: Mapping, *, say: Say) -> dict:
    """The 24 runs, carried out a second time with the same budgets, and compared."""
    runs = by_name(config, execution_set(results)["repeats"])
    counted = carry_out(results, config, streams, calibrations, runs, experiment=REPEATS, say=say)
    first = {}
    for part in dict.fromkeys(r.part for r in runs):
        first |= {tuple(r.manifest["key"][k] for k in KEY_FIELDS): r for r in runs_of(results.root, experiment_of(part))}
    again = {tuple(r.manifest["key"][k] for k in KEY_FIELDS): r for r in runs_of(results.root, REPEATS)}
    _need(set(again) <= set(first), "a repeat has no first run")
    pairs = [compare_repeats(first[k], r) for k, r in again.items() if r.status == first[k].status == COMPLETED]
    out = {"schema_version": 1, **counted, "n_compared": len(pairs), "n_same_decisions": sum(p["same_decisions"] for p in pairs),
           "n_same_forecasts": sum(p["same_forecasts"] for p in pairs), "pairs": pairs}
    path = experiment_folder(results, REPEATS) / "comparison.json"
    if not path.exists():
        write_once_bytes(path, canonical_json_bytes(out))
    return out


def replays(results: ResultsFolder, config: P.V1Config, streams: Streams, calibrations: Mapping, *, say: Say) -> dict:
    runs, out = by_name(config, execution_set(results)["replays"]), []
    for part in dict.fromkeys(r.part for r in runs):
        out += replay_runs(results, config, streams, calibrations, [r for r in runs if r.part == part], experiment=experiment_of(part), say=say)
    return {"planned": len(runs), "replayed": len(out), "identical": sum(x["identical"] for x in out),
            "different": [x["run_id"] for x in out if not x["identical"]]}


def status(results_root: Path) -> dict:
    """What is stored, without verifying contents. For progress only."""
    found = Counter()
    for p in sorted(results_root.iterdir()) if results_root.is_dir() else []:
        if p.is_dir() and not p.name.startswith(".") and p.name != "aggregates":
            m = json.loads((p / MANIFEST).read_bytes())
            found[m["experiment_id"], m["status"]] += 1
    final = execution_set(results_root)
    parts = [P.GATE.name, *(final["parts"] if final else [])]
    return {"execution_set": None if final is None else final["n_runs"],
            "parts": {p: {"planned": P.PART[p].size, "completed": found[experiment_of(p), COMPLETED], "failed": found[experiment_of(p), "failed"]}
                      for p in parts}, "repeats": found[REPEATS, COMPLETED]}


__all__ = ["DriverError", "carry_out", "decide_gate", "execution_set", "freeze", "gate", "omit", "read_plan", "repeats", "replays", "run_part",
           "runs_of", "settings", "status"]
