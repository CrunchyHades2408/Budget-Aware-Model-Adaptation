"""The timing trace of a run with limits, and its replay (Phase 4 M4e; J3, A-49, A-110).

A time budget makes decisions depend on measured times. The trace holds every such time, so that the run can be calculated again
without a clock and without a worker: the same data, configuration, seed and trace must give the same forecasts, models,
decisions, attempts, events, charges and metrics. An independent new run may differ; that is a different question.

**How.** The replay uses the same runner, policies and ``EnforcingBudgetManager``. Only the worker is replaced: ``ReplayWorker``
returns the recorded times and outcomes and fits the completed models again in this process. Admission, estimates, charges and
thresholds are therefore calculated anew from the recorded times, not copied. Every job is compared with the trace first;
a missing, surplus or different entry stops the replay.

**What is compared.** ``replay_digest`` covers every table column, metric and compliance value except the durations that the replay
itself has again: the policy's and the evaluation's run time, the run's wall time and the position of events on the clock.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass

import numpy as np

from ..budget import worker as W
from ..budget.calibration import Calibration, CalibrationError
from ..budget.enforcing import EnforcingBudgetManager
from ..budget.profiles import PROFILES, BudgetConfigError, BudgetRequest, ResolvedBudget, resolve_budget
from ..models.forecaster import _fingerprint, fit_model, make_pipeline
from ..persistence import runs_phase4 as R4
from ..persistence import tables as T
from ..persistence.jsonio import canonical_json_bytes
from ..utils.hashing import sha256_bytes

SCHEMA = "bama.timing_trace/1"
_FIT = ("outcome", "error", "allowance_s", "t_submit", "t_start", "t_end", "t_detected", "t_request", "t_stopped", "t_recorded",
        "timeout_kind")
# Durations that a replay measures again. Everything else must be identical.
PHYSICAL = {"decisions": ("policy_us",), "budget_events": ("since_first_event_s",), "attempts": ("evaluation_s",)}
PHYSICAL_ITEMS = ("evaluation", "run_stream")               # ``wall_s`` of these rows of ``timings``
PHYSICAL_METRICS = ("run_wall_s", "policy_us_median", "policy_us_p99")
PHYSICAL_OVERHEAD = ("holdout_evaluation", "policy")


class ReplayError(RuntimeError):
    """The trace is incomplete, damaged or not that of this run. Nothing is filled in."""


# ------------------------------------------------------------------ writing
def _fit(f: W.WorkerFit) -> dict:
    return {n: getattr(f, n) for n in _FIT}


def build(m: EnforcingBudgetManager, calibration: Calibration, *, complete: bool) -> dict:
    """Everything that was measured and can influence a decision, with full precision, and a hash over all of it."""
    content = {
        "schema": SCHEMA, "complete": complete, "stream_id": m._stream_id, "calibration": calibration.record,
        "starts": [{"origin_idx": s.origin_idx, **asdict(s.record)} for s in m.starts],
        "initial_fit": None if m.initial_fit is None else _fit(m.initial_fit),
        "attempts": [{"attempt_idx": a.index, "origin_idx": a.origin_idx, "version": a.version, "est_cost_s": a.est_cost_s,
                      "remaining_deployments": a.remaining_deployments, "worker_started": a.worker_started,
                      "training_sha256": a.training_sha256, "charged_s": a.fit.fit_s, "charge_basis": a.fit.basis,
                      "reason_code": a.reason_code, "fit": _fit(a.fit)} for a in m.attempts],
        "events": [[e.origin_idx, e.event] for e in m.events(m._stream_id)]}
    return {**content, "content_sha256": sha256_bytes(canonical_json_bytes(content))}


def check(trace: Mapping) -> dict:
    """The trace, if it is whole. Raises for any damage or gap."""
    try:
        content = {k: v for k, v in trace.items() if k != "content_sha256"}
        if sha256_bytes(canonical_json_bytes(content)) != trace["content_sha256"]:
            raise ReplayError("the trace does not match its hash")
        numbers = [a["attempt_idx"] for a in trace["attempts"]]
        ok = (trace["schema"] == SCHEMA and trace["complete"] is True and trace["initial_fit"] is not None
              and numbers == list(range(1, len(numbers) + 1))
              and len(trace["starts"]) == 1 + sum(a["worker_started"] for a in trace["attempts"]))
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise ReplayError(f"not a timing trace: {e!r}") from e
    if not ok:
        raise ReplayError("the trace is incomplete: a start, the initial fit or an attempt is missing, or the run did not finish")
    return dict(trace)


# ------------------------------------------------------------------ the worker of a replay
class ReplayWorker:
    """Stands in for ``FitWorker``: no process and no clock. Completed fits are fitted again in this process."""

    def __init__(self, trace: dict, warm_up, stream_id: str):
        if stream_id != trace["stream_id"]:
            raise ReplayError(f"the trace belongs to {trace['stream_id']!r}, not {stream_id!r}")
        self._trace, self._stream_id, self._n_starts, self._n_attempts, self._initial = trace, stream_id, 0, 0, False

    @property
    def alive(self) -> bool:
        """As recorded: the next attempt says whether it needed a new worker."""
        left = self._trace["attempts"][self._n_attempts:]
        restarted = self._n_starts - 1 - sum(a["worker_started"] for a in self._trace["attempts"][:self._n_attempts])
        return not left or not left[0]["worker_started"] or restarted > 0

    def start(self) -> W.WorkerStart:
        if self._n_starts >= len(self._trace["starts"]):
            raise ReplayError("the run needs a worker start that the trace does not have")
        record = self._trace["starts"][self._n_starts]
        self._n_starts += 1
        return W.WorkerStart(**{k: v for k, v in record.items() if k != "origin_idx"})

    def close(self) -> None:
        """There is no process."""

    def _result(self, job, recorded: dict) -> W.WorkerFit:
        model = None
        if recorded["outcome"] == W.COMPLETED:
            model = fit_model(job.spec, job.rows, stream_id=self._stream_id, delay=job.delay, version=job.version)
        return W.WorkerFit(model=model, **recorded)

    def fit(self, job, allowance_s: float | None) -> W.WorkerFit:
        if allowance_s is None:
            if self._initial:
                raise ReplayError("a second fit without a limit")
            self._initial = True
            return self._result(job, self._trace["initial_fit"])
        if self._n_attempts >= len(self._trace["attempts"]):
            raise ReplayError(f"the run makes attempt {self._n_attempts + 1}, which the trace does not have")
        a = self._trace["attempts"][self._n_attempts]
        here = {"version": job.version, "allowance_s": allowance_s,
                "training_sha256": _fingerprint(job.spec, make_pipeline(job.spec), job.rows, self._stream_id, job.delay)}
        there = {"version": a["version"], "allowance_s": a["fit"]["allowance_s"], "training_sha256": a["training_sha256"]}
        if here != there:
            raise ReplayError(f"attempt {a['attempt_idx']} differs from the trace: {here} instead of {there}")
        self._n_attempts += 1
        return self._result(job, a["fit"])


# ------------------------------------------------------------------ what must be identical
def _without_physical(name: str, columns: Mapping) -> bytes:
    schema = next(s for s in R4.TABLES.values() if s.name == name)
    kept = [T.ColumnSpec(c.name, c.type, c.nullable, T.ColumnClass.DETERMINISTIC) for c in schema.columns
            if c.name not in PHYSICAL.get(name, ())]
    values = {c.name: columns[c.name] for c in kept}
    if name == "timings":
        again = np.isin(np.asarray(columns["item"], dtype=str), PHYSICAL_ITEMS)
        values["wall_s"] = np.where(again, 0.0, columns["wall_s"])
    return T.table_bytes(T.TableSchema(schema.name, schema.version, T.TableKind.DETERMINISTIC, tuple(kept)), values)


def replay_parts(tables: Mapping, metrics: dict, compliance: dict, trace: dict) -> dict[str, str]:
    """A hash per part, so that a difference can be named."""
    metrics = {**metrics, "compute": {k: v for k, v in metrics["compute"].items() if k not in PHYSICAL_METRICS}}
    compliance = {**compliance, "uncharged_s": {k: v for k, v in compliance["uncharged_s"].items() if k not in PHYSICAL_OVERHEAD}}
    return {**{s.name: sha256_bytes(_without_physical(s.name, tables[s.name])) for s in R4.TABLES.values()},
            "metrics": sha256_bytes(canonical_json_bytes(metrics)), "compliance": sha256_bytes(canonical_json_bytes(compliance)),
            "trace": trace["content_sha256"]}


def replay_digest(tables: Mapping, metrics: dict, compliance: dict, trace: dict) -> str:
    """One hash over all parts. It depends on the PyArrow version, like the deterministic digests."""
    return sha256_bytes(canonical_json_bytes(replay_parts(tables, metrics, compliance, trace)))


@dataclass(frozen=True)
class Replay:
    run_id: str
    digest: str
    stored_digest: str
    different: tuple[str, ...]                              # names of the parts that differ

    @property
    def identical(self) -> bool:
        return not self.different and self.digest == self.stored_digest


def _budget_again(config: dict, calibration: Calibration) -> ResolvedBudget:
    """The budget, worked out again from the calibration of the trace. It must be the one of the configuration."""
    b = config["budget"]
    request = (BudgetRequest("profile", b["label"]) if b["label"] in PROFILES
               else BudgetRequest("custom", b["label"], b["max_deployments"], b["max_charged_seconds"]))
    again = resolve_budget(request, stream_length=b["stream_length"], tau_ref_s=calibration.tau_ref_s, calibration_sha256=calibration.sha256)
    if again.to_json() != b:
        raise ReplayError("the budget of the run does not follow from the calibration of its trace")
    return again


def replay_run(run: R4.EnforcedRun, settings: Mapping) -> Replay:
    """Calculate a completed run again. ``settings``: ``stream``, ``spec``, ``delay``, ``window``, a new ``policy``, ``config_ref``."""
    from . import phase4_storage as S
    from .runner import RunError, run_stream
    if run.status != R4.COMPLETED:
        raise ReplayError(f"{run.run_id} is a failed run")
    trace = check(run.json(R4.TRACE))
    config, stream, policy = run.config, settings["stream"], settings["policy"]
    try:
        calibration = Calibration.from_json(trace["calibration"])
        budget = _budget_again(config, calibration)
    except (CalibrationError, BudgetConfigError) as e:
        raise ReplayError(str(e)) from e
    same = S.run_config(experiment_id=config["experiment_id"], stream=config["stream"], spec=settings["spec"], window=settings["window"],
                        delay=settings["delay"], policy=policy, budget=budget)
    if canonical_json_bytes(same) != canonical_json_bytes(config) or settings["config_ref"] != run.manifest["config_ref"] \
            or stream.stream_id != config["stream"]["id"] or stream.source_sha256 != run.manifest["data"]["source_sha256"]:
        raise ReplayError(f"{run.run_id}: these are not the data and settings of the run")
    workers = []

    def make(job, sid):
        workers.append(ReplayWorker(trace, job, sid))
        return workers[-1]
    with EnforcingBudgetManager(stream.stream_id, budget, make_worker=make) as m:
        try:
            result = run_stream(stream, spec=settings["spec"], delay=settings["delay"], window=settings["window"], policy=policy,
                                budget=m, config_ref=settings["config_ref"])
        except RunError as e:
            if isinstance(e.__cause__, ReplayError):
                raise e.__cause__ from e
            raise ReplayError(f"{run.run_id}: the replay stopped: {e}") from e
    (w,) = workers
    if w._n_attempts != len(trace["attempts"]) or w._n_starts != len(trace["starts"]):
        raise ReplayError(f"{run.run_id}: the trace has entries that the replay did not need")
    tables = S.tables_of(result, stream, m, config["stream"].get("symbol"), 0.0)
    staged = R4.staged(config, tables)
    S.check_tables(staged, settings["config_ref"])
    metrics, compliance = S.compute_metrics(staged), S.compute_compliance(staged)
    again = build(m, calibration, complete=True)
    new = replay_parts(tables, metrics, compliance, again)
    old = replay_parts({s.name: run.table(s.name) for s in R4.TABLES.values()}, run.json(R4.METRICS), run.json(R4.COMPLIANCE), trace)
    return Replay(run.run_id, sha256_bytes(canonical_json_bytes(new)), run.manifest["replay_digest"],
                  tuple(n for n in old if old[n] != new[n]))


# ------------------------------------------------------------------ two independent runs
def compare_repeats(first: R4.EnforcedRun, second: R4.EnforcedRun) -> dict:
    """An independent physical repeat: what is the same, and where the decisions part. Differences are reported, not judged."""
    from .storage import rows_of
    a, b = (rows_of(r.table("decisions")) for r in (first, second))
    columns = ("origin_idx", "decision", "reason_code", "attempt_idx", "model_version_after")
    parted = next((x["origin_idx"] for x, y in zip(a, b) if any(x[c] != y[c] for c in columns)), None)
    p, q = (r.table("predictions")["y_hat"] for r in (first, second))
    used = [r.json(R4.COMPLIANCE)["used"]["charged_s"] for r in (first, second)]
    return {"run": first.run_id, "repeated_run": second.run_id, "same_decisions": parted is None, "first_different_session": parted,
            "same_forecasts": bool(np.array_equal(p, q)), "n_different_forecasts": int((p != q).sum()),
            "charged_s": used, "charged_ratio": used[1] / used[0] if used[0] > 0 else None,
            "same_tables_without_times": all(f["deterministic_digest"] == g["deterministic_digest"] for f, g in zip(
                first.manifest["files"], second.manifest["files"]) if "schema" in f)}
