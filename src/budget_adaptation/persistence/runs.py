"""Run folders ``results/<run_id>/``: write once, verify, read, index (Phase 3 M3h; A-99, DATA_SCHEMA §9.13).

This module knows files, hashes and table schemas. It knows nothing about models or policies and calculates no metric;
``experiments.storage`` turns a finished run into tables and calls it.

Writing. ``ResultsFolder`` holds an exclusive operating-system lock on one results folder, so one experiment process
writes there at a time; the system releases the lock when the process ends for any reason. ``RunWriter`` collects the
files in ``.tmp-<run_id>``: ``write_*`` adds a file once, ``verify`` reads every file back, ``extend`` is the
pre-finalization extension point, and ``finish`` writes the manifest last and renames the folder. A finished folder is
never changed, and nothing is ever deleted: after an error the temporary folder stays, and it is never a run.

The extension point is the only way to add a file after the tables. It is called at most once, with a ``StagedRun``:
the stored tables and the configuration as fresh copies, without a path. It returns JSON objects by file name, and
only the names in ``ADDITIONAL_FILES`` are accepted. The writer alone writes them. ``finish`` then reads every file back
again, so a changed, missing or unknown file ends the attempt before a manifest exists.

Reading. ``read_run`` accepts a folder only if its manifest, its list of files, every hash and every table are right.
"""
from __future__ import annotations

import copy
import datetime as dt
import os
import re
import time
from collections.abc import Callable, Mapping
from pathlib import Path

import pyarrow as pa

from ..utils.hashing import sha256_bytes
from ..utils.io import WriteOnceError, write_once_bytes
from ..utils.paths import is_onedrive_path
from ..utils.serialize import csv_bytes_from_rows
from . import schemas as S
from . import tables as T
from .jsonio import canonical_json_bytes, loads_strict

MANIFEST_VERSION = 1
COMPLETED, FAILED = "completed", "failed"
MANIFEST, CONFIG, GROUND_TRUTH_REF, INDEX = "manifest.json", "config.json", "ground_truth_ref.json", "index.csv"
TABLES: dict[str, dict[int, T.TableSchema]] = {
    f"{group[0].name}.parquet": {s.version: s for s in group}
    for group in ((S.PREDICTIONS_V2,), (S.DECISIONS, S.DECISIONS_V2), (S.MODELS,), (S.BUDGET_EVENTS,), (S.TIMINGS,),
                  (S.EVENTS,))}
ADDITIONAL_FILES = ("metrics.json",)                        # the extension point; unused in M3h
EXCLUSIVE_LOCK = "exclusive_lock"                           # manifest ``load.method``

MANIFEST_KEYS = ("schema_version", "run_id", "experiment_id", "status", "started_at", "finished_at", "code",
                 "config_sha256", "config_ref", "data", "key", "environment", "load", "files", "error")
KEY_FIELDS = ("stream_id", "data_kind", "scenario", "generation_seed", "family", "policy", "detector", "delay",
              "profile", "model_seed")
INDEX_COLUMNS = ("run_id", "experiment_id", "stream_id", "data_kind", "scenario", "generation_seed", "family", "policy",
                 "detector", "delay", "profile", "model_seed", "status", "started_at", "config_sha256",
                 "manifest_sha256", "path")

RUN_ID = re.compile(r"\d{8}T\d{6}Z_[A-Za-z0-9_\-]+_D\d+_[a-z]+_s\d+_[0-9a-f]{8}")
_TEMPORARY, _LOCK = ".tmp-", ".lock"
_MAX_PATH = 259                                             # Windows, without the terminating null
_LONGEST_NAME = max((*TABLES, *ADDITIONAL_FILES, MANIFEST, CONFIG, GROUND_TRUTH_REF), key=len)
_RETRY_S = 5.0                                              # a virus scanner or indexer may hold a new file briefly

Extension = Callable[["StagedRun"], Mapping[str, dict]]


class StorageError(RuntimeError):
    """A run could not be stored, or a stored run is not intact."""


# ------------------------------------------------------------------ names
def make_run_id(started: dt.datetime, *, stream_id: str, family: str, policy: str, delay: int, profile: str,
                model_seed: int, config_sha256: str) -> str:
    """EXPERIMENTAL_PROTOCOL §8. ``started`` is an aware UTC time."""
    if started.utcoffset() != dt.timedelta(0):
        raise StorageError("the start of a run must be an aware UTC time")
    run_id = (f"{started:%Y%m%dT%H%M%SZ}_{stream_id}_{family}_{policy}_D{delay}_{profile}_s{model_seed}_"
              f"{config_sha256[:8]}")
    if not RUN_ID.fullmatch(run_id):
        raise StorageError(f"not a valid run ID: {run_id!r}")
    return run_id


