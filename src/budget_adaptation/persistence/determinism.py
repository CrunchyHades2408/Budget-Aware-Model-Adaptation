"""Parquet determinism probe for the two supported table variants (Phase 3 M2.4a; A-47, A-49, A-57-A-63 and the
M2.4 approvals of 2026-12-24).

The probe answers one question with evidence: does each Parquet variant (``zstd3``, ``none``) write the same input
to the same bytes under controlled changes of the process environment, and does the decoded content survive exactly?
It uses only fixed synthetic software-test data built from the test-data seed ``PROBE_SEED`` (20261224; not a
research parameter; separate from model seed 42 and the synthetic generation seeds). It reads no market data,
no Phase 2 simulation output and nothing from the final-test period.

It is a validation tool, not part of the production write path: production code never imports it, it is not
exported from ``budget_adaptation.persistence``, it does not change ``tables.py`` or ``jsonio.py`` and it never sets
``SELECTED_PARQUET_VARIANT`` (the report records it as ``null``). Variant selection is a separate, later decision.

Inputs (approved sizes 0, 1, 1,230 and 200,000 rows) are built only from NumPy integer draws and exact operations
(bit patterns read as float64, integer-to-float conversion, correctly rounded division), never from transcendental
functions, so that Windows and Linux build identical inputs. *Logical input digests* make that checkable: masked
positions are replaced by the documented placeholders before hashing (the writer ignores them), and for measurement
tables identity uses the deterministic columns only; process-specific measured and provenance values are hashed and
recorded separately and never enter identity.

Conditions (each recorded separately per variant as ``pass``, ``fail`` or ``not_exercised``):

* ``G01``   inputs are rebuilt identically in one process (variant-independent; reported under each variant).
* ``P01``   two writes in one process, with other tables written in between.
* ``P02``   different insertion orders of the input mapping (schema order, reversed, shuffled).
* ``P03``   round trip through the production reader reproduces the logical input exactly.
* ``P04``   rewrite from the decoded data gives identical bytes.
* ``P05``   arbitrary values under masks (NaN, NaT, other numbers and strings) do not change the bytes.
* ``P06``   PyArrow CPU and IO thread pools at 1, at the default and at 4 give identical bytes; the original pool
  sizes are restored.
* ``P07``   production ``write_table`` to two different output paths (one with spaces and non-ASCII characters)
  gives the same bytes as ``table_bytes``.
* ``P08``   footer contract: exactly the four ``bama.*`` keys with the schema's values, ``created_by``, one row group,
  per-column compression of the variant, statistics on every non-empty column chunk.
* ``P09``   production ``ParquetWriter`` writing directly to a file equals its ``BufferOutputStream`` output,
  including the four footer keys (DATA_SCHEMA 9.5, A-59).
* ``P10``   ``pq.write_table`` file output equals its ``BufferOutputStream`` output (same options, no ``bama.*``
  keys; supplemental evidence, still reported and required separately).
* ``P11``   measurement tables: the deterministic digest ignores measured and provenance values.
* ``P12``   no leaks: a unique sentinel in the output path and in an environment variable, and the host and user
  names (when at least 8 characters long), appear neither in the file bytes nor in the decoded content.
* ``C01``-``C10``  separate interpreter processes, each changing exactly one thing relative to the baseline C01
  (hash seed 0, time zone ``UTC0``, locale ``C``, plain working directory, plain output path, default Arrow pools):
  C02 ``PYTHONHASHSEED=1``; C03 ``PYTHONHASHSEED`` unset (randomised); C04 time zone ``IST-5:30``; C05 time zone
  ``EST5EDT``; C06 locale ``de-DE``; C07 locale ``tr-TR``; C08 working directory with a space and non-ASCII
  characters; C09 deeply nested output path with a space and non-ASCII characters; C10 Arrow CPU and IO pools at 1.
  Every child also carries its own sentinel (environment variable, working directory and output path). A child
  whose requested change did not take effect (for example a locale that is not installed) is ``not_exercised``,
  never ``pass``. Linux limitation (approved; no locale packages are installed): only the C, C.UTF-8 and POSIX
  locales exist there, so C06 and C07 are expected to be ``not_exercised`` on Linux.

Command line (``scripts/phase3_determinism_probe.py`` or ``python -m budget_adaptation.persistence.determinism``)::

    run     --out DIR [--variant zstd3|none|both] [--require-exercised C06,C07]
    compare REPORT_A REPORT_B [--files-a DIR] [--files-b DIR] [--out FILE]

``run`` exit codes: 0 no failed condition (and every ``--require-exercised`` condition exercised); 1 a failed or a
required-but-not-exercised condition (the report is still written); 2 usage or environment error.
``compare`` exit codes: 0 equivalent under A-58 for every common variant; 1 not equivalent or undetermined; 2 the
reports cannot be compared (different probe version, writer options, PyArrow version or input digests) or, when
``--files-a``/``--files-b`` are given, a file a report refers to is missing or does not match that report (path,
size, SHA-256, decoded digests, footer or schema); each affected file is named.
``compare`` is limited to the probe's own two tables and reuses the A-40 ``floats_agree``; it is not the general
table comparator of M2.5.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import getpass
import hashlib
import locale
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
from pathlib import Path
from typing import Iterator

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from ..utils.io import write_once_bytes
from ..utils.paths import is_onedrive_path
from . import tables as T
from .jsonio import canonical_json_bytes, read_json, write_json_once

REPORT_SCHEMA = "bama.m24_determinism_probe/1"
CHILD_SCHEMA = "bama.m24_determinism_child/1"
COMPARISON_SCHEMA = "bama.m24_determinism_comparison/1"
PROBE_VERSION = 1
PROBE_SEED = 20261224                     # software-test seed (M2.4 approval); not a research parameter
PROBE_SIZES = (0, 1, 1230, 200_000)       # approved sizes (M2.4 approval)
EXPECTED_PYARROW = "26.0.1"
SENTINEL_ENV = "BAMA_PROBE_SENTINEL"
MIN_NAME_SEARCH = 8                       # host/user names shorter than this are not searched (false positives)
CHILD_TIMEOUT_S = 3600

PASS, FAIL, NOT_EXERCISED = "pass", "fail", "not_exercised"


def _sentinel() -> str:
    """A unique marker for leak checks (short enough for Windows' 260-character path limit)."""
    return "BAMASNTL" + uuid.uuid4().hex[:16]

# ------------------------------------------------------------------------------------------- probe tables
_D, _M, _P = T.ColumnClass.DETERMINISTIC, T.ColumnClass.MEASURED, T.ColumnClass.PROVENANCE
_I, _F, _B, _S, _DT = (T.ColumnType.INT64, T.ColumnType.FLOAT64, T.ColumnType.BOOL, T.ColumnType.STRING,
                       T.ColumnType.DATE32)

PROBE_DETERMINISTIC = T.TableSchema("probe_deterministic", 1, T.TableKind.DETERMINISTIC, (
    T.ColumnSpec("i64", _I, False, _D), T.ColumnSpec("i64_n", _I, True, _D),
    T.ColumnSpec("f64", _F, False, _D), T.ColumnSpec("f64_n", _F, True, _D),
    T.ColumnSpec("flag", _B, False, _D), T.ColumnSpec("flag_n", _B, True, _D),
    T.ColumnSpec("s_rep", _S, False, _D), T.ColumnSpec("s_hi", _S, False, _D), T.ColumnSpec("s_n", _S, True, _D),
    T.ColumnSpec("d", _DT, False, _D), T.ColumnSpec("d_n", _DT, True, _D),
))
PROBE_MEASUREMENT = T.TableSchema("probe_measurement", 1, T.TableKind.MEASUREMENT, (
    T.ColumnSpec("i64", _I, False, _D), T.ColumnSpec("f64_n", _F, True, _D), T.ColumnSpec("s_rep", _S, False, _D),
    T.ColumnSpec("d", _DT, False, _D), T.ColumnSpec("flag_n", _B, True, _D),
    T.ColumnSpec("elapsed_s", _F, False, _M),
    T.ColumnSpec("worker_pid", _I, False, _P), T.ColumnSpec("worker_tag", _S, False, _P),
))
PROBE_TABLES = (PROBE_DETERMINISTIC, PROBE_MEASUREMENT)
_TABLE_INDEX = {PROBE_DETERMINISTIC.name: 0, PROBE_MEASUREMENT.name: 1}
_SCHEMAS = {s.name: s for s in PROBE_TABLES}

_I64 = np.iinfo(np.int64)
INT_SPECIALS = (int(_I64.min), int(_I64.max), 0, -1, 1, 2 ** 53, -(2 ** 53) - 1)
FLOAT_SPECIALS_HEX = (
    "-0x0.0p+0", "0x0.0p+0",                                   # negative and positive zero
    "0x0.0000000000001p-1022", "-0x0.0000000000001p-1022",     # smallest subnormals
    "0x0.fffffffffffffp-1022",                                 # largest subnormal
    "0x1.0000000000000p-1022",                                 # smallest normal
    "0x1.fffffffffffffp+1023", "-0x1.fffffffffffffp+1023",     # largest finite
    "0x1.a56e1fc2f8f36p-997", "0x1.7d4b57562e710p+996",        # 1.2290795231290237e-300, 9.974612446844242e+299
    "0x1.999999999999ap-4", "0x1.5555555555555p-2",            # 0.1, 1/3
    "-0x1.8000000000000p+0", "0x1.0000000000000p+53",          # -1.5, 2**53
)
REASON_VOCABULARY = ("W_NO_ALARM", "T_PERIODIC", "R_FIT_FAILED", "B_BUDGET_EXHAUSTED", "S_SKIPPED", "D_DRIFT",
                     "K_KEEP", "U_UNKNOWN")
STRING_TOKENS = ("a", "b", "Z", "0", "9", "_", "-", " ", "é", "ß", "ø", "न", "म", "स", "्", "ते", "数", "据", "中",
                 "😀", "🚀", "\t", "\n", '"', "'", ",", ";", "\\", "/")
STRING_SPECIALS = ("", "नमस्ते", "数据", "😀🚀", "line\nbreak", "tab\tsep", "quote\"'\\", "x" * 300, "\u00e9",
                   "e\u0301")
DATE_SPECIALS = ("1969-12-31", "1970-01-01", "2007-09-17", "2026-12-17", "1900-01-01", "2099-12-31")
_DAY_MIN, _DAY_MAX = -25567, 47481       # 1900-01-01 .. 2099-12-31


def _rng(table: str, rows: int, column: int) -> np.random.Generator:
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence([PROBE_SEED, _TABLE_INDEX[table], rows,
                                                                       column])))


