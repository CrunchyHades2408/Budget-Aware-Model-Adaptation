"""Tables of Version 1, from stored runs alone (A-119; output contract of specification section 10.4).

Files of one set stand in a folder named after the hash of their content, next to ``summary.json``; ``current.json`` names the set in use.
Planned, failed, omitted and missing runs stay visible in every count. Nothing is ranked and nothing is filled in.
"""
from __future__ import annotations

import csv
import math
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from statistics import median

from ..persistence.jsonio import canonical_json_bytes, loads_strict
from ..persistence.runs import COMPLETED, ResultsFolder
from ..persistence.runs_phase4 import EnforcedRun
from ..reporting.aggregates import mean_and_sd
from ..utils.hashing import sha256_bytes
from ..utils.io import write_once_bytes
from ..utils.serialize import csv_bytes_from_rows
from . import plan as P
from . import statistics as S
from .driver import REPEATS, execution_set, experiment_of, runs_of
from .measures import COLUMNS, OVERHEADS, run_measures, scored_rows

LABEL = "validation data; untuned policies; exploratory"
PILOT_SHA256 = "069d20b7840eddaf5052edce2987ce19f425f8f8be42f8843468a5c5a03f9418"   # accepted Phase 3 table (A-101, A-103)
P0 = "p0_no_retraining"
P0_OF = {"x3_budgets": "x1_moderate", "x4_real": "x1_moderate", "x4_strong": "x2_strong"}       # parts that do not repeat P0
POLICY_KEYS = ("part", "data_kind", "scenario", "family", "delay", "budget", "policy")
POLICY_COLUMNS = (
    *POLICY_KEYS, "label", "n_planned", "n_completed", "n_failed", *(f"{n}_{s}" for n in (
        "rmse_vs_zero", "mae_vs_zero", "rmse_vs_zero_before", "rmse_vs_zero_after", "change_vs_p0", "change_vs_p0_after") for s in ("mean", "sd")),
    "n_better_than_p0", "n_identical_to_p0", "deployments_mean", "attempts_mean", "rejected_mean", "n_runs_without_deployment", "alarms_sum",
    "blocked_by_deployments_sum", "blocked_by_time_sum", "blocked_count_used_up_sum", "blocked_time_used_up_sum", "charged_s_sum",
    "allocated_s_sum", "uncharged_s_sum", "n_compliant", "n_overruns", "first_deployment_delay_median", "n_without_deployment_after_change")
MODEL_COLUMNS = ("source", "data_kind", "scenario", "family", "delay", "n_runs", "rmse_vs_zero_mean", "rmse_vs_zero_sd", "mae_vs_zero_mean",
                 "mae_vs_zero_sd", "n_better_than_zero_rmse")
OVERHEAD_COLUMNS = ("family", "n_runs", "candidate_fits", "charged_s", *(f"{n}_s" for n in OVERHEADS), "measured_total_s", "charged_share",
                    "run_wall_s", "forecasting_and_bookkeeping_s", "calibrations", "calibration_total_s", "fit_s_median", "fit_s_cv")


class TableError(ValueError):
    """The stored runs do not fit the execution set."""


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise TableError(message)


def _text(v) -> str:
    return "" if v is None else repr(v) if type(v) is float else str(v)


def csv_bytes(columns: Sequence[str], rows: Sequence[Mapping]) -> bytes:
    return csv_bytes_from_rows(columns, [[_text(r.get(c)) for c in columns] for r in rows])


def _part(row: Mapping) -> str:
    return row["experiment_id"].removeprefix("v1_")


def _values(rows: Sequence[Mapping], name: str) -> list:
    return [r[name] for r in rows if r.get(name) is not None]


def add_p0(rows: Sequence[dict]) -> None:
    """RMSE relative to P0 on the same stream, family and delay. P0 never updates, so its budget does not matter."""
    of = {(_part(r), r["stream_id"], r["family"], r["delay"]): r for r in rows if r["policy"] == P0 and r["status"] == COMPLETED}
    for r in rows:
        base = of.get((P0_OF.get(_part(r), _part(r)), r["stream_id"], r["family"], r["delay"]))
        if r["status"] == COMPLETED and base is not None:
            _need(base["n_scored"] == r["n_scored"], f"{r['run_id']}: not scored on the sessions of P0")
            r["change_vs_p0"] = r["rmse_model"] / base["rmse_model"] - 1
            r["change_vs_p0_after"] = None if r["rmse_after"] is None else r["rmse_after"] / base["rmse_after"] - 1


