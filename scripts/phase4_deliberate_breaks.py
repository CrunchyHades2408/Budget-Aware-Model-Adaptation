"""Deliberate breaks for the Phase 4 acceptance (M4f): each rule is switched off once, and a named test must notice it.

    python scripts/phase4_deliberate_breaks.py --out NEW_FILE.json

Every break is made in a temporary copy of the tracked source, tests and configuration; the repository itself is only read, and
its files are hashed before and after. First the unbroken copy must pass all tests used here. A break counts as detected only if
the expected test itself fails; a crash while collecting does not count. Exit code 0: every break was detected.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = "src/budget_adaptation/"
PARTS = ("src", "tests", "configs", "scripts", "pyproject.toml")
MANAGER, RUNS, STORE, STRESS, WORKER = ("tests/unit/test_enforcing_manager.py", "tests/integration/test_enforced_runs.py",
                                        "tests/integration/test_phase4_storage.py", "tests/integration/test_phase4_stress.py",
                                        "tests/unit/test_fit_worker.py")
CASE = STRESS + "::test_case"
# (name, file, text, replacement, test that must fail)
BREAKS = [
    ("admission bypass", "budget/enforcing.py", "        if reason is None:\n            self._admitted = origin_idx, own",
     "        reason = None\n        if reason is None:\n            self._admitted = origin_idx, own", CASE + "[remaining time below the estimate]"),
    ("deployment limit exceeded", "budget/enforcing.py", "reason = (COUNT_EXHAUSTED if self._deployed >= self.budget.max_deployments",
     "reason = (COUNT_EXHAUSTED if self._deployed > self.budget.max_deployments", RUNS + "::test_deployment_limit_holds_and_blocks_are_logged"),
    ("time limit exceeded", "budget/enforcing.py", "TIME_INSUFFICIENT if self._remaining_s < own", "TIME_INSUFFICIENT if self._remaining_s < 0",
     RUNS + "::test_time_limit_holds"),
    ("failed fit not charged", "budget/enforcing.py", "        self._charged_s += fit.fit_s\n",
     "        self._charged_s += fit.fit_s if fit.outcome == W.COMPLETED else 0.0\n",
     RUNS + "::test_failed_candidate_is_logged_charged_and_followed_by_the_cooldown"),
    ("rejected candidate deployed", "experiments/updates.py", "if not evaluation.accepted:", "if False:",
     RUNS + "::test_rejected_candidate_is_never_used"),
    ("timed-out candidate accepted", "budget/worker.py", "if allowance_s is not None and result.fit_s > allowance_s:", "if False:", WORKER),
    ("unreleased labels exposed", "streams/gate.py", "        self._tracker.advance_to(self.clock + 1)\n",
     "        self._tracker.advance_to(self.clock + 1 + self.delay)\n", RUNS + "::test_holdout_is_the_latest_labels_and_never_reaches_the_worker[5]"),
    ("holdout inside the training rows", "models/holdout.py", "TrainingRows(rows.origin_idx[:-h], rows.X[:-h], rows.y[:-h])",
     "TrainingRows(rows.origin_idx[h:], rows.X[h:], rows.y[h:])", RUNS + "::test_holdout_split_and_its_limits"),
    ("cooldown one session short", "policies/baap.py", "if since is not None and since < p.c:", "if since is not None and since < p.c - 1:",
     RUNS + "::test_every_decision_of_a_run_matches_the_formulas[0]"),
    ("wrong reason code", "experiments/updates.py", 'getattr(fit, "reason_code", None) or "R_FIT_FAILED"', '"R_FIT_FAILED"',
     CASE + "[worker crash in the fit]"),
    ("missing timeline event", "experiments/phase4_storage.py", 'if d["reason_code"] == "R_CANDIDATE_NOT_BETTER":', "if False:",
     STRESS + "::test_baap_accepts_rejects_and_cools_down"),
    ("blocked request not logged", "budget/enforcing.py", "        self._log(origin_idx, ADMISSION_GRANTED if reason is None else ADMISSION_BLOCKED,",
     "        if reason is None: self._log(origin_idx, ADMISSION_GRANTED,", RUNS + "::test_deployment_limit_holds_and_blocks_are_logged"),
    ("invalid worker answer accepted", "budget/worker.py", "for name, value in expected.items():", "for name, value in ():", WORKER),
    ("worker with other code accepted", "budget/worker.py", "if hello.get(name) != mine:", "if False:", WORKER),
    ("replay difference not reported", "experiments/timing_trace.py", "tuple(n for n in old if old[n] != new[n])", "()",
     STORE + "::test_a_changed_last_time_gives_another_digest"),
    ("replay does not compare the job with the trace", "experiments/timing_trace.py", "        if here != there:\n", "        if False:\n",
     STORE + "::test_an_inconsistent_trace_stops_the_replay"),
    ("damaged trace accepted", "experiments/timing_trace.py", 'if sha256_bytes(canonical_json_bytes(content)) != trace["content_sha256"]:',
     "if False:", STORE + "::test_a_damaged_trace_and_other_settings_are_refused"),
    ("missing stock hidden in an aggregate", "reporting/budget_tables.py", '"n_expected": len(members)', '"n_expected": len(done)',
     STORE + "::test_group_sums_by_hand"),
    ("custom budget read as a multiple of tau_ref", "budget/profiles.py", "request.max_deployments, request.max_charged_seconds\n",
     "request.max_deployments, request.max_charged_seconds * tau_ref_s\n", "tests/unit/test_budget_profiles.py"),
    ("Phase 3 run read as a Phase 4 run", "persistence/runs_phase4.py", 'm["schema_version"] != MANIFEST_VERSION:',
     'm["schema_version"] not in (1, 2):', STORE + "::test_the_two_readers_refuse_each_other"),
    ("overrun hidden in the compliance report", "evaluation/compliance.py", '"time": not any(x > 0 for x in overrun)', '"time": True',
     CASE + "[timeout, stopped]"),
]


def tree_hash(root):
    digest = hashlib.sha256()
    for part in PARTS:
        for p in sorted([root / part] if (root / part).is_file() else (root / part).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts and ".egg-info" not in str(p):
                digest.update(p.relative_to(root).as_posix().encode() + b"\0" + hashlib.sha256(p.read_bytes()).digest())
    return digest.hexdigest()


def copy_to(folder):
    for part in PARTS:
        if (ROOT / part).is_file():
            shutil.copy2(ROOT / part, folder / part)
        else:
            shutil.copytree(ROOT / part, folder / part, ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))


def run_tests(folder, tests):
    env = {**os.environ, "PYTHONPATH": str(folder / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "-rf", "--tb=line", *tests], cwd=folder, env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    except subprocess.TimeoutExpired:
        return None, []
    return p.returncode, [x for x in p.stdout.splitlines() if x.startswith(("FAILED", "ERROR"))] or p.stdout.splitlines()[-3:]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True, help="new JSON file")
    parser.add_argument("--only", help="only breaks whose name contains this text; no evidence")
    a = parser.parse_args()
    before, rows, started = tree_hash(ROOT), [], time.strftime("%Y-%m-%dT%H:%M:%S%z")
    for name, file, old, _, _ in BREAKS:
        n = (ROOT / SRC / file).read_text(encoding="utf-8").count(old)
        if n != 1:
            sys.exit(f"{name}: the text to change occurs {n} times in {file}")
    chosen = [b for b in BREAKS if not a.only or a.only in b[0]]
    with tempfile.TemporaryDirectory(prefix="p4brk", ignore_cleanup_errors=True) as t:
        folder = Path(t) / "r"
        folder.mkdir()
        copy_to(folder)
        code, last = run_tests(folder, sorted({b[4] for b in chosen}))
        print(f"unbroken copy: {'passes' if code == 0 else 'FAILS'}  {last[-1] if last else ''}", flush=True)
        if code != 0:
            return 1
        for name, file, old, new, test in chosen:
            path = folder / SRC / file
            original = path.read_bytes()
            path.write_bytes(original.decode("utf-8").replace(old, new).encode("utf-8"))
            code, last = run_tests(folder, [test])
            path.write_bytes(original)
            detected = code == 1 and last[0].startswith(f"FAILED {test.split('::')[0]}")
            restored = tree_hash(folder) == before
            rows.append({"break": name, "file": SRC + file, "changed_to": new.strip(), "expected_test": test, "detected": detected,
                         "failed_test": last[0][:300] if last else None, "restored": restored})
            print(f"{'DETECTED' if detected and restored else 'MISSED'}  {name}  |  {last[0][:150] if last else code}", flush=True)
    unchanged = tree_hash(ROOT) == before
    ok = all(r["detected"] and r["restored"] for r in rows) and unchanged
    with open(a.out, "x", encoding="utf-8", newline="\n") as f:
        json.dump({"schema_version": 1, "started": started, "source_sha256": before, "repository_unchanged": unchanged, "complete": not a.only,
                   "n": len(rows), "detected": sum(r["detected"] for r in rows), "breaks": rows}, f, indent=1)
    print(f"P4-BREAKS {sum(r['detected'] for r in rows)} of {len(rows)} detected; repository unchanged: {unchanged}", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