def _put_specials(values: np.ndarray, specials) -> np.ndarray:
    k = min(len(values), len(specials))
    for i in range(k):
        values[i] = specials[i]
    return values


def _ints(rng: np.random.Generator, n: int) -> np.ndarray:
    v = rng.integers(_I64.min, _I64.max, size=n, dtype=np.int64, endpoint=True)
    return _put_specials(v, INT_SPECIALS)


def _floats(rng: np.random.Generator, n: int) -> np.ndarray:
    """Finite float64 values from explicit bit patterns (all exponents incl. subnormals) and exact decimals."""
    mant = rng.integers(0, 1 << 52, size=n, dtype=np.int64).astype(np.uint64)
    expo = rng.integers(0, 0x7FF, size=n, dtype=np.int64).astype(np.uint64)        # 0..0x7FE: always finite
    sign = rng.integers(0, 2, size=n, dtype=np.int64).astype(np.uint64)
    bits = (sign << np.uint64(63)) | (expo << np.uint64(52)) | mant
    raw = bits.view(np.float64)
    dec = rng.integers(-10 ** 9, 10 ** 9, size=n, dtype=np.int64).astype(np.float64) / 1000.0
    pick = rng.integers(0, 2, size=n, dtype=np.int64).astype(bool)
    v = np.where(pick, raw, dec).astype(np.float64)
    return _put_specials(v, [float.fromhex(h) for h in FLOAT_SPECIALS_HEX])


def _bools(rng: np.random.Generator, n: int) -> np.ndarray:
    return rng.integers(0, 2, size=n, dtype=np.int64).astype(bool)


def _strings_repeated(rng: np.random.Generator, n: int) -> np.ndarray:
    idx = rng.integers(0, len(REASON_VOCABULARY), size=n, dtype=np.int64).tolist()
    out = np.empty(n, dtype=object)
    for i, k in enumerate(idx):
        out[i] = REASON_VOCABULARY[k]
    return out


def _strings_high(rng: np.random.Generator, n: int) -> np.ndarray:
    lengths = rng.integers(0, 13, size=n, dtype=np.int64).tolist()
    tokens = rng.integers(0, len(STRING_TOKENS), size=int(sum(lengths)), dtype=np.int64).tolist()
    out = np.empty(n, dtype=object)
    pos = 0
    for i, length in enumerate(lengths):
        out[i] = f"{i:06d}:" + "".join(STRING_TOKENS[t] for t in tokens[pos:pos + length])
        pos += length
    return _put_specials(out, STRING_SPECIALS)


def _strings_medium(rng: np.random.Generator, n: int) -> np.ndarray:
    idx = rng.integers(0, 1000, size=n, dtype=np.int64).tolist()
    out = np.empty(n, dtype=object)
    for i, k in enumerate(idx):
        out[i] = f"n{k:03d}"
    return out


def _dates(rng: np.random.Generator, n: int) -> np.ndarray:
    days = rng.integers(_DAY_MIN, _DAY_MAX, size=n, dtype=np.int64, endpoint=True).astype("datetime64[D]")
    return _put_specials(days, [np.datetime64(s, "D") for s in DATE_SPECIALS])


def _mask(rng: np.random.Generator, n: int) -> np.ndarray:
    m = rng.integers(0, 10, size=n, dtype=np.int64) == 0        # about 10 % nulls
    if n:
        m[0] = True                                            # row 0 always null (one row: an all-null column)
    return m


_MAKERS = {"i64": _ints, "i64_n": _ints, "f64": _floats, "f64_n": _floats, "flag": _bools, "flag_n": _bools,
           "s_rep": _strings_repeated, "s_hi": _strings_high, "s_n": _strings_medium, "d": _dates, "d_n": _dates}


def deterministic_columns(schema: T.TableSchema, rows: int) -> dict:
    """The probe's deterministic input columns for ``schema`` at ``rows`` rows (exact dtypes, platform-independent)."""
    if rows < 0:
        raise ValueError("rows must be >= 0")
    out = {}
    for j, spec in enumerate(schema.columns):
        if spec.column_class is not _D:
            continue
        values = _MAKERS[spec.name](_rng(schema.name, rows, j), rows)
        if spec.nullable:
            values = np.ma.MaskedArray(values, mask=_mask(_rng(schema.name, rows, 1000 + j), rows))
        out[spec.name] = values
    return out


def process_columns(rows: int, elapsed_s: float, pid: int, tag: str) -> dict:
    """Measured and provenance columns of the measurement table (process-specific; never part of identity)."""
    tags = np.empty(rows, dtype=object)
    tags[:] = tag
    return {"elapsed_s": np.full(rows, float(elapsed_s), dtype=np.float64),
            "worker_pid": np.full(rows, int(pid), dtype=np.int64), "worker_tag": tags}


def build_inputs(rows: int, tag: str) -> dict:
    """Both probe tables at ``rows`` rows; measurement values come from this process (time, PID, ``tag``)."""
    t0 = time.perf_counter()
    det = deterministic_columns(PROBE_DETERMINISTIC, rows)
    meas = deterministic_columns(PROBE_MEASUREMENT, rows)
    elapsed = time.perf_counter() - t0
    meas.update(process_columns(rows, elapsed, os.getpid(), tag))
    return {PROBE_DETERMINISTIC.name: _ordered(PROBE_DETERMINISTIC, det),
            PROBE_MEASUREMENT.name: _ordered(PROBE_MEASUREMENT, meas)}


def _ordered(schema: T.TableSchema, cols: dict) -> dict:
    return {n: cols[n] for n in schema.names()}


# ------------------------------------------------------------------------------------------ logical digests
def column_digest(spec: T.ColumnSpec, value) -> str:
    """SHA-256 of a column's logical content: masked positions are replaced by the documented placeholders."""
    data = np.ma.getdata(value)
    n = len(data)
    mask = np.ma.getmaskarray(value).astype(bool) if spec.nullable else np.zeros(n, dtype=bool)
    h = hashlib.sha256()
    h.update(canonical_json_bytes({"name": spec.name, "type": spec.type.value, "nullable": spec.nullable,
                                   "rows": n}))
    h.update(mask.astype(np.uint8).tobytes())
    if spec.type is _S:
        for s, m in zip(data.tolist(), mask.tolist()):
            b = b"" if m else s.encode("utf-8")
            h.update(len(b).to_bytes(8, "little"))
            h.update(b)
    else:
        if spec.type is _I:
            v = data.astype("<i8", copy=True)
        elif spec.type is _F:
            v = data.astype("<f8", copy=True)
        elif spec.type is _B:
            v = data.astype(np.uint8, copy=True)
        else:                                                       # date32: days since 1970-01-01
            v = data.astype("datetime64[D]").astype("<i8", copy=True)
        v[mask] = 0
        h.update(v.tobytes())
    return h.hexdigest()


