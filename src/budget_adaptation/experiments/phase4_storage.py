"""Run one stream with limits and store the run (Phase 4 M4e; A-110, A-112, DATA_SCHEMA §9.14).

``run_and_store_enforced`` calls the same ``run_stream`` as Phase 3, with an ``EnforcingBudgetManager``. Nothing is written while the
run is going on. ``tables_of`` turns a result into the stored tables; the replay uses the same function, so a replay that
decides the same gives the same tables.
"""
from __future__ import annotations

import datetime as dt
import importlib.metadata
import re
import time
from collections.abc import Mapping

import numpy as np

from ..budget import worker as W
from ..budget.calibration import Calibration
from ..budget.enforcing import EnforcingBudgetManager, MakeWorker
from ..budget.profiles import ResolvedBudget
from ..budget.protocol import DEPLOYMENT_REGISTERED, FIT_STARTED
from ..evaluation.compliance import compute_compliance
from ..evaluation.metrics_phase4 import compute_metrics
from ..models.forecaster import ModelSpec
from ..persistence import runs as R
from ..persistence import runs_phase4 as R4
from ..persistence.schemas import MODELS
from ..persistence.schemas_phase4 import ATTEMPTS, BUDGET_EVENTS_V2, EVENTS_V2, TIMINGS_V2
from ..policies.baap import BaapPolicy
from ..policies.base import RETRAIN, Policy
from ..policies.drift_detector import DriftRetraining
from ..streams.data import StreamData
from ..utils.env import git_state
from ..utils.environment import experiment_environment
from ..utils.hashing import sha256_bytes
from ..utils.paths import repo_root
from . import timing_trace
from .config import FEATURE_SET
from .decision_log_v3 import is_request
from .phase4_config import baap_descriptor
from .runner import RunError, RunResult, run_stream
from .storage import STAGE, RealSource, SyntheticSource, _columns, _origin, _policy_settings, ground_truth_ref, model_columns, rows_of


# ------------------------------------------------------------------ configuration
def policy_settings(policy: Policy) -> dict:
    if isinstance(policy, BaapPolicy):
        descriptor = baap_descriptor(policy)
        return {"name": policy.name, "parameters": descriptor["params"], "descriptor": descriptor,
                "descriptor_sha256": sha256_bytes(R4.canonical_json_bytes(descriptor))}
    return _policy_settings(policy)


def run_config(*, experiment_id: str, stream: dict, spec: ModelSpec, window: int, delay: int, policy: Policy,
               budget: ResolvedBudget) -> dict:
    """``config.json``, version 2: as version 1, with the resolved budget."""
    if not re.fullmatch(r"[a-z0-9_]+", experiment_id):
        raise R.StorageError(f"invalid experiment ID {experiment_id!r}")
    return {"schema_version": 2, "experiment_id": experiment_id, "stage": STAGE, "stream": stream, "feature_set": FEATURE_SET,
            "model": {"family": spec.family, "params": dict(spec.params), "seed": spec.seed}, "window": window, "delay": delay,
            "policy": policy_settings(policy), "budget": budget.to_json()}


def run_key(stream: StreamData, case: dict, spec: ModelSpec, policy: Policy, delay: int, budget: ResolvedBudget) -> dict:
    return {"stream_id": stream.stream_id, "data_kind": stream.data_kind, **case, "family": spec.family, "policy": policy.name,
            "detector": getattr(policy, "detector", None) if isinstance(policy, DriftRetraining) else None, "delay": delay,
            "profile": budget.label, "model_seed": spec.seed}


# ------------------------------------------------------------------ tables
def _date(stream: StreamData, s: int):
    return None if stream.session_dates is None else np.datetime64(stream.session_dates[s], "D")