def policy_rows(rows: Sequence[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault(tuple({**r, "part": _part(r)}[k] for k in POLICY_KEYS), []).append(r)
    out = []
    for key, members in groups.items():
        done = [r for r in members if r["status"] == COMPLETED]
        row = dict(zip(POLICY_KEYS, key)) | {"label": LABEL, "n_planned": len(members), "n_completed": len(done), "n_failed": len(members) - len(done)}
        for n in ("rmse_vs_zero", "mae_vs_zero", "rmse_vs_zero_before", "rmse_vs_zero_after", "change_vs_p0", "change_vs_p0_after"):
            row[f"{n}_mean"], row[f"{n}_sd"] = mean_and_sd(_values(done, n))
        if done:
            changes, delays = _values(done, "change_vs_p0"), _values(done, "first_deployment_delay")
            row |= {"n_better_than_p0": sum(x < 0 for x in changes), "n_identical_to_p0": sum(x == 0 for x in changes),
                    "deployments_mean": mean_and_sd(_values(done, "deployments"))[0], "attempts_mean": mean_and_sd(_values(done, "attempts"))[0],
                    "rejected_mean": mean_and_sd(_values(done, "rejected_candidates"))[0], "n_runs_without_deployment": sum(r["deployments"] == 0 for r in done),
                    **{f"{n}_sum": sum(_values(done, n)) for n in ("alarms", "blocked_by_deployments", "blocked_by_time", "blocked_count_used_up",
                                                                   "blocked_time_used_up")},
                    "charged_s_sum": math.fsum(_values(done, "charged_s")), "allocated_s_sum": math.fsum(_values(done, "allocated_s")),
                    "uncharged_s_sum": math.fsum(r[f"uncharged_{n}_s"] for r in done for n in OVERHEADS),
                    "n_compliant": sum(r["compliant"] for r in done), "n_overruns": sum(r["overrun_s"] > 0 for r in done)}
            if any(r["first_change"] is not None for r in done):
                row |= {"first_deployment_delay_median": median(delays) if delays else None, "n_without_deployment_after_change": len(done) - len(delays)}
        out.append(row)
    return out


def _pilot_rows(path: Path) -> list[dict]:
    """P0 of all four model families from the accepted Phase 3 table, whose hash is fixed here."""
    data = path.read_bytes()
    _need(sha256_bytes(data) == PILOT_SHA256, f"{path} is not the accepted comparison table of Phase 3")
    rows = list(csv.DictReader(data.decode("utf-8").splitlines()))
    return [{"data_kind": r["data_kind"], "scenario": r["scenario"] or P.REAL, "family": r["family"], "delay": int(r["delay"]),
             "rmse_vs_zero": float(r["rmse_vs_zero"]), "mae_vs_zero": float(r["mae_vs_zero"])} for r in rows if r["status"] == COMPLETED]


def model_rows(rows: Sequence[dict], pilot: Sequence[dict]) -> list[dict]:
    """The models without any update (P0), against the zero forecast."""
    own = [r for r in rows if r["policy"] == P0 and r["status"] == COMPLETED and _part(r) in ("x1_moderate", "x2_core", "x2_strong", "x2_strong_delay")]
    out = []
    for source, members in (("Version 1", own), ("Phase 3 pilot", pilot)):
        groups: dict[tuple, list] = {}
        for r in members:
            groups.setdefault((r["data_kind"], r["scenario"], r["family"], r["delay"]), []).append(r)
        for key, g in groups.items():
            a, b = (mean_and_sd([r[n] for r in g]) for n in ("rmse_vs_zero", "mae_vs_zero"))
            out.append({"source": source, **dict(zip(("data_kind", "scenario", "family", "delay"), key)), "n_runs": len(g), "rmse_vs_zero_mean": a[0],
                        "rmse_vs_zero_sd": a[1], "mae_vs_zero_mean": b[0], "mae_vs_zero_sd": b[1],
                        "n_better_than_zero_rmse": sum(r["rmse_vs_zero"] < 1 for r in g)})
    return out


def overhead_rows(rows: Sequence[dict], runs: Mapping[str, EnforcedRun]) -> list[dict]:
    """Charged and uncharged time by model family over the experiment runs, and the calibrations they needed."""
    out = []
    for f in P.THREE:
        done = [r for r in rows if r["family"] == f and r["status"] == COMPLETED]
        if not done:
            continue
        fits, calibrations = [], {}
        for r in done:
            run = runs[r["run_id"]]
            fits += [v for v in run.table("attempts")["charged_s"].tolist() if v is not None]
            c = run.json("timing_trace.json")["calibration"]
            calibrations[sha256_bytes(canonical_json_bytes(c))] = c
        total = {n: math.fsum(r[f"uncharged_{n}_s"] for r in done) for n in OVERHEADS}
        charged, wall = math.fsum(r["charged_s"] for r in done), math.fsum(r["run_wall_s"] for r in done)
        measured = charged + math.fsum(total.values())
        mean, sd = mean_and_sd(fits)
        out.append({"family": f, "n_runs": len(done), "candidate_fits": len(fits), "charged_s": charged, **{f"{n}_s": v for n, v in total.items()},
                    "measured_total_s": measured, "charged_share": charged / measured, "run_wall_s": wall, "forecasting_and_bookkeeping_s": wall - measured,
                    "calibrations": len(calibrations), "calibration_total_s": math.fsum(_calibration_s(c) for c in calibrations.values()),
                    "fit_s_median": median(fits) if fits else None, "fit_s_cv": sd / mean if fits and sd is not None else None})
    return out


def _calibration_s(record: Mapping) -> float:
    """Everything that was measured for one calibration: worker starts, warm-ups and the seven fits."""
    return math.fsum(x[n] for x in record["fits"] for n in ("startup_s", "warm_up_fit_s", "fit_s") if x[n] is not None)


def collect(results: ResultsFolder | Path) -> tuple[dict, dict[str, EnforcedRun], list[dict]]:
    """(final execution set, its stored runs, one row each). A run that the set does not plan stops it."""
    root = results if isinstance(results, Path) else results.root
    final = execution_set(root)
    _need(final is not None, "the execution set is not frozen")
    runs, rows = {}, []
    for part, about in final["parts"].items():
        stored = runs_of(root, experiment_of(part))
        _need(len(stored) <= about["runs"], f"{part} has more runs than planned")
        runs |= {r.run_id: r for r in stored}
        rows += [run_measures(r) for r in stored]
    for p in P.PARTS:
        _need(p.name in final["parts"] or not runs_of(root, experiment_of(p.name)), f"{p.name} was left out and has runs")
    add_p0(rows)
    return final, runs, rows


def build(results: ResultsFolder, pilot_table: Path, *, allow_incomplete: bool = False) -> tuple[Path, dict]:
    """Write all tables once. The same runs always give the same folder."""
    results.require_lock()
    final, runs, rows = collect(results)
    done = [r for r in rows if r["status"] == COMPLETED]
    _need(allow_incomplete or len(rows) == final["n_runs"], f"{len(rows)} of {final['n_runs']} runs of the final execution set are stored")

    def errors(run_id: str) -> dict[int, float]:
        return {r["origin_idx"]: (r["y_true"] - r["y_hat"]) ** 2 for r in scored_rows(runs[run_id])}
    tests = S.table(list(final["parts"]), done, errors)
    policy = policy_rows(rows)
    files = {"runs.csv": csv_bytes(("part", *COLUMNS, "change_vs_p0", "change_vs_p0_after"), [{**r, "part": _part(r)} for r in rows]), "policy_comparison.csv": csv_bytes(POLICY_COLUMNS, policy),
             "model_comparison.csv": csv_bytes(MODEL_COLUMNS, model_rows(rows, _pilot_rows(pilot_table))),
             "statistical_tests.csv": csv_bytes(S.COLUMNS, tests), "overhead_summary.csv": csv_bytes(OVERHEAD_COLUMNS, overhead_rows(rows, runs)),
             "budget_experiment.csv": csv_bytes(POLICY_COLUMNS, [r for r in policy if r["part"] == "x3_budgets"])}
    made = [t for t in tests if t["p_wilcoxon"] is not None]
    summary = {"schema_version": 1, "label": LABEL, "commits": sorted({r.manifest["code"]["commit"] for r in runs.values()}),
               "files": {n: sha256_bytes(d) for n, d in files.items()}, "runs": {i: r.manifest_sha256 for i, r in runs.items()},
               "counts": {"planned_unique_runs": final["n_runs"], "stored": len(rows), "completed": len(done), "failed": len(rows) - len(done),
                          "by_part": {p: sum(_part(r) == p for r in rows) for p in final["parts"]},
                          "omitted_by_gate": final["omitted_by_gate"], "omitted_for_time": {p: c["runs"] for p, c in final["omitted_for_time"].items()},
                          "repeats": len(runs_of(results.root, REPEATS)), "replays_planned": len(final["replays"]),
                          "compliant": sum(r["compliant"] for r in done), "overruns": sum(r["overrun_s"] > 0 for r in done),
                          "deployed_after_overrun": sum(r["deployed_after_overrun"] for r in done)},
               "tests": {"comparisons": len(tests), "tests_made": len(made), "exploratory": sum(t["role"] == S.EXPLORATORY for t in made),
                         "descriptive": sum(t["role"] == S.DESCRIPTIVE for t in made), "groups": len({t["group"] for t in tests}),
                         "exploratory_groups": len({t["group"] for t in made if t["role"] == S.EXPLORATORY})}}
    data = canonical_json_bytes(summary)
    base = results.root / "aggregates" / "version1"
    folder = base / "tables" / sha256_bytes(data)[:16]
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in {**files, "summary.json": data}.items():
        if (folder / name).exists():
            _need((folder / name).read_bytes() == content, f"{folder / name} was changed")
        else:
            write_once_bytes(folder / name, content)
    new = base / ".current.new"
    new.write_bytes(canonical_json_bytes({"tables": folder.name}))
    os.replace(new, base / "current.json")
    return folder, summary


def current_folder(root: str | Path) -> Path:
    base = Path(root) / "aggregates" / "version1"
    _need((base / "current.json").is_file(), "no tables have been built yet")
    return base / "tables" / loads_strict((base / "current.json").read_bytes().decode("utf-8"))["tables"]
