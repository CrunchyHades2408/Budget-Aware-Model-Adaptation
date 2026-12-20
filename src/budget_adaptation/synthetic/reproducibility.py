"""Cross-platform reproducibility policy for synthetic streams (A-40, from P-41 option a).

Policy:

1. **Same platform:** the same configuration, seed and generator version give byte-identical deterministic files
   (``stream.csv``, ``ground_truth.csv``, ``ground_truth.json``).
2. **Across platforms** (e.g. Windows and Linux): every discrete element must be identical, and every floating-point
   value must agree within ``REL_TOL`` relative or ``ABS_TOL`` absolute:
   ``|x - y| <= max(ABS_TOL, REL_TOL * max(|x|, |y|))``; missing values must be missing in both. Discrete means
   integers, strings, booleans and the structure of the JSON metadata (keys, list lengths), so session numbers,
   segments, regime labels, volumes, shock flags, change points, events, transitions, configuration and its hashes
   must match exactly.
3. Values are stored at full precision (shortest round-trip floats); nothing is rounded to force byte identity.
4. Every generated stream and every experiment run records its numerical environment
   (:func:`numerical_environment`: OS, Python, NumPy, SciPy, pandas and related versions).

Observed on 2026-12-20 between Windows and Linux (exact parsing): identical random draws and discrete ground truth;
derived floats differ by at most 6.9e-18 absolute in returns, 3.5e-18 absolute in the oracle mean and 5.4e-16
relative in prices (PHASE_2_IMPLEMENTATION_REPORT §14), well inside the tolerances.
"""
from __future__ import annotations

import csv
import importlib.metadata as md
import json
import math
import platform
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..utils.hashing import sha256_file
from .generator import STREAM_COLUMNS, TRUTH_COLUMNS
from .io import DETERMINISTIC_FILES

REL_TOL = 1e-12
ABS_TOL = 1e-15
NUMERICAL_PACKAGES = ("numpy", "scipy", "pandas", "pydantic", "pyyaml")
_CSV_COLUMNS = {"stream.csv": STREAM_COLUMNS, "ground_truth.csv": TRUTH_COLUMNS}
_DISCRETE_CSV = {"session", "segment", "regime", "volume", "shock_flag"}


def numerical_environment() -> dict:
    """OS, Python and numerical-library versions that can affect floating-point results (A-40, item 4)."""
    versions = {}
    for name in NUMERICAL_PACKAGES:
        try:
            versions[name] = md.version(name)
        except md.PackageNotFoundError:
            versions[name] = None
    try:
        blas = np.__config__.CONFIG["Build Dependencies"]["blas"]
        blas_info = {"name": blas.get("name"), "version": blas.get("version")}
    except (AttributeError, KeyError, TypeError):
        blas_info = None
    return {"os": platform.system(), "os_release": platform.release(), "os_version": platform.version(),
            "platform": platform.platform(), "machine": platform.machine(), "byteorder": sys.byteorder,
            "python": sys.version.split()[0], "python_implementation": platform.python_implementation(),
            "python_compiler": platform.python_compiler(), "packages": versions, "numpy_blas": blas_info}


def floats_agree(x: float, y: float, rel_tol: float = REL_TOL, abs_tol: float = ABS_TOL) -> bool:
    """The A-40 numeric criterion for one pair of values (NaN agrees only with NaN)."""
    if math.isnan(x) or math.isnan(y):
        return math.isnan(x) and math.isnan(y)
    return abs(x - y) <= max(abs_tol, rel_tol * max(abs(x), abs(y)))


@dataclass
class FileComparison:
    name: str
    byte_identical: bool
    problems: list[str] = field(default_factory=list)
    max_abs_diff: float = 0.0
    max_rel_diff: float = 0.0
    n_values_differing: int = 0
    max_ulps: int = 0

    @property
    def equivalent(self) -> bool:
        return not self.problems


@dataclass
class StreamComparison:
    stream: str
    files: list[FileComparison]

    @property
    def byte_identical(self) -> bool:
        return all(f.byte_identical for f in self.files)

    @property
    def equivalent(self) -> bool:
        return all(f.equivalent for f in self.files)


def _ulps(x: float, y: float) -> int:
    """Distance in units in the last place between two finite doubles of the same sign class."""
    ix, iy = (struct.unpack("<q", struct.pack("<d", v))[0] for v in (x, y))
    ix = ix if ix >= 0 else -(ix & 0x7FFFFFFFFFFFFFFF)
    iy = iy if iy >= 0 else -(iy & 0x7FFFFFFFFFFFFFFF)
    return abs(ix - iy)


def _read_rows(path: Path) -> list[list[str]]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.reader(fh))