def utc_text(moment: dt.datetime) -> str:
    return moment.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


# ------------------------------------------------------------------ one process per results folder
def _lock(fd: int) -> None:
    """Exclusive and without waiting. The system also releases it when the process ends."""
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(fd: int) -> None:
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fd, fcntl.LOCK_UN)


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


class ResultsFolder:
    """A results folder that this process alone may write to. Use it as a context manager."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        if is_onedrive_path(self.root):
            raise StorageError(f"the results folder must be outside OneDrive (A-03): {self.root}")
        self._file = None

    def __enter__(self) -> "ResultsFolder":
        if self._file is not None:
            raise StorageError("this results folder is already open")
        self.root.mkdir(parents=True, exist_ok=True)
        file = (self.root / _LOCK).open("ab")
        try:
            file.seek(0)
            _lock(file.fileno())
        except OSError as e:
            file.close()
            raise StorageError(f"another process writes to {self.root}") from e
        self._file = file
        return self

    def __exit__(self, *exc) -> None:
        file, self._file = self._file, None
        file.seek(0)
        _unlock(file.fileno())
        file.close()

    def require_lock(self) -> None:
        if self._file is None:
            raise StorageError("open the results folder first: with ResultsFolder(root) as results")

    def start(self, make_id: Callable[[dt.datetime], str],
              now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc)
              ) -> tuple["RunWriter", dt.datetime]:
        """A writer with a new run ID, and the start time in it. Waits for the next second if the ID is taken."""
        self.require_lock()
        for _ in range(50):
            started = now()
            run_id = make_id(started)
            final, temporary = self.root / run_id, self.root / (_TEMPORARY + run_id)
            longest = len(str(temporary / _LONGEST_NAME))
            if longest > _MAX_PATH:
                raise StorageError(f"the results folder path is too long: files would have {longest} characters, "
                                   f"Windows allows {_MAX_PATH}")
            if not os.path.lexists(final):
                try:
                    temporary.mkdir()
                    return RunWriter(self, run_id), started
                except FileExistsError:
                    pass
            time.sleep(0.1)
        raise StorageError(f"no free run ID: {run_id} exists")

    def leftovers(self) -> list[str]:
        """Temporary folders of attempts that did not finish. They are never runs and are not removed."""
        return sorted(p.name for p in self.root.iterdir() if p.name.startswith(_TEMPORARY))

    def rebuild_index(self) -> Path:
        """Write ``index.csv`` from the manifests of all runs. Any damaged or unknown folder stops it; the old index
        then stays as it is."""
        self.require_lock()
        rows = []
        for folder in sorted(p for p in self.root.iterdir() if p.is_dir() and not p.name.startswith(".")):
            if folder.name == "aggregates":                 # comparison tables (M3i), DATA_SCHEMA §9.13.13
                continue
            run = read_run(folder)
            m = {**run.manifest, **run.manifest["key"], "manifest_sha256": run.manifest_sha256, "path": run.run_id}
            rows.append([m[c] for c in INDEX_COLUMNS])
        new = self.root / ".index.new"
        new.write_bytes(csv_bytes_from_rows(INDEX_COLUMNS, rows))
        try:
            _retry(lambda: os.replace(new, self.root / INDEX))
        except PermissionError as e:
            raise StorageError(f"{INDEX} is in use by another program; the runs are not affected") from e
        return self.root / INDEX


# ------------------------------------------------------------------ reading
def _json_object(name: str, data: bytes) -> dict:
    try:
        obj = loads_strict(data.decode("utf-8"))
        if type(obj) is dict and canonical_json_bytes(obj) == data:
            return obj
    except ValueError as e:                                 # JsonValueError, UnicodeDecodeError, JSONDecodeError
        raise StorageError(f"{name} is not valid JSON: {e}") from e
    raise StorageError(f"{name} is not a canonical JSON object")


class StagedRun:
    """What the extension point sees: the stored tables and the configuration, as copies. No path, no ground truth."""

    def __init__(self, config: bytes, tables: Mapping[str, tuple[T.TableSchema, bytes]]):
        self._config, self._tables = config, dict(tables)

    @property
    def config(self) -> dict:
        return _json_object(CONFIG, self._config)

    def table(self, name: str) -> dict:
        """Columns of ``name``, for example ``predictions``."""
        schema, data = self._tables[f"{name}.parquet"]
        return T.read_table_bytes(data, schema)


class StoredRun:
    """An intact run folder. ``table`` reads and checks a file again each time."""

    def __init__(self, path: Path, manifest: dict, manifest_sha256: str):
        self.path, self.manifest_sha256, self._manifest = path, manifest_sha256, manifest

    @property
    def run_id(self) -> str:
        return self.path.name

    @property
    def manifest(self) -> dict:
        return copy.deepcopy(self._manifest)

    @property
    def status(self) -> str:
        return self._manifest["status"]

    def _bytes(self, name: str) -> bytes:
        entry = next((f for f in self._manifest["files"] if f["name"] == name), None)
        if entry is None:
            raise StorageError(f"{self.run_id} has no {name}")
        return _checked(self.path, entry)

    def json(self, name: str) -> dict:
        return _json_object(name, self._bytes(name))

    @property
    def config(self) -> dict:
        return self.json(CONFIG)

    def table(self, name: str) -> dict:
        file = f"{name}.parquet"
        data = self._bytes(file)
        entry = next(f for f in self._manifest["files"] if f["name"] == file)
        return T.read_table_bytes(data, TABLES[file][entry["version"]])


def _checked(folder: Path, entry: dict) -> bytes:
    name = entry["name"]
    try:
        data = (folder / name).read_bytes()
    except OSError as e:
        raise StorageError(f"{folder.name}: {name} cannot be read") from e
    if len(data) != entry["bytes"] or sha256_bytes(data) != entry["sha256"]:
        raise StorageError(f"{folder.name}: {name} does not match its hash")
    return data


def _check_files(folder: Path, names: set[str]) -> None:
    found = {p.name for p in folder.iterdir()}
    if found != names:
        raise StorageError(f"{folder.name}: missing files {sorted(names - found)}, unknown files "
                           f"{sorted(found - names)}")


def _table_entry(name: str, schema: T.TableSchema, data: bytes) -> dict:
    """Manifest entry of a table, from the bytes of the file."""
    columns = T.read_table_bytes(data, schema)
    variant = T.SELECTED_PARQUET_VARIANT
    if T.table_bytes(schema, columns, variant=variant) != data:
        raise StorageError(f"{name} is not the file that its own content gives")
    return {"name": name, "bytes": len(data), "sha256": sha256_bytes(data), "schema": schema.name,
            "version": schema.version, "rows": T.validate_columns(schema, columns), "variant": variant.value,
            "deterministic_digest": T.deterministic_digest(schema, columns, variant=variant)}


def _check_table(run: str, entry: dict, data: bytes, pyarrow: str) -> None:
    """The digest depends on the PyArrow version, so it is recalculated only under the version that wrote it."""
    schema = TABLES[entry["name"]][entry["version"]]
    columns = T.read_table_bytes(data, schema)
    ok = (set(entry) == {"name", "bytes", "sha256", "schema", "version", "rows", "variant", "deterministic_digest"}
          and entry["schema"] == schema.name and entry["rows"] == T.validate_columns(schema, columns))
    if ok and pyarrow == pa.__version__:
        ok = entry["deterministic_digest"] == T.deterministic_digest(schema, columns,
                                                                     variant=T.ParquetVariant(entry["variant"]))
    if not ok:
        raise StorageError(f"{run}: {entry['name']} contradicts its manifest entry")


def _required(manifest: dict) -> tuple[set[str], set[str]]:
    """(files that must exist, files that may exist), without the manifest."""
    if manifest["status"] == FAILED:
        return {CONFIG}, {CONFIG}
    need = {CONFIG, *TABLES}
    if manifest["key"]["data_kind"] == "synthetic":
        need.add(GROUND_TRUTH_REF)
    return need, need | set(ADDITIONAL_FILES)


def _check_manifest(name: str, m: dict) -> None:
    """Structure and consistency of a manifest for the folder ``name``. File contents are checked elsewhere."""
    if set(m) != set(MANIFEST_KEYS) or type(m["key"]) is not dict or set(m["key"]) != set(KEY_FIELDS):
        raise StorageError(f"{name}: the manifest does not have the fields of version {MANIFEST_VERSION}")
    names = [f["name"] for f in m["files"]]
    need, allowed = _required(m)
    config = next((f["sha256"] for f in m["files"] if f["name"] == CONFIG), None)
    k = m["key"]
    middle = f"_{k['stream_id']}_{k['family']}_{k['policy']}_D{k['delay']}_{k['profile']}_s{k['model_seed']}_"
    rules = {
        "schema version": type(m["schema_version"]) is int and m["schema_version"] == MANIFEST_VERSION,
        "run ID": m["run_id"] == name and RUN_ID.fullmatch(name) is not None
        and name[16:] == f"{middle}{m['config_sha256'][:8]}"
        and name[:15] == re.sub(r"[-:]", "", m["started_at"])[:15],
        "status": m["status"] in (COMPLETED, FAILED),
        "error": (m["error"] is None) == (m["status"] == COMPLETED),
        "configuration hash": config == m["config_sha256"],
        "list of files": len(set(names)) == len(names) and need <= set(names) <= allowed,
    }
    broken = [rule for rule, ok in rules.items() if not ok]
    if broken:
        raise StorageError(f"{name}: the manifest is inconsistent: {', '.join(broken)}")


def read_run(folder: str | Path) -> StoredRun:
    """Open a finished run and check all of it. Raises ``StorageError`` for anything else."""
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
    return StoredRun(folder, manifest, sha256_bytes(data))


# ------------------------------------------------------------------ writing
_TABLES, _EXTENDING, _EXTENDED, _FINISHED = "tables", "extending", "extended", "finished"


class RunWriter:
    """Collects the files of one run. Created by ``ResultsFolder.start``."""

    def __init__(self, results: ResultsFolder, run_id: str):
        self.run_id, self._results = run_id, results
        self._folder, self._final = results.root / (_TEMPORARY + run_id), results.root / run_id
        self._entries: dict[str, dict] = {}
        self._state = _TABLES                               # _TABLES -> (_EXTENDING -> _EXTENDED) -> _FINISHED

    def _write(self, name: str, data: bytes, entry: dict) -> None:
        if self._state != (_EXTENDING if name in ADDITIONAL_FILES else _TABLES):
            raise StorageError(f"{name} cannot be added now")
        try:
            write_once_bytes(self._folder / name, data)
        except WriteOnceError as e:
            raise StorageError(f"{name} was already written") from e
        self._entries[name] = entry

    def write_json(self, name: str, obj: dict) -> None:
        """``config.json`` or ``ground_truth_ref.json``."""
        if name not in (CONFIG, GROUND_TRUTH_REF):
            raise StorageError(f"{name} is not a JSON file of a run")
        self._write_object(name, obj)

    def _write_object(self, name: str, obj: dict) -> None:
        if type(obj) is not dict:
            raise StorageError(f"{name} must be a JSON object")
        data = canonical_json_bytes(obj)
        self._write(name, data, {"name": name, "bytes": len(data), "sha256": sha256_bytes(data)})

    def write_table(self, schema: T.TableSchema, columns: T.Columns) -> None:
        name = f"{schema.name}.parquet"
        if TABLES.get(name, {}).get(schema.version) is not schema:
            raise StorageError(f"{schema.name} version {schema.version} is not a table of a run")
        data = T.table_bytes(schema, columns)
        self._write(name, data, _table_entry(name, schema, data))

    def verify(self) -> StagedRun:
        """Read every file back. Exactly the written files must be there, unchanged."""
        _check_files(self._folder, set(self._entries))
        data = {name: _checked(self._folder, entry) for name, entry in self._entries.items()}
        return StagedRun(data[CONFIG], {n: (TABLES[n][self._entries[n]["version"]], data[n]) for n in data
                                        if n in TABLES})

    def extend(self, extension: Extension) -> None:
        """The pre-finalization extension point (A-99 clarification). At most once, after all tables. If it fails, the
        run cannot be finished."""
        if self._state != _TABLES:
            raise StorageError("the extension point was already used")
        if not set(TABLES) <= set(self._entries):
            raise StorageError("the extension point needs the tables of a completed run")
        staged, self._state = self.verify(), _EXTENDING
        added = extension(staged)
        if not isinstance(added, Mapping) or not set(added) <= set(ADDITIONAL_FILES):
            raise StorageError(f"the extension point may add only {list(ADDITIONAL_FILES)}")
        for name, obj in added.items():
            self._write_object(name, obj)
        self._state = _EXTENDED

    def finish(self, head: dict) -> StoredRun:
        """Write the manifest, ``head`` plus the list of files, and rename the folder. The last step of a run."""
        self._results.require_lock()
        if self._state not in (_TABLES, _EXTENDED):
            raise StorageError(f"{self.run_id} is finished, or its extension failed")
        manifest = {**head, "schema_version": MANIFEST_VERSION, "run_id": self.run_id,
                    "files": [self._entries[n] for n in sorted(self._entries)]}
        _check_manifest(self.run_id, manifest)
        self.verify()
        data = canonical_json_bytes(manifest)
        self._state = _FINISHED
        write_once_bytes(self._folder / MANIFEST, data)
        if (self._folder / MANIFEST).read_bytes() != data:
            raise StorageError(f"{self.run_id}: the manifest was not written correctly")
        if os.path.lexists(self._final):                    # the lock keeps other writers out
            raise StorageError(f"{self.run_id} exists and is never replaced")
        try:
            _retry(lambda: os.rename(self._folder, self._final))
        except OSError as e:
            raise StorageError(f"{self.run_id}: the finished files could not be moved to their final folder") from e
        return read_run(self._final)
