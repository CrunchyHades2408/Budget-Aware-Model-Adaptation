"""Canonical JSON for Phase 3 manifests, configurations and metrics (A-47; Phase 3 M2.3).

Canonical form: keys sorted at every level, indentation of one space, ASCII escaping (``ensure_ascii``), UTF-8
bytes, LF line endings and exactly one trailing newline. Only exact JSON-native Python types are accepted:
``dict`` with ``str`` keys, ``list``, ``str``, ``int``, finite ``float``, ``bool`` and ``None``. Everything else
(tuples, sets, bytes, dates, NumPy scalars and arrays, NaN, +inf, -inf, subclasses) is rejected with an error that
names the offending path, e.g. ``$.cost.charged_s``. Callers convert values explicitly; an unlimited budget, for
example, is written as ``null`` plus a flag, never as ``Infinity``.

``read_json`` is strict: it rejects duplicate keys and the non-standard tokens ``NaN``, ``Infinity`` and
``-Infinity``. The Phase 1 writer ``utils.io.write_once_json`` is unchanged and is not canonical.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from ..utils.io import write_once_bytes

JSON_INDENT = 1


class JsonValueError(ValueError):
    """A value that cannot be written as canonical JSON, or JSON text that the strict reader refuses."""


def _check(obj: object, path: str) -> None:
    t = type(obj)
    if obj is None or t is bool or t is int or t is str:
        return
    if t is float:
        if not math.isfinite(obj):
            raise JsonValueError(f"{path}: non-finite float {obj!r} is not allowed")
        return
    if t is list:
        for i, item in enumerate(obj):
            _check(item, f"{path}[{i}]")
        return
    if t is dict:
        for key, value in obj.items():
            if type(key) is not str:
                raise JsonValueError(f"{path}: dictionary key {key!r} has type {type(key).__name__}; only str keys "
                                     "are allowed")
            _check(value, f"{path}.{key}")
        return
    raise JsonValueError(f"{path}: unsupported type {t.__module__}.{t.__qualname__}")


def canonical_json_bytes(obj: object) -> bytes:
    """Canonical JSON bytes of ``obj`` (see the module docstring)."""
    _check(obj, "$")
    text = json.dumps(obj, sort_keys=True, indent=JSON_INDENT, ensure_ascii=True, allow_nan=False)
    return (text + "\n").encode("utf-8")


def write_json_once(path: str | Path, obj: object) -> Path:
    """Write ``obj`` as canonical JSON; never overwrites an existing file (``utils.io.WriteOnceError``)."""
    return write_once_bytes(Path(path), canonical_json_bytes(obj))


def _reject_constant(token: str) -> None:
    raise JsonValueError(f"non-standard JSON token {token!r} is not allowed")


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict:
    out: dict = {}
    for key, value in pairs:
        if key in out:
            raise JsonValueError(f"duplicate key {key!r}")
        out[key] = value
    return out


def loads_strict(text: str) -> object:
    """Parse JSON text strictly (no duplicate keys, no NaN/Infinity tokens)."""
    return json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_reject_constant)


def read_json(path: str | Path) -> object:
    """Read a UTF-8 JSON file strictly (no duplicate keys, no NaN/Infinity tokens)."""
    return loads_strict(Path(path).read_bytes().decode("utf-8"))