def _budget_events(m: EnforcingBudgetManager) -> dict:
    events = m.events(m._stream_id)
    return _columns(BUDGET_EVENTS_V2, [{
        "event_idx": k, "stream_id": e.stream_id, "origin_idx": e.origin_idx, "event": e.event, "fit_kind": e.fit_kind,
        "version": e.version, "n_deployed_after": e.n_deployed_after, "est_cost_s": e.est_cost_s, "deadline_s": e.deadline_s,
        "deadline_unlimited": None if e.deadline_s is None else False, "pipeline_fit_s": e.pipeline_fit_s, "wall_s": e.wall_s,
        "charged_s": e.charged_s, "charged_after_s": e.charged_after_s, "since_first_event_s": e.at_s - events[0].at_s,
        "reason": e.reason, "attempt_idx": e.attempt_idx, "supplied_cost_s": e.supplied_cost_s, "charge_basis": e.charge_basis,
        "overrun_s": e.overrun_s, "uncertainty_s": e.uncertainty_s} for k, e in enumerate(events)])


def _attempts(result: RunResult, stream: StreamData, m: EnforcingBudgetManager, symbol: str | None) -> dict:
    decisions = {d["attempt_idx"]: d for d in rows_of(result.decisions) if d["attempt_idx"] is not None}
    evaluations, rows = dict(result.evaluations), []
    for a in m.attempts:
        d, f, ev = decisions[a.index], a.fit, evaluations.get(a.index)
        deployed = d["decision"] == RETRAIN
        stopped = f.t_request is not None
        rows.append({
            "attempt_id": f"{result.stream_id}:a{a.index}", "attempt_idx": a.index, "stream_id": result.stream_id, "symbol": symbol,
            "family": result.spec.family, "policy": result.policy, "profile": m.budget.label, "delay": result.delay,
            "origin_idx": a.origin_idx, "origin_date": _date(stream, a.origin_idx), "trigger": d["trigger"],
            "current_version": d["model_version_before"], "candidate_version": f"{result.spec.family}-v{a.version}",
            "training_sha256": a.training_sha256, "admitted": True, "est_cost_s": a.est_cost_s,
            "remaining_deployments_before": a.remaining_deployments, "remaining_s_before": a.allowance_s,
            "worker_started": a.worker_started, "outcome": f.outcome, "timeout_kind": f.timeout_kind, "error": f.error,
            "charged_s": f.fit_s, "charge_basis": f.basis, "uncertainty_s": f.uncertainty_s, "overrun_s": f.overrun_s,
            "before_fit_s": f.before_s, "after_fit_s": f.after_s,
            "detected_after_deadline_s": f.t_detected - f.t_deadline if stopped else None,
            "stop_latency_s": f.t_stopped - f.t_request if stopped else None,
            **({} if ev is None else {
                "holdout_first_origin_idx": ev.result.first_origin, "holdout_last_origin_idx": ev.result.last_origin,
                "holdout_n": ev.result.n, "holdout_mae_candidate": ev.result.mae_candidate,
                "holdout_mae_current": ev.result.mae_current, "holdout_skill_candidate": ev.result.skill_candidate,
                "evaluation_s": ev.wall_s, "accepted": ev.accepted}),
            "deployed": deployed, "result": "DEPLOYED" if deployed else d["reason_code"],
            "remaining_deployments_after": a.remaining_deployments - deployed, "remaining_s_after": a.remaining_after_s})
    return _columns(ATTEMPTS, rows)


def _timings(result: RunResult, m: EnforcingBudgetManager, run_wall_s: float) -> dict:
    """Worker starts and warm-ups, the initial fit, every candidate fit, every evaluation, and the whole run."""
    family, sid, rows = result.spec.family, result.stream_id, []
    for s in m.starts:
        rows += [{"item": "worker_start", "origin_idx": s.origin_idx, "status": "completed", "wall_s": s.record.startup_s},
                 {"item": "warm_up_fit", "origin_idx": s.origin_idx, "status": "completed", "pipeline_fit_s": s.record.warm_up_fit_s,
                  "charged_s": 0.0, "wall_s": s.record.warm_up_total_s}]
    first = m.initial_fit
    rows.append({"item": "initial_fit", "origin_idx": m.starts[0].origin_idx, "model_version": f"{family}-v1", "status": "completed",
                 "pipeline_fit_s": first.fit_s, "charged_s": 0.0, "wall_s": first.before_s + first.fit_s + first.after_s})
    evaluations = dict(result.evaluations)
    for a in m.attempts:
        about = {"origin_idx": a.origin_idx, "model_version": f"{family}-v{a.version}", "attempt_idx": a.index}
        rows.append({**about, "item": "candidate_fit", "status": "completed" if a.reason_code is None else "failed",
                     "pipeline_fit_s": a.fit.fit_s, "charged_s": a.fit.fit_s, "wall_s": a.fit.before_s + a.fit.fit_s + a.fit.after_s})
        if a.index in evaluations:
            rows.append({**about, "item": "evaluation", "status": "completed", "charged_s": 0.0, "wall_s": evaluations[a.index].wall_s})
    rows.append({"item": "run_stream", "status": "completed", "wall_s": run_wall_s})
    return _columns(TIMINGS_V2, [{"timing_idx": k, "stream_id": sid, **r} for k, r in enumerate(rows)])


