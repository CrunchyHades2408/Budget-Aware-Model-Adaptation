"""``metrics.json`` of one run, from its stored tables alone (Phase 3 M3i; A-100, EXPERIMENTAL_PROTOCOL §3.1 and §3.2,
DATA_SCHEMA §9.13.10).

* ``metrics_extension`` is passed to ``run_and_store`` and uses the extension point of M3h: it gets copies of the
  stored tables and returns ``metrics.json`` and nothing else. The storage code writes the file.
* ``compute_metrics`` takes anything with ``table(name)``, so it works in the same way on a finished run.
* ``verify_metrics`` calculates the metrics of a finished run again and requires identical bytes.

Nothing is estimated, rounded or filled in. Tables that contradict each other raise ``MetricsError``; a metric that has
no value is ``None`` with one of three reasons. The calculation uses the standard library only.
"""
from __future__ import annotations

import math
from collections.abc import Sequence

from ..persistence.jsonio import canonical_json_bytes

SCHEMA_VERSION = 1                                          # of the file
METRICS_VERSION = 1                                         # of the definitions; raise with every change of meaning
FILE = "metrics.json"

NO_SCORED, NOT_FINITE, ZERO_DENOMINATOR = "no_scored_origins", "not_finite", "zero_denominator"
FORECASTS = {"model": "y_hat", "zero": "y_hat_zero", "train_mean": "y_hat_train_mean"}
RATIOS = {"mae_vs_zero": ("mae", "zero"), "rmse_vs_zero": ("rmse", "zero"),
          "mae_vs_train_mean": ("mae", "train_mean"), "rmse_vs_train_mean": ("rmse", "train_mean")}

# What becomes of a session, by the reason code of its decision (A-52): (decision, fit attempted, outcome).
NO_REQUEST, BLOCKED, FIT_FAILED, DEPLOYED = "no request", "blocked", "FIT_FAILED", "FIT_COMPLETED"
CODES = {
    "W_NO_RETRAINING_POLICY": ("WAIT", False, NO_REQUEST), "W_PERIOD_NOT_ELAPSED": ("WAIT", False, NO_REQUEST),
    "W_INSUFFICIENT_FEEDBACK": ("WAIT", False, NO_REQUEST), "W_NO_EVIDENCE": ("WAIT", False, NO_REQUEST),
    "W_NO_ALARM": ("WAIT", False, NO_REQUEST),
    "W_NO_NEW_LABELS": ("WAIT", False, BLOCKED), "R_BUDGET_COUNT_EXHAUSTED": ("REJECT", False, BLOCKED),
    "R_BUDGET_TIME_INSUFFICIENT": ("REJECT", False, BLOCKED),
    "R_FIT_FAILED": ("REJECT", True, FIT_FAILED),
    "T_PERIODIC": ("RETRAIN", True, DEPLOYED), "T_ERROR_THRESHOLD": ("RETRAIN", True, DEPLOYED),
    "T_DRIFT_ALARM": ("RETRAIN", True, DEPLOYED),
}
BLOCKED_CODES = tuple(code for code, (_, _, outcome) in CODES.items() if outcome == BLOCKED)


class MetricsError(ValueError):
    """The stored tables contradict each other, or stored metrics are not those of their run."""


def _need(ok: bool, what: str) -> None:
    if not ok:
        raise MetricsError(what)


def _rows(run, name: str) -> list[dict]:
    """The rows of a stored table as plain Python values, ``None`` for a null."""
    columns = run.table(name)
    return [dict(zip(columns, values)) for values in zip(*(c.tolist() for c in columns.values()))]


def percentile(values: Sequence[float], q: int) -> float:
    """Linear interpolation between the sorted values; the position is worked out in whole numbers."""
    _need(len(values) > 0, "a percentile needs at least one value")
    x = sorted(values)
    k, r = divmod(q * (len(x) - 1), 100)
    return x[k] if r == 0 else x[k] + (r / 100) * (x[k + 1] - x[k])