def table_digest(schema: T.TableSchema, cols: dict, *, deterministic_only: bool) -> dict:
    """Per-column logical digests and a combined digest over the selected columns, in schema order."""
    specs = schema.deterministic_columns() if deterministic_only else schema.columns
    digests = {s.name: column_digest(s, cols[s.name]) for s in specs}
    combined = hashlib.sha256(canonical_json_bytes({"table": schema.name, "version": schema.version,
                                                    "columns": [[n, d] for n, d in digests.items()]})).hexdigest()
    return {"sha256": combined, "columns": digests}


def input_record(schema: T.TableSchema, cols: dict) -> dict:
    """Deterministic identity of an input (deterministic columns only) plus, separately, its process values."""
    rec = {"deterministic": table_digest(schema, cols, deterministic_only=True)}
    others = [s for s in schema.columns if s.column_class is not _D]
    if others:
        rec["process_values_sha256"] = hashlib.sha256(
            b"".join(column_digest(s, cols[s.name]).encode() for s in others)).hexdigest()
    return rec


# ------------------------------------------------------------------------------------------ helpers
def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def peak_rss_bytes() -> int | None:
    """Peak resident memory of this process, or None if unavailable.

    Linux: ``VmHWM`` from ``/proc/self/status`` (per process; ``ru_maxrss`` is not used because a child started by
    fork and exec inherits its parent's high-water mark). Windows: the peak working set. Elsewhere: ``ru_maxrss``.
    """
    try:
        if sys.platform.startswith("linux"):
            with open("/proc/self/status", encoding="ascii", errors="replace") as f:
                for line in f:
                    if line.startswith("VmHWM:"):
                        return int(line.split()[1]) * 1024
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class _PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            if psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                return int(pmc.PeakWorkingSetSize)
            return None
        import resource
        r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(r) if sys.platform == "darwin" else int(r) * 1024
    except Exception:                                                # pragma: no cover - platform-specific
        return None


def _tree_bytes(root: Path) -> int:
    return sum(p.stat().st_size for p in Path(root).rglob("*") if p.is_file())


def _discard(folder: Path, stats: dict) -> None:
    """Delete one of the probe's own scratch folders once checked, recording its size (keeps disk use low)."""
    if folder.exists():
        stats["scratch_folder_max_bytes"] = max(stats.get("scratch_folder_max_bytes", 0), _tree_bytes(folder))
        shutil.rmtree(folder, ignore_errors=True)


@contextlib.contextmanager
def arrow_threads(cpu: int | None, io: int | None) -> Iterator[dict]:
    """Set PyArrow's CPU and IO pool sizes for the body and restore the original sizes afterwards (also on error)."""
    original = (pa.cpu_count(), pa.io_thread_count())
    try:
        if cpu is not None:
            pa.set_cpu_count(cpu)
        if io is not None:
            pa.set_io_thread_count(io)
        yield {"cpu_count": int(pa.cpu_count()), "io_thread_count": int(pa.io_thread_count())}
    finally:
        pa.set_cpu_count(original[0])
        pa.set_io_thread_count(original[1])


def _pools() -> dict:
    return {"cpu_count": int(pa.cpu_count()), "io_thread_count": int(pa.io_thread_count())}


def process_context() -> dict:
    """Effective time zone, locale and hash-seed state of this process (no paths)."""
    conv = locale.localeconv()
    return {
        "timezone": {"TZ": os.environ.get("TZ"), "tzname": [str(x) for x in time.tzname],
                     "timezone_s": int(time.timezone), "altzone_s": int(time.altzone), "daylight": int(time.daylight),
                     "utc_offset_at_1700000000": time.strftime("%z", time.localtime(1_700_000_000))},
        "locale": {"LC_ALL": locale.setlocale(locale.LC_ALL), "decimal_point": str(conv["decimal_point"]),
                   "thousands_sep": str(conv["thousands_sep"])},
        "hash": {"PYTHONHASHSEED": os.environ.get("PYTHONHASHSEED"),
                 "hash_randomization": int(sys.flags.hash_randomization), "hash_of_probe_string": hash("bama-m24")},
        "arrow_pools": _pools(),
    }


def _git_record() -> dict:
    try:
        from ..utils.paths import repo_root
        root = repo_root(Path(__file__))
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=60)
        status = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"],
                                capture_output=True, text=True, timeout=60)
        if head.returncode != 0 or status.returncode != 0:
            return {"commit": None, "dirty": None, "changed_entries": None}
        entries = [ln for ln in status.stdout.splitlines() if ln.strip()]
        return {"commit": head.stdout.strip(), "dirty": bool(entries), "changed_entries": len(entries)}
    except Exception:
        return {"commit": None, "dirty": None, "changed_entries": None}


def _pyarrow_build() -> dict:
    b = pa.cpp_build_info
    return {"version": pa.__version__, "cpp_version": b.version, "so_version": b.so_version,
            "compiler_id": b.compiler_id, "compiler_version": b.compiler_version, "package_kind": b.package_kind,
            "build_type": b.build_type,
            "codecs_available": {c: bool(pa.Codec.is_available(c))
                                 for c in ("zstd", "snappy", "gzip", "lz4", "brotli")}}


def writer_record() -> dict:
    """The production writer settings the probe tests (read from tables.py, never changed)."""
    return {"options": {k: v for k, v in T.PARQUET_WRITER_OPTIONS.items()},
            "variants": {v.value: dict(o) for v, o in T.PARQUET_VARIANT_OPTIONS.items()},
            "row_group_size": T.ROW_GROUP_SIZE, "footer_keys": list(T.FOOTER_KEYS),
            "selected_variant": None if T.SELECTED_PARQUET_VARIANT is None else T.SELECTED_PARQUET_VARIANT.value}


def _cond(cid: str, name: str, outcome: str, **details) -> dict:
    return {"id": cid, "name": name, "outcome": outcome, "details": details}


def _file_key(schema: T.TableSchema, rows: int) -> str:
    return f"{schema.name}_{rows}"


def _identity(schema: T.TableSchema, cols: dict, variant: T.ParquetVariant, data: bytes) -> str:
    """Deterministic identity of written bytes: the file hash (deterministic tables) or the projection digest."""
    if schema.kind is T.TableKind.DETERMINISTIC:
        return sha256(data)
    return T.deterministic_digest(schema, cols, variant=variant)


def _schema_fields(data: bytes) -> list:
    meta = pq.read_metadata(pa.BufferReader(data))
    return [[f.name, str(f.type), bool(f.nullable)] for f in meta.schema.to_arrow_schema()]


def _search(data: bytes, needles: list[str]) -> list[str]:
    found = []
    for s in needles:
        for enc in ("utf-8", "utf-16-le"):
            if s.encode(enc) in data:
                found.append(f"{enc}:{len(s)}-char needle")
    return found


def _decoded_strings_contain(schema: T.TableSchema, decoded: dict, needles: list[str]) -> bool:
    for spec in schema.columns:
        if spec.type is _S:
            for s in np.ma.getdata(decoded[spec.name]).tolist():
                if any(x in s for x in needles):
                    return True
    return False


def _name_needles() -> tuple[list[str], dict]:
    names, info = [], {}
    for label, getter in (("host", socket.gethostname), ("user", getpass.getuser)):
        try:
            value = str(getter())
        except Exception:
            value = ""
        searched = len(value) >= MIN_NAME_SEARCH
        info[label] = {"length": len(value), "searched": searched}
        if searched:
            names.append(value)
    return names, info


# ------------------------------------------------------------------------------------------ in-process battery
def _footer_problems(schema: T.TableSchema, variant: T.ParquetVariant, data: bytes, rows: int) -> list[str]:
    problems = []
    s = T.footer_summary(data)
    if s["metadata"] != schema.footer_metadata():
        problems.append(f"footer metadata {s['metadata']} != {schema.footer_metadata()}")
    if s["created_by"] != f"parquet-cpp-arrow version {EXPECTED_PYARROW}":
        problems.append(f"created_by {s['created_by']!r}")
    if s["num_rows"] != rows:
        problems.append(f"num_rows {s['num_rows']} != {rows}")
    if s["num_row_groups"] != 1:
        problems.append(f"{s['num_row_groups']} row groups (expected 1, also for zero rows with pyarrow 26.0.1)")
    want = "ZSTD" if variant is T.ParquetVariant.ZSTD3 else "UNCOMPRESSED"
    if len(s["columns"]) != len(schema.columns):
        problems.append(f"{len(s['columns'])} column chunks for {len(schema.columns)} columns")
    for c in s["columns"]:
        if c["compression"] != want:
            problems.append(f"column {c['path']}: compression {c['compression']} != {want}")
        if rows > 0 and not c["has_statistics"]:
            problems.append(f"column {c['path']}: no statistics")
    try:
        T.read_table_bytes(data, schema)
    except T.TableError as e:
        problems.append(f"production reader rejected the file: {e}")
    return problems