def event_columns(decisions: Mapping, budget_events: Mapping, family: str) -> dict:
    """The timeline, from the two tables alone. Per session: alarm, request, budget events, rejected candidate."""
    budget: dict[int, list[dict]] = {}
    for e in rows_of(budget_events):
        budget.setdefault(e["origin_idx"], []).append(e)
    rows, alarmed, before = [], set(), False
    for d in rows_of(decisions):
        s, in_use = d["origin_idx"], d["model_version_before"]
        at = {"stream_id": d["stream_id"], "origin_idx": s, "model_version": in_use,
              "origin_date": None if d["origin_date"] is None else np.datetime64(d["origin_date"], "D")}
        requested = is_request(d["decision"], d["reason_code"])
        # P3: its request begins with the alarm and stays (A-93). BAAP-v1 stores the alarm itself.
        new_alarm = d["alarm"] is True and not before
        before = d["alarm"] is True
        if requested and d["policy"] == DriftRetraining.name and in_use not in alarmed:
            alarmed.add(in_use)
            new_alarm = True
        if new_alarm:
            rows.append({**at, "kind": "detected", "event": "DRIFT_ALARM", "source": "decisions"})
        if requested:
            rows.append({**at, "kind": "request", "event": "UPDATE_REQUEST", "reason_code": d["reason_code"], "source": "decisions",
                         "attempt_idx": d["attempt_idx"]})
        rows += [{**at, "kind": "budget", "event": e["event"], "fit_kind": e["fit_kind"], "reason_code": e["reason"],
                  "source": "budget_events", "attempt_idx": e["attempt_idx"],
                  "model_version": in_use if e["version"] is None else f"{family}-v{e['version']}"} for e in budget.pop(s, [])]
        if d["reason_code"] == "R_CANDIDATE_NOT_BETTER":
            rows.append({**at, "kind": "acceptance", "event": "CANDIDATE_REJECTED", "reason_code": d["reason_code"],
                         "source": "decisions", "attempt_idx": d["attempt_idx"]})
    if budget:
        raise R.StorageError(f"budget events outside the stage: sessions {sorted(budget)}")
    return _columns(EVENTS_V2, [{"event_idx": k, **r} for k, r in enumerate(rows)])


def tables_of(result: RunResult, stream: StreamData, m: EnforcingBudgetManager, symbol: str | None, run_wall_s: float) -> dict:
    events = _budget_events(m)
    return {"predictions": result.predictions, "decisions": result.decisions, MODELS.name: model_columns(result, stream),
            "budget_events": events, "timings": _timings(result, m, run_wall_s),
            "events": event_columns(result.decisions, events, result.spec.family), "attempts": _attempts(result, stream, m, symbol)}


