"""Run one stream and store the run (Phase 3 M3h; A-99 and its clarification, DATA_SCHEMA §9.13).

``run_and_store`` calls the unchanged ``run_stream`` and stores what it returns. Nothing here runs between the first
and the last session, so storage cannot influence a forecast, a decision or a fit.

* The configuration is read from the objects that run, not from the YAML files, so it cannot name other settings.
* A run that stops with a ``RunError`` is stored as failed, without tables (A-88), and the error is raised again.
* ``check_tables`` compares the stored tables with each other after they were read back from disk.
* Ground truth is read only after the run has ended, and only for its reference file.
* No metric is calculated. M3i adds them through ``extension`` (``persistence.runs``, pre-finalization extension point).
"""
from __future__ import annotations

import datetime as dt
import importlib.metadata
import json
import math
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..budget.permissive import PermissiveBudgetManager
from ..budget.protocol import (CANDIDATE, DEPLOYMENT_REGISTERED, FIT_COMPLETED, FIT_FAILED, FIT_STARTED, INITIAL,
                               BudgetEvent)
from ..models.forecaster import ModelSpec
from ..persistence import runs as R
from ..persistence import tables as T
from ..persistence.schemas import BUDGET_EVENTS, EVENTS, MODELS, PREDICTIONS_V2, TIMINGS
from ..policies.base import RETRAIN, WAIT, NoRetraining, Policy
from ..policies.drift_detector import DriftRetraining
from ..policies.error_threshold import ErrorThreshold
from ..policies.periodic import PeriodicRetraining
from ..streams.data import StreamData
from ..synthetic.generator import SyntheticStream
from ..synthetic.io import serialise
from ..utils.env import git_state
from ..utils.environment import experiment_environment
from ..utils.hashing import sha256_bytes
from ..utils.paths import repo_root
from .config import FEATURE_SET
from .descriptor import descriptor_bytes, descriptor_ref
from .runner import RunError, RunResult, run_stream

PROFILE, STAGE = "permissive", "validation"
_FITS = (FIT_COMPLETED, FIT_FAILED)


# ------------------------------------------------------------------ where the stream comes from
@dataclass(frozen=True)
class RealSource:
    """The Phase 1 build that ``load_real_streams`` read."""
    build_dir: Path


@dataclass(frozen=True, eq=False)
class SyntheticSource:
    """The Phase 2 stream that ``synthetic_stream`` read. Its ground truth is used only after the run."""
    stream: SyntheticStream


def _origin(stream: StreamData, source: RealSource | SyntheticSource) -> tuple[dict, dict, dict]:
    """(``config.stream``, manifest ``data``, scenario and seed for ``key``), checked against the stream."""
    period = {"first_idx": stream.stage_start, "last_idx": stream.stage_end - 1, "first_date": None, "last_date": None}
    if stream.data_kind == "real" and isinstance(source, RealSource):
        manifest = json.loads((Path(source.build_dir) / "build_manifest.json").read_bytes())
        build_id, files = manifest["build_id"], manifest["files"]
        if files["features.csv"] != stream.source_sha256:
            raise R.StorageError("the stream was not read from this build")
        dates = stream.session_dates
        period.update(first_date=dates[stream.stage_start].isoformat(), last_date=dates[-1].isoformat())
        return ({"id": stream.stream_id, "kind": "real", "build_id": build_id,
                 "symbol": stream.stream_id.removeprefix("real_")},
                {"kind": "real", "build_id": build_id, "features_sha256": files["features.csv"],
                 "partitions_sha256": files["partitions.json"], "source_sha256": stream.source_sha256,
                 "period": period},
                {"scenario": None, "generation_seed": None})
    if stream.data_kind == "synthetic" and isinstance(source, SyntheticSource):
        meta = source.stream.meta
        if (source.stream.stream_id, meta["config_sha256"]) != (stream.stream_id, stream.source_sha256):
            raise R.StorageError("the stream was not read from this synthetic stream")
        kind = meta["mechanism"], meta["pattern"], meta["severity"]
        case = {"scenario": "none" if kind[0] == "none" else "_".join(kind), "generation_seed": meta["seed"]}
        return ({"id": stream.stream_id, "kind": "synthetic", **case,
                 "generator_config_sha256": meta["config_sha256"]},
                {"kind": "synthetic", "generator_config_sha256": meta["config_sha256"],
                 "source_sha256": stream.source_sha256, "period": period}, case)
    raise R.StorageError(f"a {stream.data_kind} stream does not come from {type(source).__name__}")


