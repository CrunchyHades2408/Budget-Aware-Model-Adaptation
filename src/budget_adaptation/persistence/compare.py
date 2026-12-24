"""Comparison of two typed tables under the approved reproducibility rules (Phase 3 M2.5a; A-40, A-57, A-58).

``compare_table_files`` compares two Parquet files and ``compare_tables`` two sets of in-memory columns, both against
a ``TableSchema`` the caller expects. The result keeps three questions apart:

* **Outcome** (deterministic columns only): ``equivalent``, ``not_equivalent``, or ``invalid`` when a side is missing,
  unreadable or does not conform to the expected schema, so that nothing can be compared.
* **Identity**: ``deterministic_content_identical`` (every deterministic column bit-identical, masks included; needs no
  Parquet variant) and, for files, ``byte_identical`` (whole file). Both are reported and never decide the outcome.
* **Measurement diagnostics**: differences in measured and provenance columns, in ``diagnostics`` and
  ``measurement_values_differ``. They never affect the outcome or the identity and have no tolerance.

Rules: rows are compared by position. Null masks must be equal, and values under masks are never compared (the mask is
authoritative, A-57). Integers, booleans, strings (by code point) and dates must be equal. Floats that are not
bit-identical must satisfy the A-40 ``floats_agree``, the only tolerance, which is not configurable. Comparing a valid
table with itself is equivalent. The compression variant is irrelevant to the outcome.

``floats_agree`` lives in the frozen Phase 2 package and is imported when first needed, so importing this module does
not load ``synthetic``. This module does not use the M2.4 determinism probe.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Mapping

import numpy as np
import pyarrow as pa

from ..utils.hashing import sha256_bytes
from . import tables as T


class Outcome(str, Enum):
    EQUIVALENT = "equivalent"
    NOT_EQUIVALENT = "not_equivalent"
    INVALID = "invalid"


class ColumnStatus(str, Enum):
    IDENTICAL = "identical"                    # same masks, bit-identical values
    WITHIN_TOLERANCE = "within_tolerance"      # deterministic floats only: differing bits, all accepted by A-40
    DIFFERENT = "different"


@dataclass(frozen=True)
class ColumnComparison:
    """One column. Counts are rows; the ``max_*`` and ``n_outside_tolerance`` fields are None where not applicable."""
    name: str
    type: str
    column_class: str
    status: ColumnStatus
    n_mask_differences: int
    n_values_differing: int                    # non-null on both sides, not bit-identical
    n_outside_tolerance: int | None            # deterministic float columns only
    max_abs_diff: float | None                 # float columns only (inf if the difference overflows)
    max_rel_diff: float | None                 # float columns only
    first_row: int | None                      # first row that breaks a rule, else the first that differs at all

    def to_dict(self) -> dict:
        return {"name": self.name, "type": self.type, "column_class": self.column_class,
                "status": self.status.value, "n_mask_differences": self.n_mask_differences,
                "n_values_differing": self.n_values_differing, "n_outside_tolerance": self.n_outside_tolerance,
                "max_abs_diff": _finite(self.max_abs_diff), "max_rel_diff": _finite(self.max_rel_diff),
                "first_row": self.first_row}


@dataclass(frozen=True)
class TableComparison:
    table: str
    version: int
    kind: str
    outcome: Outcome
    problems: tuple[str, ...] = ()                         # why the outcome is not ``equivalent``
    rows_a: int | None = None
    rows_b: int | None = None
    deterministic_content_identical: bool | None = None    # None if invalid
    measurement_values_differ: bool | None = None          # None if invalid, rows not comparable, or no such columns
    columns: tuple[ColumnComparison, ...] = ()             # deterministic columns: these decide the outcome
    diagnostics: tuple[ColumnComparison, ...] = ()         # measured and provenance columns: reported only
    byte_identical: bool | None = None                     # whole files; None for in-memory tables
    sha256_a: str | None = None
    sha256_b: str | None = None

    def to_dict(self) -> dict:
        """JSON-safe form for ``jsonio`` (an overflowed difference becomes null)."""
        return {"table": self.table, "version": self.version, "kind": self.kind, "outcome": self.outcome.value,
                "problems": list(self.problems), "rows_a": self.rows_a, "rows_b": self.rows_b,
                "deterministic_content_identical": self.deterministic_content_identical,
                "measurement_values_differ": self.measurement_values_differ,
                "columns": [c.to_dict() for c in self.columns],
                "diagnostics": [c.to_dict() for c in self.diagnostics],
                "byte_identical": self.byte_identical, "sha256_a": self.sha256_a, "sha256_b": self.sha256_b}


def _finite(x: float | None) -> float | None:
    return x if x is not None and math.isfinite(x) else None


def _compare_column(spec: T.ColumnSpec, a: np.ndarray, b: np.ndarray) -> ColumnComparison:
    """Compare one validated column of equal length on both sides."""
    judged = spec.column_class is T.ColumnClass.DETERMINISTIC
    is_float = spec.type is T.ColumnType.FLOAT64
    mask_a, mask_b = np.ma.getmaskarray(a), np.ma.getmaskarray(b)
    mask_rows = np.flatnonzero(mask_a != mask_b)
    both = np.flatnonzero(~mask_a & ~mask_b)
    x, y = np.ma.getdata(a)[both], np.ma.getdata(b)[both]
    differs = x.view(np.int64) != y.view(np.int64) if is_float else x != y
    value_rows = both[np.asarray(differs, dtype=bool)]

    failing, outside, max_abs, max_rel = value_rows, None, None, None
    if is_float:
        from ..synthetic.reproducibility import floats_agree             # A-40; deferred, see the module docstring
        max_abs = max_rel = 0.0
        rejected = []
        for row in value_rows.tolist():
            u, v = float(np.ma.getdata(a)[row]), float(np.ma.getdata(b)[row])
            diff, scale = abs(u - v), max(abs(u), abs(v))
            max_abs = max(max_abs, diff)
            max_rel = max(max_rel, diff / scale if scale else 0.0)       # scale 0: -0.0 against +0.0
            if judged and not floats_agree(u, v):
                rejected.append(row)
        if judged:
            failing, outside = np.array(rejected, dtype=np.int64), len(rejected)

    broken = np.concatenate([mask_rows, failing])
    shown = broken if len(broken) else value_rows
    status = (ColumnStatus.DIFFERENT if len(broken) else
              ColumnStatus.WITHIN_TOLERANCE if len(value_rows) else ColumnStatus.IDENTICAL)
    return ColumnComparison(spec.name, spec.type.value, spec.column_class.value, status, len(mask_rows),
                            len(value_rows), outside, max_abs, max_rel, int(shown.min()) if len(shown) else None)


def _describe(c: ColumnComparison) -> str:
    parts = []
    if c.n_mask_differences:
        parts.append(f"{c.n_mask_differences} null positions differ")
    if c.n_outside_tolerance:
        parts.append(f"{c.n_outside_tolerance} values outside the A-40 tolerance")
    elif c.n_outside_tolerance is None and c.n_values_differing:
        parts.append(f"{c.n_values_differing} values differ")
    return f"column {c.name}: {', '.join(parts)} (first at row {c.first_row})"


def _check_schema(schema: T.TableSchema) -> None:
    if not isinstance(schema, T.TableSchema):
        raise T.TableError("schema must be a TableSchema")


def compare_tables(schema: T.TableSchema, a: T.Columns, b: T.Columns) -> TableComparison:
    """Compare two sets of columns against ``schema``; a side that does not conform makes the result ``invalid``."""
    _check_schema(schema)
    rows: list[int | None] = []
    problems = []
    for side, columns in (("A", a), ("B", b)):
        try:
            if not isinstance(columns, Mapping):
                raise T.TableError(f"columns must be a mapping, got {type(columns).__name__}")
            rows.append(T.validate_columns(schema, columns))
        except T.TableError as e:
            rows.append(None)
            problems.append(f"{side}: {e}")
    base = TableComparison(schema.name, schema.version, schema.kind.value, Outcome.INVALID, tuple(problems), *rows)
    if problems:
        return base
    if rows[0] != rows[1]:
        return replace(base, outcome=Outcome.NOT_EQUIVALENT, deterministic_content_identical=False,
                       problems=(f"row counts differ: A has {rows[0]}, B has {rows[1]}",))
    results = [_compare_column(s, a[s.name], b[s.name]) for s in schema.columns]
    judged = tuple(c for c in results if c.column_class == T.ColumnClass.DETERMINISTIC.value)
    diagnostics = tuple(c for c in results if c.column_class != T.ColumnClass.DETERMINISTIC.value)
    problems = tuple(_describe(c) for c in judged if c.status is ColumnStatus.DIFFERENT)
    return replace(base, outcome=Outcome.NOT_EQUIVALENT if problems else Outcome.EQUIVALENT, problems=problems,
                   deterministic_content_identical=all(c.status is ColumnStatus.IDENTICAL for c in judged),
                   measurement_values_differ=(any(c.status is not ColumnStatus.IDENTICAL for c in diagnostics)
                                              if diagnostics else None),
                   columns=judged, diagnostics=diagnostics)


def _load(schema: T.TableSchema, path: str | Path, side: str) -> tuple[bytes | None, dict | None, str | None]:
    """(file bytes, decoded columns, problem)."""
    try:
        data = Path(path).read_bytes()
    except FileNotFoundError:
        return None, None, f"{side}: file missing: {path}"
    except OSError as e:
        return None, None, f"{side}: file cannot be read: {e}"
    try:
        return data, T.read_table_bytes(data, schema), None
    except (T.TableError, pa.ArrowException, OSError, UnicodeDecodeError) as e:    # damaged pages raise Arrow errors
        return data, None, f"{side}: not a valid {schema.name} table: {path}: {e}"


def compare_table_files(schema: T.TableSchema, path_a: str | Path, path_b: str | Path) -> TableComparison:
    """Compare two table files against ``schema``. Both are always read and validated, also when byte-identical."""
    _check_schema(schema)
    data_a, columns_a, problem_a = _load(schema, path_a, "A")
    data_b, columns_b, problem_b = _load(schema, path_b, "B")
    problems = tuple(p for p in (problem_a, problem_b) if p)
    if problems:
        result = TableComparison(schema.name, schema.version, schema.kind.value, Outcome.INVALID, problems)
    else:
        result = compare_tables(schema, columns_a, columns_b)
    return replace(result, byte_identical=None if data_a is None or data_b is None else data_a == data_b,
                   sha256_a=None if data_a is None else sha256_bytes(data_a),
                   sha256_b=None if data_b is None else sha256_bytes(data_b))