def _shuffled(schema: T.TableSchema, cols: dict) -> dict:
    order = list(schema.names())
    np.random.Generator(np.random.PCG64(PROBE_SEED)).shuffle(order)
    return {n: cols[n] for n in order}


_JUNK = {_I: 123_456_789, _F: float("nan"), _B: True, _S: "JUNK-UNDER-MASK", _DT: np.datetime64("NaT", "D")}


def _junk_under_masks(schema: T.TableSchema, cols: dict) -> dict:
    out = {}
    for spec in schema.columns:
        v = cols[spec.name]
        if spec.nullable:
            data = np.ma.getdata(v).copy()
            mask = np.ma.getmaskarray(v).copy()
            data[mask] = _JUNK[spec.type]
            v = np.ma.MaskedArray(data, mask=mask)
        out[spec.name] = v
    return out


def _writer_file_bytes(schema: T.TableSchema, cols: dict, variant: T.ParquetVariant, path: Path) -> bytes:
    """Production writer settings, but writing directly to a file (P09)."""
    table = T._arrow_table(schema, cols)
    writer = pq.ParquetWriter(str(path), schema.arrow_schema(), **T.PARQUET_WRITER_OPTIONS,
                              **T.PARQUET_VARIANT_OPTIONS[variant])
    try:
        writer.write_table(table, row_group_size=T.ROW_GROUP_SIZE)
        writer.add_key_value_metadata(schema.footer_metadata())
    finally:
        writer.close()
    return path.read_bytes()


def _write_table_bytes(schema: T.TableSchema, cols: dict, variant: T.ParquetVariant, where) -> None:
    table = T._arrow_table(schema, cols)
    pq.write_table(table, where, row_group_size=T.ROW_GROUP_SIZE, **T.PARQUET_WRITER_OPTIONS,
                   **T.PARQUET_VARIANT_OPTIONS[variant])


def _run_variant(variant: T.ParquetVariant, inputs: dict, out_dir: Path, scratch: Path, log, stats: dict) -> dict:
    """Reference files and the in-process conditions P01-P12 for one variant."""
    files, refs, decoded_all = [], {}, {}
    ref_dir = out_dir / "reference" / variant.value
    for rows, by_table in inputs.items():
        for schema in PROBE_TABLES:
            cols = by_table[schema.name]
            data = T.table_bytes(schema, cols, variant=variant)
            key = _file_key(schema, rows)
            write_once_bytes(ref_dir / f"{key}.parquet", data)
            decoded = T.read_table_bytes(data, schema)
            decoded_all[key] = decoded
            refs[key] = data
            entry = {"key": key, "table": schema.name, "rows": rows, "path": f"reference/{variant.value}/{key}.parquet",
                     "sha256": sha256(data), "bytes": len(data),
                     "deterministic_identity": _identity(schema, cols, variant, data),
                     "schema_fields": _schema_fields(data), "footer": T.footer_summary(data),
                     "decoded": table_digest(schema, decoded, deterministic_only=True)}
            files.append(entry)

    def each():
        for rows, by_table in inputs.items():
            for schema in PROBE_TABLES:
                yield rows, schema, by_table[schema.name], _file_key(schema, rows)

    conds = []

    def record(c):
        conds.append(c)
        log(f"{variant.value} {c['id']} {c['outcome']}")

    # P01 two writes in one process (other tables were written in between, above)
    bad = [k for rows, s, cols, k in each() if T.table_bytes(s, cols, variant=variant) != refs[k]]
    record(_cond("P01", "repeat_same_process", FAIL if bad else PASS, mismatched=bad, writes_per_table=2))

    # P02 insertion order
    bad = []
    for rows, s, cols, k in each():
        for label, variant_cols in (("reversed", dict(reversed(list(cols.items())))), ("shuffled", _shuffled(s, cols))):
            if T.table_bytes(s, variant_cols, variant=variant) != refs[k]:
                bad.append(f"{k}:{label}")
    record(_cond("P02", "column_insertion_order", FAIL if bad else PASS, mismatched=bad,
                 orders=["schema", "reversed", "shuffled"]))

    # P03 round trip reproduces the logical input
    bad = [k for rows, s, cols, k in each()
           if table_digest(s, decoded_all[k], deterministic_only=False)["sha256"]
           != table_digest(s, cols, deterministic_only=False)["sha256"]]
    record(_cond("P03", "round_trip_exact", FAIL if bad else PASS, mismatched=bad,
                 reader="ParquetFile.read(use_threads=False)"))

    # P04 rewrite from decoded data
    bad = [k for rows, s, cols, k in each() if T.table_bytes(s, decoded_all[k], variant=variant) != refs[k]]
    record(_cond("P04", "rewrite_from_decoded", FAIL if bad else PASS, mismatched=bad))

    # P05 arbitrary values under masks
    bad = [k for rows, s, cols, k in each()
           if T.table_bytes(s, _junk_under_masks(s, cols), variant=variant) != refs[k]]
    record(_cond("P05", "masked_values_ignored", FAIL if bad else PASS, mismatched=bad,
                 junk={"int64": 123456789, "float64": "NaN", "bool": True, "string": "JUNK-UNDER-MASK",
                       "date32": "NaT"}))

    # P06 Arrow thread pools: 1, default, 4; restore
    before = _pools()
    settings, bad, seen = [(1, 1), (None, None), (4, 4)], [], []
    for cpu, io in settings:
        with arrow_threads(cpu, io) as inside:
            seen.append(inside)
            bad += [f"{k}:cpu={inside['cpu_count']}" for rows, s, cols, k in each()
                    if T.table_bytes(s, cols, variant=variant) != refs[k]]
    after = _pools()
    restored = after == before
    distinct = len({x["cpu_count"] for x in seen})
    outcome = FAIL if (bad or not restored) else (PASS if distinct >= 2 else NOT_EXERCISED)
    record(_cond("P06", "arrow_threads_one_default_four", outcome, mismatched=bad, pools_inside=seen,
                 pools_before=before, pools_after=after, restored=restored, distinct_cpu_counts=distinct))

    # P07 production write_table to two different output paths
    sentinel = _sentinel()
    path_roots = [scratch / f"p07-{variant.value}" / "plain",
                  scratch / f"p07-{variant.value}" / f"path with space é न {sentinel}" / "nested" / "deeper"]
    bad = []
    for rows, s, cols, k in each():
        for i, root in enumerate(path_roots):
            p = T.write_table(root / f"{k}.parquet", s, cols, variant=variant)
            if p.read_bytes() != refs[k]:
                bad.append(f"{k}:path{i}")
    _discard(scratch / f"p07-{variant.value}", stats)
    record(_cond("P07", "production_write_paths", FAIL if bad else PASS, mismatched=bad,
                 paths=["plain", "space, non-ASCII, sentinel, nested"]))

    # P08 footer contract
    problems = {}
    for rows, s, cols, k in each():
        p = _footer_problems(s, variant, refs[k], rows)
        if p:
            problems[k] = p
    record(_cond("P08", "footer_contract", FAIL if problems else PASS, problems=problems,
                 zero_row_representation={k: {"num_row_groups": e["footer"]["num_row_groups"],
                                              "statistics": [c["has_statistics"] for c in e["footer"]["columns"]]}
                                          for k, e in ((f["key"], f) for f in files) if e["rows"] == 0}))

    # P09 production ParquetWriter: file versus BufferOutputStream (with the four keys)
    bad = []
    d9 = scratch / f"p09-{variant.value}"
    d9.mkdir(parents=True)
    for rows, s, cols, k in each():
        if _writer_file_bytes(s, cols, variant, d9 / f"{k}.parquet") != refs[k]:
            bad.append(k)
    _discard(d9, stats)
    record(_cond("P09", "file_vs_buffer_parquetwriter", FAIL if bad else PASS, mismatched=bad,
                 footer_keys=list(T.FOOTER_KEYS)))

    # P10 pq.write_table: file versus BufferOutputStream (supplemental, no bama keys)
    bad, shas, keys_found = [], {}, {}
    d10 = scratch / f"p10-{variant.value}"
    d10.mkdir(parents=True)
    for rows, s, cols, k in each():
        sink = pa.BufferOutputStream()
        _write_table_bytes(s, cols, variant, sink)
        buf = sink.getvalue().to_pybytes()
        fpath = d10 / f"{k}.parquet"
        _write_table_bytes(s, cols, variant, str(fpath))
        fbytes = fpath.read_bytes()
        shas[k] = sha256(fbytes)
        meta = pq.read_metadata(pa.BufferReader(fbytes)).metadata or {}
        keys_found[k] = sorted(x.decode("utf-8") for x in meta)
        if fbytes != buf:
            bad.append(k)
    _discard(d10, stats)
    record(_cond("P10", "file_vs_buffer_write_table", FAIL if bad else PASS, mismatched=bad, sha256=shas,
                 footer_keys_found=keys_found))

    # P11 measurement identity ignores measured and provenance values
    bad, full_differs = [], {}
    s = PROBE_MEASUREMENT
    for rows, by_table in inputs.items():
        cols = by_table[s.name]
        k = _file_key(s, rows)
        other = dict(cols)
        # different measured and provenance values: another elapsed time, PID and tag
        other.update(process_columns(rows, 1.0 + time.perf_counter() % 1.0, os.getpid() + 1, "p11-" + _sentinel()))
        d_ref = T.deterministic_digest(s, cols, variant=variant)
        d_other = T.deterministic_digest(s, other, variant=variant)
        proj = sha256(T.deterministic_projection_bytes(s, cols, variant=variant))
        full_differs[k] = T.table_bytes(s, other, variant=variant) != refs[k]
        if not (d_ref == d_other == proj):
            bad.append(k)
        if rows > 0 and not full_differs[k]:
            bad.append(f"{k}:changed process values did not change the full file")
    record(_cond("P11", "measurement_identity", FAIL if bad else PASS, mismatched=bad,
                 full_file_differs_when_process_values_differ=full_differs))

    # P12 no leaks: path and environment sentinels, host and user names
    sentinel = _sentinel()
    names, name_info = _name_needles()
    previous = os.environ.get(SENTINEL_ENV)
    os.environ[SENTINEL_ENV] = sentinel
    d12 = scratch / f"p12-{variant.value}-{sentinel}"
    try:
        bad = []
        for rows, s, cols, k in each():
            p = T.write_table(d12 / f"{k}-{sentinel}.parquet", s, cols, variant=variant)
            data = p.read_bytes()
            needles = [sentinel, str(d12)] + names
            if data != refs[k]:
                bad.append(f"{k}:bytes differ with a sentinel environment")
            hits = _search(data, needles)
            if hits:
                bad.append(f"{k}:found {hits}")
            summary = T.footer_summary(data)
            footer_text = (summary["created_by"] + "".join(summary["metadata"].keys())
                           + "".join(summary["metadata"].values()))
            if any(x in footer_text for x in needles):
                bad.append(f"{k}:footer contains a sentinel or name")
            if _decoded_strings_contain(s, decoded_all[k], needles):
                bad.append(f"{k}:decoded strings contain a sentinel or name")
    finally:
        _discard(d12, stats)
        if previous is None:
            os.environ.pop(SENTINEL_ENV, None)
        else:
            os.environ[SENTINEL_ENV] = previous
    record(_cond("P12", "no_leaks", FAIL if bad else PASS, problems=bad, names=name_info,
                 raw_search_note="raw-byte search sees column pages only for the uncompressed variant; the footer "
                                 "is never compressed; byte identity under different sentinels is the main proof"))
    return {"files": files, "conditions": conds}


