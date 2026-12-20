"""Deterministic serialisation of synthetic streams (Phase 2 output format; DATA_SCHEMA §6).

Files written for one stream, in ``<output dir>/<stream_id>/`` (write-once, never overwritten):

* ``stream.csv``          observable values (``STREAM_COLUMNS``)                       deterministic
* ``ground_truth.csv``    per-session truth incl. oracle mean (``TRUTH_COLUMNS``)       deterministic
* ``ground_truth.json``   seed, version, full config + SHA-256, drift metadata          deterministic
* ``provenance.json``     creation time, environment, git state, numerical environment (A-40), SHA-256 of the three
                          files above  (not deterministic)

Deterministic files: stable column order, floats written with Python's shortest round-trip repr (reading the CSV
back gives the identical float64 values), JSON with sorted keys, UTF-8, LF line endings, no timestamps.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

from ..utils.env import capture_environment
from ..utils.hashing import sha256_bytes
from ..utils.io import write_once_bytes
from ..utils.paths import repo_root
from ..utils.serialize import csv_bytes_from_rows
from .generator import STREAM_COLUMNS, TRUTH_COLUMNS, SyntheticStream

DETERMINISTIC_FILES = ("stream.csv", "ground_truth.csv", "ground_truth.json")
# pandas >= 3 parses floats round-trip exactly by default (and deprecates float_precision); pandas 2 needs the option
_READ_KW = {} if int(pd.__version__.split(".")[0]) >= 3 else {"float_precision": "round_trip"}


def csv_bytes(df: pd.DataFrame, columns: list[str]) -> bytes:
    """CSV with the given column order, shortest round-trip floats, empty field for NaN, LF line endings."""
    if list(df.columns) != columns:
        raise ValueError(f"unexpected columns {list(df.columns)}")
    return csv_bytes_from_rows(columns, zip(*[df[c].tolist() for c in columns]))


def json_bytes(obj) -> bytes:
    """Sorted keys, indent 1, ASCII-safe, LF; NaN/Infinity are rejected (they are not valid JSON)."""
    return (json.dumps(obj, sort_keys=True, indent=1, ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")


def serialise(s: SyntheticStream) -> dict[str, bytes]:
    meta = dict(s.meta)
    return {"stream.csv": csv_bytes(s.stream, STREAM_COLUMNS),
            "ground_truth.csv": csv_bytes(s.ground_truth, TRUTH_COLUMNS),
            "ground_truth.json": json_bytes(_jsonable(meta))}


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        if math.isinf(f):
            return "inf" if f > 0 else "-inf"
        return f
    if isinstance(obj, np.bool_):
        return bool(obj)
    return obj


def output_dir(path: str | Path) -> Path:
    p = Path(path)
    return p if p.is_absolute() else repo_root() / p


def write_stream(s: SyntheticStream, out_dir: str | Path) -> Path:
    """Write the stream's files into ``out_dir/<stream_id>/``. Refuses to overwrite an existing stream."""
    d = output_dir(out_dir) / s.stream_id
    if d.exists():
        raise FileExistsError(f"stream directory already exists (write-once): {d}")
    from .reproducibility import numerical_environment      # local import: reproducibility imports this module
    files = serialise(s)
    for name, data in files.items():
        write_once_bytes(d / name, data)
    prov = {"stream_id": s.stream_id, "generator_version": s.meta["generator_version"],
            "files_sha256": {k: sha256_bytes(v) for k, v in files.items()},
            "environment": capture_environment(repo_root()),
            "numerical_environment": numerical_environment(),     # A-40: OS, Python, numerical-library versions
            "note": "provenance.json holds the creation time and environment; it is the only non-deterministic file"}
    write_once_bytes(d / "provenance.json", json_bytes(_jsonable(prov)))
    return d


def read_stream_csv(path: str | Path) -> pd.DataFrame:
    """Read ``stream.csv`` (observable values only; never reads ground truth). Floats round-trip exactly
    (checked by tests/unit/test_synthetic_io_cli.py)."""
    df = pd.read_csv(path, dtype={"segment": str}, **_READ_KW)
    if list(df.columns) != STREAM_COLUMNS:
        raise ValueError("not a synthetic stream.csv")
    return df


def read_ground_truth_csv(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype={"segment": str, "regime": str}, **_READ_KW)
    if list(df.columns) != TRUTH_COLUMNS:
        raise ValueError("not a synthetic ground_truth.csv")
    return df
