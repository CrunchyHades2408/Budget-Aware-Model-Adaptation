"""Independent check of the results of Version 1: separate code that imports nothing of the project (criteria E5, P5-2, P5-3, P5-5, P5-9).

    python scripts/version1_check_results.py RESULTS_FOLDER

It reads the stored runs directly, calculates errors, comparisons, tests and counts again, and compares them with the tables. It also checks the
rules that every run must obey: limits, acceptance, seed roles, sessions before the reserved period, and one plan per part.
"""
import csv
import itertools
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

ROOT = Path(sys.argv[1])
BASE = ROOT / "aggregates" / "version1"
problems, checked = [], Counter()


def check(ok, what, kind):
    checked[kind] += 1
    if not ok:
        problems.append(f"{kind}: {what}")


def near(a, b):
    return a is not None and b is not None and abs(a - b) <= 1e-9 * max(1e-9, abs(a), abs(b))


def rows(path):
    with open(path, encoding="utf-8", newline="") as f:
        return [{k: (None if v == "" else v) for k, v in r.items()} for r in csv.DictReader(f)]


def number(x):
    return None if x is None else float(x)


frozen = json.loads((BASE / "execution_set.json").read_bytes())
gate = json.loads((BASE / "gate_s.json").read_bytes()) if (BASE / "gate_s.json").is_file() else None
omitted = {p.stem.removeprefix("omitted_") for p in BASE.glob("omitted_*.json")}
parts = {n: v["runs"] for n, v in frozen["parts"].items() if n not in omitted}
tables = BASE / "tables" / json.loads((BASE / "current.json").read_bytes())["tables"]
table = {r["run_id"]: r for r in rows(tables / "runs.csv")}

# ------------------------------------------------------------------ every stored run
runs, stored, roles = {}, Counter(), defaultdict(set)
for folder in sorted(p for p in ROOT.iterdir() if p.is_dir() and not p.name.startswith(".") and p.name != "aggregates"):
    m = json.loads((folder / "manifest.json").read_bytes())
    part, k = m["experiment_id"].removeprefix("v1_"), m["key"]
    stored[part, m["status"]] += 1
    check(m["code"]["dirty"] is False, folder.name, "clean commit")
    if k["data_kind"] == "synthetic":
        roles["gate" if part == "gate_s" else "experiments"].add(k["generation_seed"])
    if m["status"] != "completed":
        continue
    p = pq.read_table(folder / "predictions.parquet").to_pylist()
    d = pq.read_table(folder / "decisions.parquet").to_pylist()
    a = pq.read_table(folder / "attempts.parquet").to_pylist()
    config = json.loads((folder / "config.json").read_bytes())
    b, params = config["budget"], config["policy"]["parameters"]
    if k["data_kind"] == "real":
        check(max(str(x["origin_date"]) for x in d) < "2022-01-01", folder.name, "sessions before the reserved period")
    ok = [x for x in p if x["label_status"] == "revealed"]
    square = {x["origin_idx"]: (x["y_true"] - x["y_hat"]) ** 2 for x in ok}
    zero = {x["origin_idx"]: x["y_true"] ** 2 for x in ok}
    change = json.loads((folder / "ground_truth_ref.json").read_bytes())["change_points"] if k["data_kind"] == "synthetic" else []
    after = [s for s in square if change and s >= change[0]]
    deployed = [x for x in d if x["decision"] == "RETRAIN"]
    charged = 0.0
    for x in a:                                             # both limits, from the attempts alone
        left = max(0.0, b["max_charged_seconds"] - charged)
        check(x["est_cost_s"] <= left, folder.name, "admission within the remaining time")
        check(not (x["deployed"] and x["charged_s"] > left), folder.name, "no deployment after an overrun")
        charged += x["charged_s"]
        if k["policy"].startswith("p4_baap_v1") and x["holdout_mae_candidate"] is not None:
            better = x["holdout_mae_candidate"] <= (1 - params["delta_acc"]) * x["holdout_mae_current"]
            check(x["accepted"] == (True if k["policy"].endswith("accept_all") else better), folder.name, "acceptance rule")
    check(len(deployed) <= b["max_deployments"], folder.name, "deployment limit")
    check(len(deployed) == sum(x["deployed"] for x in a), folder.name, "deployments in both tables")
    r = {"part": part, "key": k, "square": square, "n": len(ok), "rmse": math.sqrt(math.fsum(square.values()) / len(ok)),
         "zero": math.sqrt(math.fsum(zero.values()) / len(ok)), "after": math.sqrt(math.fsum(square[s] for s in after) / len(after)) if after else None,
         "deployments": len(deployed), "charged": charged}
    runs[folder.name] = r
    if part in parts:
        t = table.get(folder.name)
        check(t is not None, folder.name, "run is in runs.csv")
        if t:
            check(near(number(t["rmse_model"]), r["rmse"]) and near(number(t["rmse_vs_zero"]), r["rmse"] / r["zero"]), folder.name, "RMSE")
            check((r["after"] is None) == (t["rmse_after"] is None) and (r["after"] is None or near(number(t["rmse_after"]), r["after"])), folder.name,
                  "RMSE after the change")
            check(int(t["deployments"]) == r["deployments"] and near(number(t["charged_s"]) + 1, r["charged"] + 1), folder.name, "deployments and charged time")