# ------------------------------------------------------------------------------------------ child processes
TZ_UTC, TZ_KOLKATA, TZ_NEW_YORK = "UTC0", "IST-5:30", "EST5EDT"   # POSIX TZ strings, valid for glibc and the MS CRT
LOCALE_DE = ("de-DE", "de_DE.UTF-8", "de_DE.utf8", "German_Germany.1252", "de_DE")
LOCALE_TR = ("tr-TR", "tr_TR.UTF-8", "tr_TR.utf8", "Turkish_Turkey.1254", "tr_TR")

# id -> (description, change relative to the C01 baseline)
CHILD_CONDITIONS = {
    "C01": ("baseline: PYTHONHASHSEED=0, TZ=UTC0, locale C, plain working directory and output path, default "
            "Arrow pools", {}),
    "C02": ("PYTHONHASHSEED=1", {"hashseed": "1"}),
    "C03": ("PYTHONHASHSEED unset (randomised)", {"hashseed": None}),
    "C04": ("time zone IST-5:30 (Asia/Kolkata, UTC+05:30)", {"tz": TZ_KOLKATA}),
    "C05": ("time zone EST5EDT (America/New_York)", {"tz": TZ_NEW_YORK}),
    "C06": ("locale de-DE (decimal comma)", {"locale": LOCALE_DE}),
    "C07": ("locale tr-TR (decimal comma, Turkish casing)", {"locale": LOCALE_TR}),
    "C08": ("working directory with a space and non-ASCII characters", {"cwd": "special"}),
    "C09": ("deeply nested output path with a space and non-ASCII characters", {"out": "special"}),
    "C10": ("PyArrow CPU and IO thread pools at 1", {"arrow_threads": 1}),
}


def _child_main(spec_path: str) -> int:
    spec = read_json(Path(spec_path))
    t0 = time.perf_counter()
    applied = None
    attempts = []
    for cand in spec["locale_candidates"]:
        try:
            locale.setlocale(locale.LC_ALL, cand)
            applied = cand
            break
        except locale.Error:
            attempts.append(cand)
    ctx = process_context()
    result = {"schema": CHILD_SCHEMA, "id": spec["id"], "locale_requested": spec["locale_candidates"],
              "locale_applied": applied, "locale_unavailable": attempts, "context": ctx,
              "same_package": str(Path(T.__file__).resolve().parent) == spec["package_dir"],
              "cwd_as_requested": Path(os.getcwd()).resolve() == Path(spec["cwd"]).resolve(),
              "sentinel_in_env": os.environ.get(SENTINEL_ENV) == spec["sentinel"]}
    n_threads = spec["arrow_threads"]
    cm = arrow_threads(n_threads, n_threads) if n_threads else contextlib.nullcontext(None)
    with cm as inside:
        result["arrow_pools_inside"] = _pools() if inside is not None else None
        result["variants"], result["inputs"] = _child_work(spec)
    result["arrow_pools_after"] = _pools()
    result["seconds"] = time.perf_counter() - t0
    result["peak_rss_bytes"] = peak_rss_bytes()
    result["bytes_written"] = _tree_bytes(Path(spec["out_dir"]))
    write_json_once(Path(spec["result_path"]), result)
    return 0


def _child_work(spec: dict) -> tuple[dict, dict]:
    out_dir = Path(spec["out_dir"])
    sentinel = spec["sentinel"]
    needles = [sentinel, spec["out_dir"], spec["cwd"]]
    inputs, by_rows = {}, {}
    for rows in spec["sizes"]:
        by_rows[rows] = build_inputs(rows, tag="child-" + spec["id"])
        for s in PROBE_TABLES:
            inputs[_file_key(s, rows)] = input_record(s, by_rows[rows][s.name])["deterministic"]["sha256"]
    variants = {}
    for vname in spec["variants"]:
        v = T.ParquetVariant(vname)
        files = {}
        for rows, by_table in by_rows.items():
            for s in PROBE_TABLES:
                cols = by_table[s.name]
                k = _file_key(s, rows)
                p = T.write_table(out_dir / vname / f"{k}.parquet", s, cols, variant=v)
                data = p.read_bytes()
                decoded = T.read_table_bytes(data, s)
                files[k] = {"sha256": sha256(data), "deterministic_identity": _identity(s, cols, v, data),
                            "decoded": table_digest(s, decoded, deterministic_only=True)["sha256"],
                            "leaks": _search(data, needles) + (
                                ["decoded strings"] if _decoded_strings_contain(s, decoded, needles) else [])}
        variants[vname] = files
    return variants, inputs


def _child_env(hashseed: str | None, tz: str, sentinel: str) -> dict:
    env = dict(os.environ)
    for k in ("PYTHONHASHSEED", "TZ", SENTINEL_ENV):
        env.pop(k, None)
    if hashseed is not None:
        env["PYTHONHASHSEED"] = hashseed
    env["TZ"] = tz
    env[SENTINEL_ENV] = sentinel
    return env


