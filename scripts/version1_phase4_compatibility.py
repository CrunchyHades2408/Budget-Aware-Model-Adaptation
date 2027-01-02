"""Does the code of Version 1 still read and reproduce Phase 4? (criterion E3; A-49, A-110)

    python scripts/version1_phase4_compatibility.py --phase4-results FOLDER --build FOLDER [--expect 444] [--replays 24]

The results folder is only read; no lock is taken and nothing is written. Every stored run is opened and checked, its metrics and compliance
are calculated again, and some runs, chosen by the hash of their ID, are replayed completely from their timing trace.
"""
import argparse
import hashlib
import sys
from pathlib import Path

from budget_adaptation.experiments import phase4_validation as V
from budget_adaptation.experiments.phase4_config import load_phase4_config, make_policy
from budget_adaptation.experiments.phase4_storage import verify_run
from budget_adaptation.experiments.pilot import load_streams
from budget_adaptation.experiments.timing_trace import replay_run
from budget_adaptation.persistence.runs_phase4 import read_enforced_run


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--phase4-results", type=Path, required=True)
    p.add_argument("--build", type=Path, required=True)
    p.add_argument("--expect", type=int, default=444)
    p.add_argument("--replays", type=int, default=24)
    a = p.parse_args()

    def files():
        return {x.relative_to(a.phase4_results).as_posix(): (x.stat().st_size, x.stat().st_mtime_ns) for x in a.phase4_results.rglob("*") if x.is_file()}
    before = files()
    runs = [read_enforced_run(x) for x in sorted(a.phase4_results.iterdir()) if x.is_dir() and not x.name.startswith(".") and x.name != "aggregates"]
    for r in runs:
        verify_run(r)
    print(f"stored Phase 4 runs opened, checked and calculated again: {len(runs)}", flush=True)
    config = load_phase4_config()
    planned = {}
    for which in "abc":
        for r in V.planned_runs(config, which):
            planned.setdefault((r.stream, r.family, r.delay, r.profile, r.configuration), r)
    streams, same = load_streams(config.phase3, a.build, list(planned.values())), 0
    by_stream = {s.stream_id: name for name, (s, _) in streams.items()}
    chosen = sorted(runs, key=lambda r: hashlib.sha256(r.run_id.encode()).hexdigest())[:a.replays]
    for r in chosen:
        k = r.manifest["key"]
        name = "p3_" + k["detector"] if k["detector"] else k["policy"]
        stream = streams[by_stream[k["stream_id"]]][0]
        policy, ref = make_policy(config, name, k["profile"])
        x = replay_run(r, {"stream": stream, "spec": V._spec(config, stream, k["family"]), "delay": k["delay"],
                           "window": config.phase3.models.training_window.size, "policy": policy, "config_ref": ref})
        same += x.identical
        print(f"replay {r.run_id}: {'identical' if x.identical else 'DIFFERENT ' + ','.join(x.different)}", flush=True)
    ok = len(runs) == a.expect and same == len(chosen) == a.replays and files() == before
    print(f"V1-PHASE4-COMPATIBILITY {len(runs)} runs, {same} of {len(chosen)} replays identical, folder unchanged: {files() == before}, ok: {ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