for part, n in parts.items():
    check(stored[part, "completed"] + stored[part, "failed"] == n, f"{part}: {n} planned", "every run of the execution set is stored")
for (part, _), n in stored.items():
    check(part in parts or part in ("gate_s", "repeats"), f"{part} has {n} runs", "no run outside the execution set")
check(roles["gate"] <= set(range(910, 920)) and roles["experiments"] <= set(range(1000, 1010)), str(dict(roles)), "seed roles")
check(len(table) == sum(parts.values()), str(len(table)), "size of runs.csv")


# ------------------------------------------------------------------ comparisons
def exact_p(d):
    """Wilcoxon signed-rank by listing all signs."""
    x = [v for v in d if v != 0]
    if len(x) < 6:
        return None
    order = sorted(range(len(x)), key=lambda i: abs(x[i]))
    rank = {i: r + 1 for r, i in enumerate(order)}
    w = sum(rank[i] for i in range(len(x)) if x[i] > 0)
    counts = Counter(sum(c) for c in itertools.product(*((0, r) for r in range(1, len(x) + 1))))
    total = 2 ** len(x)
    return min(1.0, 2 * min(sum(n for v, n in counts.items() if v <= w), sum(n for v, n in counts.items() if v >= w)) / total)


def label(k):
    return "p3_" + k["detector"] if k["detector"] else k["policy"]


def scenario(k):
    if k["data_kind"] == "real":
        return "real"
    return "concept_abrupt_strong_artificial" if k["scenario"] == "concept_abrupt_high" else k["scenario"]


index = {(r["part"], scenario(r["key"]), r["key"]["stream_id"], r["key"]["family"], r["key"]["delay"], r["key"]["profile"], label(r["key"])): r
         for r in runs.values()}
