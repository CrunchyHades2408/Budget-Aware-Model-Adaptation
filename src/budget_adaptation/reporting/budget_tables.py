"""Budget and compliance tables over many runs with limits (Phase 4 M4e; A-112, BUDGET_MANAGER_DESIGN §9, DATA_SCHEMA §9.14).

``runs.csv`` has one row per planned run, ``groups.csv`` one per policy configuration over the streams of a comparison block.
Budgets belong to runs (A-106), so a group adds up what its runs were given; no equal budgets are needed or assumed. A custom
budget has its own name and therefore its own groups. A missing or failed run stays visible in every count and is never
filled in. Sums use ``math.fsum``. Nothing is ranked.

The tables are written once, into a folder named after the hash of their content.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

from ..persistence.jsonio import canonical_json_bytes
from ..persistence.runs import COMPLETED, KEY_FIELDS, ResultsFolder
from ..persistence.runs_phase4 import COMPLIANCE, METRICS, EnforcedRun
from ..utils.hashing import sha256_bytes
from ..utils.io import write_once_bytes
from ..utils.serialize import csv_bytes_from_rows
from .aggregates import BLOCK, AggregateError, ExpectedMatrix, mean_and_sd
from .environment import experiment_folder

SCHEMA_VERSION = 1
MISSING = "missing"
COUNTS = ("attempts", "timeouts", "failed_fits", "worker_crashes", "invalid_answers", "rejected_candidates", "blocked_by_deployments",
          "blocked_by_time", "worker_starts")
OVERHEADS = ("worker_start", "warm_up", "initial_fit", "before_and_after_candidate_fits", "holdout_evaluation", "policy")
ERRORS = ("mae_model", "mae_zero", "mae_vs_zero", "rmse_model", "rmse_zero", "rmse_vs_zero")
VALUES = ("allocated_deployments", "allocated_s", "used_deployments", "charged_s", "remaining_deployments", "remaining_s",
          "share_of_time_used", *COUNTS, "overrun_s", "max_overrun_s", "max_termination_overshoot_s", "charge_uncertainty_s",
          *(f"uncharged_{n}_s" for n in OVERHEADS), "within_deployments", "within_time", "compliant", "n_scored", *ERRORS)
RUN_COLUMNS = (*KEY_FIELDS, "status", "run_id", "budget_source", *VALUES)
SUMS = ("allocated_deployments", "allocated_s", "used_deployments", "charged_s", *COUNTS, "overrun_s",
        "charge_uncertainty_s", *(f"uncharged_{n}_s" for n in OVERHEADS))
GROUP_KEYS = (*BLOCK, "policy", "detector")
GROUP_COLUMNS = (
    *GROUP_KEYS, "n_expected", "n_completed", "n_failed", "n_missing", "missing_streams", *(f"{n}_sum" for n in SUMS), "charged_s_mean",
    "charged_s_sd", "charged_of_allocated", "remaining_deployments_mean", "remaining_deployments_min", "remaining_s_mean",
    "remaining_s_min", "n_streams_with_timeout", "n_streams_with_overrun", "max_overrun_s", "max_termination_overshoot_s",
    "n_compliant", *(f"{n}_{s}" for n in ERRORS for s in ("mean", "sd", "n")))


def _need(ok: bool, what: str) -> None:
    if not ok:
        raise AggregateError(what)


def match_runs(matrix: ExpectedMatrix, stored: Sequence[EnforcedRun]) -> list[tuple]:
    """(planned run, its stored run or ``None``). A surplus, second or different run raises."""
    expected, found = {r.id: r for r in matrix.runs}, {}
    for run in stored:
        m = run.manifest
        key = tuple(m["key"][k] for k in KEY_FIELDS)
        _need(key in expected, f"{run.run_id} is not in the plan")
        _need(key not in found, f"{run.run_id}: a second run with the same key")
        e = expected[key]
        for what, value, planned in (("configuration", m["config_sha256"], e.config_sha256), ("config_ref", m["config_ref"], e.config_ref),
                                     ("data", m["data"], e.data), ("commit", m["code"]["commit"], matrix.commit),
                                     ("experiment", m["experiment_id"], matrix.experiment_id)):
            _need(value == planned, f"{run.run_id}: {what} is not the planned one")
        _need(m["code"]["dirty"] is False, f"{run.run_id}: the working tree was changed")
        found[key] = run
    return [(r, found.get(r.id)) for r in matrix.runs]


def _values(metrics: dict, c: dict) -> dict:
    e, rel = metrics["errors"], metrics["relative"]
    return {
        "budget_source": c["source"], "allocated_deployments": c["allocated"]["deployments"], "allocated_s": c["allocated"]["charged_s"],
        "used_deployments": c["used"]["deployments"], "charged_s": c["used"]["charged_s"],
        "remaining_deployments": c["remaining"]["deployments"], "remaining_s": c["remaining"]["charged_s"],
        "share_of_time_used": c["share_of_time_used"], **{n: c["counts"][n] for n in COUNTS}, "overrun_s": c["overrun_s"],
        "max_overrun_s": c["max_overrun_s"], "max_termination_overshoot_s": c["max_termination_overshoot_s"],
        "charge_uncertainty_s": c["charge_uncertainty_s"], **{f"uncharged_{n}_s": c["uncharged_s"][n] for n in OVERHEADS},
        "within_deployments": int(c["within"]["deployments"]), "within_time": int(c["within"]["time"]), "compliant": int(c["compliant"]),
        "n_scored": metrics["observations"]["n_scored"], "mae_model": e["mae"]["model"], "mae_zero": e["mae"]["zero"],
        "mae_vs_zero": rel["mae_vs_zero"], "rmse_model": e["rmse"]["model"], "rmse_zero": e["rmse"]["zero"], "rmse_vs_zero": rel["rmse_vs_zero"]}


def run_rows(pairs: Sequence[tuple]) -> list[dict]:
    rows = []
    for planned, run in pairs:
        row = dict.fromkeys(RUN_COLUMNS) | planned.key | {"status": MISSING if run is None else run.status}
        if run is not None:
            row["run_id"] = run.run_id
            row["budget_source"] = run.config["budget"]["source"]
            if run.status == COMPLETED:
                row |= _values(run.json(METRICS), run.json(COMPLIANCE))
        rows.append(row)
    return rows


def group_rows(rows: Sequence[dict]) -> list[dict]:
    """Sums and means over the completed runs of each group, next to how many runs were planned, failed and are missing."""
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault(tuple(r[k] for k in GROUP_KEYS), []).append(r)
    out = []
    for key, members in groups.items():
        done = [r for r in members if r["status"] == COMPLETED]

        def values(name: str) -> list:
            return [r[name] for r in done if r[name] is not None]

        row = dict.fromkeys(GROUP_COLUMNS) | dict(zip(GROUP_KEYS, key)) | {
            "n_expected": len(members), "n_completed": len(done), "n_missing": sum(r["status"] == MISSING for r in members),
            "missing_streams": ";".join(r["stream_id"] for r in members if r["status"] != COMPLETED) or None}
        row["n_failed"] = row["n_expected"] - row["n_completed"] - row["n_missing"]
        if done:
            row |= {f"{n}_sum": math.fsum(values(n)) if n.endswith("_s") else sum(values(n)) for n in SUMS}
            row["charged_s_mean"], row["charged_s_sd"] = mean_and_sd(values("charged_s"))
            row["charged_of_allocated"] = row["charged_s_sum"] / row["allocated_s_sum"]
            for n in ("remaining_deployments", "remaining_s"):
                row[f"{n}_mean"], row[f"{n}_min"] = mean_and_sd(values(n))[0], min(values(n))
            row |= {"n_streams_with_timeout": sum(x > 0 for x in values("timeouts")),
                    "n_streams_with_overrun": sum(x > 0 for x in values("overrun_s")), "max_overrun_s": max(values("max_overrun_s")),
                    "max_termination_overshoot_s": max(values("max_termination_overshoot_s"), default=None),
                    "n_compliant": sum(values("compliant"))}
            for n in ERRORS:
                row[f"{n}_mean"], row[f"{n}_sd"] = mean_and_sd(values(n))
                row[f"{n}_n"] = len(values(n))
        out.append(row)
    return out


def _csv(columns: Sequence[str], rows: Sequence[dict]) -> bytes:
    return csv_bytes_from_rows(columns, [[_text(r[c]) for c in columns] for r in rows])


def _text(value) -> str:
    return "" if value is None else repr(value) if type(value) is float else str(value)


def build_tables(results: ResultsFolder, matrix: ExpectedMatrix, stored: Sequence[EnforcedRun]) -> tuple[Path, dict]:
    """Write both tables once and return their folder and a summary. The same runs always give the same folder."""
    results.require_lock()
    pairs = match_runs(matrix, stored)
    rows = run_rows(pairs)
    groups = group_rows(rows)
    files = {"runs.csv": _csv(RUN_COLUMNS, rows), "groups.csv": _csv(GROUP_COLUMNS, groups)}
    summary = {"schema_version": SCHEMA_VERSION, "experiment_id": matrix.experiment_id, "commit": matrix.commit,
               "files": {n: sha256_bytes(d) for n, d in files.items()},
               "runs": {run.run_id: run.manifest_sha256 for _, run in pairs if run is not None},
               "planned": len(rows), **{s: sum(r["status"] == s for r in rows) for s in (COMPLETED, "failed", MISSING)},
               "compliant": sum(r["compliant"] or 0 for r in rows), "groups": len(groups)}
    data = canonical_json_bytes(summary)
    folder = experiment_folder(results, matrix.experiment_id) / "budget_tables" / sha256_bytes(data)[:16]
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in {**files, "summary.json": data}.items():
        if (folder / name).exists():
            _need((folder / name).read_bytes() == content, f"{folder / name} was changed")
        else:
            write_once_bytes(folder / name, content)
    return folder, summary
