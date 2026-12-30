"""Generations of comparison tables: identity, publishing, selection (Phase 3 M3i; DATA_SCHEMA §9.13.14).

``results/aggregates/<experiment_id>/<generation ID>/`` is one immutable table set. Its ID is the complete SHA-256 over
the inputs, the versions, the calculation code and the builder environment. ``CURRENT.json`` names the active
generation and is the only file that is ever replaced.

``build_aggregates`` works under the lock of M3h: the caller opens ``ResultsFolder`` and keeps it open. The files go
into a temporary folder, are read back, the manifest is written last, the folder is renamed and opened with the normal
reader, and only then does ``CURRENT.json`` name it. A build that stops earlier leaves the active generation as it
was. Nothing is ever deleted, and there is no "newest generation".

Reading needs no lock. It checks every file, the identity and the generation ID in every row.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import time
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..evaluation.metrics import METRICS_VERSION
from ..persistence.jsonio import canonical_json_bytes, loads_strict
from ..persistence.runs import COMPLETED, ResultsFolder, utc_text
from ..utils.environment import cpu_info, thread_env
from ..utils.hashing import sha256_bytes
from ..utils.io import write_once_bytes
from .aggregates import (COMPARISON_UNIT, TABLES, TABLES_VERSION, AggregateError, ExpectedMatrix, Run, build_rows,
                         load_runs, parse_table, table_bytes)
from .environment import (builder_environment, check_environments, covering_records, experiment_folder, power_items,
                          read_records)

IDENTITY_VERSION = MANIFEST_VERSION = 1
MATRIX, ENVIRONMENT, MANIFEST, CURRENT = "expected_matrix.json", "environment.json", "manifest.json", "CURRENT.json"
FILES = (MATRIX, ENVIRONMENT, *TABLES)                      # without the manifest
IDENTITY = ("identity_version", "experiment_id", "expected_matrix_sha256", "environment_sha256", "source_runs",
            "metrics_version", "tables_version", "code_fingerprint", "builder_environment_sha256")
CURRENT_KEYS = {"schema_version", "experiment_id", "generation_id", "manifest_sha256", "previous_generation_id",
                "activated_at"}
GENERATION_ID = re.compile(r"[0-9a-f]{64}")
_TEMPORARY = ".tmp-"
_MAX_PATH = 259                                             # Windows, without the terminating null
_RETRY_S = 5.0

# Every project module that is loaded when tables are built (tested).
CODE = ("__init__.py",
        "evaluation/__init__.py", "evaluation/metrics.py",
        "reporting/__init__.py", "reporting/aggregates.py", "reporting/environment.py", "reporting/generations.py",
        "persistence/__init__.py", "persistence/jsonio.py", "persistence/runs.py", "persistence/schemas.py",
        "persistence/tables.py",
        "utils/__init__.py", "utils/environment.py", "utils/hashing.py", "utils/io.py", "utils/paths.py",
        "utils/serialize.py")


def _need(ok: bool, what: str) -> None:
    if not ok:
        raise AggregateError(what)


def _object(name: str, data: bytes) -> dict:
    """A canonical JSON object."""
    try:
        obj = loads_strict(data.decode("utf-8"))
        if type(obj) is dict and canonical_json_bytes(obj) == data:
            return obj
    except ValueError as e:
        raise AggregateError(f"{name} is not valid JSON: {e}") from e
    raise AggregateError(f"{name} is not a canonical JSON object")


# ------------------------------------------------------------------ identity
def code_fingerprint(package: Path | None = None) -> str:
    """SHA-256 over the names and contents of the calculation code, with normalised line endings."""
    package = Path(__file__).resolve().parents[1] if package is None else package
    return sha256_bytes(canonical_json_bytes(
        {name: sha256_bytes((package / name).read_bytes().replace(b"\r\n", b"\n")) for name in CODE}))


def generation_id(identity: dict) -> str:
    _need(set(identity) == set(IDENTITY), "the identity does not have exactly its parts")
    return sha256_bytes(canonical_json_bytes(identity))


# ------------------------------------------------------------------ one table set in memory
@dataclass(frozen=True)
class _Set:
    id: str
    files: dict[str, bytes] = field(repr=False)             # without the manifest
    content: dict = field(repr=False)                       # block ``content`` of the manifest


def _calculate(matrix: ExpectedMatrix, records: list[dict], runs: list[Run], *, stored_id: str | None = None) -> _Set:
    """Everything in memory. ``stored_id`` only for a verification: the ID that stands in the rows."""
    condition = check_environments({r.run_id: r.environment for r in runs}, records)
    builder = builder_environment()
    files = {MATRIX: canonical_json_bytes(matrix.to_json()), ENVIRONMENT: canonical_json_bytes({"records": records})}
    identity = {
        "identity_version": IDENTITY_VERSION, "experiment_id": matrix.experiment_id,
        "expected_matrix_sha256": sha256_bytes(files[MATRIX]), "environment_sha256": sha256_bytes(files[ENVIRONMENT]),
        "source_runs": sorted([r.run_id, r.manifest_sha256] for r in runs),
        "metrics_version": METRICS_VERSION, "tables_version": TABLES_VERSION, "code_fingerprint": code_fingerprint(),
        "builder_environment_sha256": sha256_bytes(canonical_json_bytes(builder))}
    new_id = generation_id(identity)
    rows = build_rows(runs)
    files |= {name: table_bytes(name, rows[name], stored_id or new_id) for name in TABLES}
    completed = sum(r.status == COMPLETED for r in runs)
    content = {
        "schema_version": MANIFEST_VERSION, "generation_id": new_id, "identity": identity,
        "builder_environment": builder, "comparison_unit": COMPARISON_UNIT,
        "n_runs": {"expected": len(runs), "completed": completed, "failed": len(runs) - completed}, **condition,
        "column_roles": {name: {n: role for n, _, role in columns} for name, columns in TABLES.items()},
        "files": [_entry(name, files[name]) for name in sorted(files)]}
    return _Set(new_id, files, content)


def _entry(name: str, data: bytes) -> dict:
    entry = {"name": name, "bytes": len(data), "sha256": sha256_bytes(data)}
    return entry if name not in TABLES else {**entry, "rows": data.count(b"\n") - 1, "columns": len(TABLES[name])}


# ------------------------------------------------------------------ reading
@dataclass(frozen=True)
class Generation:
    """An intact table set, read completely."""
    path: Path
    manifest: dict = field(repr=False)
    manifest_sha256: str
    files: dict[str, bytes] = field(repr=False)

    @property
    def id(self) -> str:
        return self.path.name

    def rows(self, table: str) -> list[dict]:
        """Typed rows of ``run_metrics``, ``model_comparison`` or ``policy_comparison``."""
        return parse_table(f"{table}.csv", self.files[f"{table}.csv"])


def _read(folder: Path) -> Generation:
    """Open one generation and check all of it."""
    name = folder.name
    _need(GENERATION_ID.fullmatch(name) is not None and (folder / MANIFEST).is_file(), f"{name} is not a generation")
    found, expected = {p.name for p in folder.iterdir()}, {MANIFEST, *FILES}
    _need(found == expected, f"{name}: missing files {sorted(expected - found)}, unknown files "
                             f"{sorted(found - expected)}")
    data = (folder / MANIFEST).read_bytes()
    manifest = _object(f"{name}: {MANIFEST}", data)
    files = {n: (folder / n).read_bytes() for n in FILES}
    try:
        content = manifest["content"]
        identity = content["identity"]
        _need(set(manifest) == {"content", "provenance"} and content["schema_version"] == MANIFEST_VERSION,
              f"{name}: the manifest does not have the fields of version {MANIFEST_VERSION}")
        for entry in content["files"]:
            _need(entry == _entry(entry["name"], files[entry["name"]]),
                  f"{name}: {entry['name']} does not match its hash")
        _need([e["name"] for e in content["files"]] == sorted(FILES), f"{name}: the manifest does not list its files")
        _need(generation_id(identity) == content["generation_id"] == name, f"{name}: the ID is not that of its parts")
        _need((identity["expected_matrix_sha256"], identity["environment_sha256"],
               identity["builder_environment_sha256"])
              == (sha256_bytes(files[MATRIX]), sha256_bytes(files[ENVIRONMENT]),
                  sha256_bytes(canonical_json_bytes(content["builder_environment"]))),
              f"{name}: the identity does not belong to the files")
        for table in TABLES:
            _need({r["generation_id"] for r in parse_table(table, files[table])} <= {name},
                  f"{name}: {table} belongs to another generation")
    except (KeyError, TypeError) as e:
        raise AggregateError(f"{name}: not a valid manifest: {e!r}") from e
    return Generation(folder, manifest, sha256_bytes(data), files)


def _current(folder: Path) -> dict | None:
    """Content of ``CURRENT.json``; ``None`` if there is none. Raises if it is damaged."""
    if not (folder / CURRENT).exists():
        return None
    current = _object(CURRENT, (folder / CURRENT).read_bytes())
    _need(set(current) == CURRENT_KEYS and current["experiment_id"] == folder.name
          and GENERATION_ID.fullmatch(str(current["generation_id"])) is not None, f"{CURRENT} is not valid")
    return current


def read_aggregates(results: ResultsFolder, experiment_id: str, generation_id: str | None = None) -> Generation:
    """The generation with this complete ID, or the active one. Never another one."""
    folder = experiment_folder(results, experiment_id)
    if generation_id is not None:
        _need(GENERATION_ID.fullmatch(generation_id) is not None, "a generation is named by its complete ID")
        _need((folder / generation_id).is_dir(), f"there is no generation {generation_id}")
        return _read(folder / generation_id)
    current = _current(folder)
    _need(current is not None, f"{experiment_id} has no active generation")
    _need((folder / current["generation_id"]).is_dir(), f"{CURRENT} names a generation that does not exist")
    generation = _read(folder / current["generation_id"])
    _need(generation.manifest_sha256 == current["manifest_sha256"], f"{CURRENT} does not fit its generation")
    return generation


def list_generations(results: ResultsFolder, experiment_id: str) -> list[dict]:
    """All complete generations by creation time. Each is verified."""
    folder = experiment_folder(results, experiment_id)
    current = _current(folder)
    found = [_read(p) for p in folder.iterdir() if GENERATION_ID.fullmatch(p.name)] if folder.is_dir() else []
    out = [{"generation_id": g.id, "created_at": g.manifest["provenance"]["created_at"],
            "active": current is not None and g.id == current["generation_id"]} for g in found]
    return sorted(out, key=lambda x: (x["created_at"], x["generation_id"]))


def leftovers(results: ResultsFolder, experiment_id: str) -> list[str]:
    """Temporary folders of builds that did not finish. They are never generations and are not removed."""
    folder = experiment_folder(results, experiment_id)
    return sorted(p.name for p in folder.iterdir() if p.name.startswith(_TEMPORARY)) if folder.is_dir() else []


# ------------------------------------------------------------------ publishing
def _retry(action: Callable[[], None]) -> None:
    """Repeat ``action`` for a short time while Windows reports that a file is in use."""
    end = time.monotonic() + _RETRY_S
    while True:
        try:
            return action()
        except PermissionError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.1)


def activate_generation(results: ResultsFolder, experiment_id: str, generation_id: str) -> Generation:
    """Verify a complete generation and make it the active one. Nothing is written if it already is."""
    results.require_lock()
    generation = read_aggregates(results, experiment_id, generation_id)
    folder = generation.path.parent
    try:
        before = _current(folder)
    except AggregateError:                                  # a damaged pointer is replaced; nothing is guessed from it
        before = None
    if before is not None and (before["generation_id"], before["manifest_sha256"]) == (generation.id,
                                                                                      generation.manifest_sha256):
        return generation
    data = canonical_json_bytes({
        "schema_version": 1, "experiment_id": experiment_id, "generation_id": generation.id,
        "manifest_sha256": generation.manifest_sha256,
        "previous_generation_id": None if before is None else before["generation_id"],
        "activated_at": utc_text(dt.datetime.now(dt.timezone.utc))})
    new = folder / ".CURRENT.new"
    with new.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        _retry(lambda: os.replace(new, folder / CURRENT))
    except OSError as e:
        raise AggregateError(f"{CURRENT} could not be replaced; the active generation is unchanged") from e
    return generation


def _reuse(folder: Path, new: _Set) -> None:
    """The existing generation must be intact and have exactly the content that was calculated now."""
    old = _read(folder)
    for part, value in new.content["identity"].items():
        _need(old.manifest["content"]["identity"][part] == value, f"{new.id}: same ID, but another {part}")
    for name in FILES:
        _need(old.files[name] == new.files[name], f"{new.id} exists with a different {name}")
    _need(canonical_json_bytes(old.manifest["content"]) == canonical_json_bytes(new.content),
          f"{new.id} exists with a different manifest")


def _temporary(folder: Path, new_id: str) -> Path:
    """A new temporary folder. One that an interrupted build left behind stays as it is."""
    for n in range(1, 1000):
        path = folder / (f"{_TEMPORARY}{new_id}" if n == 1 else f"{_TEMPORARY}{new_id}-{n}")
        longest = len(str(path / max((*FILES, MANIFEST), key=len)))
        _need(longest <= _MAX_PATH, f"the results folder path is too long: {longest} characters, Windows allows "
                                    f"{_MAX_PATH}")
        try:
            path.mkdir(parents=True)
            if n > 1:
                warnings.warn(f"{folder} holds unfinished earlier builds of {new_id}", RuntimeWarning, stacklevel=2)
            return path
        except FileExistsError:
            continue
    raise AggregateError("too many unfinished builds")


def _publish(results: ResultsFolder, folder: Path, new: _Set, code: dict) -> None:
    """Temporary folder, read back, manifest last, rename."""
    temporary = _temporary(folder, new.id)
    for name in FILES:
        write_once_bytes(temporary / name, new.files[name])
    for name in FILES:
        _need((temporary / name).read_bytes() == new.files[name], f"{name} was not written correctly")
    manifest = canonical_json_bytes({"content": new.content, "provenance": {
        "created_at": utc_text(dt.datetime.now(dt.timezone.utc)), "code": code, "thread_env": thread_env(),
        "logical_cores": cpu_info()["logical_cores"], "power": power_items()}})
    write_once_bytes(temporary / MANIFEST, manifest)
    _need((temporary / MANIFEST).read_bytes() == manifest, f"{MANIFEST} was not written correctly")
    results.require_lock()
    _need(not os.path.lexists(folder / new.id), f"{new.id} exists and is never replaced")
    try:
        _retry(lambda: os.rename(temporary, folder / new.id))
    except OSError as e:
        raise AggregateError(f"{new.id}: the finished files could not be moved to their final folder") from e


def build_aggregates(results: ResultsFolder, matrix: ExpectedMatrix, *, code: dict) -> tuple[Generation, str]:
    """Build, publish and activate the tables of one experiment. Returns the generation and ``created`` or ``reused``.

    ``results`` must be open, and stays open for the whole build. ``code``: commit and state of the working tree of the
    building process, for the manifest only; the identity uses the fingerprint of the code itself.
    """
    results.require_lock()
    _need(set(code) == {"commit", "dirty"}, "code needs commit and dirty")
    folder = experiment_folder(results, matrix.experiment_id)
    records = read_records(results, matrix.experiment_id)
    runs = load_runs(results, matrix)
    new = _calculate(matrix, covering_records(records, {r.run_id for r in runs}), runs)
    if os.path.lexists(folder / new.id):
        _reuse(folder / new.id, new)
        status = "reused"
    else:
        _publish(results, folder, new, code)
        status = "created"
    return activate_generation(results, matrix.experiment_id, new.id), status       # verifies the final folder first


# ------------------------------------------------------------------ verification
def verify_aggregates(results: ResultsFolder, experiment_id: str, generation_id: str | None = None) -> dict:
    """Calculate the tables of a generation again from its runs.

    ``content_reproduced``: the same bytes, with the stored ID in the rows. Separately, whether this was done with the
    code and in the builder environment of the generation.
    """
    g = read_aggregates(results, experiment_id, generation_id)
    matrix = ExpectedMatrix.from_bytes(g.files[MATRIX])
    records = _object(ENVIRONMENT, g.files[ENVIRONMENT])["records"]
    new = _calculate(matrix, records, load_runs(results, matrix), stored_id=g.id)
    old, now = g.manifest["content"]["identity"], new.content["identity"]
    different = [part for part in IDENTITY if old[part] != now[part]]
    return {"generation_id": g.id, "content_reproduced": all(g.files[n] == new.files[n] for n in FILES),
            "same_code": not {"code_fingerprint", "metrics_version", "tables_version"} & set(different),
            "same_builder_environment": "builder_environment_sha256" not in different,
            "identity_differences": different,
            "commit_of_generation": g.manifest["provenance"]["code"]["commit"]}


def compare_generations(results: ResultsFolder, experiment_id: str, a: str, b: str) -> dict:
    """Do two generations have the same tables, apart from the column ``generation_id``?"""
    x, y = (read_aggregates(results, experiment_id, i) for i in (a, b))

    def values(g: Generation, table: str) -> list[dict]:
        return [{k: repr(v) for k, v in row.items() if k != "generation_id"}
                for row in parse_table(table, g.files[table])]
    same = {name: values(x, name) == values(y, name) for name in TABLES}
    p, q = (g.manifest["content"]["identity"] for g in (x, y))
    return {"same_content": all(same.values()), "tables": same,
            "identity_differences": [part for part in IDENTITY if p[part] != q[part]]}
