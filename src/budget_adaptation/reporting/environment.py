"""Environment of an experiment and of the process that builds its tables (Phase 3 M3i; EXPERIMENTAL_PROTOCOL §3.2.5,
DATA_SCHEMA §9.13.14 and §9.13.15).

**Experiment records.** The script that carries out an experiment calls ``write_record`` at the beginning and at the end
of every session. A record holds what the accepted run manifest does not: the Windows revision, the hash of
``ucrtbase.dll``, the power plan and the power source, and which runs of the experiment exist at this moment. The run
IDs, not clocks, say to which session a run belongs.

**Material differences** between runs and records refuse a table set, because it contains times. A changed power state
is only flagged.

**Builder environment.** What can influence the calculation or the text of the tables; part of the generation identity.

Windows items are read with the standard library. ``None`` means that an item could not be read, ``NOT_APPLICABLE`` that
the system is not Windows.
"""
from __future__ import annotations

import datetime as dt
import os
import platform
import re
import sys
from pathlib import Path

from ..persistence.jsonio import canonical_json_bytes, loads_strict
from ..persistence.runs import ResultsFolder, read_run, utc_text
from ..utils.environment import cpu_info, experiment_environment, package_versions
from ..utils.hashing import sha256_bytes
from ..utils.io import write_once_bytes

START, END = "start", "end"
NOT_APPLICABLE = "not_applicable"
WINDOWS_ITEMS = ("full_version", "ucrtbase_sha256", "edition", "display_version")
POWER_ITEMS = ("plan", "mode", "source", "battery_saver", "battery_percent")
RECORD_KEYS = {"schema_version", "experiment_id", "number", "kind", "captured_at", "run_ids", "environment", "windows",
               "power"}
EXPERIMENT_ID = re.compile(r"[a-z0-9_]+")


class EnvironmentMismatch(ValueError):
    """Environments that do not belong together, or experiment records that are incomplete."""


# ------------------------------------------------------------------ Windows
def _registry() -> dict:
    """Full version with revision, edition and display version."""
    import winreg
    out = dict.fromkeys(("full_version", "edition", "display_version"))
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion") as key:
            for name, value in (("full_version", "UBR"), ("edition", "EditionID"),
                                ("display_version", "DisplayVersion")):
                try:
                    out[name] = str(winreg.QueryValueEx(key, value)[0])
                except OSError:
                    pass
    except OSError:
        pass
    if out["full_version"] is not None:
        out["full_version"] = f"{platform.version()}.{out['full_version']}"
    return out


def _ucrtbase() -> str | None:
    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    try:
        return sha256_bytes((system / "ucrtbase.dll").read_bytes())
    except OSError:
        return None


def _power() -> dict:
    """Power plan and, if Windows gives it, power mode as GUIDs; power source, battery saver and charge."""
    import ctypes
    import uuid
    from ctypes import wintypes

    class Status(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_ubyte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte),
                    ("saver", ctypes.c_ubyte), ("life", wintypes.DWORD), ("full_life", wintypes.DWORD)]

    out = dict.fromkeys(POWER_ITEMS)
    try:
        kernel32, powrprof = ctypes.WinDLL("kernel32"), ctypes.WinDLL("powrprof")
        kernel32.LocalFree.argtypes, kernel32.LocalFree.restype = [ctypes.c_void_p], ctypes.c_void_p
        plan = ctypes.c_void_p()
        if powrprof.PowerGetActiveScheme(None, ctypes.byref(plan)) == 0 and plan.value:
            out["plan"] = str(uuid.UUID(bytes_le=ctypes.string_at(plan.value, 16)))
            kernel32.LocalFree(plan)
        mode = (ctypes.c_ubyte * 16)()
        read_mode = getattr(powrprof, "PowerGetEffectiveOverlayScheme", None)
        if read_mode is not None and read_mode(ctypes.byref(mode)) == 0:
            out["mode"] = str(uuid.UUID(bytes_le=bytes(mode)))
        status = Status()
        if kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            out["source"] = {0: "battery", 1: "ac"}.get(status.ac)
            out["battery_saver"] = bool(status.saver & 1)
            out["battery_percent"] = status.percent if status.percent <= 100 else None
    except (OSError, AttributeError):
        pass
    return out


def windows_items() -> dict:
    if platform.system() != "Windows":
        return dict.fromkeys(WINDOWS_ITEMS, NOT_APPLICABLE)
    return {**_registry(), "ucrtbase_sha256": _ucrtbase()}


