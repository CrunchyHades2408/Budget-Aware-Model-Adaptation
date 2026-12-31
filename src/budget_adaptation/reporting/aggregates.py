"""Which stored runs belong together, and the three comparison tables (Phase 3 M3i; EXPERIMENTAL_PROTOCOL §3.2.4 to
§3.2.8, DATA_SCHEMA §9.13.13).

``ExpectedMatrix`` is made before the runs. ``load_runs`` returns exactly its runs, each verified, or raises: nothing is
left out silently. ``build_rows`` turns them into rows. Only streams are averaged, that is, stocks or the generation
seeds of one scenario; everything else is a key. This module writes nothing.
"""
from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from ..evaluation.metrics import BLOCKED_CODES, MetricsError, verify_metrics
from ..persistence.jsonio import canonical_json_bytes, loads_strict
from ..persistence.runs import COMPLETED, FAILED, KEY_FIELDS, ResultsFolder, StoredRun, read_run
from ..utils.hashing import sha256_bytes
from ..utils.serialize import csv_bytes_from_rows
from .environment import EXPERIMENT_ID

TABLES_VERSION = 1                                          # raise with every change of a rule, column or name
P0 = "p0_no_retraining"
COMPARISON_UNIT = "policy_detector_configuration"


class AggregateError(ValueError):
    """The runs do not belong together, or a table set is not intact. No table is made."""


def _need(ok: bool, what: str) -> None:
    if not ok:
        raise AggregateError(what)


# ------------------------------------------------------------------ expected matrix
@dataclass(frozen=True)
class ExpectedRun:
    """One run as it was planned. ``key`` has the key fields of the run manifest, ``data`` is its ``data`` block."""
    key: dict
    config_sha256: str
    config_ref: str
    data: dict

    @property
    def id(self) -> tuple:
        return tuple(self.key[k] for k in KEY_FIELDS)


@dataclass(frozen=True)
class ExpectedMatrix:
    experiment_id: str
    commit: str
    package_version: str
    runs: tuple[ExpectedRun, ...] = field(repr=False)

    def __post_init__(self) -> None:
        _need(EXPERIMENT_ID.fullmatch(self.experiment_id) is not None, f"invalid experiment ID {self.experiment_id!r}")
        _need(re.fullmatch(r"[0-9a-f]{40}", self.commit) is not None, "the matrix needs a complete commit ID")
        _need(len(self.runs) > 0, "the expected matrix is empty")
        object.__setattr__(self, "runs", tuple(sorted(self.runs, key=lambda r: _order(r.id))))
        for r in self.runs:
            _need(set(r.key) == set(KEY_FIELDS), "an expected run does not have the key fields of a run manifest")
            _need((r.key["detector"] is not None) == (r.key["policy"] == "p3_drift_detector"),
                  f"{r.id}: exactly P3 has a detector")
            real = r.key["data_kind"] == "real"
            _need((r.key["scenario"] is None) == (r.key["generation_seed"] is None) == real,
                  f"{r.id}: exactly synthetic streams have a scenario and a generation seed")
        ids = [r.id for r in self.runs]
        _need(len(set(ids)) == len(ids), "the expected matrix names a run twice")
        seeds: dict[str, set] = {}
        for r in self.runs:
            seeds.setdefault(r.key["family"], set()).add(r.key["model_seed"])
        _need(all(len(s) == 1 for s in seeds.values()), "more than one model seed: not part of the protocol")
        streams: dict[tuple, set] = {}
        for r in self.runs:
            k = r.key
            streams.setdefault((k["data_kind"], k["scenario"], k["generation_seed"], k["stream_id"]
                                if k["data_kind"] == "real" else None), set()).add(k["stream_id"])
        _need(all(len(s) == 1 for s in streams.values()), "several streams for one scenario and generation seed")
        for block, runs in _blocks(self.runs).items():
            names, configurations = {r.key["stream_id"] for r in runs}, {_configuration(r.key) for r in runs}
            expected = {(s, c) for s in names for c in configurations}
            _need({(r.key["stream_id"], _configuration(r.key)) for r in runs} == expected,
                  f"{block}: not every stream has every policy configuration")

    def to_json(self) -> dict:
        return {"schema_version": 1, "experiment_id": self.experiment_id, "commit": self.commit,
                "package_version": self.package_version,
                "runs": [{"key": r.key, "config_sha256": r.config_sha256, "config_ref": r.config_ref, "data": r.data}
                         for r in self.runs]}

    @classmethod
    def from_bytes(cls, data: bytes) -> "ExpectedMatrix":
        try:
            o = loads_strict(data.decode("utf-8"))
            runs = [ExpectedRun(r["key"], r["config_sha256"], r["config_ref"], r["data"]) for r in o["runs"]]
            matrix = cls(o["experiment_id"], o["commit"], o["package_version"], tuple(runs))
        except (KeyError, TypeError, UnicodeDecodeError) as e:
            raise AggregateError(f"not an expected matrix: {e!r}") from e
        _need(canonical_json_bytes(matrix.to_json()) == data, "the expected matrix is not in its canonical form")
        return matrix


