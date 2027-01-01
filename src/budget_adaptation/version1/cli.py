"""Version 1 from the command line: ``bama-v1`` or ``python -m budget_adaptation.version1.cli``.

    plan                       numbers of the approved plan; reads no data
    demo [--strong]            one short run with BAAP-v1, its replay, and refused requests for reserved data (no evidence);
                               --strong shows the artificial control, once its experiment runs are stored
    smoke                      one run of every kind outside the artificial control, with replays, tables and figures, in a temporary folder
    calibrate [gate|all]       reference fit times of every stream and family, once
    gate                       Gate S: 120 runs, replays and the decision by the fixed limits
    freeze [--reason TEXT]     write the final execution set; --reason only if Gate S failed without a defect
    omit PART --reason TEXT    leave out one optional part for lack of time, before its first run
    run PART [--limit N]       carry out one part of the execution set; continues where it stopped
    repeats | replays          24 independent repeats; 170 replays
    tables | figures           from the stored runs; the same runs always give the same tables
    verify                     every stored run is opened, checked and calculated again
    status                     what is stored

Experiments are only started here, never from the dashboard (A-16). Validation data only: reserved data is refused by the loader.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from ..budget.calibration import CalibrationError
from ..experiments.config import ConfigError
from ..experiments.phase4_storage import run_and_store_enforced, verify_run
from ..experiments.phase4_validation import calibrate_all, read_calibration
from ..experiments.timing_trace import ReplayError, replay_run
from ..persistence.reader import RunReader
from ..persistence.runs import COMPLETED, ResultsFolder, StorageError
from ..reporting.aggregates import AggregateError
from ..streams.data import StreamError, synthetic_stream
from ..synthetic.generator import generate
from . import driver as D
from . import plan as P
from . import tables as T


def _say(text: str) -> None:
    print(f"{dt.datetime.now():%H:%M:%S} {text}", flush=True)


def _calibrations(results: ResultsFolder, config: P.V1Config, streams, runs) -> dict:
    return {k: read_calibration(results, config.phase4, streams[k[0]][0], k[1]) for k in dict.fromkeys((r.stream, r.family) for r in runs)}


def refused_requests(config: P.V1Config) -> list[str]:
    """Three requests for data that Version 1 may not use. Every one must be refused before anything is read."""
    out = []
    tries = (("reserved test seed 2000 in the plan", lambda: P.check_roles([P.V1Run("x2_core", (P.SYNTHETIC, "none", 2000), "ridge", 0, "moderate", "p0_no_retraining")])),
             ("consumed design seed 900", lambda: P.check_roles([P.V1Run("gate_s", (P.SYNTHETIC, P.STRONG, 900), "ridge", 0, "moderate", "p0_no_retraining")])),
             ("reserved test seed 2000 at the loader", lambda: synthetic_stream(_labelled_as_test(config))))
    for name, attempt in tries:
        try:
            attempt()
        except (P.PlanError, StreamError) as e:
            out.append(f"refused: {name} ({e})")
        else:
            raise D.DriverError(f"NOT refused: {name}")
    return out


def _labelled_as_test(config: P.V1Config):
    """A stream of an ordinary seed whose label is changed to 2000, so that no reserved stream is ever generated."""
    import dataclasses
    made = generate(P.scenario_config(config, "none", 1000))
    return dataclasses.replace(made, meta={**made.meta, "seed": 2000})


def demo(config: P.V1Config, strong: bool = False) -> int:
    """Under a minute. A synthetic stream that Phases 3 and 4 already used, or the artificial control; the result is not stored."""
    part, scenario = ("x2_strong", P.STRONG) if strong else ("x2_core", "concept_abrupt_medium")
    run = P.V1Run(part, (P.SYNTHETIC, scenario, 1000), "ridge", 0, "moderate", "p4_baap_v1")
    _say(f"one synthetic stream with a known change ({scenario}); Ridge; BAAP-v1; moderate budget")
    streams = P.load_v1_streams(config, None, [run])
    with tempfile.TemporaryDirectory(prefix="v1demo") as folder, ResultsFolder(Path(folder) / "r") as results:
        _say("measuring the reference fit time (seven fits in fresh processes) ...")
        calibrations = calibrate_all(results, config.phase4, streams, [run])
        s = D.settings(config, streams, calibrations, run)
        _say(f"budget: {s['budget'].max_deployments} deployments and {s['budget'].max_charged_seconds:.4f} s of fitting")
        stored = run_and_store_enforced(results, experiment_id="v1_demo", **s)
        from .measures import run_measures
        m = run_measures(stored)
        for d in RunReader(results.root).run(stored.run_id).frame("decisions").itertuples():
            if d.decision != "WAIT":
                change = m["first_change"]
                _say(f"  session {d.origin_idx} ({d.origin_idx - change:+d} from the change): {d.decision:8s} {d.reason_code}; left: "
                     f"{d.remaining_deployments} deployments, {d.remaining_s:.4f} s before this decision")
        _say(f"stored and verified: {stored.run_id}")
        _say(f"deployments {m['deployments']}, rejected {m['rejected_candidates']}, charged {m['charged_s']:.4f} s, within budget: {bool(m['compliant'])}")
        x = replay_run(stored, D.settings(config, streams, calibrations, run))
        _say(f"replay from the timing trace: {'IDENTICAL' if x.identical else 'DIFFERENT'} ({x.digest[:16]})")
        for line in refused_requests(config):
            _say(line)
    return 0 if x.identical else 1


def smoke(config: P.V1Config, build: Path, pilot_table: Path) -> int:
    """Every kind of run once, and the whole chain behind it. In a temporary folder; nothing of it is evidence.

    The artificial control and the seeds of Gate S are left out: nobody may see them before the gate is carried out."""
    chosen: list[P.V1Run] = []
    parts = [p.name for p in P.PARTS if not p.strong]
    for part in parts:
        seen = set()
        for r in P.planned_runs(config, part):
            kind = (r.stream[0] if r.stream[0] == P.REAL else r.stream[1], r.family, r.delay, r.budget, r.configuration)
            heavy = r.family == "random_forest" and r.configuration in ("p0_no_retraining", "p3_adwin", "p3_page_hinkley", "p2_error_threshold")
            if r.part in ("x2_core", "x1_strict", "x1_moderate") and (heavy or (r.family == "random_forest" and r.part != "x1_moderate")):
                continue
            if kind not in seen:
                seen.add(kind)
                chosen.append(r)
    streams = P.load_v1_streams(config, build, chosen)
    _say(f"V1 smoke: {len(chosen)} runs on {len(streams)} streams")
    ok = True
    with tempfile.TemporaryDirectory(prefix="v1s") as folder, ResultsFolder(Path(folder) / "r") as results:
        calibrations = calibrate_all(results, config.phase4, streams, chosen, say=_say)
        for part in parts:
            runs = [r for r in chosen if r.part == part]
            count = D.carry_out(results, config, streams, calibrations, runs, experiment=D.experiment_of(part), say=_say)
            replayed = D.replay_runs(results, config, streams, calibrations, D.draw(runs, min(4, len(runs))), experiment=D.experiment_of(part), say=_say)
            ok &= count["completed"] == len(runs) and all(x["identical"] for x in replayed)
        for part in parts:
            for r in D.runs_of(results.root, D.experiment_of(part)):
                verify_run(r)
        # tables and figures need a frozen set; this one exists only in the temporary folder and says so
        D._write(D.decision_folder(results) / D.SET_FILE, {
            "schema_version": 1, "frozen_at": D._now(), "commit": "smoke", "gate_s_passed": True, "omitted_by_gate": {}, "n_runs": 1340,
            "parts": {p: {"runs": P.PART[p].size, "essential": P.PART[p].essential} for p in parts}, "repeats": [], "replays": []})
        made, summary = T.build(results, pilot_table, allow_incomplete=True)
        from .figures import draw_all
        drawn = draw_all(RunReader(results.root))
        ok &= summary["counts"]["completed"] == len(chosen) and len(drawn) >= 9
    for line in refused_requests(config):
        _say(line)
    _say(f"V1-SMOKE {'ok' if ok else 'NOT OK'} {len(chosen)} runs, {len(drawn)} figures")
    return 0 if ok else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bama-v1", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["plan", "demo", "smoke", "calibrate", "gate", "freeze", "omit", "run", "repeats", "replays", "tables", "figures",
                                           "verify", "status"])
    parser.add_argument("name", nargs="?", help="a part for 'run' and 'omit'; gate or all for 'calibrate'")
    parser.add_argument("--build", type=Path, help="Phase 1 build of record")
    parser.add_argument("--results", type=Path, help="results folder of Version 1, outside OneDrive")
    parser.add_argument("--pilot-table", type=Path, help="accepted model_comparison.csv of Phase 3")
    parser.add_argument("--reason")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--strong", action="store_true", help="demo: the artificial control")
    a = parser.parse_args(argv)
    config = P.load_v1_config()

    def needs(*names: str) -> None:
        missing = [n for n in names if getattr(a, n) is None]
        if missing:
            parser.error(f"'{a.action}' needs {', '.join('--' + m.replace('_', '-') if m != 'name' else 'a name' for m in missing)}")
    if a.action == "plan":
        _say(f"V1-PLAN {json.dumps(P.totals(config))}")
        for p in P.PART.values():
            _say(f"  {p.group:7s} {p.name:16s} {p.size:4d} runs  {'essential' if p.essential else 'optional '}  {p.text}")
        return 0
    if a.action == "demo":
        return demo(config, a.strong)
    if a.action == "smoke":
        needs("build", "pilot_table")
        return smoke(config, a.build, a.pilot_table)
    needs("results")
    if a.action == "status":
        _say(f"V1-STATUS {json.dumps(D.status(a.results))}")
        return 0
    gate_runs = P.planned_runs(config, P.GATE.name)
    with ResultsFolder(a.results) as results:
        if a.action == "calibrate":
            needs("name", "build")
            runs = list(gate_runs) if a.name == "gate" else [r for p in D.execution_set(results)["parts"] for r in P.planned_runs(config, p)]
            made = calibrate_all(results, config.phase4, P.load_v1_streams(config, a.build, runs), runs, say=_say)
            _say(f"V1-CALIBRATIONS {len(made)}")
            return 0
        if a.action == "gate":
            streams = P.load_v1_streams(config, None, gate_runs)
            out = D.gate(results, config, streams, _calibrations(results, config, streams, gate_runs), say=_say)
            for f, v in out["families"].items():
                _say(f"  {f}: " + ", ".join(f"{k} {x:.4f}" if type(x) is float else f"{k} {x}" for k, x in v.items() if type(x) is not list))
            _say(f"V1-GATE-S {'PASSED' if out['passed'] else 'NOT PASSED'} {json.dumps(out['criteria'])} overruns {out['n_overruns']}")
            return 0 if out["passed"] else 3
        if a.action == "freeze":
            out = D.freeze(results, config, strong_omitted_reason=a.reason)
            _say(f"V1-SET {out['n_runs']} runs, {len(out['repeats'])} repeats, {len(out['replays'])} replays, parts {list(out['parts'])}")
            return 0
        if a.action == "omit":
            needs("name", "reason")
            _say(f"V1-OMITTED {json.dumps(D.omit(results, a.name, a.reason))}")
            return 0
        if a.action in ("run", "repeats", "replays"):
            final = D.execution_set(results)
            if final is None:
                raise D.DriverError("the execution set is not frozen: gate and freeze come first")
            if a.action == "run":
                needs("name")
                if a.name not in P.PART or a.name == P.GATE.name:
                    parser.error(f"unknown part {a.name!r}")
            runs = P.planned_runs(config, a.name) if a.action == "run" else D.by_name(config, final[a.action])
            needs(*(["build"] if any(r.stream[0] == P.REAL for r in runs) else []))
            streams = P.load_v1_streams(config, a.build, runs)
            calibrations = _calibrations(results, config, streams, runs)
            if a.action == "run":
                _say(f"V1-COUNTS {a.name} {json.dumps(D.run_part(results, config, streams, calibrations, a.name, say=_say, limit=a.limit))}")
                return 0
            out = getattr(D, a.action)(results, config, streams, calibrations, say=_say)
            _say(f"V1-{a.action.upper()} {json.dumps({k: v for k, v in out.items() if k != 'pairs'})}")
            return 0 if a.action == "repeats" or out["identical"] == out["planned"] else 1
        if a.action == "verify":
            final, n, bad = D.execution_set(results), 0, 0
            for e in [D.experiment_of(P.GATE.name), *(D.experiment_of(p) for p in (final["parts"] if final else {})), D.REPEATS]:
                for r in D.runs_of(results.root, e):
                    n += 1
                    if r.status == COMPLETED:
                        verify_run(r)
                    else:
                        bad += 1
                        _say(f"failed run: {r.run_id}: {r.manifest['error']}")
            _say(f"V1-VERIFIED {n} runs, {bad} failed")
            return 0
        if a.action == "tables":
            needs("pilot_table")
            folder, summary = T.build(results, a.pilot_table)
            _say(f"V1-TABLES {folder} {json.dumps(summary['counts'])} {json.dumps(summary['tests'])}")
            return 0
        from .figures import draw_all
        _say(f"V1-FIGURES {len(draw_all(RunReader(results.root)))}")
        return 0


def entry() -> None:
    try:
        sys.exit(main())
    except (ConfigError, D.DriverError, T.TableError, StorageError, AggregateError, CalibrationError, ReplayError, StreamError) as error:
        sys.exit(f"stopped: {error}")


if __name__ == "__main__":
    entry()