# ------------------------------------------------------------------ observations and errors
def _observations(predictions: list[dict], decisions: list[dict]) -> tuple[dict, list[dict]]:
    """(block ``observations``, the scored rows)."""
    scored, reasons = [], {"MISSING_LABEL": 0, "WITHHELD_FINAL_TEST": 0}
    for p in predictions:
        at, reason = f"forecast at session {p['origin_idx']}", p["unavailable_reason"]
        if p["label_status"] == "revealed":
            _need(p["y_true"] is not None and reason is None, f"{at}: a revealed label without a value")
            _need(p["error"] == p["y_true"] - p["y_hat"], f"{at}: the stored error is not y_true - y_hat")
            scored.append(p)
        else:
            _need(p["label_status"] == "unavailable" and reason in reasons, f"{at}: unknown label status or reason")
            _need(p["y_true"] is None and p["error"] is None, f"{at}: an unavailable label with a value")
            reasons[reason] += 1
    sessions = [d["origin_idx"] for d in decisions]
    _need(len(set(sessions)) == len(sessions) > 0, "decisions: a session is missing or repeated")
    _need([p["origin_idx"] for p in predictions] == [d["origin_idx"] for d in decisions if d["forecast_made"]],
          "predictions and decisions disagree about the sessions with a forecast")
    return {"n_sessions": len(decisions), "n_forecasts": len(predictions),
            "n_sessions_without_forecast": sum(not d["forecast_made"] for d in decisions), "n_scored": len(scored),
            "n_missing_label": reasons["MISSING_LABEL"], "n_withheld": reasons["WITHHELD_FINAL_TEST"]}, scored


def _sum(values: Sequence[float]) -> float:
    """``math.fsum``, infinite if the exact sum is outside the range of a float."""
    try:
        return math.fsum(values)
    except OverflowError:
        return math.inf


def _errors(scored: list[dict]) -> tuple[dict, dict, dict]:
    """Blocks ``errors``, ``relative`` and ``null_reasons``."""
    errors: dict[str, dict] = {"mae": {}, "rmse": {}}
    relative, reasons, n = {}, {}, len(scored)

    def put(block: dict, name: str, path: str, value: float | None, reason: str | None) -> None:
        if reason is None and not math.isfinite(value):
            reason = NOT_FINITE
        block[name] = value if reason is None else None
        if reason is not None:
            reasons[path] = reason

    for name, column in FORECASTS.items():
        e = [p["y_true"] - p[column] for p in scored]
        reason = None if n else NO_SCORED
        put(errors["mae"], name, f"errors.mae.{name}", _sum([abs(x) for x in e]) / n if n else None, reason)
        put(errors["rmse"], name, f"errors.rmse.{name}", math.sqrt(_sum([x * x for x in e]) / n) if n else None, reason)
    for name, (metric, reference) in RATIOS.items():
        value, base = errors[metric]["model"], errors[metric][reference]
        reason = (NO_SCORED if not n else NOT_FINITE if value is None or base is None
                  else ZERO_DENOMINATOR if base == 0 else None)
        put(relative, name, f"relative.{name}", value / base if reason is None else None, reason)
    return errors, relative, reasons


# ------------------------------------------------------------------ updates and times
def _updates(decisions: list[dict], budget: list[dict], events: list[dict], models: list[dict]) -> dict:
    """Block ``updates``. Every session is classified by its reason code and compared with the budget manager's log."""
    requests, attempts, blocked = [], [], dict.fromkeys(BLOCKED_CODES, 0)
    for d in decisions:
        s, code = d["origin_idx"], d["reason_code"]
        _need(code in CODES, f"session {s}: unknown reason code {code!r}")
        decision, attempted, outcome = CODES[code]
        _need((d["decision"], d["fit_attempted"]) == (decision, attempted),
              f"session {s}: decision or fit_attempted does not belong to {code}")
        if outcome != NO_REQUEST:
            requests.append((s, code))
        if attempted:
            attempts.append((s, outcome))
        if outcome == BLOCKED:
            blocked[code] += 1

    log: dict[tuple, list] = {("ADMISSION_GRANTED", None): [], ("FIT_STARTED", "candidate"): [],
                              ("FIT_COMPLETED", "candidate"): [], ("FIT_FAILED", "candidate"): [],
                              ("DEPLOYMENT_REGISTERED", None): []}
    for e in budget[2:]:
        kind = (e["event"], e["fit_kind"])
        _need(kind in log, f"budget event {e['event_idx']}: {kind[0]!r} of a {kind[1]!r} fit is not expected here")
        log[kind].append(e["origin_idx"])
    deployed = [s for s, outcome in attempts if outcome == DEPLOYED]
    failed = [s for s, outcome in attempts if outcome == FIT_FAILED]
    rules = {
        "requests": [(e["origin_idx"], e["reason_code"]) for e in events if e["event"] == "UPDATE_REQUEST"] == requests,
        "admissions": log["ADMISSION_GRANTED", None] == [s for s, _ in attempts],
        "started fits": log["FIT_STARTED", "candidate"] == [s for s, _ in attempts],
        "completed fits": log["FIT_COMPLETED", "candidate"] == deployed,
        "failed fits": log["FIT_FAILED", "candidate"] == failed,
        "deployments": log["DEPLOYMENT_REGISTERED", None] == deployed and len(models) == 1 + len(deployed),
        "requests = attempts + blocked": len(requests) == len(attempts) + sum(blocked.values()),
    }
    broken = [name for name, ok in rules.items() if not ok]
    _need(not broken, f"the update records disagree: {', '.join(broken)}")
    return {"n_requests": len(requests), "n_attempts": len(attempts), "n_completed": len(deployed),
            "n_failed": len(failed), "n_deployed": len(deployed), "n_blocked": blocked}