def _run_children(variants: list[T.ParquetVariant], root: Path, log, stats: dict) -> list[dict]:
    package_dir = str(Path(T.__file__).resolve().parent)
    results = []
    for cid, (desc, change) in CHILD_CONDITIONS.items():
        sentinel = _sentinel()
        work = root / f"{cid}-{sentinel}"
        cwd = work / (f"cwd with space é न {sentinel}" if change.get("cwd") == "special" else "cwd")
        out = (work / "o" / "nested path é न" / "deeper" / sentinel / "out" if change.get("out") == "special"
               else work / "out")
        cwd.mkdir(parents=True)
        spec = {"id": cid, "variants": [v.value for v in variants], "sizes": list(PROBE_SIZES),
                "locale_candidates": list(change.get("locale", ("C",))), "sentinel": sentinel,
                "arrow_threads": change.get("arrow_threads"), "package_dir": package_dir,
                "cwd": str(cwd), "out_dir": str(out), "result_path": str(work / "result.json")}
        spec_path = work / "spec.json"
        write_json_once(spec_path, spec)
        env = _child_env(change.get("hashseed", "0") if "hashseed" in change else "0", change.get("tz", TZ_UTC),
                         sentinel)
        cmd = [sys.executable, "-P", "-m", "budget_adaptation.persistence.determinism", "child", str(spec_path)]
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, timeout=CHILD_TIMEOUT_S)
            code, stderr = proc.returncode, proc.stderr.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            code, stderr = None, f"timed out after {CHILD_TIMEOUT_S} s"
        seconds = time.perf_counter() - t0
        res = read_json(Path(spec["result_path"])) if Path(spec["result_path"]).exists() else None
        _discard(work / ("o" if change.get("out") == "special" else "out"), stats)
        results.append({"id": cid, "description": desc, "change": {k: (list(v) if isinstance(v, tuple) else v)
                                                                   for k, v in change.items()},
                        "exit_code": code, "wall_seconds": seconds, "stderr_tail": stderr[-2000:], "result": res})
        log(f"child {cid} exit {code} {seconds:.1f}s")
    return results


def _exercised(cid: str, res: dict, baseline_hash: int | None) -> tuple[bool, str]:
    ctx = res["context"]
    tz, loc, hs = ctx["timezone"], ctx["locale"], ctx["hash"]
    if cid == "C01":
        ok = (hs["PYTHONHASHSEED"] == "0" and hs["hash_randomization"] == 0 and tz["timezone_s"] == 0
              and res["locale_applied"] == "C")
        return ok, "baseline settings in effect" if ok else "baseline settings not in effect"
    if cid == "C02":
        ok = (hs["PYTHONHASHSEED"] == "1" and hs["hash_randomization"] == 1
              and hs["hash_of_probe_string"] != baseline_hash)
        return ok, f"hash of probe string differs from C01: {hs['hash_of_probe_string'] != baseline_hash}"
    if cid == "C03":
        ok = hs["PYTHONHASHSEED"] is None and hs["hash_randomization"] == 1
        return ok, "hash randomisation on, PYTHONHASHSEED unset" if ok else "hash seed state not as requested"
    if cid == "C04":
        return tz["timezone_s"] == -19800, f"effective offset {tz['utc_offset_at_1700000000']}"
    if cid == "C05":
        return tz["timezone_s"] == 18000, f"effective offset {tz['utc_offset_at_1700000000']}"
    if cid in ("C06", "C07"):
        ok = res["locale_applied"] is not None and loc["decimal_point"] == ","
        if res["locale_applied"] is None:
            return ok, f"none of {res['locale_requested']} is available"
        return ok, f"applied {res['locale_applied']!r}, decimal point {loc['decimal_point']!r}"
    if cid == "C08":
        return bool(res["cwd_as_requested"]), "working directory with space and non-ASCII characters"
    if cid == "C09":
        return True, "nested output path with space and non-ASCII characters"
    if cid == "C10":
        inside = res.get("arrow_pools_inside") or {}
        ok = inside.get("cpu_count") == 1 and inside.get("io_thread_count") == 1
        return ok, f"pools inside {inside}, after {res.get('arrow_pools_after')}"
    raise ValueError(cid)


def _child_conditions(variant: T.ParquetVariant, children: list[dict], files: list[dict], inputs: dict) -> list[dict]:
    ref = {f["key"]: f for f in files}
    base = next((c for c in children if c["id"] == "C01"), None)
    base_hash = (base["result"]["context"]["hash"]["hash_of_probe_string"]
                 if base and base["result"] else None)
    conds = []
    for ch in children:
        cid, res = ch["id"], ch["result"]
        details = {"description": ch["description"], "exit_code": ch["exit_code"]}
        if ch["exit_code"] != 0 or res is None:
            details["stderr_tail"] = ch["stderr_tail"]
            conds.append(_cond(cid, "separate_process", FAIL, **details))
            continue
        problems = []
        if not res["same_package"]:
            problems.append("child imported a different budget_adaptation package")
        if not res["sentinel_in_env"]:
            problems.append("child sentinel environment variable missing")
        for k, d in res["inputs"].items():
            if d != inputs[k]:
                problems.append(f"{k}: input digest differs")
        got = res["variants"].get(variant.value, {})
        for k, r in ref.items():
            c = got.get(k)
            if c is None:
                problems.append(f"{k}: missing")
                continue
            if c["deterministic_identity"] != r["deterministic_identity"]:
                problems.append(f"{k}: deterministic identity differs")
            if r["table"] == PROBE_DETERMINISTIC.name and c["sha256"] != r["sha256"]:
                problems.append(f"{k}: file bytes differ")
            if c["decoded"] != r["decoded"]["sha256"]:
                problems.append(f"{k}: decoded content differs")
            if c["leaks"]:
                problems.append(f"{k}: leaks {c['leaks']}")
        if res.get("arrow_pools_after") != res["context"]["arrow_pools"]:
            problems.append("Arrow pools not restored in the child")
        exercised, note = _exercised(cid, res, base_hash)
        details.update({"effective": {"timezone": res["context"]["timezone"], "locale": res["context"]["locale"],
                                      "locale_applied": res["locale_applied"], "hash": res["context"]["hash"],
                                      "arrow_pools_inside": res.get("arrow_pools_inside")},
                        "exercised_note": note, "problems": problems})
        if problems:
            outcome = FAIL
        elif cid == "C01" and not exercised:
            outcome = FAIL
        else:
            outcome = PASS if exercised else NOT_EXERCISED
        conds.append(_cond(cid, "separate_process", outcome, **details))
    return conds


# ------------------------------------------------------------------------------------------ run
class ProbeUsageError(Exception):
    pass


def _inside_git_worktree(path: Path) -> bool:
    return any((p / ".git").exists() for p in [path, *path.parents])


def _check_out_dir(out: Path) -> Path:
    out = Path(out).absolute()
    if out.exists():
        raise ProbeUsageError(f"output folder already exists: {out} (the probe writes into a new folder only)")
    if not out.parent.is_dir():
        raise ProbeUsageError(f"parent folder does not exist: {out.parent}")
    parent = out.parent.resolve()
    if _inside_git_worktree(parent):
        raise ProbeUsageError(f"output folder is inside a Git worktree: {out}")
    if is_onedrive_path(parent):
        raise ProbeUsageError(f"output folder is inside OneDrive: {out}")
    return parent / out.name