def _order(values: Sequence) -> tuple:
    """Sort key: empty first, numbers as numbers."""
    return tuple((v is not None, 0 if v is None else v) for v in values)


def _configuration(key: dict) -> tuple:
    return key["policy"], key["detector"]


BLOCK = ("data_kind", "scenario", "family", "delay", "profile", "model_seed")


def _blocks(runs: Sequence) -> dict[tuple, list]:
    """Comparison blocks: runs in which only the stream and the policy configuration differ. The window is the same in
    all runs (level 1)."""
    out: dict[tuple, list] = {}
    for r in runs:
        out.setdefault(tuple(r.key[k] for k in BLOCK), []).append(r)
    return out


# ------------------------------------------------------------------ the runs
@dataclass(frozen=True)
class Run:
    """What the tables need of one stored run."""
    run_id: str
    manifest_sha256: str
    config_sha256: str
    key: dict
    window: int
    status: str
    error: dict | None
    metrics: dict | None
    environment: dict = field(repr=False)


def _same(what: str, group: dict[object, list[tuple[str, object]]]) -> None:
    """In every group all values are equal. ``group``: name of the group -> [(run ID, value)]."""
    for name, values in group.items():
        first_id, first = values[0]
        for run_id, value in values:
            _need(value == first, f"{what} differs{'' if name == () else f' for {name}'}: runs {first_id} and {run_id}")


def _collect(stored: Sequence[StoredRun], name, value) -> dict:
    out: dict = {}
    for r in stored:
        out.setdefault(name(r), []).append((r.run_id, value(r)))
    return out


def _check_levels(stored: Sequence[StoredRun], metrics: dict[str, dict]) -> None:
    """The four matching levels. The environment is compared in ``environment.check_environments``."""
    manifest = {r.run_id: r.manifest for r in stored}
    config = {r.run_id: r.config for r in stored}

    def key(*names):
        return lambda r: tuple(manifest[r.run_id]["key"][n] for n in names)

    def everything(r):
        return ()

    # 1. all runs
    for what in ("stage", "feature_set", "window", "budget"):
        _same(what, _collect(stored, everything, lambda r: config[r.run_id][what]))
    _need(all(c["stage"] == "validation" for c in config.values()), "only the validation stage is allowed in Phase 3")
    _same("schema version of the manifest", _collect(stored, everything, lambda r: (
        manifest[r.run_id]["schema_version"])))
    for r in stored:
        _need(manifest[r.run_id]["load"] == {"start": 1, "end": 1, "method": "exclusive_lock"},
              f"{r.run_id}: more than one experiment process")
    real = [r for r in stored if manifest[r.run_id]["key"]["data_kind"] == "real"]
    _same("the build", _collect(real, everything, lambda r: [
        manifest[r.run_id]["data"][n] for n in ("build_id", "features_sha256", "partitions_sha256")]))
    completed = [r for r in stored if r.status == COMPLETED]
    versions = {r.run_id: {f["name"]: f["version"] for f in manifest[r.run_id]["files"] if "schema" in f}
                for r in completed}
    _same("schema versions of the tables", _collect(completed, lambda r: (manifest[r.run_id]["key"]["policy"] == P0,),
                                                    lambda r: versions[r.run_id]))
    # 2. one stream
    _same("the data of the stream", _collect(stored, key("stream_id"), lambda r: manifest[r.run_id]["data"]))
    predictions = {r.run_id: r.table("predictions") for r in completed}
    _same("the scored set", _collect(completed, key("stream_id"), lambda r: _digest(
        [predictions[r.run_id][c].tolist() for c in ("origin_idx", "label_status", "unavailable_reason", "y_true")])))
    _same("the zero forecast's error", _collect(completed, key("stream_id"), lambda r: [
        metrics[r.run_id]["errors"][m]["zero"] for m in ("mae", "rmse")]))
    # 3. one model or policy setting
    _same("the model parameters", _collect(stored, key("family"), lambda r: config[r.run_id]["model"]["params"]))
    _same("the model seed", _collect(stored, key("family"), lambda r: config[r.run_id]["model"]["seed"]))
    _same("the policy parameters", _collect(stored, key("policy", "detector"), lambda r: [
        config[r.run_id]["policy"], manifest[r.run_id]["config_ref"]]))
    # 4. one start
    first = {}
    for r in completed:
        models = r.table("models")
        first[r.run_id] = {c: models[c].tolist()[0] for c in (
            "first_origin_idx", "last_origin_idx", "n_rows", "y_train_mean", "training_sha256")}
    _same("the initial training window", _collect(completed, key("stream_id", "delay"), lambda r: {
        k: v for k, v in first[r.run_id].items() if k != "training_sha256"}))
    _same("the initial training data", _collect(completed, key("stream_id", "delay", "family"),
                                                lambda r: first[r.run_id]["training_sha256"]))


