"""``metrics.json`` of a run with limits, version 2, from its stored tables alone (Phase 4 M4e; A-112).

The blocks ``observations``, ``errors``, ``relative`` and ``null_reasons`` are those of ``metrics`` (version 1), by the same
functions. ``updates`` knows the outcomes of Phase 4, and ``compute`` the worker. The records must agree; nothing is estimated.
"""
from __future__ import annotations

from .metrics import MetricsError, _errors, _need, _observations, _rows, percentile

SCHEMA_VERSION = METRICS_VERSION = 2
NO_REQUEST, BLOCKED, ATTEMPT = "no request", "blocked", "attempt"

# reason code -> (decision, what becomes of the session). Codes of both lists; an unknown one is an error.
CODES = {
    **dict.fromkeys(("W_NO_RETRAINING_POLICY", "W_PERIOD_NOT_ELAPSED", "W_INSUFFICIENT_FEEDBACK", "W_NO_EVIDENCE", "W_NO_ALARM",
                     "W_COOLDOWN", "W_ALARM_WITHOUT_DETERIORATION"), ("WAIT", NO_REQUEST)),
    "W_NO_NEW_LABELS": ("WAIT", BLOCKED), "R_BUDGET_COUNT_EXHAUSTED": ("REJECT", BLOCKED),
    "R_BUDGET_TIME_INSUFFICIENT": ("REJECT", BLOCKED),
    **dict.fromkeys(("R_FIT_FAILED", "R_FIT_TIMEOUT", "R_WORKER_CRASH", "R_INVALID_ANSWER", "R_CANDIDATE_NOT_BETTER"),
                    ("REJECT", ATTEMPT)),
    **dict.fromkeys(("T_PERIODIC", "T_ERROR_THRESHOLD", "T_DRIFT_ALARM", "T_DETERIORATION", "T_DETERIORATION_WITH_ALARM"),
                    ("RETRAIN", ATTEMPT)),
}
BLOCKED_CODES = tuple(c for c, (_, kind) in CODES.items() if kind == BLOCKED)
REJECTED_CODES = tuple(c for c, (decision, kind) in CODES.items() if kind == ATTEMPT and decision == "REJECT")


def _updates(decisions: list[dict], attempts: list[dict], events: list[dict], models: list[dict]) -> dict:
    requests, tried, count = [], [], dict.fromkeys(CODES, 0)
    for d in decisions:
        s, code = d["origin_idx"], d["reason_code"]
        _need(code in CODES, f"session {s}: unknown reason code {code!r}")
        decision, kind = CODES[code]
        _need((d["decision"], d["fit_attempted"]) == (decision, kind == ATTEMPT),
              f"session {s}: decision or fit_attempted does not belong to {code}")
        count[code] += 1
        if kind != NO_REQUEST:
            requests.append((s, code))
        if kind == ATTEMPT:
            tried.append((s, d["attempt_idx"], code if decision == "REJECT" else "DEPLOYED"))
    deployed = [s for s, _, result in tried if result == "DEPLOYED"]
    rules = {
        "requests": [(e["origin_idx"], e["reason_code"]) for e in events if e["event"] == "UPDATE_REQUEST"] == requests,
        "attempts": [(a["origin_idx"], a["attempt_idx"], a["result"]) for a in attempts] == tried,
        "deployments": [m["deployed_at_idx"] for m in models[1:]] == deployed == [a["origin_idx"] for a in attempts if a["deployed"]],
    }
    broken = [name for name, ok in rules.items() if not ok]
    _need(not broken, f"the update records disagree: {', '.join(broken)}")
    return {"n_requests": len(requests), "n_attempts": len(tried), "n_deployed": len(deployed),
            "n_blocked": {c: count[c] for c in BLOCKED_CODES}, "n_rejected": {c: count[c] for c in REJECTED_CODES},
            "n_cooldown_sessions": count["W_COOLDOWN"]}


def _compute(decisions: list[dict], budget: list[dict], attempts: list[dict], timings: list[dict]) -> dict:
    """The running totals of the budget manager must be reproduced exactly after every event."""
    _need([(e["event"], e["fit_kind"]) for e in budget[:3]]
          == [("WORKER_STARTED", None), ("FIT_STARTED", "initial"), ("FIT_COMPLETED", "initial")],
          "the budget log does not begin with a worker start and a completed initial fit")
    charged, deployed = 0.0, 0
    for e in budget:
        if e["fit_kind"] == "candidate" and e["event"] in ("FIT_COMPLETED", "FIT_FAILED", "FIT_TIMED_OUT"):
            charged += e["charged_s"]
        else:
            _need(e["charged_s"] in (None, 0.0), f"budget event {e['event_idx']}: {e['event']} is charged")
        deployed += e["event"] == "DEPLOYMENT_REGISTERED"
        _need((e["charged_after_s"], e["n_deployed_after"]) == (charged, deployed),
              f"budget event {e['event_idx']}: the running totals are not reproduced")
    total = 0.0
    for a in attempts:
        total += a["charged_s"]
    _need(total == charged, "attempts and budget events disagree about the charged time")
    _need([t["item"] for t in timings].count("run_stream") == 1 and timings[-1]["item"] == "run_stream", "timings are incomplete")
    initial = next(t for t in timings if t["item"] == "initial_fit")
    policy_us = [d["policy_us"] for d in decisions]
    return {"charged_s": charged, "initial_pipeline_fit_s": initial["pipeline_fit_s"], "initial_wall_s": initial["wall_s"],
            "run_wall_s": timings[-1]["wall_s"], "policy_us_median": percentile(policy_us, 50), "policy_us_p99": percentile(policy_us, 99)}


def compute_metrics(run) -> dict:
    """``run`` needs only ``table(name) -> columns``."""
    t = {n: _rows(run, n) for n in ("predictions", "decisions", "budget_events", "timings", "events", "models", "attempts")}
    observations, scored = _observations(t["predictions"], t["decisions"])
    compute = _compute(t["decisions"], t["budget_events"], t["attempts"], t["timings"])
    errors, relative, reasons = _errors(scored)
    return {"schema_version": SCHEMA_VERSION, "observations": observations, "errors": errors, "relative": relative,
            "updates": _updates(t["decisions"], t["attempts"], t["events"], t["models"]), "null_reasons": reasons, "compute": compute}


__all__ = ["BLOCKED_CODES", "CODES", "MetricsError", "REJECTED_CODES", "compute_metrics"]
