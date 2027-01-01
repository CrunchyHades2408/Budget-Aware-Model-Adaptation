"""Run folders of runs with limits: manifest version 2 (Phase 4 M4e; A-112, DATA_SCHEMA §9.14).

A module of its own, because ``runs.py`` belongs to the code that identifies the Phase 3 comparison tables. Both kinds of run
live in different results folders: the reader of each version refuses the other one, and nothing is converted.

``ResultsFolder`` and its lock are those of Phase 3. A finished folder is written once: all files first, each read back and
checked, the manifest last, then one rename. Nothing is replaced or deleted.

A completed run holds ``config.json``, seven tables, ``timing_trace.json``, ``metrics.json``, ``compliance.json`` and, for
synthetic streams, ``ground_truth_ref.json``. A failed run holds ``config.json`` and, if fits were made, the trace.
"""
from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path

import pyarrow as pa

from ..utils.hashing import sha256_bytes
from ..utils.io import write_once_bytes
from . import tables as T
from .jsonio import canonical_json_bytes
from .runs import (COMPLETED, CONFIG, FAILED, GROUND_TRUTH_REF, KEY_FIELDS, MANIFEST, MANIFEST_KEYS, RUN_ID, ResultsFolder,
                   RunWriter, StagedRun, StorageError, StoredRun, _check_files, _checked, _json_object, _retry, _table_entry)
from .schemas import MODELS, PREDICTIONS_V2
from .schemas_phase4 import ATTEMPTS, BUDGET_EVENTS_V2, DECISIONS_V3, EVENTS_V2, TIMINGS_V2

MANIFEST_VERSION = 2
TRACE, METRICS, COMPLIANCE = "timing_trace.json", "metrics.json", "compliance.json"
TABLES = {f"{s.name}.parquet": s for s in (PREDICTIONS_V2, DECISIONS_V3, MODELS, BUDGET_EVENTS_V2, TIMINGS_V2, EVENTS_V2, ATTEMPTS)}
JSON_FILES = (CONFIG, TRACE, METRICS, COMPLIANCE, GROUND_TRUTH_REF)
KEYS = (*MANIFEST_KEYS, "replay_digest")


class EnforcedRun(StoredRun):
    """An intact run folder of version 2."""

    def table(self, name: str) -> dict:
        file = f"{name}.parquet"
        if file not in TABLES:
            raise StorageError(f"{self.run_id} has no table {name!r}")
        return T.read_table_bytes(self._bytes(file), TABLES[file])


def _required(manifest: dict) -> tuple[set[str], set[str]]:
    if manifest["status"] == FAILED:
        return {CONFIG}, {CONFIG, TRACE}
    need = {CONFIG, TRACE, METRICS, COMPLIANCE, *TABLES}
    return (need | {GROUND_TRUTH_REF},) * 2 if manifest["key"]["data_kind"] == "synthetic" else (need, need)


def _check_manifest(name: str, m: dict) -> None:
    if type(m.get("schema_version")) is not int or m["schema_version"] != MANIFEST_VERSION:
        raise StorageError(f"{name}: manifest version {m.get('schema_version')!r} is not one of a run with limits")
    if set(m) != set(KEYS) or type(m["key"]) is not dict or set(m["key"]) != set(KEY_FIELDS):
        raise StorageError(f"{name}: the manifest does not have the fields of version {MANIFEST_VERSION}")
    names, k = [f["name"] for f in m["files"]], m["key"]
    need, allowed = _required(m)
    config = next((f["sha256"] for f in m["files"] if f["name"] == CONFIG), None)
    middle = f"_{k['stream_id']}_{k['family']}_{k['policy']}_D{k['delay']}_{k['profile']}_s{k['model_seed']}_"
    rules = {
        "run ID": m["run_id"] == name and RUN_ID.fullmatch(name) is not None and name[16:] == f"{middle}{m['config_sha256'][:8]}"
        and name[:15] == re.sub(r"[-:]", "", m["started_at"])[:15],
        "status": m["status"] in (COMPLETED, FAILED),
        "error": (m["error"] is None) == (m["status"] == COMPLETED) == (m["replay_digest"] is not None),
        "configuration hash": config == m["config_sha256"],
        "list of files": len(set(names)) == len(names) and need <= set(names) <= allowed,
    }
    broken = [rule for rule, ok in rules.items() if not ok]
    if broken:
        raise StorageError(f"{name}: the manifest is inconsistent: {', '.join(broken)}")


