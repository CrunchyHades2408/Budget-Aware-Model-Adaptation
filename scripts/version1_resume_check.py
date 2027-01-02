"""Read-only check of the stored experiments of Version 1. Standard library only; imports nothing of the project and writes nothing into RESULTS.

    python scripts/version1_resume_check.py RESULTS --total 1660 --snapshot NEW_FILE.json     before the repeats: must find no trace of them
    python scripts/version1_resume_check.py RESULTS --total 1660 --against FILE.json          afterwards: everything is still the same

It compares the stored runs with the frozen execution set and with the plan of every part, reads every file of every run against the
hashes in its manifest, lists the policy configurations of every comparison group, and looks for remains of the repeats.
"""
import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

KEY = ("stream_id", "data_kind", "scenario", "generation_seed", "family", "policy", "detector", "delay", "profile", "model_seed")
BLOCK = ("data_kind", "scenario", "family", "delay", "profile", "model_seed")
EXAMPLE = ("real", None, "gradient_boosting", 0, "moderate", 42)           # the group named in the message of 2 January 2027
REPEATS = "v1_repeats"


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=Path)
    parser.add_argument("--total", type=int, required=True)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--against", type=Path)
    a = parser.parse_args()
    root, problems, files = a.results, [], {}
    final = read(root / "aggregates" / "version1" / "execution_set.json")
    runs = defaultdict(list)
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".") and p.name != "aggregates"):
        m = read(folder / "manifest.json")
        runs[m["experiment_id"]].append((folder.name, m))
        if m["experiment_id"] == REPEATS:
            continue
        files[f"{folder.name}/manifest.json"] = sha(folder / "manifest.json")
        names = {f["name"] for f in m["files"]} | {"manifest.json"}
        if {p.name for p in folder.iterdir()} != names:
            problems.append(f"{folder.name}: other files than in its manifest")
        for f in m["files"]:
            files[f"{folder.name}/{f['name']}"] = digest = sha(folder / f["name"]) if (folder / f["name"]).is_file() else "missing"
            if digest != f["sha256"]:
                problems.append(f"{folder.name}/{f['name']}: damaged or missing")
    total = 0
    for part, v in final["parts"].items():
        plan, stored = read(root / "aggregates" / f"v1_{part}" / "planned_runs.json"), runs[f"v1_{part}"]
        want = {tuple(r["key"][k] for k in KEY): r for r in plan["runs"]}
        have = Counter(tuple(m["key"][k] for k in KEY) for _, m in stored)
        status = Counter(m["status"] for _, m in stored)
        missing, extra, double = set(want) - set(have), set(have) - set(want), [k for k, n in have.items() if n > 1]
        wrong = [n for n, m in stored if (k := tuple(m["key"][x] for x in KEY)) in want and
                 (m["config_sha256"], m["config_ref"], m["data"], m["code"]["commit"], m["code"]["dirty"]) !=
                 (want[k]["config_sha256"], want[k]["config_ref"], want[k]["data"], final["commit"], False)]
        total += len(stored)
        ok = len(want) == len(stored) == v["runs"] and plan["commit"] == final["commit"] and not (missing or extra or double or wrong)
        print(f"{'ok     ' if ok else 'PROBLEM'} {part:16s} approved {v['runs']:4d}  planned {len(want):4d}  stored {len(stored):4d}  {dict(status)}"
              f"  missing {len(missing)}, extra {len(extra)}, double {len(double)}, different {len(wrong)}")
        if not ok:
            problems.append(f"{part}: stored runs are not those of the plan: missing {sorted(map(str, missing))[:3]}")
        groups = defaultdict(lambda: defaultdict(set))
        for _, m in stored:
            groups[tuple(m["key"][b] for b in BLOCK)][m["key"]["stream_id"]].add((m["key"]["policy"], m["key"]["detector"]))
        for g, streams in groups.items():
            everything = set().union(*streams.values())
            lacking = {s: sorted(map(str, everything - c)) for s, c in streams.items() if c != everything}
            if lacking:
                problems.append(f"{part}, {g}: configurations missing: {lacking}")
            if g == EXAMPLE:
                print(f"        group {g}: {len(streams)} streams x {len(everything)} policy configurations = {sum(map(len, streams.values()))} runs, "
                      f"lacking: {lacking or 'none'}")
    print(f"unique runs stored: {total}; execution set: {final['n_runs']}; approved: {a.total}")
    if not total == final["n_runs"] == a.total:
        problems.append("the number of unique runs is not the approved one")
    for p in sorted((root / "aggregates").rglob("*")):
        name = p.relative_to(root).as_posix()
        if p.is_file() and not name.startswith(f"aggregates/{REPEATS}/"):
            files[name] = sha(p)
    remains = {"repeat runs": len(runs[REPEATS]), "repeat folder in aggregates": int((root / "aggregates" / REPEATS).exists()),
               "unfinished run folders": sum(p.name.startswith(".tmp-") for p in root.iterdir())}
    print(f"remains of the repeats or of an interrupted run: {remains}")
    if a.against:
        before = read(a.against)["files"]
        changed = [n for n, h in before.items() if files.get(n) != h]
        print(f"files before: {len(before)}; changed or missing now: {len(changed)}; added since: {len(files.keys() - before.keys())}")
        problems += [f"changed since the snapshot: {n}" for n in changed[:10]]
    elif any(remains.values()):
        problems.append("there are remains; they have to be examined first")
    if a.snapshot and not problems:
        with open(a.snapshot, "x", encoding="utf-8") as f:
            json.dump({"execution_set_sha256": files["aggregates/version1/execution_set.json"], "files": files}, f, indent=0, sort_keys=True)
    for p in problems:
        print("PROBLEM", p)
    print(f"V1-RESUME-CHECK {len(files)} files, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
