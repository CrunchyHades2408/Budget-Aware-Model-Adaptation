"""Facts for the end-of-phase review of Version 1. Reads the stored results and changes nothing in them.

    python scripts/version1_review_check.py facts --results RESULTS --out NEW_FILE.json
        1. how much the forecast error of the 24 independent repeats differs from the first runs, and why decisions parted
        2. how often the alarm inside BAAP-v1 was active. Column 'alarms' of runs.csv counts only the detectors of P3
    python scripts/version1_review_check.py clean --results RESULTS
        One documented experiment in this environment: Ridge on the artificial control, seed 1000. P0 and P2 are carried out again in a
        temporary folder and must equal the stored runs in every value that is not a time; the stored BAAP-v1 run is replayed from its timing trace.
"""
import argparse
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

from budget_adaptation.experiments.phase4_storage import run_and_store_enforced
from budget_adaptation.experiments.timing_trace import compare_repeats, replay_run
from budget_adaptation.persistence.reader import RunReader
from budget_adaptation.persistence.runs import KEY_FIELDS, ResultsFolder
from budget_adaptation.version1 import driver as D
from budget_adaptation.version1 import plan as P
from budget_adaptation.version1.cli import _calibrations
from budget_adaptation.version1.measures import run_measures

INPUTS = ("skill_recent", "skill_reference", "deterioration")      # of a BAAP-v1 decision; they do not depend on time
TIMES = ("remaining_s", "next_cost_s", "cost_fraction", "threshold")


def key(run):
    return tuple(run.manifest["key"][k] for k in KEY_FIELDS)


def parting(reader, a, b, session):
    """Values of the first decision that differs."""
    x, y = (reader.run(r).frame("decisions").set_index("origin_idx").loc[session] for r in (a, b))

    def same(c):
        return x[c] == y[c] or (x[c] != x[c] and y[c] != y[c]) or (x[c] is None and y[c] is None)
    return {"first": [x.decision, x.reason_code], "repeat": [y.decision, y.reason_code],
            "same_evidence": all(same(c) for c in INPUTS if c in x.index), "different_time_values": [c for c in TIMES if c in x.index and not same(c)]}


def facts(root, out):
    reader, rows, groups = RunReader(root), [], {}
    first = {key(r): r for p in P.PARTS for r in D.runs_of(root, D.experiment_of(p.name))}
    for again in D.runs_of(root, D.REPEATS):
        one = first[key(again)]
        c, m, n = compare_repeats(one, again), run_measures(one), run_measures(again)
        row = {"run": one.run_id, "policy": m["policy"], "family": m["family"], "budget": m["budget"], "same_decisions": c["same_decisions"],
               "charged_ratio": c["charged_ratio"], "rmse_change": n["rmse_model"] / m["rmse_model"] - 1, "deployments": [m["deployments"], n["deployments"]]}
        if not c["same_decisions"]:
            row["first_difference"] = {"session": c["first_different_session"], **parting(reader, one.run_id, again.run_id, c["first_different_session"])}
        rows.append(row)
        print(json.dumps(row))
    for run in first.values():
        policy = run.manifest["key"]["policy"]
        if policy.startswith("p4_"):
            d = reader.run(run.run_id).frame("decisions")
            g = groups.setdefault(policy, Counter())
            g.update(runs=1, decisions=len(d), with_alarm=int((d.alarm == True).sum()),                                        # noqa: E712
                     requests_by_alarm=int((d.reason_code == "T_DETERIORATION_WITH_ALARM").sum()), runs_with_alarm=int((d.alarm == True).any()))  # noqa: E712
    for p, g in sorted(groups.items()):
        print(p, dict(g))
    changed = [abs(r["rmse_change"]) for r in rows if not r["same_decisions"]]
    parted = [r["first_difference"] for r in rows if not r["same_decisions"]]
    explained = sum(d["same_evidence"] and bool(d["different_time_values"]) for d in parted)
    with open(out, "x", encoding="utf-8") as f:
        json.dump({"schema_version": 1, "repeats": rows, "baap_alarms": {p: dict(g) for p, g in groups.items()}}, f, indent=1)
    print(f"V1-REVIEW-FACTS repeats {len(rows)}, same decisions {len(rows) - len(changed)}, different {len(changed)}, of these with the same evidence and "
          f"another time {explained}; largest RMSE change {100 * max(changed, default=0):.2f} %, median {100 * sorted(changed)[len(changed) // 2] if changed else 0:.2f} %; "
          f"BAAP-v1 decisions with alarm {sum(g['with_alarm'] for g in groups.values())}")
    return 0


def clean(root):
    config = P.load_v1_config()
    runs = [P.V1Run("x2_strong", (P.SYNTHETIC, P.STRONG, 1000), "ridge", 0, "moderate", p) for p in ("p0_no_retraining", "p2_error_threshold", "p4_baap_v1")]
    streams, experiment, ok = P.load_v1_streams(config, None, runs), D.experiment_of("x2_strong"), []
    with ResultsFolder(root) as results:
        calibrations = _calibrations(results, config, streams, runs)
        stored = {key(r): r for r in D.runs_of(results.root, experiment)}
    with tempfile.TemporaryDirectory(prefix="v1c") as folder, ResultsFolder(Path(folder) / "r") as new:
        for r in runs:
            one = stored[D.expected(experiment, D.settings(config, streams, calibrations, r)).id]
            settings = D.settings(config, streams, calibrations, r)
            if r.configuration == "p4_baap_v1":
                x = replay_run(one, settings)
                same, how = x.identical, "replayed from the timing trace"
            else:
                c = compare_repeats(one, run_and_store_enforced(new, experiment_id=experiment, **settings))
                same, how = c["same_decisions"] and c["same_forecasts"] and c["same_tables_without_times"], "carried out again"
            m = run_measures(one)
            ok.append(same)
            print(f"{r.configuration}: {how}: {'IDENTICAL' if same else 'DIFFERENT'}; stored RMSE / zero {m['rmse_vs_zero']:.6f}, deployments {m['deployments']}")
    print(f"V1-CLEAN-REPRODUCTION {sum(ok)} of {len(ok)} identical; Python {sys.version.split()[0]} in {sys.prefix}")
    return 0 if all(ok) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["facts", "clean"])
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    a = parser.parse_args()
    if a.action == "facts" and a.out is None:
        parser.error("'facts' needs --out")
    sys.exit(facts(a.results, a.out) if a.action == "facts" else clean(a.results))
