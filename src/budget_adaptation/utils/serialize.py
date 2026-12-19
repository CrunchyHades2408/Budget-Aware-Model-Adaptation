"""Deterministic text serialisation shared by Phase 2 outputs (synthetic streams, feedback records)."""
from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

import numpy as np


def fmt_value(x) -> str:
    """CSV field: shortest round-trip repr for floats, empty for NaN/None, 1/0 for booleans."""
    if x is None:
        return ""
    if isinstance(x, (bool, np.bool_)):
        return "1" if x else "0"
    if isinstance(x, (int, np.integer)):
        return str(int(x))
    if isinstance(x, (float, np.floating)):
        f = float(x)
        return "" if math.isnan(f) else repr(f)
    s = str(x)
    if any(ch in s for ch in ",\"\n\r"):
        raise ValueError(f"field {s!r} would need CSV quoting; not allowed in deterministic outputs")
    return s


def csv_bytes_from_rows(columns: Sequence[str], rows: Iterable[Sequence]) -> bytes:
    """Header + rows, LF line endings, UTF-8."""
    lines = [",".join(columns)]
    for row in rows:
        if len(row) != len(columns):
            raise ValueError("row length does not match the columns")
        lines.append(",".join(fmt_value(v) for v in row))
    return ("\n".join(lines) + "\n").encode("utf-8")
