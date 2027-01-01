"""Does the Phase 4 code still read and reproduce Phase 3? (M4f; A-49, A-112)

    python scripts/phase4_phase3_compatibility.py --phase3-results FOLDER --build FOLDER --work NEW_FOLDER

The Phase 3 results folder is only read. It is copied into ``--work``, a new folder outside OneDrive, because opening a results
folder writes its lock file. In the copy, with the code of this repository:

1. every stored run is opened and checked, and its metrics are calculated again (800 expected);
2. the comparison tables are calculated again and must have the same content and the same code fingerprint;
3. the 40 INFY runs of the pilot are carried out again and compared with the stored ones, everything except measured times.

At the end the original folder must have the same files with the same hashes as at the beginning.
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

from budget_adaptation.evaluation.metrics import metrics_extension, verify_metrics
from budget_adaptation.experiments import pilot as P
from budget_adaptation.experiments.config import load_phase3_config
from budget_adaptation.experiments.storage import run_and_store
from budget_adaptation.persistence.runs import COMPLETED, ResultsFolder, read_run
from budget_adaptation.reporting.generations import verify_aggregates


def say(text):
    print(text, flush=True)


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file()}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("--phase3-results", "--build", "--work"):
        parser.add_argument(name, type=Path, required=True)
    parser.add_argument("--stock", default="INFY")
    parser.add_argument("--expect", type=int, nargs=2, default=(800, 40), metavar=("STORED", "REPEATED"))
    a = parser.parse_args()
    config = load_phase3_config()
    experiment = config.pilot.experiment_id
    before = hashes(a.phase3_results)
    a.work.mkdir()
    shutil.copytree(a.phase3_results, a.work / "phase3")
    ok = hashes(a.work / "phase3") == before
    say(f"copied {len(before)} files; copy identical: {ok}")
    runs = [read_run(p) for p in sorted((a.work / "phase3").iterdir()) if p.is_dir() and not p.name.startswith(".") and p.name != "aggregates"]
    for r in runs:
        if r.status == COMPLETED:
            verify_metrics(r)
    versions = sorted({r.manifest["schema_version"] for r in runs})
    say(f"stored Phase 3 runs verified: {len(runs)}, manifest versions {versions}")
    ok &= len(runs) == a.expect[0] and versions == [1]
    with ResultsFolder(a.work / "phase3") as results:
        v = verify_aggregates(results, experiment)
    say(f"comparison tables {v['generation_id']}: content reproduced {v['content_reproduced']}, same code {v['same_code']}, "
        f"same builder environment {v['same_builder_environment']}, differences {v['identity_differences']}")
    ok &= v["content_reproduced"] is True and v["same_code"] is True
    stored = {P._id(r.manifest["key"]): r for r in runs if r.manifest["experiment_id"] == experiment}
    chosen = [r for r in P.pilot_runs(config) if r.stream == (P.REAL, a.stock)]
    streams, different = P.load_streams(config, a.build, chosen), []
    with ResultsFolder(a.work / "again") as results:
        for n, r in enumerate(chosen, 1):
            new = run_and_store(results, experiment_id=experiment, extension=metrics_extension, **P._settings(config, streams, r))
            first, again = P._deterministic(stored[P._id(new.manifest["key"])]), P._deterministic(new)
            items = sorted(k for k in first.keys() | again.keys() if first.get(k) != again.get(k))
            different += [[new.run_id, items]] if items else []
            say(f"{n}/{len(chosen)} {r.family} D={r.delay} {r.policy} {r.detector or '-'}: {'identical' if not items else items}")
    untouched = hashes(a.phase3_results) == before
    ok &= untouched and not different and len(chosen) == a.expect[1]
    say("P4-PHASE3-COMPATIBILITY " + json.dumps({
        "stored_runs": len(runs), "generation": v["generation_id"], "tables_reproduced": v["content_reproduced"], "same_code": v["same_code"],
        "repeated": len(chosen), "identical": len(chosen) - len(different), "different": different, "original_unchanged": untouched, "ok": bool(ok)}))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