def ground_truth_ref(source: SyntheticStream, scenario: str) -> dict:
    """``ground_truth_ref.json``. The hash is that of the exact ``ground_truth.json`` bytes (A-99 clarification)."""
    meta = source.meta
    return {"schema_version": 1, "stream_id": source.stream_id, "scenario": scenario, "generation_seed": meta["seed"],
            "generator_config_sha256": meta["config_sha256"],
            "ground_truth_sha256": sha256_bytes(serialise(source)["ground_truth.json"]),
            "change_points": [int(n) for n in meta["change_points"]]}


# ------------------------------------------------------------------ configuration
def _policy_settings(policy: Policy) -> dict:
    """Name and all parameters of the policy object; for P3 also its descriptor (A-94)."""
    kind, extra = type(policy), {"descriptor": None, "descriptor_sha256": None}
    if kind is NoRetraining:
        parameters = {}
    elif kind is PeriodicRetraining:
        parameters = {"period": policy.period}
    elif kind is ErrorThreshold:
        parameters = {"tau_e": policy.tau_e, "n_e": policy.n_e}
    elif kind is DriftRetraining:
        parameters = {"detector": policy.detector, "params": dict(policy.params)}
        extra = {"descriptor": json.loads(descriptor_bytes(policy)), "descriptor_sha256": descriptor_ref(policy)}
    else:
        raise R.StorageError(f"{kind.__name__} is not a policy of Phase 3")
    return {"name": policy.name, "parameters": parameters, **extra}


def run_config(*, experiment_id: str, stream: dict, spec: ModelSpec, window: int, delay: int, policy: Policy) -> dict:
    """``config.json`` (DATA_SCHEMA §9.13.7). ``null`` means unlimited."""
    if not re.fullmatch(r"[a-z0-9_]+", experiment_id):
        raise R.StorageError(f"invalid experiment ID {experiment_id!r}")
    return {"schema_version": 1, "experiment_id": experiment_id, "stage": STAGE, "stream": stream,
            "feature_set": FEATURE_SET,
            "model": {"family": spec.family, "params": dict(spec.params), "seed": spec.seed},
            "window": window, "delay": delay, "policy": _policy_settings(policy),
            "budget": {"profile": PROFILE, "max_deployments": None, "max_charged_seconds": None}}


# ------------------------------------------------------------------ tables
_PLACEHOLDER = {T.ColumnType.INT64: 0, T.ColumnType.FLOAT64: 0.0, T.ColumnType.BOOL: False, T.ColumnType.STRING: "",
                T.ColumnType.DATE32: np.datetime64("1970-01-01", "D")}
_DTYPE = {T.ColumnType.INT64: np.int64, T.ColumnType.FLOAT64: np.float64, T.ColumnType.BOOL: np.bool_,
          T.ColumnType.STRING: object, T.ColumnType.DATE32: "datetime64[D]"}


def _columns(schema: T.TableSchema, rows: Sequence[Mapping]) -> dict[str, np.ndarray | np.ma.MaskedArray]:
    """Typed columns of ``rows``. ``None`` is a null; a value that a row does not name is ``None``."""
    out = {}
    for c in schema.columns:
        values = [r.get(c.name) for r in rows]
        mask = np.array([v is None for v in values], dtype=bool)
        if mask.any() and not c.nullable:
            raise R.StorageError(f"{schema.name}.{c.name} has no value in row {int(mask.argmax())}")
        data = np.empty(len(values), dtype=_DTYPE[c.type])
        data[:] = [_PLACEHOLDER[c.type] if v is None else v for v in values]
        out[c.name] = np.ma.MaskedArray(data, mask=mask) if c.nullable else data
    unknown = {name for r in rows for name in r} - set(schema.names())
    if unknown:
        raise R.StorageError(f"{schema.name} has no columns {sorted(unknown)}")
    return out