base_part = {"x4_real": "x1_moderate", "x4_strong": "x2_strong"}
tests = rows(tables / "statistical_tests.csv")
groups = defaultdict(list)
for t in tests:
    variant = t["policy_a"].startswith("p4_baap_v1_variant_")
    group = t["group"]
    part = ("x4_strong" if t["scenario"] != "real" else "x4_real") if variant else (
        {"strict": "x1_strict"}.get(t["budget"], "x1_moderate") if t["scenario"] == "real" else
        "x2_core" if t["scenario"] != "concept_abrupt_strong_artificial" else "x2_strong_delay" if t["delay"] == "5" else "x2_strong")
    other = base_part.get(part, part)
    key = (t["scenario"], t["family"], int(t["delay"]), t["budget"])
    a = {i[2]: r for i, r in index.items() if (i[0], i[1], *i[3:]) == (part, *key, t["policy_a"])}
    b = {i[2]: r for i, r in index.items() if (i[0], i[1], *i[3:]) == (other, *key, t["policy_b"])}
    name = "after" if "change" in t["measure"] else "rmse"
    units = sorted(set(a) & set(b))
    d = [math.log(a[u][name] / b[u][name]) for u in units]
    what = f"{group}: {t['policy_a']} against {t['policy_b']}, {t['family']}"
    check(len(d) == int(t["n_pairs"]) == 10, what, "ten pairs")
    check(all(a[u]["square"].keys() == b[u]["square"].keys() for u in units), what, "pairs scored on the same sessions")
    check(near(math.expm1(math.fsum(d) / len(d)), number(t["mean_change"])) or abs(number(t["mean_change"])) < 1e-15, what, "mean change")
    p, stored_p = exact_p(d), number(t["p_wilcoxon"])
    check((p is None) == (stored_p is None) and (p is None or near(p, stored_p)), what, "exact Wilcoxon p")
    check(number(t["ci_low"]) <= number(t["mean_change"]) + 1e-12 and number(t["mean_change"]) <= number(t["ci_high"]) + 1e-12, what, "interval holds the mean")
    check(t["role"] == ("descriptive" if t["scenario"] == "real" else "exploratory"), what, "role")
    check(not any(w in t["reading"] for w in ("significant", "proven", "confirmed", "superior")), what, "wording")
    groups[group].append((p, number(t["p_holm_group"])))
    if t["scenario"] == "real":                             # the interval again, slowly and with other random numbers: it must be close
        sessions = sorted(set().union(*(a[u]["square"] for u in units)))
        lo, n = sessions[0], sessions[-1] - sessions[0] + 1
        ea, eb = (np.array([[s[u]["square"].get(lo + i, 0.0) for u in units] for i in range(n)]) for s in (a, b))
        rng, means = np.random.default_rng(1), []
        for _ in range(2000):
            idx = (rng.integers(0, n, math.ceil(n / 20))[:, None] + np.arange(20)).ravel()[:n] % n
            means.append(0.5 * np.mean(np.log(ea[idx].sum(0) / eb[idx].sum(0))))
        low, high = np.expm1(np.percentile(means, [2.5, 97.5]))
        width = max(high - low, 1e-12)
        check(abs(low - number(t["ci_low"])) < 0.15 * width and abs(high - number(t["ci_high"])) < 0.15 * width, what, "date interval, second calculation")
for group, values in groups.items():
    known = sorted((p, h) for p, h in values if p is not None)
    largest = 0.0
    for i, (p, h) in enumerate(known):
        largest = max(largest, min(1.0, (len(known) - i) * p))
        check(near(largest, h), group, "Holm within the group")

# ------------------------------------------------------------------ count and time limits separately
x3 = rows(tables / "budget_experiment.csv")
if x3:
    def blocked(budget, column):
        return sum(int(r[column]) for r in x3 if r["budget"] == budget)
    print("X3 requests that met a used-up limit (count, time):",
          {b: (blocked(b, "blocked_count_used_up_sum"), blocked(b, "blocked_time_used_up_sum")) for b in dict.fromkeys(r["budget"] for r in x3)})
    print("X3 count-only cell informative:", blocked("ktightbfree", "blocked_count_used_up_sum") > 0 == blocked("ktightbfree", "blocked_time_used_up_sum"),
          "| time-only cell informative:", blocked("kfreebtight", "blocked_time_used_up_sum") > 0 == blocked("kfreebtight", "blocked_count_used_up_sum"),
          "| free cell without blocks:", blocked("kfreebfree", "blocked_time_used_up_sum") == 0 == blocked("kfreebfree", "blocked_count_used_up_sum"))
for name, n in checked.items():
    print(f"  {n:7d}  {name}")
for x in problems[:40]:
    print("PROBLEM", x)
print(f"V1-CHECK {sum(checked.values())} checks, {len(problems)} problems; {len(runs)} completed runs read; gate passed: {None if gate is None else gate['passed']}")
sys.exit(1 if problems else 0)