def check_tables(run, config_ref: str) -> None:
    """The tables tell one story, and it is that of the configuration. Exact comparisons only."""
    c = run.config
    family, policy = c["model"]["family"], c["policy"]["name"]
    t = {n: rows_of(run.table(n)) for n in ("predictions", "decisions", "models", "budget_events", "timings", "attempts", "events")}
    p, d, m, b, a = (t[n] for n in ("predictions", "decisions", "models", "budget_events", "attempts"))
    deployed = [x for x in d if x["decision"] == RETRAIN]
    means = {x["model_version"]: x["y_train_mean"] for x in m}
    fits = [e for e in b if e["fit_kind"] == "candidate" and e["event"] != FIT_STARTED]
    measured = ("origin_idx", "attempt_idx", "pipeline_fit_s", "charged_s", "wall_s")
    rules = {
        "stream": {x["stream_id"] for rows in t.values() for x in rows} == {c["stream"]["id"]},
        "delay": {x["delay"] for x in p + d + a} == {c["delay"]},
        "policy": {x["policy"] for x in d + a} == {policy} and {x["config_ref"] for x in p + d} == {config_ref},
        "budget": {x["profile"] for x in a} <= {c["budget"]["label"]} and d[0]["remaining_deployments"] == c["budget"]["max_deployments"]
        and d[0]["remaining_s"] == c["budget"]["max_charged_seconds"],
        "forecasts": [x["origin_idx"] for x in p] == [x["origin_idx"] for x in d if x["forecast_made"]],
        "models": [x["model_version"] for x in m] == [d[0]["model_version_before"]] + [x["model_version_after"] for x in deployed]
        == [f"{family}-v{k}" for k in range(1, len(m) + 1)] and {(x["family"], x["seed"]) for x in m} == {(family, c["model"]["seed"])}
        and {x["n_rows"] for x in m} == {c["window"]},
        "deployments": [x["deployed_at_idx"] for x in m[1:]] == [x["origin_idx"] for x in deployed]
        == [e["origin_idx"] for e in b if e["event"] == DEPLOYMENT_REGISTERED],
        "training-window means": all(means.get(x["model_version"]) == x["y_hat_train_mean"] for x in p),
        "attempts": [(x["origin_idx"], x["attempt_idx"]) for x in a]
        == [(x["origin_idx"], x["attempt_idx"]) for x in d if x["fit_attempted"]]
        == [(e["origin_idx"], e["attempt_idx"]) for e in b if e["event"] == FIT_STARTED and e["fit_kind"] == "candidate"]
        and [x["attempt_idx"] for x in a] == list(range(1, len(a) + 1)) and len({x["attempt_id"] for x in a}) == len(a),
        "budget before each decision": all(
            (x["remaining_deployments_before"], x["remaining_s_before"], x["est_cost_s"])
            == (y["remaining_deployments"], y["remaining_s"], y["next_cost_s"]) for x, y in zip(a, (x for x in d if x["fit_attempted"]))),
        "timings": [[x[n] for n in measured] for x in t["timings"] if x["item"] == "candidate_fit"] == [[e[n] for n in measured] for e in fits]
        and [x["charged_s"] for x in a] == [e["charged_s"] for e in fits]
        and all(x["charged_s"] in (None, 0.0) for x in t["timings"] if x["item"] != "candidate_fit"),
        "timeline": rows_of(event_columns(run.table("decisions"), run.table("budget_events"), family)) == t["events"],
    }
    broken = [name for name, ok in rules.items() if not ok]
    if broken:
        raise R.StorageError(f"the stored tables contradict each other: {', '.join(broken)}")