def rows_of(columns: Mapping) -> list[dict]:
    """The rows of a table, with ``None`` for a null."""
    names = list(columns)
    return [dict(zip(names, values)) for values in zip(*(columns[n].tolist() for n in names))]


def model_columns(result: RunResult, stream: StreamData) -> dict:
    dates = stream.session_dates
    return _columns(MODELS, [{
        "stream_id": result.stream_id, "model_version": m.model_version, "version": m.version, "family": m.spec.family,
        "seed": m.spec.seed, "fit_kind": INITIAL if k == 0 else CANDIDATE, "deployed_at_idx": s,
        "deployed_at_date": None if dates is None else np.datetime64(dates[s], "D"), "n_rows": m.n_rows,
        "first_origin_idx": m.first_origin, "last_origin_idx": m.last_origin, "y_train_mean": m.train_mean,
        "training_sha256": m.training_sha256} for k, (s, m) in enumerate(result.models)])


def budget_event_columns(events: Sequence[BudgetEvent]) -> dict:
    def row(k: int, e: BudgetEvent) -> dict:
        unlimited = None if e.deadline_s is None else math.isinf(e.deadline_s)
        return {"event_idx": k, "stream_id": e.stream_id, "origin_idx": e.origin_idx, "event": e.event,
                "fit_kind": e.fit_kind, "version": e.version, "n_deployed_after": e.n_deployed_after,
                "est_cost_s": e.est_cost_s, "deadline_s": None if unlimited else e.deadline_s,
                "deadline_unlimited": unlimited, "pipeline_fit_s": e.pipeline_fit_s, "wall_s": e.wall_s,
                "charged_s": e.charged_s, "charged_after_s": e.charged_after_s,
                "since_first_event_s": e.at_s - events[0].at_s}
    return _columns(BUDGET_EVENTS, [row(k, e) for k, e in enumerate(events)])


def timing_columns(result: RunResult, run_wall_s: float) -> dict:
    """One row per finished or failed fit, and a last one for the whole ``run_stream`` call."""
    rows = [{"stream_id": e.stream_id, "item": f"{e.fit_kind}_fit", "origin_idx": e.origin_idx,
             "model_version": f"{result.spec.family}-v{e.version}",
             "status": "completed" if e.event == FIT_COMPLETED else "failed", "pipeline_fit_s": e.pipeline_fit_s,
             "charged_s": e.charged_s, "wall_s": e.wall_s} for e in result.budget_events if e.event in _FITS]
    rows.append({"stream_id": result.stream_id, "item": "run_stream", "status": "completed", "wall_s": run_wall_s})
    return _columns(TIMINGS, [{"timing_idx": k, **r} for k, r in enumerate(rows)])


def event_columns(decisions: Mapping, budget_events: Mapping, family: str) -> dict:
    """The timeline, from the two tables alone. Per session: alarm, request, budget events.

    A policy asked for an update wherever the decision is not WAIT, or is WAIT only because there was no new label. The
    first such session of a P3 model is that of its alarm: the request stays pending until a new model is deployed
    (A-93).
    """
    budget: dict[int, list[dict]] = {}
    for e in rows_of(budget_events):
        budget.setdefault(e["origin_idx"], []).append(e)
    rows, alarmed = [], set()
    for d in rows_of(decisions):
        s, in_use = d["origin_idx"], d["model_version_before"]
        at = {"stream_id": d["stream_id"], "origin_idx": s,
              "origin_date": None if d["origin_date"] is None else np.datetime64(d["origin_date"], "D")}
        if d["decision"] != WAIT or d["reason_code"] == "W_NO_NEW_LABELS":
            if d["policy"] == DriftRetraining.name and in_use not in alarmed:
                alarmed.add(in_use)
                rows.append({**at, "kind": "detected", "event": "DRIFT_ALARM", "model_version": in_use,
                             "source": "decisions"})
            rows.append({**at, "kind": "request", "event": "UPDATE_REQUEST", "reason_code": d["reason_code"],
                         "model_version": in_use, "source": "decisions"})
        rows += [{**at, "kind": "budget", "event": e["event"], "fit_kind": e["fit_kind"], "source": "budget_events",
                  "model_version": in_use if e["version"] is None else f"{family}-v{e['version']}"}
                 for e in budget.pop(s, [])]
    if budget:
        raise R.StorageError(f"budget events outside the stage: sessions {sorted(budget)}")
    return _columns(EVENTS, [{"event_idx": k, **r} for k, r in enumerate(rows)])


