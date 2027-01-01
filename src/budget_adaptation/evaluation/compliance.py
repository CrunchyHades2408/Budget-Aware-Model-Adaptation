"""``compliance.json``: did one run respect its budget? (Phase 4 M4e; A-106, A-108, BUDGET_MANAGER_DESIGN §9 and §11.1.)

Calculated from the stored configuration and tables, not from the budget manager. The time limit counts as respected only if no
attempt has an overrun; there is no allowance, and the overrun stands next to the answer. Uncharged time is listed by kind and
never added to the charged time.
"""
from __future__ import annotations

import math

from .metrics import MetricsError, _rows

SCHEMA_VERSION = 1


class ComplianceError(MetricsError):
    """The records of the budget contradict each other."""


def _need(ok: bool, what: str) -> None:
    if not ok:
        raise ComplianceError(what)


def compute_compliance(run) -> dict:
    """``run`` needs ``config`` and ``table(name) -> columns``."""
    b = run.config["budget"]
    k, limit = b["max_deployments"], b["max_charged_seconds"]
    attempts, decisions, timings = (_rows(run, n) for n in ("attempts", "decisions", "timings"))
    charged, deployed = 0.0, 0
    for a in attempts:
        at = f"attempt {a['attempt_idx']}"
        _need(a["remaining_s_before"] == max(0.0, limit - charged), f"{at}: the remaining time before the fit is not reproduced")
        _need(a["remaining_deployments_before"] == k - deployed, f"{at}: the remaining deployments before the fit are not reproduced")
        _need(a["admitted"] and a["remaining_deployments_before"] >= 1 and a["remaining_s_before"] >= a["est_cost_s"],
              f"{at}: it was not admissible")
        _need(a["overrun_s"] == max(0.0, a["charged_s"] - a["remaining_s_before"]), f"{at}: the overrun is not reproduced")
        _need(not (a["deployed"] and a["overrun_s"] > 0), f"{at}: a candidate that broke its allowance was deployed")
        charged += a["charged_s"]
        deployed += a["deployed"]
        _need((a["remaining_s_after"], a["remaining_deployments_after"]) == (max(0.0, limit - charged), k - deployed),
              f"{at}: the remaining budget after it is not reproduced")
    results = [a["result"] for a in attempts]
    codes = [d["reason_code"] for d in decisions]
    overrun = [a["overrun_s"] for a in attempts]
    stops = [a["detected_after_deadline_s"] + a["stop_latency_s"] for a in attempts
             if a["detected_after_deadline_s"] is not None and a["stop_latency_s"] is not None]

    def overhead(item: str, column: str = "wall_s") -> float:
        return math.fsum(t[column] for t in timings if t["item"] == item)
    within = {"deployments": deployed <= k, "time": not any(x > 0 for x in overrun)}
    return {
        "schema_version": SCHEMA_VERSION, "budget": b["label"], "source": b["source"],
        "allocated": {"deployments": k, "charged_s": limit}, "used": {"deployments": deployed, "charged_s": charged},
        "remaining": {"deployments": k - deployed, "charged_s": max(0.0, limit - charged)},
        "share_of_time_used": charged / limit,
        "counts": {"attempts": len(attempts), "timeouts": results.count("R_FIT_TIMEOUT"), "failed_fits": results.count("R_FIT_FAILED"),
                   "worker_crashes": results.count("R_WORKER_CRASH"), "invalid_answers": results.count("R_INVALID_ANSWER"),
                   "rejected_candidates": results.count("R_CANDIDATE_NOT_BETTER"),
                   "blocked_by_deployments": codes.count("R_BUDGET_COUNT_EXHAUSTED"),
                   "blocked_by_time": codes.count("R_BUDGET_TIME_INSUFFICIENT"),
                   "worker_starts": sum(t["item"] == "worker_start" for t in timings)},
        "overrun_s": math.fsum(overrun), "max_overrun_s": max(overrun, default=0.0),
        "max_termination_overshoot_s": max(stops, default=None),
        "charge_uncertainty_s": math.fsum(a["uncertainty_s"] for a in attempts),
        "uncharged_s": {"worker_start": overhead("worker_start"), "warm_up": overhead("warm_up_fit"),
                        "initial_fit": overhead("initial_fit"),
                        "before_and_after_candidate_fits": math.fsum(a["before_fit_s"] + a["after_fit_s"] for a in attempts),
                        "holdout_evaluation": overhead("evaluation"),
                        "policy": math.fsum(d["policy_us"] for d in decisions) / 1e6},
        "within": within, "compliant": all(within.values())}