def run_probe(out: Path, variants: list[T.ParquetVariant], require_exercised: list[str], log=print) -> tuple[int, dict]:
    if pa.__version__ != EXPECTED_PYARROW:
        raise ProbeUsageError(f"pyarrow {pa.__version__} installed, the probe requires {EXPECTED_PYARROW}")
    out = _check_out_dir(out)
    t_start = time.perf_counter()
    timings, stats = {}, {}
    out.mkdir()
    started = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    scratch_root = Path(tempfile.mkdtemp(prefix="bama-m24-probe-"))
    try:
        t0 = time.perf_counter()
        inputs = {rows: build_inputs(rows, tag="parent") for rows in PROBE_SIZES}
        timings["build_inputs_s"] = time.perf_counter() - t0
        input_digests, input_records = {}, {}
        for rows, by_table in inputs.items():
            for s in PROBE_TABLES:
                rec = input_record(s, by_table[s.name])
                input_records[_file_key(s, rows)] = rec
                input_digests[_file_key(s, rows)] = rec["deterministic"]["sha256"]
        t0 = time.perf_counter()
        rebuilt = {rows: build_inputs(rows, tag="parent-rebuild") for rows in PROBE_SIZES}
        g01_bad = [_file_key(s, rows) for rows, by_table in rebuilt.items() for s in PROBE_TABLES
                   if input_record(s, by_table[s.name])["deterministic"]["sha256"] != input_digests[_file_key(s, rows)]]
        del rebuilt
        timings["rebuild_inputs_s"] = time.perf_counter() - t0
        g01 = _cond("G01", "inputs_rebuilt_identically", FAIL if g01_bad else PASS, mismatched=g01_bad)
        log(f"G01 {g01['outcome']}")

        report_variants = {}
        for v in variants:
            t0 = time.perf_counter()
            res = _run_variant(v, inputs, out, scratch_root / "parent", log, stats)
            res["conditions"].insert(0, g01)
            report_variants[v.value] = res
            timings[f"in_process_{v.value}_s"] = time.perf_counter() - t0
        parent_peak = peak_rss_bytes()
        del inputs

        t0 = time.perf_counter()
        children = _run_children(variants, scratch_root / "children", log, stats)
        timings["children_s"] = time.perf_counter() - t0
        for v in variants:
            report_variants[v.value]["conditions"] += _child_conditions(v, children, report_variants[v.value]["files"],
                                                                        input_digests)
        scratch_left = _tree_bytes(scratch_root)
    finally:
        shutil.rmtree(scratch_root, ignore_errors=True)

    failed, not_exercised, required_missing = {}, {}, {}
    for vname, res in report_variants.items():
        failed[vname] = [c["id"] for c in res["conditions"] if c["outcome"] == FAIL]
        not_exercised[vname] = [c["id"] for c in res["conditions"] if c["outcome"] == NOT_EXERCISED]
        required_missing[vname] = [c for c in require_exercised if c in not_exercised[vname]]
        res["outcome"] = (FAIL if failed[vname] else
                          ("pass_with_not_exercised" if not_exercised[vname] else PASS))
        res["condition_counts"] = {o: sum(1 for c in res["conditions"] if c["outcome"] == o)
                                   for o in (PASS, FAIL, NOT_EXERCISED)}
    child_summary = [{"id": c["id"], "exit_code": c["exit_code"], "wall_seconds": c["wall_seconds"],
                      "child_seconds": c["result"]["seconds"] if c["result"] else None,
                      "peak_rss_bytes": c["result"]["peak_rss_bytes"] if c["result"] else None,
                      "bytes_written": c["result"]["bytes_written"] if c["result"] else None} for c in children]
    timings["total_s"] = time.perf_counter() - t_start
    ok = not any(failed.values()) and not any(required_missing.values())
    report = {
        "schema": REPORT_SCHEMA, "probe_version": PROBE_VERSION, "started_utc": started,
        "platform": {"system": platform.system(), "release": platform.release(), "machine": platform.machine()},
        "git": _git_record(), "pyarrow_build": _pyarrow_build(), "environment": _environment(),
        "process_context": process_context(), "writer": writer_record(),
        "inputs": {"seed": PROBE_SEED, "sizes": list(PROBE_SIZES),
                   "tables": {s.name: {"kind": s.kind.value, "version": s.version,
                                       "columns": [[c.name, c.type.value, c.nullable, c.column_class.value]
                                                   for c in s.columns]} for s in PROBE_TABLES},
                   "digests": input_records},
        "children": [{"id": cid, "description": d, "change": {k: (list(x) if isinstance(x, tuple) else x)
                                                              for k, x in ch.items()}}
                     for cid, (d, ch) in CHILD_CONDITIONS.items()],
        "variants": report_variants,
        "measurements": {"timings_s": timings, "parent_peak_rss_bytes": parent_peak, "children": child_summary,
                         "scratch_folder_max_bytes": stats.get("scratch_folder_max_bytes", 0),
                         "scratch_bytes_left_before_final_cleanup": scratch_left,
                         "reference_bytes": _tree_bytes(out / "reference")},
        "summary": {"selected_variant": None, "variants": {v: report_variants[v]["outcome"] for v in report_variants},
                    "failed": failed, "not_exercised": not_exercised, "require_exercised": require_exercised,
                    "required_but_not_exercised": required_missing, "all_required_passed": ok,
                    "limitations": _limitations(children)},
    }
    write_json_once(out / "report.json", report)
    return (0 if ok else 1), report


def _environment() -> dict:
    from ..utils.environment import experiment_environment
    return experiment_environment()


def _limitations(children: list[dict]) -> list[str]:
    out = []
    for c in children:
        r = c["result"]
        if r and c["id"] in ("C06", "C07") and r["locale_applied"] is None:
            out.append(f"{c['id']}: none of the requested locales {r['locale_requested']} is installed on this system "
                       f"({platform.system()}); the condition is not exercised here")
    return out


# ------------------------------------------------------------------------------------------ compare
def _load_decoded(files_dir: Path, variant: str, key: str, schema: T.TableSchema) -> dict:
    return T.read_table_bytes((files_dir / "reference" / variant / f"{key}.parquet").read_bytes(), schema)


def _float_columns_agree(a: dict, b: dict, spec: T.ColumnSpec) -> tuple[bool, int, int]:
    """A-40 check of one float column; returns (agree, differing bit patterns, disagreeing values)."""
    from ..synthetic.reproducibility import floats_agree
    ma = np.ma.getmaskarray(a[spec.name]) if spec.nullable else np.zeros(len(a[spec.name]), bool)
    mb = np.ma.getmaskarray(b[spec.name]) if spec.nullable else np.zeros(len(b[spec.name]), bool)
    if len(ma) != len(mb) or not np.array_equal(ma, mb):
        return False, -1, -1
    xa = np.ma.getdata(a[spec.name])[~ma]
    xb = np.ma.getdata(b[spec.name])[~mb]
    diff = np.nonzero(xa.view(np.int64) != xb.view(np.int64))[0]
    bad = sum(1 for i in diff.tolist() if not floats_agree(float(xa[i]), float(xb[i])))
    return bad == 0, len(diff), bad


def _first_difference(a: bytes, b: bytes) -> dict:
    n = min(len(a), len(b))
    idx = next((i for i in range(n) if a[i] != b[i]), n)
    footer_start = len(a) - 8 - int.from_bytes(a[-8:-4], "little") if len(a) >= 12 else 0
    return {"offset": idx, "sizes": [len(a), len(b)], "region": "footer" if idx >= footer_start else "column data"}


def verify_reference_files(report: dict, files_dir: Path, label: str) -> tuple[list[str], int]:
    """Check every Parquet file a report refers to against that report (used by ``compare`` with ``--files-*``).

    For each file entry: the recorded path must be ``reference/<variant>/<key>.parquet``; the file must exist; its
    size and SHA-256 must equal the report's; and the facts the report records about those bytes (decoded column
    digests, footer summary, schema fields) must match what the file actually contains. Returns the problems (one per
    affected file and check, naming the file) and the number of files that passed every check.
    """
    problems, verified = [], 0
    for variant, res in sorted(report.get("variants", {}).items()):
        for e in res.get("files", []):
            key = e.get("key")
            where = f"report {label}, {variant}/{key}"
            try:
                schema = _SCHEMAS[e["table"]]
                expected = f"reference/{variant}/{_file_key(schema, e['rows'])}.parquet"
                if key != _file_key(schema, e["rows"]) or e["path"] != expected:
                    problems.append(f"{where}: report refers to {e['path']!r}, expected {expected!r}")
                    continue
                path = Path(files_dir) / expected
                if not path.is_file():
                    problems.append(f"{where}: file missing: {path}")
                    continue
                data = path.read_bytes()
                bad = []
                if len(data) != e["bytes"]:
                    bad.append(f"size {len(data)} bytes, report records {e['bytes']}")
                if sha256(data) != e["sha256"]:
                    bad.append(f"SHA-256 {sha256(data)} differs from the recorded {e['sha256']}")
                if not bad:
                    if table_digest(schema, T.read_table_bytes(data, schema), deterministic_only=True) != e["decoded"]:
                        bad.append("decoded content differs from the report's recorded column digests")
                    if T.footer_summary(data) != e["footer"]:
                        bad.append("footer differs from the report's recorded footer summary")
                    if _schema_fields(data) != e["schema_fields"]:
                        bad.append("schema differs from the report's recorded schema fields")
                if bad:
                    problems.append(f"{where}: {path}: " + "; ".join(bad))
                else:
                    verified += 1
            except (KeyError, TypeError) as ex:
                problems.append(f"{where}: report entry incomplete ({ex!r})")
            except T.TableError as ex:
                problems.append(f"{where}: file is not readable as the recorded table ({ex})")
    return problems, verified