def check_tables(staged: R.StagedRun | R.StoredRun, config_ref: str) -> None:
    """The stored tables tell one story, and it is that of the stored configuration. Exact comparisons only."""
    c = staged.config
    family, policy = c["model"]["family"], c["policy"]["name"]
    tables = {n: staged.table(n) for n in ("predictions", "decisions", "models", "budget_events", "timings", "events")}
    p, d, m, b, t = (rows_of(tables[n]) for n in ("predictions", "decisions", "models", "budget_events", "timings"))
    fits = [e for e in b if e["event"] in _FITS]
    measured = ("origin_idx", "pipeline_fit_s", "charged_s", "wall_s")
    means = {x["model_version"]: x["y_train_mean"] for x in m}
    used = [d[0]["model_version_before"]] + [x["model_version_after"] for x in d if x["decision"] == RETRAIN]
    again = event_columns(tables["decisions"], tables["budget_events"], family)
    rules = {
        "stream": {x["stream_id"] for rows in (p, d, m, b, t) for x in rows} == {c["stream"]["id"]},
        "delay": {x["delay"] for x in p + d} == {c["delay"]},
        "policy": {x["policy"] for x in d} == {policy} and {x["config_ref"] for x in p + d} == {config_ref},
        "forecasts": [x["origin_idx"] for x in p] == [x["origin_idx"] for x in d if x["forecast_made"]],
        "models": [x["model_version"] for x in m] == [f"{family}-v{k}" for k in range(1, len(m) + 1)] == used
        and [x["version"] for x in m] == list(range(1, len(m) + 1))
        and {(x["family"], x["seed"]) for x in m} == {(family, c["model"]["seed"])}
        and {x["n_rows"] for x in m} == {c["window"]},
        "deployments": [x["deployed_at_idx"] for x in m]
        == [d[0]["origin_idx"]] + [x["origin_idx"] for x in d if x["decision"] == RETRAIN]
        and [(x["origin_idx"], x["version"]) for x in b if x["event"] == DEPLOYMENT_REGISTERED]
        == [(x["deployed_at_idx"], x["version"]) for x in m[1:]],
        "training-window means": all(means.get(x["model_version"]) == x["y_hat_train_mean"] for x in p),
        "timings": [[x[n] for n in measured] for x in t[:-1]] == [[x[n] for n in measured] for x in fits]
        and [(x["item"], x["model_version"], x["status"] == "completed") for x in t[:-1]]
        == [(f"{e['fit_kind']}_fit", f"{family}-v{e['version']}", e["event"] == FIT_COMPLETED) for e in fits]
        and [x["item"] for x in t].count("run_stream") == 1 and t[-1]["item"] == "run_stream",
        "attempted fits": [x["origin_idx"] for x in d if x["fit_attempted"]]
        == [e["origin_idx"] for e in b if e["event"] == FIT_STARTED and e["fit_kind"] == CANDIDATE],
        "timeline": rows_of(again) == rows_of(tables["events"]),
    }
    broken = [name for name, ok in rules.items() if not ok]
    if broken:
        raise R.StorageError(f"the stored tables contradict each other: {', '.join(broken)}")