def _compute(decisions: list[dict], budget: list[dict], timings: list[dict]) -> dict:
    """Block ``compute``. The running totals of the budget manager must be reproduced exactly after every event."""
    _need([e["event_idx"] for e in budget] == list(range(len(budget))), "budget events are not in the order of the log")
    _need([(e["event"], e["fit_kind"]) for e in budget[:2]]
          == [("FIT_STARTED", "initial"), ("FIT_COMPLETED", "initial")],
          "the budget log does not begin with a completed initial fit")
    charged, deployed, fits = 0.0, 0, []
    for e in budget:
        if e["event"] in ("FIT_COMPLETED", "FIT_FAILED"):
            _need(None not in (e["charged_s"], e["pipeline_fit_s"], e["wall_s"]), "a finished fit without its times")
            fits.append((f"{e['fit_kind']}_fit", e["origin_idx"], "completed" if e["event"] == "FIT_COMPLETED"
                         else "failed", e["pipeline_fit_s"], e["charged_s"], e["wall_s"]))
            if e["fit_kind"] == "candidate":
                charged += e["charged_s"]
            else:
                _need(e["charged_s"] == 0.0, "the initial fit is charged")
        deployed += e["event"] == "DEPLOYMENT_REGISTERED"
        _need(e["charged_after_s"] == charged and e["n_deployed_after"] == deployed,
              f"budget event {e['event_idx']}: the running totals are not reproduced")
    names = ("item", "origin_idx", "status", "pipeline_fit_s", "charged_s", "wall_s")
    _need([tuple(t[n] for n in names) for t in timings[:-1]] == fits and timings[-1]["item"] == "run_stream",
          "timings and budget events disagree")
    pipeline_s, wall_s = 0.0, 0.0
    for fit in fits[1:]:                                    # in the same order as the charged time
        pipeline_s += fit[3]
        wall_s += fit[5]
    policy_us = [d["policy_us"] for d in decisions]
    return {"charged_s": budget[-1]["charged_after_s"], "initial_pipeline_fit_s": fits[0][3],
            "initial_wall_s": fits[0][5], "candidate_pipeline_fit_s": pipeline_s, "candidate_wall_s": wall_s,
            "run_wall_s": timings[-1]["wall_s"], "policy_us_median": percentile(policy_us, 50),
            "policy_us_p99": percentile(policy_us, 99)}


# ------------------------------------------------------------------ public
def compute_metrics(run) -> dict:
    """The content of ``metrics.json``. ``run`` needs only ``table(name) -> columns``."""
    predictions, decisions, budget, timings, events, models = (
        _rows(run, n) for n in ("predictions", "decisions", "budget_events", "timings", "events", "models"))
    observations, scored = _observations(predictions, decisions)
    _need(len(budget) > 0 and len(timings) > 0, "a completed run has budget events and timings")
    compute = _compute(decisions, budget, timings)
    errors, relative, reasons = _errors(scored)
    return {"schema_version": SCHEMA_VERSION, "observations": observations, "errors": errors, "relative": relative,
            "updates": _updates(decisions, budget, events, models), "null_reasons": reasons, "compute": compute}


def metrics_extension(staged) -> dict[str, dict]:
    """For the argument ``extension`` of ``run_and_store`` (A-99 clarification): ``metrics.json`` and nothing else."""
    return {FILE: compute_metrics(staged)}


def verify_metrics(run) -> dict:
    """The stored metrics of a finished run, after an identical second calculation from its tables."""
    _need(any(f["name"] == FILE for f in run.manifest["files"]), f"{run.run_id} has no {FILE}")
    stored = run.json(FILE)
    _need(canonical_json_bytes(stored) == canonical_json_bytes(compute_metrics(run)),
          f"{run.run_id}: {FILE} is not what its tables give")
    return stored