def _check_table(run: str, entry: dict, data: bytes, pyarrow: str) -> None:
    """The digest depends on the PyArrow version, so it is recalculated only under the version that wrote it."""
    schema = TABLES[entry["name"]]
    if entry.get("version") != schema.version or entry.get("schema") != schema.name:
        raise StorageError(f"{run}: {entry['name']} has version {entry.get('version')!r}, expected {schema.version}")
    expected = dict(entry) if pyarrow != pa.__version__ else _table_entry(entry["name"], schema, data)
    if expected != entry or entry["rows"] != T.validate_columns(schema, T.read_table_bytes(data, schema)):
        raise StorageError(f"{run}: {entry['name']} contradicts its manifest entry")


def read_enforced_run(folder: str | Path) -> EnforcedRun:
    """Open a finished run and check all of it. Raises ``StorageError`` for anything else, runs of Phase 3 included."""
    folder = Path(folder)
    if not RUN_ID.fullmatch(folder.name) or not (folder / MANIFEST).is_file():
        raise StorageError(f"{folder.name} is not a finished run")
    data = (folder / MANIFEST).read_bytes()
    manifest = _json_object(MANIFEST, data)
    try:
        _check_manifest(folder.name, manifest)
        _check_files(folder, {MANIFEST, *(f["name"] for f in manifest["files"])})
        for entry in manifest["files"]:
            content = _checked(folder, entry)
            if entry["name"] in TABLES:
                _check_table(folder.name, entry, content, manifest["environment"]["pyarrow"]["version"])
            else:
                _json_object(entry["name"], content)
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        raise StorageError(f"{folder.name}: not a valid run: {e!r}") from e
    return EnforcedRun(folder, manifest, sha256_bytes(data))


def staged(config: dict, tables: Mapping[str, T.Columns]) -> StagedRun:
    """What the calculations see before the run is written: the tables after a round trip through their file format."""
    return StagedRun(canonical_json_bytes(config), {
        name: (schema, T.table_bytes(schema, tables[schema.name])) for name, schema in TABLES.items()})


def write_run(results: ResultsFolder, reserved: RunWriter, head: dict, jsons: Mapping[str, dict],
              tables: Mapping[str, T.Columns]) -> EnforcedRun:
    """Write all files into the folder that ``ResultsFolder.start`` reserved, check them, then the manifest and the rename."""
    results.require_lock()
    folder, final, run_id = reserved._folder, reserved._final, reserved.run_id
    if any(folder.iterdir()):
        raise StorageError(f"{run_id}: the reserved folder is not empty")
    if not set(jsons) <= set(JSON_FILES) or not set(tables) <= {s.name for s in TABLES.values()}:
        raise StorageError(f"{run_id}: unknown files {sorted(jsons)}, {sorted(tables)}")
    entries = []
    for name, obj in jsons.items():
        data = canonical_json_bytes(obj)
        write_once_bytes(folder / name, data)
        entries.append({"name": name, "bytes": len(data), "sha256": sha256_bytes(data)})
    for name, columns in tables.items():
        schema = TABLES[f"{name}.parquet"]
        data = T.table_bytes(schema, columns)
        write_once_bytes(folder / f"{name}.parquet", data)
        entries.append(_table_entry(f"{name}.parquet", schema, data))
    manifest = {**head, "schema_version": MANIFEST_VERSION, "run_id": run_id, "files": sorted(entries, key=lambda e: e["name"])}
    _check_manifest(run_id, manifest)
    _check_files(folder, {e["name"] for e in entries})
    for e in entries:
        _checked(folder, e)
    data = canonical_json_bytes(manifest)
    write_once_bytes(folder / MANIFEST, data)
    if os.path.lexists(final):
        raise StorageError(f"{run_id} exists and is never replaced")
    try:
        _retry(lambda: os.rename(folder, final))
    except OSError as e:
        raise StorageError(f"{run_id}: the finished files could not be moved to their final folder") from e
    return read_enforced_run(final)


def list_runs(results: ResultsFolder, experiment_id: str | None = None) -> list[EnforcedRun]:
    """Every run of the folder, verified, in the order of the run IDs. An unknown folder stops it."""
    runs = [read_enforced_run(p) for p in sorted(results.root.iterdir())
            if p.is_dir() and not p.name.startswith(".") and p.name != "aggregates"] if results.root.is_dir() else []
    return [r for r in runs if experiment_id is None or r.manifest["experiment_id"] == experiment_id]