# ------------------------------------------------------------------ one stored run
def run_and_store_enforced(results: R.ResultsFolder, *, experiment_id: str, stream: StreamData, source: RealSource | SyntheticSource,
                           spec: ModelSpec, delay: int, window: int, policy: Policy, config_ref: str, budget: ResolvedBudget,
                           calibration: Calibration, make_worker: MakeWorker = W.FitWorker) -> R4.EnforcedRun:
    """One run and its folder. Everything that can be checked is checked before the run starts."""
    results.require_lock()
    if type(config_ref) is not str or not config_ref:
        raise R.StorageError("a stored run needs a config_ref")
    c = calibration.record
    if calibration.sha256 != budget.calibration_sha256 or calibration.tau_ref_s != budget.tau_ref_s:
        raise R.StorageError("the budget was not resolved with this calibration")
    if (c["stream_id"], c["family"], c["params"], c["seed"]) != (stream.stream_id, spec.family, dict(spec.params), spec.seed):
        raise R.StorageError("the calibration is that of another stream or model")
    if budget.stream_length != stream.stage_end - stream.stage_start:
        raise R.StorageError("the budget was resolved for another stream length")
    origin, data, case = _origin(stream, source)
    config = run_config(experiment_id=experiment_id, stream=origin, spec=spec, window=window, delay=delay, policy=policy, budget=budget)
    config_sha256 = sha256_bytes(R4.canonical_json_bytes(config))
    key = run_key(stream, case, spec, policy, delay, budget)
    git = git_state(repo_root())
    code = {"commit": git["commit"], "dirty": git["dirty"], "package_version": importlib.metadata.version("budget-adaptation")}
    environment = experiment_environment()
    reserved, started = results.start(lambda now: R.make_run_id(
        now, stream_id=stream.stream_id, family=spec.family, policy=policy.name, delay=delay, profile=budget.label,
        model_seed=spec.seed, config_sha256=config_sha256))

    def head(error: dict | None, digest: str | None) -> dict:
        return {"experiment_id": experiment_id, "status": R.COMPLETED if error is None else R.FAILED,
                "started_at": R.utc_text(started), "finished_at": R.utc_text(dt.datetime.now(dt.timezone.utc)), "code": code,
                "config_sha256": config_sha256, "config_ref": config_ref, "data": data, "key": key, "environment": environment,
                "load": {"start": 1, "end": 1, "method": R.EXCLUSIVE_LOCK}, "error": error, "replay_digest": digest}

    manager = EnforcingBudgetManager(stream.stream_id, budget, make_worker=make_worker)
    begin = time.perf_counter()
    try:
        with manager:
            result = run_stream(stream, spec=spec, delay=delay, window=window, policy=policy, budget=manager, config_ref=config_ref)
    except RunError as e:
        jsons = {R4.CONFIG: config}
        if manager.initial_fit is not None:
            jsons[R4.TRACE] = timing_trace.build(manager, calibration, complete=False)
        R4.write_run(results, reserved, head({"session": e.session, "step": e.step, "message": str(e.__cause__ or e)}, None), jsons, {})
        e.add_note(f"stored as failed run {reserved.run_id}")
        raise
    wall_s = time.perf_counter() - begin
    tables = tables_of(result, stream, manager, origin.get("symbol"), wall_s)
    staged = R4.staged(config, tables)
    check_tables(staged, config_ref)
    metrics, compliance = compute_metrics(staged), compute_compliance(staged)
    jsons = {R4.CONFIG: config, R4.TRACE: timing_trace.build(manager, calibration, complete=True), R4.METRICS: metrics,
             R4.COMPLIANCE: compliance}
    if isinstance(source, SyntheticSource):
        jsons[R.GROUND_TRUTH_REF] = ground_truth_ref(source.stream, case["scenario"])
    digest = timing_trace.replay_digest(tables, metrics, compliance, jsons[R4.TRACE])
    return R4.write_run(results, reserved, head(None, digest), jsons, tables)


def verify_run(run: R4.EnforcedRun) -> tuple[dict, dict]:
    """Metrics and compliance of a stored run, calculated again from its tables and identical to the stored ones."""
    check_tables(run, run.manifest["config_ref"])
    for name, again in ((R4.METRICS, compute_metrics(run)), (R4.COMPLIANCE, compute_compliance(run))):
        if R4.canonical_json_bytes(run.json(name)) != R4.canonical_json_bytes(again):
            raise R.StorageError(f"{run.run_id}: {name} is not what its tables give")
    metrics, compliance = run.json(R4.METRICS), run.json(R4.COMPLIANCE)
    tables = {s.name: run.table(s.name) for s in R4.TABLES.values()}
    if timing_trace.replay_digest(tables, metrics, compliance, run.json(R4.TRACE)) != run.manifest["replay_digest"]:
        raise R.StorageError(f"{run.run_id}: the replay digest is not that of its files")
    return metrics, compliance


__all__ = ["check_tables", "event_columns", "run_and_store_enforced", "run_config", "run_key", "tables_of", "verify_run"]
