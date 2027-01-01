"""What one stored run says, for the tables of Version 1. Calculated from its files alone; the engine's own metrics are taken over.

New against ``metrics.json``: errors before and after the first known change of a synthetic stream, and the adaptation delay. Change
points are read here, after the run, from ``ground_truth_ref.json``. No policy ever sees them, and real streams have none.
"""
from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np

from ..evaluation.metrics import _observations, _rows
from ..persistence.runs import COMPLETED, GROUND_TRUTH_REF
from ..persistence.runs_phase4 import COMPLIANCE, METRICS, EnforcedRun
from .plan import SYNTHETIC, scenario_name

OVERHEADS = ("worker_start", "warm_up", "initial_fit", "before_and_after_candidate_fits", "holdout_evaluation", "policy")
COUNTS = ("attempts", "rejected_candidates", "blocked_by_deployments", "blocked_by_time", "timeouts", "failed_fits")
SEGMENT = ("rmse_{}", "mae_{}", "rmse_vs_zero_{}", "mae_vs_zero_{}", "n_scored_{}")


def policy_label(key: dict) -> str:
    return "p3_" + key["detector"] if key["detector"] else key["policy"]


def scored_rows(run: EnforcedRun) -> list[dict]:
    """The forecasts that count, by the rule of the engine (A-100)."""
    return _observations(_rows(run, "predictions"), _rows(run, "decisions"))[1]


def _rmse(x: np.ndarray) -> float:
    return math.sqrt(math.fsum((x * x).tolist()) / len(x))


def _mae(x: np.ndarray) -> float:
    return math.fsum(np.abs(x).tolist()) / len(x)


def segment(rows: Sequence[dict], name: str) -> dict:
    """Errors of the model and of the zero forecast on these rows; ``None`` where there are no rows."""
    if not rows:
        return {k.format(name): 0 if k.startswith("n_") else None for k in SEGMENT}
    y = np.array([r["y_true"] for r in rows])
    e = y - np.array([r["y_hat"] for r in rows])
    return dict(zip((k.format(name) for k in SEGMENT), (_rmse(e), _mae(e), _rmse(e) / _rmse(y), _mae(e) / _mae(y), len(rows))))


def run_measures(run: EnforcedRun) -> dict:
    """One flat row per run. A failed run keeps its key and status and has no values."""
    m, k = run.manifest, run.manifest["key"]
    row = {"run_id": run.run_id, "experiment_id": m["experiment_id"], "status": m["status"], "data_kind": k["data_kind"], "stream_id": k["stream_id"],
           "unit": k["stream_id"].removeprefix("real_") if k["data_kind"] != SYNTHETIC else f"seed {k['generation_seed']}",
           "scenario": scenario_name(k), "generation_seed": k["generation_seed"], "family": k["family"], "policy": policy_label(k),
           "delay": k["delay"], "budget": k["profile"].removeprefix("custom")}
    if m["status"] != COMPLETED:
        return row
    metrics, c = run.json(METRICS), run.json(COMPLIANCE)
    scored = scored_rows(run)
    change = run.json(GROUND_TRUTH_REF)["change_points"] if k["data_kind"] == SYNTHETIC else []
    first = change[0] if change else None
    row |= {"n_scored": metrics["observations"]["n_scored"], "rmse_model": metrics["errors"]["rmse"]["model"],
            "mae_model": metrics["errors"]["mae"]["model"], "rmse_zero": metrics["errors"]["rmse"]["zero"], "mae_zero": metrics["errors"]["mae"]["zero"],
            "rmse_vs_zero": metrics["relative"]["rmse_vs_zero"], "mae_vs_zero": metrics["relative"]["mae_vs_zero"],
            "rmse_vs_train_mean": metrics["relative"]["rmse_vs_train_mean"], "first_change": first, "n_changes": len(change)}
    row |= segment([r for r in scored if first is not None and r["origin_idx"] < first], "before")
    row |= segment([r for r in scored if first is not None and r["origin_idx"] >= first], "after")
    decisions, attempts, events = (_rows(run, n) for n in ("decisions", "attempts", "events"))
    deployed = [d["origin_idx"] for d in decisions if d["decision"] == "RETRAIN"]
    requests = [e["origin_idx"] for e in events if e["event"] == "UPDATE_REQUEST"]
    alarms = [e["origin_idx"] for e in events if e["event"] == "DRIFT_ALARM"]

    def delay(sessions: list[int]) -> int | None:
        return next((s - first for s in sessions if s >= first), None) if first is not None else None
    limit_used = [d for d in decisions if d["reason_code"] in ("R_BUDGET_COUNT_EXHAUSTED", "R_BUDGET_TIME_INSUFFICIENT")]
    return row | {
        "deployments": c["used"]["deployments"], "deployments_before_change": None if first is None else sum(s < first for s in deployed),
        "first_deployment_delay": delay(deployed), "first_request_delay": delay(requests), "first_alarm_delay": delay(alarms), "alarms": len(alarms),
        "requests": len(requests), **{n: c["counts"][n] for n in COUNTS},
        # ``admit`` names the count first if both limits are used up; the stored rest of the budget shows both (plan, section I.2)
        "blocked_count_used_up": sum(d["remaining_deployments"] == 0 for d in limit_used),
        "blocked_time_used_up": sum(d["remaining_s"] < d["next_cost_s"] for d in limit_used),
        "allocated_deployments": c["allocated"]["deployments"], "allocated_s": c["allocated"]["charged_s"], "charged_s": c["used"]["charged_s"],
        "share_of_time_used": c["share_of_time_used"], **{f"uncharged_{n}_s": c["uncharged_s"][n] for n in OVERHEADS},
        "run_wall_s": metrics["compute"]["run_wall_s"], "overrun_s": c["overrun_s"], "within_deployments": int(c["within"]["deployments"]),
        "within_time": int(c["within"]["time"]), "compliant": int(c["compliant"]),
        "deployed_after_overrun": sum(bool(a["deployed"]) and a["overrun_s"] > 0 for a in attempts)}


COLUMNS = ("run_id", "experiment_id", "status", "data_kind", "stream_id", "unit", "scenario", "generation_seed", "family", "policy", "delay", "budget",
           "n_scored", "rmse_model", "mae_model", "rmse_zero", "mae_zero", "rmse_vs_zero", "mae_vs_zero", "rmse_vs_train_mean", "first_change",
           "n_changes", *(k.format(s) for s in ("before", "after") for k in SEGMENT), "deployments", "deployments_before_change",
           "first_deployment_delay", "first_request_delay", "first_alarm_delay", "alarms", "requests", *COUNTS, "blocked_count_used_up",
           "blocked_time_used_up", "allocated_deployments", "allocated_s", "charged_s", "share_of_time_used",
           *(f"uncharged_{n}_s" for n in OVERHEADS), "run_wall_s", "overrun_s", "within_deployments", "within_time", "compliant",
           "deployed_after_overrun")