def power_items() -> dict:
    return _power() if platform.system() == "Windows" else dict.fromkeys(POWER_ITEMS, NOT_APPLICABLE)


# ------------------------------------------------------------------ experiment records
def experiment_folder(results: ResultsFolder, experiment_id: str) -> Path:
    if not EXPERIMENT_ID.fullmatch(experiment_id):
        raise EnvironmentMismatch(f"invalid experiment ID {experiment_id!r}")
    return results.root / "aggregates" / experiment_id


def read_records(results: ResultsFolder, experiment_id: str) -> list[dict]:
    """All records in their order. Raises if one is missing, damaged or out of turn."""
    folder = experiment_folder(results, experiment_id) / "records"
    files = sorted(folder.iterdir(), key=lambda p: p.name) if folder.is_dir() else []
    records = []
    for number, path in enumerate(files, 1):
        data = path.read_bytes()
        try:
            r = loads_strict(data.decode("utf-8"))
            ok = (type(r) is dict and canonical_json_bytes(r) == data and set(r) == RECORD_KEYS
                  and r["schema_version"] == 1 and r["experiment_id"] == experiment_id and r["number"] == number
                  and path.name == f"{number:04d}_{r['kind']}.json")
        except (ValueError, KeyError, TypeError) as e:
            raise EnvironmentMismatch(f"{path.name} is not a valid experiment record: {e}") from e
        if not ok:
            raise EnvironmentMismatch(f"{path.name} is not the experiment record number {number}")
        records.append(r)
    check_order(records)
    return records


def check_order(records: list[dict]) -> None:
    """``end`` only after ``start``; the runs only become more."""
    for before, r in zip([None, *records], records):
        previous = None if before is None else before["kind"]
        if r["kind"] not in (START, END) or (r["kind"] == END and previous != START):
            raise EnvironmentMismatch(f"experiment record {r['number']}: {r['kind']!r} does not follow {previous!r}")
        if before is not None and not set(before["run_ids"]) <= set(r["run_ids"]):
            raise EnvironmentMismatch(f"experiment record {r['number']}: runs of an earlier record are gone")


def _run_ids(results: ResultsFolder, experiment_id: str) -> list[str]:
    """The runs of this experiment that exist now. Each is verified."""
    folders = [p for p in sorted(results.root.iterdir()) if p.is_dir() and not p.name.startswith(".")
               and p.name != "aggregates"]
    return [p.name for p in folders if read_run(p).manifest["experiment_id"] == experiment_id]


def write_record(results: ResultsFolder, experiment_id: str, kind: str) -> Path:
    """Write the next record, once. Called by the experiment script while it holds the results folder."""
    results.require_lock()
    number = len(read_records(results, experiment_id)) + 1
    record = {
        "schema_version": 1, "experiment_id": experiment_id, "number": number, "kind": kind,
        "captured_at": utc_text(dt.datetime.now(dt.timezone.utc)),
        "run_ids": _run_ids(results, experiment_id),
        "environment": experiment_environment(), "windows": windows_items(), "power": power_items()}
    check_order([*read_records(results, experiment_id), record])
    path = experiment_folder(results, experiment_id) / "records" / f"{number:04d}_{kind}.json"
    return write_once_bytes(path, canonical_json_bytes(record))


def covering_records(records: list[dict], run_ids: set[str]) -> list[dict]:
    """The records up to the first one that lists every run. Every run must first appear at the end of its session, or
    at the next start if the session was interrupted."""
    check_order(records)
    if not records or set(records[0]["run_ids"]) & run_ids:
        raise EnvironmentMismatch("no experiment record was made before the first run")
    for before, r in zip(records, records[1:]):
        new = (set(r["run_ids"]) - set(before["run_ids"])) & run_ids
        if new and before["kind"] == END:
            raise EnvironmentMismatch(f"run {min(new)} was made between experiment records {before['number']} and "
                                      f"{r['number']}, outside a session")
        if run_ids <= set(r["run_ids"]):
            return records[:r["number"]]
    raise EnvironmentMismatch("no experiment record was made after the last run")


# ------------------------------------------------------------------ material differences
def _material(environment: dict) -> dict:
    """The material items of the ``environment`` block of a run manifest, without the thread pools."""
    n, cpu = environment["numerical_environment"], environment["cpu"]
    return {
        **{name: n[name] for name in ("os", "os_release", "os_version", "machine", "byteorder", "python",
                                      "python_implementation", "python_compiler", "numpy_blas")},
        **{f"package {name}": version for name, version in {**n["packages"], **environment["packages"]}.items()},
        "loaded PyArrow": environment["pyarrow"]["version"],
        **{f"thread variable {name}": value for name, value in environment["thread_env"].items()},
        "CPU model": cpu["model"], "logical cores": cpu["logical_cores"]}