def _digest(columns: list) -> str:
    return sha256_bytes(canonical_json_bytes(columns))


def load_runs(results: ResultsFolder, matrix: ExpectedMatrix) -> list[Run]:
    """Exactly the runs of the matrix, in its order, verified and comparable. Anything else raises."""
    found: dict[tuple, StoredRun] = {}
    expected = {r.id: r for r in matrix.runs}
    for folder in sorted(p for p in results.root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        if folder.name == "aggregates":
            continue
        run = read_run(folder)                              # raises for a damaged or unknown folder
        m = run.manifest
        if m["experiment_id"] != matrix.experiment_id:
            continue
        name = tuple(m["key"][k] for k in KEY_FIELDS)
        _need(name in expected, f"{run.run_id} is not in the expected matrix")
        _need(name not in found, f"{run.run_id} and {found[name].run_id if name in found else ''} have the same key")
        e = expected[name]
        for what, value, planned in (("configuration", m["config_sha256"], e.config_sha256),
                                     ("config_ref", m["config_ref"], e.config_ref), ("data", m["data"], e.data),
                                     ("commit", m["code"]["commit"], matrix.commit),
                                     ("package version", m["code"]["package_version"], matrix.package_version)):
            _need(value == planned, f"{run.run_id}: {what} is not the expected one")
        _need(m["code"]["dirty"] is False, f"{run.run_id}: the working tree was changed")
        found[name] = run
    missing = [r.key for r in matrix.runs if r.id not in found]
    _need(not missing, f"{len(missing)} expected runs are missing, for example {missing[0] if missing else ''}")
    stored = [found[r.id] for r in matrix.runs]
    try:
        metrics = {r.run_id: verify_metrics(r) for r in stored if r.status == COMPLETED}
    except MetricsError as e:
        raise AggregateError(str(e)) from e
    _check_levels(stored, metrics)
    out = []
    for r in stored:
        m = r.manifest
        out.append(Run(r.run_id, r.manifest_sha256, m["config_sha256"], m["key"], r.config["window"], r.status,
                       m["error"], metrics.get(r.run_id), m["environment"]))
    return out


# ------------------------------------------------------------------ columns: (name, type, role)
OBSERVATIONS = ("n_sessions", "n_forecasts", "n_sessions_without_forecast", "n_scored", "n_missing_label", "n_withheld")
ERRORS = tuple((f"{m}_{f}", m, f) for m in ("mae", "rmse") for f in ("model", "zero", "train_mean"))
RELATIVE = ("mae_vs_zero", "rmse_vs_zero", "mae_vs_train_mean", "rmse_vs_train_mean")
UPDATES = ("n_requests", "n_attempts", "n_completed", "n_failed", "n_deployed")
UPDATE_COLUMNS = (*UPDATES, *(f"n_blocked_{code}" for code in BLOCKED_CODES))
TIMES = ("charged_s", "initial_pipeline_fit_s", "initial_wall_s", "candidate_pipeline_fit_s", "candidate_wall_s",
         "run_wall_s")
POLICY_TIMES = ("policy_us_median", "policy_us_p99")
COMMON = ("mae_model", "rmse_model", "mae_zero", "rmse_zero", "mae_vs_zero", "rmse_vs_zero")
POLICY_DEPENDENT = ("mae_train_mean", "rmse_train_mean", "mae_vs_train_mean", "rmse_vs_train_mean")

_TEXT_KEYS = ("data_kind", "stream_id", "scenario", "family", "policy", "detector", "profile")
_ID = ("generation_id", str, "identity")


def _keys(*names: str) -> tuple:
    return tuple((n, str if n in _TEXT_KEYS else int, "key") for n in names)


def _of(kind: type, role: str, names: Sequence[str]) -> tuple:
    return tuple((n, kind, role) for n in names)


_VALUES = (*_of(int, "observation", OBSERVATIONS), *_of(float, "error", [n for n, _, _ in ERRORS]),
           *_of(float, "relative", RELATIVE))
RUN_COLUMNS = (
    _ID, *_of(str, "identity", ("run_id", "manifest_sha256", "config_sha256")),
    *_keys("data_kind", "stream_id", "scenario", "generation_seed", "family", "policy", "detector", "delay", "profile",
           "model_seed", "window"),
    ("status", str, "status"), ("cohort", str, "status"), ("error_session", int, "status"),
    ("error_step", str, "status"),
    *_VALUES, *_of(int, "update_count", UPDATE_COLUMNS), *_of(float, "measured_time", (*TIMES, *POLICY_TIMES)),
    ("null_reasons", str, "null_reasons"))
MODEL_COLUMNS = (
    _ID, ("run_id", str, "identity"),
    *_keys("data_kind", "stream_id", "scenario", "generation_seed", "family", "delay", "profile", "model_seed",
           "window"),
    ("status", str, "status"),
    *_of(int, "matching", ("n_families_expected", "n_families_completed", "families_matched")),
    *_VALUES, ("null_reasons", str, "null_reasons"))


def _statistics(names: Sequence[str], role: str) -> tuple:
    return tuple(c for n in names for c in (
        (f"{n}_mean", float, role), (f"{n}_sd", float, role), (f"{n}_n", int, role)))


def _totals(names: Sequence[str], kind: type, role: str) -> tuple:
    return tuple(c for n in names for c in ((f"{n}_sum", kind, role), (f"{n}_mean_per_run", float, role)))


POLICY_COLUMNS = (
    _ID, *_keys("data_kind", "scenario", "family", "policy", "detector", "delay", "profile", "model_seed", "window"),
    *_of(int, "run_count", ("n_runs_expected", "n_runs_used", "n_runs_failed", "n_runs_excluded")),
    *_statistics(COMMON, "common_reference"),
    *_statistics([f"policy_dependent_{n}" for n in POLICY_DEPENDENT], "policy_dependent_diagnostic"),
    *_totals(UPDATE_COLUMNS, int, "update_count"), *_totals(TIMES, float, "measured_time"),
    *_of(float, "mean_of_per_run_statistic", [f"mean_of_run_{n}" for n in POLICY_TIMES]))
TABLES = {"run_metrics.csv": RUN_COLUMNS, "model_comparison.csv": MODEL_COLUMNS,
          "policy_comparison.csv": POLICY_COLUMNS}


# ------------------------------------------------------------------ rows
def _flat(metrics: dict | None) -> dict:
    """The values of ``metrics.json`` by column name; nothing for a failed run."""
    if metrics is None:
        return {}
    return {**metrics["observations"], **{name: metrics["errors"][m][f] for name, m, f in ERRORS},
            **metrics["relative"], **{n: metrics["updates"][n] for n in UPDATES},
            **{f"n_blocked_{code}": n for code, n in metrics["updates"]["n_blocked"].items()}, **metrics["compute"],
            "null_reasons": ";".join(f"{path}={r}" for path, r in sorted(metrics["null_reasons"].items())) or None}


def mean_and_sd(values: Sequence[float]) -> tuple[float | None, float | None]:
    """Unweighted mean and sample standard deviation; ``None`` where they do not exist."""
    m = len(values)
    if m == 0:
        return None, None
    mean = math.fsum(values) / m
    return mean, None if m == 1 else math.sqrt(math.fsum((x - mean) * (x - mean) for x in values) / (m - 1))


def _policy_rows(runs: list[Run], flat: dict[str, dict]) -> tuple[list[dict], set[str]]:
    """(rows of the policy table, IDs of the runs that are used)."""
    rows, used_ids = [], set()
    for block, members in _blocks(runs).items():
        configurations = sorted({_configuration(r.key) for r in members}, key=_order)
        by_stream: dict[str, dict] = {}
        for r in members:
            by_stream.setdefault(r.key["stream_id"], {})[_configuration(r.key)] = r
        cohort = [s for s in sorted(by_stream) if all(r.status == COMPLETED for r in by_stream[s].values())]
        # per metric: only streams on which it is defined for every configuration
        defined = {n: [s for s in cohort if all(flat[r.run_id][n] is not None for r in by_stream[s].values())]
                   for n in (*COMMON, *POLICY_DEPENDENT)}
        for c in configurations:
            mine = [by_stream[s][c] for s in sorted(by_stream)]
            used = [by_stream[s][c] for s in cohort]
            used_ids |= {r.run_id for r in used}
            failed = sum(r.status == FAILED for r in mine)
            row = {**dict(zip(BLOCK, block)), "policy": c[0], "detector": c[1], "window": mine[0].window,
                   "n_runs_expected": len(mine), "n_runs_used": len(used), "n_runs_failed": failed,
                   "n_runs_excluded": len(mine) - len(used) - failed}
            for n, streams in defined.items():
                name = n if n in COMMON else f"policy_dependent_{n}"
                mean, sd = mean_and_sd([flat[by_stream[s][c].run_id][n] for s in streams])
                row |= {f"{name}_mean": mean, f"{name}_sd": sd, f"{name}_n": len(streams)}
            if used:
                for n in (*UPDATE_COLUMNS, *TIMES):
                    values = [flat[r.run_id][n] for r in used]
                    total = sum(values) if n in UPDATE_COLUMNS else math.fsum(values)
                    row |= {f"{n}_sum": total, f"{n}_mean_per_run": total / len(used)}
                for n in POLICY_TIMES:
                    row[f"mean_of_run_{n}"] = mean_and_sd([flat[r.run_id][n] for r in used])[0]
            rows.append(row)
    return rows, used_ids


def build_rows(runs: list[Run]) -> dict[str, list[dict]]:
    """The rows of the three tables by file name, without ``generation_id``."""
    flat = {r.run_id: _flat(r.metrics) for r in runs}
    policy, used = _policy_rows(runs, flat)
    run_rows, model_rows = [], []
    families: dict[tuple, list[Run]] = {}

    def start(r: Run) -> tuple:
        return tuple(r.key[k] for k in ("data_kind", "stream_id", "delay", "profile", "model_seed"))
    for r in runs:
        if r.key["policy"] == P0:
            families.setdefault(start(r), []).append(r)
    for r in runs:
        about = {**r.key, "window": r.window, "run_id": r.run_id, "status": r.status}
        error = r.error or {}
        run_rows.append({**about, "manifest_sha256": r.manifest_sha256, "config_sha256": r.config_sha256,
                         "cohort": "failed" if r.status == FAILED else "used" if r.run_id in used else "excluded",
                         "error_session": error.get("session"), "error_step": error.get("step"), **flat[r.run_id]})
        if r.key["policy"] == P0:
            group = families[start(r)]
            completed = sum(g.status == COMPLETED for g in group)
            model_rows.append({**about, **flat[r.run_id], "n_families_expected": len(group),
                               "n_families_completed": completed, "families_matched": int(completed == len(group))})
    return {"run_metrics.csv": run_rows, "model_comparison.csv": model_rows, "policy_comparison.csv": policy}


def table_bytes(name: str, rows: list[dict], generation_id: str) -> bytes:
    """One CSV file. Rows are sorted by their keys in the order of the columns."""
    columns = TABLES[name]
    keys = [n for n, _, role in columns if role == "key"]
    ordered = sorted(rows, key=lambda r: _order([r[k] for k in keys]))
    return csv_bytes_from_rows([n for n, _, _ in columns], [
        [generation_id, *(r.get(n) for n, _, _ in columns[1:])] for r in ordered])


def parse_table(name: str, data: bytes) -> list[dict]:
    """Typed rows of one CSV file; ``None`` for an empty field. Raises unless the bytes are exactly in the format."""
    columns = TABLES[name]
    try:
        header, *lines = data.decode("utf-8").removesuffix("\n").split("\n")
        _need(header == ",".join(n for n, _, _ in columns), f"{name} does not have its columns")
        rows = []
        for line in lines:
            values = line.split(",")
            _need(len(values) == len(columns), f"{name}: a row has {len(values)} fields")
            rows.append({n: None if v == "" else kind(v) for (n, kind, _), v in zip(columns, values)})
    except ValueError as e:
        raise AggregateError(f"{name} cannot be read: {e}") from e
    _need(csv_bytes_from_rows([n for n, _, _ in columns], [list(r.values()) for r in rows]) == data,
          f"{name} is not in its exact format")
    return rows