def compare_reports(a: dict, b: dict, files_a: Path | None = None, files_b: Path | None = None) -> dict:
    """Compare two probe reports under A-58 (floats with the A-40 ``floats_agree``).

    If reference folders are given, every file the corresponding report refers to is first verified against that
    report (``verify_reference_files``); any missing or mismatched file makes the comparison invalid.
    """
    problems = []
    for label, r in (("A", a), ("B", b)):
        if r.get("schema") != REPORT_SCHEMA:
            problems.append(f"report {label} has schema {r.get('schema')!r}")
    if not problems:
        if a["probe_version"] != b["probe_version"]:
            problems.append("probe versions differ")
        if a["writer"] != b["writer"]:
            problems.append("writer settings differ")
        if a["pyarrow_build"]["version"] != b["pyarrow_build"]["version"]:
            problems.append("pyarrow versions differ")
        if (a["inputs"]["seed"], a["inputs"]["sizes"], a["inputs"]["tables"]) != (
                b["inputs"]["seed"], b["inputs"]["sizes"], b["inputs"]["tables"]):
            problems.append("input definitions differ")
        da = {k: v["deterministic"] for k, v in a["inputs"]["digests"].items()}
        db = {k: v["deterministic"] for k, v in b["inputs"]["digests"].items()}
        if da != db:
            problems.append("deterministic input digests differ: the inputs are not the same on both platforms")
    files_verified = {}
    if not problems:
        for label, report, folder in (("A", a, files_a), ("B", b, files_b)):
            if folder is not None:
                found, files_verified[label.lower()] = verify_reference_files(report, Path(folder), label)
                problems += found
    result = {"schema": COMPARISON_SCHEMA, "probe_version": PROBE_VERSION,
              "a": {"platform": a.get("platform"), "git": a.get("git"), "started_utc": a.get("started_utc")},
              "b": {"platform": b.get("platform"), "git": b.get("git"), "started_utc": b.get("started_utc")},
              "valid": not problems, "problems": problems, "files_verified": files_verified, "variants": {}}
    if problems:
        result["outcome"] = "invalid"
        return result
    common = [v for v in ("zstd3", "none") if v in a["variants"] and v in b["variants"]]
    for v in common:
        fa = {f["key"]: f for f in a["variants"][v]["files"]}
        fb = {f["key"]: f for f in b["variants"][v]["files"]}
        files, status = [], "equivalent"
        for key in sorted(set(fa) | set(fb)):
            if key not in fa or key not in fb:
                files.append({"key": key, "outcome": "not_equivalent", "problems": ["file missing in one report"]})
                status = "not_equivalent"
                continue
            x, y = fa[key], fb[key]
            schema = _SCHEMAS[x["table"]]
            entry = {"key": key, "byte_identical": x["sha256"] == y["sha256"],
                     "deterministic_identity_equal": x["deterministic_identity"] == y["deterministic_identity"],
                     "problems": [], "columns": {}}
            if x["schema_fields"] != y["schema_fields"]:
                entry["problems"].append("schemas differ")
            if x["footer"]["metadata"] != y["footer"]["metadata"]:
                entry["problems"].append("footer key-value metadata differs")
            if (x["footer"]["num_rows"], x["footer"]["num_row_groups"]) != (y["footer"]["num_rows"],
                                                                             y["footer"]["num_row_groups"]):
                entry["problems"].append("row or row-group counts differ")
            decoded = None
            for spec in schema.deterministic_columns():
                ca, cb = x["decoded"]["columns"][spec.name], y["decoded"]["columns"][spec.name]
                if ca == cb:
                    entry["columns"][spec.name] = "identical"
                elif spec.type is not _F:
                    entry["columns"][spec.name] = "different (discrete: must be identical)"
                    entry["problems"].append(f"{spec.name}: discrete content differs")
                elif files_a is None or files_b is None:
                    entry["columns"][spec.name] = "different bits; A-40 check needs --files-a and --files-b"
                    entry["undetermined"] = True
                else:
                    if decoded is None:
                        decoded = (_load_decoded(files_a, v, key, schema), _load_decoded(files_b, v, key, schema))
                    agree, nbits, nbad = _float_columns_agree(decoded[0], decoded[1], spec)
                    entry["columns"][spec.name] = {"a40_agree": agree, "differing_bit_patterns": nbits,
                                                   "outside_tolerance": nbad}
                    if not agree:
                        entry["problems"].append(f"{spec.name}: floats outside the A-40 tolerance or masks differ")
            if not entry["byte_identical"] and files_a is not None and files_b is not None:
                pa_ = files_a / x["path"]
                pb_ = files_b / y["path"]
                if pa_.exists() and pb_.exists():
                    entry["first_difference"] = _first_difference(pa_.read_bytes(), pb_.read_bytes())
            entry["outcome"] = ("not_equivalent" if entry["problems"] else
                                ("undetermined" if entry.get("undetermined") else "equivalent"))
            if entry["outcome"] == "not_equivalent":
                status = "not_equivalent"
            elif entry["outcome"] == "undetermined" and status == "equivalent":
                status = "undetermined"
            files.append(entry)
        det_files = [f for f in files if f["key"].startswith(PROBE_DETERMINISTIC.name)]
        meas_files = [f for f in files if f["key"].startswith(PROBE_MEASUREMENT.name)]
        result["variants"][v] = {
            "outcome": status, "files": files, "files_compared": len(files),
            "deterministic_tables_byte_identical": [sum(1 for f in det_files if f.get("byte_identical")),
                                                    len(det_files)],
            "measurement_deterministic_identity_equal": [
                sum(1 for f in meas_files if f.get("deterministic_identity_equal")), len(meas_files)],
            "measurement_full_files_byte_identical": [sum(1 for f in meas_files if f.get("byte_identical")),
                                                      len(meas_files)],
            "note": "byte identity is reported, not required (A-58); full measurement files differ by design when "
                    "their measured or provenance values differ",
            "same_platform_outcomes": {"a": a["variants"][v].get("outcome"), "b": b["variants"][v].get("outcome")}}
    result["common_variants"] = common
    result["outcome"] = ("equivalent" if common and all(result["variants"][v]["outcome"] == "equivalent"
                                                         for v in common) else
                         ("not_equivalent" if any(result["variants"][v]["outcome"] == "not_equivalent"
                                                  for v in common) else "undetermined"))
    return result


# ------------------------------------------------------------------------------------------ command line
def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="phase3_determinism_probe",
                                description="Parquet determinism probe (Phase 3 M2.4); no variant is selected.")
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="run the full battery and write DIR/report.json and DIR/reference/")
    r.add_argument("--out", required=True, help="new output folder (outside Git worktrees and OneDrive)")
    r.add_argument("--variant", choices=["zstd3", "none", "both"], default="both")
    r.add_argument("--require-exercised", default="", help="comma-separated condition ids, e.g. C06,C07")
    c = sub.add_parser("compare", help="compare two probe reports (probe tables only; A-58 criteria)")
    c.add_argument("report_a")
    c.add_argument("report_b")
    c.add_argument("--files-a", help="the run folder of report A: every file it refers to is verified against report A "
                                     "(path, size, SHA-256, decoded digests, footer, schema), then used for byte "
                                     "offsets and the A-40 float check")
    c.add_argument("--files-b", help="the run folder of report B (verified the same way against report B)")
    c.add_argument("--out", help="write the comparison as canonical JSON to this new file")
    ch = sub.add_parser("child", help=argparse.SUPPRESS)
    ch.add_argument("spec")
    return p


def _log(msg: str) -> None:
    print(f"[probe {time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "child":
            return _child_main(args.spec)
        if args.command == "run":
            variants = ([T.ParquetVariant.ZSTD3, T.ParquetVariant.NONE] if args.variant == "both"
                        else [T.ParquetVariant(args.variant)])
            required = [x.strip() for x in args.require_exercised.split(",") if x.strip()]
            known = {"G01", *(f"P{i:02d}" for i in range(1, 13)), *CHILD_CONDITIONS}
            unknown = [x for x in required if x not in known]
            if unknown:
                raise ProbeUsageError(f"unknown condition ids {unknown}")
            code, report = run_probe(Path(args.out), variants, required, log=_log)
            s = report["summary"]
            print(f"variants: {s['variants']}")
            print(f"failed: {s['failed']}")
            print(f"not exercised: {s['not_exercised']}")
            print(f"required but not exercised: {s['required_but_not_exercised']}")
            print(f"selected variant: {s['selected_variant']}")
            print(f"report: {Path(args.out) / 'report.json'}")
            print(f"exit code: {code}")
            return code
        if args.command == "compare":
            res = compare_reports(read_json(Path(args.report_a)), read_json(Path(args.report_b)),
                                  Path(args.files_a) if args.files_a else None,
                                  Path(args.files_b) if args.files_b else None)
            if args.out:
                write_json_once(Path(args.out), res)
            print(f"valid: {res['valid']}")
            for problem in res["problems"]:
                print(f"  invalid: {problem}")
            if res["files_verified"]:
                print("reference files verified against their reports: " +
                      ", ".join(f"{k.upper()} {n}" for k, n in sorted(res["files_verified"].items())))
            for v, r in res["variants"].items():
                d, m, f = (r["deterministic_tables_byte_identical"], r["measurement_deterministic_identity_equal"],
                           r["measurement_full_files_byte_identical"])
                print(f"{v}: {r['outcome']}; deterministic tables byte-identical {d[0]}/{d[1]}; measurement "
                      f"deterministic identity equal {m[0]}/{m[1]}; measurement full files byte-identical "
                      f"{f[0]}/{f[1]} (not required)")
            print(f"outcome: {res['outcome']}")
            return 2 if not res["valid"] else (0 if res["outcome"] == "equivalent" else 1)
    except ProbeUsageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except Exception:
        traceback.print_exc()
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