def _pools(environment: dict) -> dict:
    """Library -> its loaded versions and thread counts. NumPy and SciPy bring two versions of one library."""
    out: dict[tuple, set] = {}
    for p in environment["thread_pools"]:
        out.setdefault((p["user_api"], p["internal_api"], p["prefix"]), set()).add((p["version"], p["num_threads"]))
    return out


def _difference(a: dict, b: dict) -> str | None:
    """The first material item in which two environment blocks differ, or that is unknown. Without the thread pools."""
    x, y = _material(a), _material(b)
    for name in sorted(x.keys() | y.keys()):
        unknown = x.get(name) is None and not name.startswith("thread variable")
        if unknown or x.get(name) != y.get(name):
            return name
    return None


def _pool_difference(p: dict, q: dict) -> str | None:
    """A library that both processes had loaded, with another version or number of threads."""
    for library in sorted(p.keys() & q.keys(), key=str):
        if not (p[library] <= q[library] or q[library] <= p[library]):
            return f"threads or version of {library[2]}"
    return None


def check_environments(runs: dict[str, dict], records: list[dict]) -> dict:
    """``runs``: run ID -> environment block of its manifest. Raises for a material difference.

    Returns ``timing_conditions_changed``, the records at which the power state changed, and the names of other items
    that differ without being material.
    """
    blocks = [(f"run {name}", e) for name, e in sorted(runs.items())]
    blocks += [(f"experiment record {r['number']}", r["environment"]) for r in records]
    pools: list[tuple[str, dict]] = []                      # each different state once; every pair is compared
    for name, block in blocks:
        other, item = blocks[0][0], _difference(blocks[0][1], block)
        mine = _pools(block)
        for before, seen in pools:
            if item is None and (item := _pool_difference(seen, mine)) is not None:
                other = before
        if item is not None:
            raise EnvironmentMismatch(f"{other} and {name} are not comparable: {item} differs or is unknown")
        if all(seen != mine for _, seen in pools):
            pools.append((name, mine))
    windows = records[0]["windows"]
    for r in records:
        for item in ("full_version", "ucrtbase_sha256"):
            if r["windows"][item] is None or r["windows"][item] != windows[item]:
                raise EnvironmentMismatch(f"timing and runtime are not comparable: {item} of Windows differs or is "
                                          f"unknown in experiment records 1 and {r['number']}")
    power = [{k: r["power"][k] for k in POWER_ITEMS if k != "battery_percent"} for r in records]
    changed = [r["number"] for before, now, r in zip(power, power[1:], records[1:]) if now != before]
    other = {"PyArrow thread counts": {(e["pyarrow"]["cpu_count"], e["pyarrow"]["io_thread_count"]) for _, e in blocks},
             "loaded thread pools": {str(sorted(_pools(e).items(), key=str)) for _, e in blocks},
             "Windows edition or display version": {(r["windows"]["edition"], r["windows"]["display_version"])
                                                    for r in records}}
    return {"timing_conditions_changed": bool(changed), "timing_conditions_changed_at_records": changed,
            "other_differences": sorted(name for name, values in other.items() if len(values) > 1)}


# ------------------------------------------------------------------ the process that builds the tables
def builder_environment() -> dict:
    """What can influence the calculation or the text of the tables. Every item must be known."""
    windows, info = windows_items(), sys.float_info
    out = {
        "schema_version": 1,
        "python": {"version": platform.python_version(), "implementation": platform.python_implementation(),
                   "compiler": platform.python_compiler(), "optimize": sys.flags.optimize,
                   "float_repr_style": sys.float_repr_style,
                   "float_info": {name: getattr(info, name) for name in (
                       "radix", "mant_dig", "dig", "max_exp", "min_exp", "epsilon", "max", "min", "rounds")}},
        "os": {"system": platform.system(), "release": platform.release(), "version": platform.version(),
               "full_version": windows["full_version"], "ucrtbase_sha256": windows["ucrtbase_sha256"],
               "machine": platform.machine(), "byteorder": sys.byteorder},
        "cpu_model": cpu_info()["model"], "packages": package_versions()}
    unknown = [name for block in (out["os"], out["packages"], {"cpu_model": out["cpu_model"]})
               for name, value in block.items() if value is None]
    if unknown:
        raise EnvironmentMismatch(f"the builder environment is incomplete: {', '.join(unknown)}")
    return out