# ------------------------------------------------------------------ one stored run
def run_and_store(results: R.ResultsFolder, *, experiment_id: str, stream: StreamData,
                  source: RealSource | SyntheticSource, spec: ModelSpec, delay: int, window: int, policy: Policy,
                  config_ref: str, budget: PermissiveBudgetManager | None = None,
                  extension: R.Extension | None = None) -> R.StoredRun:
    """One run and its folder. ``policy`` must be new; ``budget`` defaults to a new permissive manager.

    ``config_ref`` is the reference used in the tables: for P3 the hash of its descriptor, otherwise the hash of the
    Phase 3 configuration. Everything that can be checked is checked before the run starts.
    """
    results.require_lock()
    budget = PermissiveBudgetManager(stream.stream_id) if budget is None else budget
    if not isinstance(budget, PermissiveBudgetManager):
        raise R.StorageError("Phase 3 stores runs of the permissive budget manager only")
    if type(config_ref) is not str or not config_ref:
        raise R.StorageError("a stored run needs a config_ref")
    if isinstance(policy, DriftRetraining) and config_ref != descriptor_ref(policy):
        raise R.StorageError("the config_ref of P3 is the hash of its descriptor (A-94)")
    origin, data, case = _origin(stream, source)
    config = run_config(experiment_id=experiment_id, stream=origin, spec=spec, window=window, delay=delay,
                        policy=policy)
    config_sha256 = sha256_bytes(R.canonical_json_bytes(config))
    key = {"stream_id": stream.stream_id, "data_kind": stream.data_kind, **case, "family": spec.family,
           "policy": policy.name, "detector": getattr(policy, "detector", None), "delay": delay, "profile": PROFILE,
           "model_seed": spec.seed}
    git = git_state(repo_root())
    code = {"commit": git["commit"], "dirty": git["dirty"],
            "package_version": importlib.metadata.version("budget-adaptation")}
    environment = experiment_environment()
    writer, started = results.start(lambda now: R.make_run_id(
        now, stream_id=stream.stream_id, family=spec.family, policy=policy.name, delay=delay, profile=PROFILE,
        model_seed=spec.seed, config_sha256=config_sha256))
    writer.write_json(R.CONFIG, config)

    def finish(error: dict | None) -> R.StoredRun:
        return writer.finish({
            "experiment_id": experiment_id, "status": R.COMPLETED if error is None else R.FAILED,
            "started_at": R.utc_text(started), "finished_at": R.utc_text(dt.datetime.now(dt.timezone.utc)),
            "code": code, "config_sha256": config_sha256, "config_ref": config_ref, "data": data, "key": key,
            "environment": environment, "load": {"start": 1, "end": 1, "method": R.EXCLUSIVE_LOCK}, "error": error})

    begin = time.perf_counter()
    try:
        result = run_stream(stream, spec=spec, delay=delay, window=window, policy=policy, budget=budget,
                            config_ref=config_ref)
    except RunError as e:
        finish({"session": e.session, "step": e.step, "message": str(e.__cause__ or e)})
        e.add_note(f"stored as failed run {writer.run_id}")
        raise
    run_wall_s = time.perf_counter() - begin

    budget_events = budget_event_columns(result.budget_events)
    writer.write_table(PREDICTIONS_V2, result.predictions)
    writer.write_table(result.decisions_schema, result.decisions)
    writer.write_table(MODELS, model_columns(result, stream))
    writer.write_table(BUDGET_EVENTS, budget_events)
    writer.write_table(TIMINGS, timing_columns(result, run_wall_s))
    writer.write_table(EVENTS, event_columns(result.decisions, budget_events, spec.family))
    if isinstance(source, SyntheticSource):
        writer.write_json(R.GROUND_TRUTH_REF, ground_truth_ref(source.stream, case["scenario"]))
    check_tables(writer.verify(), config_ref)
    if extension is not None:                               # the pre-finalization extension point; unused in M3h
        writer.extend(extension)
    return finish(None)