def _compare_csv(name: str, a: Path, b: Path, rel_tol: float, abs_tol: float) -> FileComparison:
    """Field-by-field comparison. Floats are parsed with Python's float(), which is exact for the shortest
    round-trip repr the writer uses, so the verdict does not depend on the pandas version."""
    res = FileComparison(name, sha256_file(a) == sha256_file(b))
    if res.byte_identical:
        return res
    ra, rb = _read_rows(a), _read_rows(b)
    expected = _CSV_COLUMNS[name]
    if not ra or not rb or ra[0] != expected or rb[0] != expected:
        res.problems.append("column names or order differ from the schema")
        return res
    if len(ra) != len(rb):
        res.problems.append(f"row counts differ ({len(ra) - 1} vs {len(rb) - 1})")
        return res
    bad_cols: dict[str, int] = {}
    for row_a, row_b in zip(ra[1:], rb[1:]):
        if len(row_a) != len(expected) or len(row_b) != len(expected):
            res.problems.append("a row has the wrong number of fields")
            return res
        for c, sa, sb in zip(expected, row_a, row_b):
            if sa == sb:
                continue
            if c in _DISCRETE_CSV or sa == "" or sb == "":
                bad_cols[c] = bad_cols.get(c, 0) + 1          # discrete value or missing-value pattern differs
                continue
            try:
                x, y = float(sa), float(sb)
            except ValueError:
                bad_cols[c] = bad_cols.get(c, 0) + 1
                continue
            d = abs(x - y)
            res.n_values_differing += 1
            res.max_abs_diff = max(res.max_abs_diff, d)
            res.max_rel_diff = max(res.max_rel_diff, d / max(abs(x), abs(y)))
            res.max_ulps = max(res.max_ulps, _ulps(x, y))
            if not floats_agree(x, y, rel_tol, abs_tol):
                bad_cols[c] = bad_cols.get(c, 0) + 1
    for c, n in bad_cols.items():
        kind = "discrete or missing-value pattern" if c in _DISCRETE_CSV else "values outside tolerance or not numeric"
        res.problems.append(f"column {c!r}: {n} rows differ ({kind})")
    return res


def _walk(a, b, path: str, res: FileComparison, rel_tol: float, abs_tol: float) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            res.problems.append(f"{path or '<root>'}: keys differ ({sorted(set(a) ^ set(b))})")
            return
        for k in sorted(a):
            _walk(a[k], b[k], f"{path}.{k}" if path else k, res, rel_tol, abs_tol)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            res.problems.append(f"{path}: list lengths differ ({len(a)} vs {len(b)})")
            return
        for i, (x, y) in enumerate(zip(a, b)):
            _walk(x, y, f"{path}[{i}]", res, rel_tol, abs_tol)
    elif isinstance(a, float) and isinstance(b, float):
        if a != b:
            res.n_values_differing += 1
            d = abs(a - b)
            res.max_abs_diff = max(res.max_abs_diff, d)
            res.max_rel_diff = max(res.max_rel_diff, d / max(abs(a), abs(b)))
            res.max_ulps = max(res.max_ulps, _ulps(a, b))
            if not floats_agree(a, b, rel_tol, abs_tol):
                res.problems.append(f"{path}: {a!r} vs {b!r} outside tolerance")
    elif type(a) is not type(b) or a != b:
        res.problems.append(f"{path}: {a!r} vs {b!r} (discrete value differs)")


def _compare_json(a: Path, b: Path, rel_tol: float, abs_tol: float) -> FileComparison:
    res = FileComparison("ground_truth.json", sha256_file(a) == sha256_file(b))
    if not res.byte_identical:
        _walk(json.loads(a.read_text(encoding="utf-8")), json.loads(b.read_text(encoding="utf-8")), "", res,
              rel_tol, abs_tol)
    return res


def compare_stream(a: str | Path, b: str | Path, rel_tol: float = REL_TOL, abs_tol: float = ABS_TOL) -> StreamComparison:
    """Compare two directories of one stream (each holding the three deterministic files) under A-40."""
    a, b = Path(a), Path(b)
    files = []
    for name in DETERMINISTIC_FILES:
        fa, fb = a / name, b / name
        if not fa.is_file() or not fb.is_file():
            files.append(FileComparison(name, False, [f"{name} missing in {'first' if not fa.is_file() else 'second'}"]))
        elif name.endswith(".json"):
            files.append(_compare_json(fa, fb, rel_tol, abs_tol))
        else:
            files.append(_compare_csv(name, fa, fb, rel_tol, abs_tol))
    return StreamComparison(a.name, files)


def compare_runs(a: str | Path, b: str | Path, rel_tol: float = REL_TOL,
                 abs_tol: float = ABS_TOL) -> tuple[list[StreamComparison], list[str]]:
    """Compare two output folders stream by stream (matched by stream_id). Returns the comparisons and the stream
    ids present in only one folder (any such id makes the runs non-equivalent)."""
    a, b = Path(a), Path(b)
    sa = {p.name for p in a.iterdir() if p.is_dir()}
    sb = {p.name for p in b.iterdir() if p.is_dir()}
    only = sorted(sa ^ sb)
    return [compare_stream(a / s, b / s, rel_tol, abs_tol) for s in sorted(sa & sb)], only
