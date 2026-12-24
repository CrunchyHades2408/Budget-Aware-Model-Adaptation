"""Validation-stage streams for one stock or one synthetic series (Phase 3 M3a; A-21, A-48, A-50, A-51).

A ``StreamData`` covers sessions ``[0, stage_end)``: warm-up, initial pool and validation. ``stage_start`` is the first
validation session and ``stage_end`` is one past the last one. Both come from the stream's own metadata.

Labels are stored by *origin* t (the target is the return of session t + 1), as in Phase 1. The last validation origin
targets a final-test session, so its label is withheld: ``LabelStore`` has no slot for it at all.

Real streams (``load_real_streams``):

* Integrity: the raw bytes of ``features.csv`` and ``partitions.json`` are hashed and compared with the manifest.
* Content: the number of permitted rows is computed from ``partitions.json``. Exactly that many lines are requested
  from the file, so no field of a test row is decoded, split or parsed. Lines are read as bytes and handled one by
  one; file buffering may hold later bytes, which are never looked at.
* In the last validation session only the date, symbol, partition and 18 features are read; the rest of the line is
  dropped unsplit.

Synthetic streams (``synthetic_stream``) come from an in-memory Phase 2 stream, cut at ``stage_end`` by position before
any column is read. Ground truth is never read. Phase 2's CSV reader parses whole files, so it is not used here.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

import numpy as np

from ..features.core import FEATURES
from ..synthetic.features import core18_frame
from ..synthetic.generator import SyntheticStream
from ..utils.hashing import sha256_bytes

WARMUP, INITIAL_POOL, VALIDATION = "warmup", "initial_pool", "validation"
STAGE_ORDER = (WARMUP, INITIAL_POOL, VALIDATION)            # the final-test partition is never part of a stream

# Approved boundaries (A-21), as recorded in the ``config`` block of partitions.json.
APPROVED_PARTITIONS = {"warmup_sessions": 30, "initial_pool_end": "2018-12-31", "validation_start": "2019-01-01",
                       "validation_end": "2021-12-31", "test_start": "2022-01-01"}
SYNTHETIC_TEST_SEEDS = range(2000, 2030)                    # A-39; never used in Phase 3 (A-50)

_KEYS = ["date", "symbol", "partition"]
_TAIL = ["target", "target_date", "target_status", "origin_ok", "exclusion_reason"]
_HEADER = _KEYS + list(FEATURES) + _TAIL
_N_HEAD = len(_KEYS) + len(FEATURES)


class StreamError(ValueError):
    """The input does not match the approved stream layout, or an integrity check failed."""


class LabelAccessError(RuntimeError):
    """A label at or beyond the withheld boundary was requested."""


class LabelStore:
    """Private labels by origin, for origins ``[0, stage_end - 1)``. The withheld origin has no slot."""

    def __init__(self, y: np.ndarray, label_ok: np.ndarray):
        self._y, self._ok = _frozen(y, np.float64), _frozen(label_ok, np.bool_)
        if self._y.ndim != 1 or self._y.shape != self._ok.shape:
            raise StreamError("labels and label_ok must be one-dimensional and of equal length")
        if not np.isfinite(self._y[self._ok]).all():
            raise StreamError("label_ok is set for an origin without a finite label")

    def __len__(self) -> int:
        return len(self._y)

    def _check(self, origin: int) -> None:
        if not 0 <= origin < len(self._y):
            raise LabelAccessError(f"origin {origin} has no stored label (stored origins: 0..{len(self._y) - 1})")

    def ok(self, origin: int) -> bool:
        self._check(origin)
        return bool(self._ok[origin])

    def value(self, origin: int) -> float:
        self._check(origin)
        if not self._ok[origin]:
            raise LabelAccessError(f"origin {origin} has no valid label")
        return float(self._y[origin])


@dataclass(frozen=True, eq=False)
class StreamData:
    """One validation-stage stream. Labels are reachable only through ``LabelGate``."""
    stream_id: str
    data_kind: str                                          # "real" or "synthetic"
    stage_start: int                                        # first validation session
    stage_end: int                                          # one past the last validation session
    source_sha256: str                                      # features.csv, or the synthetic configuration
    partitions: tuple[str, ...] = field(repr=False)         # one per session
    session_dates: tuple[dt.date, ...] | None = field(repr=False)       # None for synthetic streams
    forecastable: np.ndarray = field(repr=False)            # validation origin with all 18 features (A-51)
    _X: np.ndarray = field(repr=False)
    _labels: LabelStore = field(repr=False)


def _frozen(a, dtype) -> np.ndarray:
    out = np.array(a, dtype=dtype)                          # always a copy
    out.flags.writeable = False
    return out


def _build_stream(*, stream_id: str, data_kind: str, counts: Sequence[int], X: np.ndarray, y: np.ndarray,
                  session_dates: tuple[dt.date, ...] | None, source_sha256: str) -> StreamData:
    """Assemble a stream. ``counts`` = sessions per ``STAGE_ORDER``; ``y`` has one entry fewer than the sessions."""
    n = sum(counts)
    start = counts[0] + counts[1]
    if min(counts) < 1:
        raise StreamError(f"every partition needs at least one session, got {tuple(counts)}")
    if X.shape != (n, len(FEATURES)) or y.shape != (n - 1,):
        raise StreamError(f"unexpected shapes: features {X.shape}, labels {y.shape}, sessions {n}")
    if np.isinf(X).any() or np.isinf(y).any():
        raise StreamError("infinite feature or label")
    partitions = tuple(p for p, c in zip(STAGE_ORDER, counts) for _ in range(c))
    complete = ~np.isnan(X).any(axis=1)
    index = np.arange(n)
    # Phase 1 definition of origin_ok: not warm-up, all 18 features defined, target defined.
    label_ok = (index[:-1] >= counts[0]) & complete[:-1] & ~np.isnan(y)
    return StreamData(stream_id=stream_id, data_kind=data_kind, stage_start=start, stage_end=n, partitions=partitions,
                      session_dates=session_dates, source_sha256=source_sha256,
                      forecastable=_frozen(complete & (index >= start), np.bool_), _X=_frozen(X, np.float64),
                      _labels=LabelStore(y, label_ok))


# ---------------------------------------------------------------------------------------------- real streams
def _read_line(fh: BinaryIO) -> bytes:
    """The only place that requests content lines of ``features.csv``."""
    return fh.readline()


def _parse_text(raw: bytes) -> str:
    try:
        return raw.decode("ascii")
    except UnicodeDecodeError as e:
        raise StreamError(f"non-ASCII field {raw!r}") from e


def _parse_float(raw: bytes) -> float:
    """Exact float64 of one field; an empty field is NaN (missing)."""
    if raw == b"":
        return math.nan
    try:
        v = float(_parse_text(raw))
    except ValueError as e:
        raise StreamError(f"not a number: {raw!r}") from e
    if not math.isfinite(v):
        raise StreamError(f"not a finite number: {raw!r}")
    return v


def _parse_bool(raw: bytes) -> bool:
    if raw not in (b"True", b"False"):
        raise StreamError(f"not a boolean: {raw!r}")
    return raw == b"True"


def _parse_date(raw: bytes) -> dt.date:
    try:
        return dt.date.fromisoformat(_parse_text(raw))
    except ValueError as e:
        raise StreamError(f"not a date: {raw!r}") from e


@dataclass(frozen=True)
class _Layout:
    counts: tuple[int, int, int]                            # sessions per STAGE_ORDER
    first: tuple[dt.date, ...]
    last: tuple[dt.date, ...]


def _stage_layout(partitions: dict) -> _Layout:
    """Permitted sessions from partitions.json, checked against A-21. The test block of the summary is not used."""
    if partitions.get("config") != APPROVED_PARTITIONS:
        raise StreamError("partitions.json does not have the approved A-21 boundaries")
    blocks = [partitions["summary"][p] for p in STAGE_ORDER]
    counts = tuple(b["sessions"] for b in blocks)
    if any(type(c) is not int or c < 1 for c in counts):
        raise StreamError(f"invalid session counts {counts}")
    first = tuple(dt.date.fromisoformat(b["first"]) for b in blocks)
    last = tuple(dt.date.fromisoformat(b["last"]) for b in blocks)
    bound = {k: dt.date.fromisoformat(v) for k, v in APPROVED_PARTITIONS.items() if k != "warmup_sessions"}
    if not (counts[0] == APPROVED_PARTITIONS["warmup_sessions"]
            and first[0] <= last[0] < first[1] <= last[1] <= bound["initial_pool_end"]
            and bound["validation_start"] <= first[2] <= last[2] <= bound["validation_end"]):
        raise StreamError("partitions.json summary contradicts the approved boundaries")
    return _Layout(counts, first, last)


def load_real_streams(build_dir: str | Path, symbols: Sequence[str]) -> dict[str, StreamData]:
    """Load the validation-stage streams of every stock of a Phase 1 build. ``symbols`` is the full stock universe of
    the build, because the number of permitted rows is sessions x stocks."""
    build, symbols = Path(build_dir), list(symbols)
    if not symbols or len(set(symbols)) != len(symbols):
        raise StreamError("symbols must be a non-empty list without duplicates")
    files = json.loads((build / "build_manifest.json").read_bytes())["files"]
    raw_partitions = (build / "partitions.json").read_bytes()
    if sha256_bytes(raw_partitions) != files["partitions.json"]:
        raise StreamError("partitions.json does not match the build manifest")
    layout = _stage_layout(json.loads(raw_partitions))
    with (build / "features.csv").open("rb") as fh:
        digest = hashlib.file_digest(fh, "sha256").hexdigest()          # integrity only: bytes, no content
        if digest != files["features.csv"]:
            raise StreamError("features.csv does not match the build manifest")
        fh.seek(0)
        dates, X, y = _read_permitted(fh, layout, symbols)
    return {s: _build_stream(stream_id=f"real_{s}", data_kind="real", counts=layout.counts, X=X[s], y=y[s],
                             session_dates=dates, source_sha256=digest) for s in symbols}


def _read_permitted(fh: BinaryIO, layout: _Layout, symbols: list[str]):
    """Read the header and exactly sessions x stocks lines, checking every session before the next is requested."""
    if _parse_text(_read_line(fh).rstrip(b"\r\n")).split(",") != _HEADER:
        raise StreamError("features.csv does not have the documented columns")
    n = sum(layout.counts)
    partitions = [p for p, c in zip(STAGE_ORDER, layout.counts) for _ in range(c)]
    firsts = {sum(layout.counts[:k]): d for k, d in enumerate(layout.first)}
    lasts = {sum(layout.counts[:k + 1]) - 1: d for k, d in enumerate(layout.last)}
    X = {s: np.full((n, len(FEATURES)), np.nan) for s in symbols}
    y = {s: np.full(n - 1, np.nan) for s in symbols}
    dates: list[dt.date] = []
    for t in range(n):
        withheld = t == n - 1                               # by position: decided before the line is read
        seen: set[str] = set()
        for _ in symbols:
            head, tail = _split_row(_read_line(fh), withheld)
            day, symbol, partition = _parse_date(head[0]), _parse_text(head[1]), _parse_text(head[2])
            if not seen:
                if dates and day <= dates[-1]:
                    raise StreamError(f"dates are not increasing at {day}")
                if day != firsts.get(t, day) or day != lasts.get(t, day) or day >= layout.last[-1] and not withheld:
                    raise StreamError(f"session {t} ({day}) contradicts partitions.json")
                dates.append(day)
            if day != dates[-1] or symbol not in X or symbol in seen:
                raise StreamError(f"session {t} ({dates[-1]}) does not have exactly one row per stock")
            if partition != partitions[t]:
                raise StreamError(f"{day} {symbol}: partition {partition!r}, expected {partitions[t]!r}")
            seen.add(symbol)
            X[symbol][t] = [_parse_float(v) for v in head[len(_KEYS):]]
            if tail is not None:
                y[symbol][t] = _parse_float(tail[0])
                ok = t >= layout.counts[0] and not np.isnan(X[symbol][t]).any() and not np.isnan(y[symbol][t])
                if _parse_bool(tail[3]) != ok:
                    raise StreamError(f"{day} {symbol}: origin_ok contradicts the features and target")
    return tuple(dates), X, y


def _split_row(raw: bytes, withheld: bool) -> tuple[list[bytes], list[bytes] | None]:
    """Key and feature fields, and the label fields unless the row is withheld (then they are dropped unsplit)."""
    parts = raw.rstrip(b"\r\n").split(b",", _N_HEAD)
    head = parts[:_N_HEAD]
    if len(head) != _N_HEAD:
        raise StreamError("incomplete row in features.csv")
    if withheld:
        return head, None
    tail = parts[_N_HEAD].split(b",") if len(parts) > _N_HEAD else []
    if len(tail) != len(_TAIL):
        raise StreamError("unexpected number of fields in features.csv")
    return head, tail


# ---------------------------------------------------------------------------------------------- synthetic streams
def synthetic_stream(stream: SyntheticStream) -> StreamData:
    """Validation-stage stream of an in-memory Phase 2 stream; sessions at or beyond ``stage_end`` are never read."""
    meta = stream.meta
    if meta["seed"] in SYNTHETIC_TEST_SEEDS:
        raise StreamError(f"seed {meta['seed']} is a synthetic test seed (A-39, A-50)")
    bounds = [tuple(meta["segments"][p]) for p in STAGE_ORDER]
    if bounds[0][0] != 0 or any(a[1] != b[0] for a, b in zip(bounds, bounds[1:])):
        raise StreamError(f"segments are not contiguous: {bounds}")
    counts = [b - a for a, b in bounds]
    n = bounds[-1][1]
    cut = stream.stream.iloc[:n].copy()                     # by position, before any column is read
    expected = [p for p, c in zip(STAGE_ORDER, counts) for _ in range(c)]
    if cut["session"].tolist() != list(range(n)) or cut["segment"].tolist() != expected:
        raise StreamError("sessions or segment labels contradict the stream metadata")
    frame = core18_frame(cut)
    return _build_stream(stream_id=stream.stream_id, data_kind="synthetic", counts=counts,
                         X=frame[FEATURES].to_numpy(np.float64), y=frame["target"].to_numpy(np.float64)[:-1],
                         session_dates=None, source_sha256=meta["config_sha256"])
