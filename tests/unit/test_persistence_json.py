"""Phase 3 M2.3a: canonical JSON (``persistence/jsonio.py``)."""
from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pytest

from budget_adaptation.persistence import jsonio as J
from budget_adaptation.utils.io import WriteOnceError

SAMPLE = {"run": "r1", "budget": {"max_deployments": None, "unlimited": True},
          "metrics": {"mae": 0.0123, "n": 718, "neg_zero": -0.0}, "codes": ["W_NO_ALARM", "T_PERIODIC"],
          "a_first": "é"}


def test_exact_bytes():
    assert J.canonical_json_bytes(SAMPLE) == (
        b'{\n "a_first": "\\u00e9",\n "budget": {\n  "max_deployments": null,\n  "unlimited": true\n },\n'
        b' "codes": [\n  "W_NO_ALARM",\n  "T_PERIODIC"\n ],\n "metrics": {\n  "mae": 0.0123,\n  "n": 718,\n'
        b'  "neg_zero": -0.0\n },\n "run": "r1"\n}\n')


def test_format_rules():
    data = J.canonical_json_bytes(SAMPLE)
    assert data.endswith(b"}\n") and not data.endswith(b"\n\n")          # exactly one trailing newline
    assert b"\r" not in data                                              # LF only
    assert all(b < 0x80 for b in data)                                    # ASCII escaping
    assert J.canonical_json_bytes({"b": 1, "a": {"d": 2, "c": 3}}).index(b'"a"') < \
        J.canonical_json_bytes({"b": 1, "a": {"d": 2, "c": 3}}).index(b'"b"')
    assert b'\n "a": {\n  "c": 3,' in J.canonical_json_bytes({"b": 1, "a": {"d": 2, "c": 3}})   # nested sorted, indent 1


def test_stable_and_order_independent():
    a = J.canonical_json_bytes({"x": 1, "y": [1, 2]})
    assert a == J.canonical_json_bytes({"y": [1, 2], "x": 1}) == J.canonical_json_bytes({"x": 1, "y": [1, 2]})


def test_values_round_trip_exactly():
    values = {"neg_zero": -0.0, "big": 2**63 + 5, "tiny": 5e-324, "max": 1.7976931348623157e308, "t": True, "one": 1}
    back = J.loads_strict(J.canonical_json_bytes(values).decode())
    assert back == values
    assert math.copysign(1.0, back["neg_zero"]) == -1.0
    assert type(back["t"]) is bool and type(back["one"]) is int


@pytest.mark.parametrize("bad,path", [
    ({"m": {"mae": float("nan")}}, "$.m.mae"),
    ({"x": float("inf")}, "$.x"),
    ({"x": [1, float("-inf")]}, "$.x[1]"),
    ({1: "a"}, "$"),
    ({"x": (1, 2)}, "$.x"),
    ({"x": {1, 2}}, "$.x"),
    ({"x": b"bytes"}, "$.x"),
    ({"x": np.float64(0.5)}, "$.x"),
    ({"x": np.int64(3)}, "$.x"),
    ({"x": [np.array([1.0])]}, "$.x[0]"),
    ({"x": dt.date(2019, 1, 1)}, "$.x"),
])
def test_rejections_name_the_path(bad, path):
    with pytest.raises(J.JsonValueError) as e:
        J.canonical_json_bytes(bad)
    assert str(e.value).startswith(path + ":")


def test_subclasses_rejected():
    class S(str):
        pass
    with pytest.raises(J.JsonValueError):
        J.canonical_json_bytes({"x": S("a")})


def test_write_once(tmp_path):
    p = tmp_path / "sub" / "manifest.json"
    J.write_json_once(p, SAMPLE)
    assert p.read_bytes() == J.canonical_json_bytes(SAMPLE)
    with pytest.raises(WriteOnceError):
        J.write_json_once(p, {"other": 1})
    assert p.read_bytes() == J.canonical_json_bytes(SAMPLE)
    assert J.read_json(p) == SAMPLE


def test_invalid_value_writes_nothing(tmp_path):
    p = tmp_path / "bad.json"
    with pytest.raises(J.JsonValueError):
        J.write_json_once(p, {"x": float("nan")})
    assert not p.exists()


@pytest.mark.parametrize("text", ['{"a": NaN}', '{"a": Infinity}', '{"a": -Infinity}', '[NaN]'])
def test_reader_rejects_non_standard_tokens(tmp_path, text):
    p = tmp_path / "t.json"
    p.write_bytes(text.encode())
    with pytest.raises(J.JsonValueError, match="non-standard"):
        J.read_json(p)


def test_reader_rejects_duplicate_keys(tmp_path):
    p = tmp_path / "d.json"
    p.write_bytes(b'{"a": 1, "b": {"c": 1, "c": 2}}')
    with pytest.raises(J.JsonValueError, match="duplicate key 'c'"):
        J.read_json(p)
