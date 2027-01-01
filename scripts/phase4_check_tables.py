"""Independent check of the Phase 4 budget tables (M4f). Uses only PyArrow, csv and json, and nothing of the package.

    python scripts/phase4_check_tables.py RESULTS EXPERIMENT [--streams N]

Every value is worked out again from the raw tables of the runs (attempts, decisions, predictions, timings) and the budget in
``config.json``, and compared with ``runs.csv`` and ``groups.csv``. ``--streams`` is the number of streams every group must have.
"""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

import pyarrow.parquet as pq

KEYS = ("data_kind", "scenario", "family", "delay", "profile", "model_seed", "policy", "detector")


def rows(folder, name):
    return pq.read_table(folder / f"{name}.parquet").to_pylist()


def near(a, b):
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)


def one_run(folder):
    """The facts of one completed run, from its raw tables."""
    limit = json.loads((folder / "config.json").read_bytes())["budget"]
    attempts, decisions = rows(folder, "attempts"), rows(folder, "decisions")
    scored = [p for p in rows(folder, "predictions") if p["y_true"] is not None]
    timings = rows(folder, "timings")
    charged = math.fsum(a["charged_s"] for a in attempts)
    deployed = sum(d["decision"] == "RETRAIN" for d in decisions)
    over = max(0.0, charged - limit["max_charged_seconds"])
    out = {
        "allocated_deployments": limit["max_deployments"], "allocated_s": limit["max_charged_seconds"], "used_deployments": deployed,
        "charged_s": charged, "remaining_deployments": limit["max_deployments"] - deployed,
        "remaining_s": max(0.0, limit["max_charged_seconds"] - charged), "attempts": len(attempts),
        "timeouts": sum(a["outcome"] == "timeout" for a in attempts),
        "rejected_candidates": sum(a["accepted"] is False for a in attempts),
        "blocked_by_deployments": sum(d["reason_code"] == "R_BUDGET_COUNT_EXHAUSTED" for d in decisions),
        "blocked_by_time": sum(d["reason_code"] == "R_BUDGET_TIME_INSUFFICIENT" for d in decisions), "overrun_s": over,
        "within_deployments": deployed <= limit["max_deployments"], "within_time": over == 0.0,
        "uncharged_worker_start_s": math.fsum(t["wall_s"] for t in timings if t["item"] == "worker_start"),
        "uncharged_policy_s": math.fsum(d["policy_us"] for d in decisions) / 1e6,
        "mae_model": math.fsum(abs(p["y_true"] - p["y_hat"]) for p in scored) / len(scored)}
    problems = []
    left_s, left_k = limit["max_charged_seconds"], limit["max_deployments"]
    for a in attempts:                                      # both limits, before every single fit
        if left_k < 1 or a["est_cost_s"] > left_s + 1e-12:
            problems.append(f"attempt {a['attempt_idx']} started without enough budget")
        if a["deployed"] and a["charged_s"] > left_s + 1e-12:
            problems.append(f"attempt {a['attempt_idx']} was deployed although it broke the time limit")
        left_s, left_k = max(0.0, left_s - a["charged_s"]), left_k - a["deployed"]
    if sum(a["deployed"] for a in attempts) != deployed:
        problems.append("attempts and decisions disagree about the deployments")
    if len(decisions) != len({d["origin_idx"] for d in decisions}) or any(d["reason_code"] is None for d in decisions):
        problems.append("not exactly one decision with a reason per session")
    return out, problems


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("results", type=Path)
    p.add_argument("experiment")
    p.add_argument("--streams", type=int)
    a = p.parse_args()
    (tables,) = (a.results / "aggregates" / a.experiment / "budget_tables").iterdir()
    problems, mine, checked = [], {}, 0
    with open(tables / "runs.csv", encoding="utf-8", newline="") as f:
        listed = list(csv.DictReader(f))
    folders = {d.name for d in a.results.iterdir() if (d / "manifest.json").is_file()
               and json.loads((d / "manifest.json").read_bytes())["experiment_id"] == a.experiment}
    if folders != {r["run_id"] for r in listed if r["run_id"]}:
        problems.append("runs.csv and the run folders name different runs")
    for r in listed:
        group = mine.setdefault(tuple(r[k] for k in KEYS), [])
        if r["status"] != "completed":
            continue
        facts, found = one_run(a.results / r["run_id"])
        problems += [f"{r['run_id']}: {x}" for x in found]
        for name, value in facts.items():
            checked += 1
            if not near(float(r[name]), float(value)):
                problems.append(f"{r['run_id']}: {name} is {r[name]}, the raw tables give {value}")
        group.append((r["stream_id"], facts))
    with open(tables / "groups.csv", encoding="utf-8", newline="") as f:
        groups = list(csv.DictReader(f))
    if sorted(tuple(g[k] for k in KEYS) for g in groups) != sorted(mine):
        problems.append("groups.csv has other groups")
    for g in groups:
        name, members = tuple(g[k] for k in KEYS), mine.get(tuple(g[k] for k in KEYS), [])
        facts = [x for _, x in members]
        want = {"n_completed": len(facts), "allocated_s_sum": math.fsum(x["allocated_s"] for x in facts),
                "charged_s_sum": math.fsum(x["charged_s"] for x in facts),
                "used_deployments_sum": sum(x["used_deployments"] for x in facts),
                "allocated_deployments_sum": sum(x["allocated_deployments"] for x in facts),
                "timeouts_sum": sum(x["timeouts"] for x in facts), "overrun_s_sum": math.fsum(x["overrun_s"] for x in facts),
                "n_streams_with_overrun": sum(x["overrun_s"] > 0 for x in facts),
                "n_compliant": sum(x["within_time"] and x["within_deployments"] for x in facts)}
        if facts:
            want |= {"charged_s_mean": want["charged_s_sum"] / len(facts), "remaining_s_min": min(x["remaining_s"] for x in facts),
                     "remaining_deployments_min": min(x["remaining_deployments"] for x in facts),
                     "charged_of_allocated": want["charged_s_sum"] / want["allocated_s_sum"],
                     "mae_model_mean": math.fsum(x["mae_model"] for x in facts) / len(facts)}
        for column, value in want.items():
            checked += 1
            if not near(float(g[column]), float(value)):
                problems.append(f"group {name}: {column} is {g[column]}, the raw tables give {value}")
        if a.streams is not None and (len({s for s, _ in members}) != a.streams or int(g["n_expected"]) != a.streams):
            problems.append(f"group {name}: {len({s for s, _ in members})} of {a.streams} streams")
    for line in problems[:20]:
        print("PROBLEM", line)
    print("P4-INDEPENDENT-CHECK", json.dumps({"experiment": a.experiment, "runs": len(listed), "groups": len(groups),
                                              "values_checked": checked, "problems": len(problems)}))
    return 1 if problems or not listed else 0


if __name__ == "__main__":
    sys.exit(main())
