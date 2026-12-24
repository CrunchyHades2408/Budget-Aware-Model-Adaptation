"""Phase 3 M2.5a: table comparison rules (``persistence/compare.py``) on in-memory columns."""
from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from budget_adaptation.persistence import compare as C
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.jsonio import canonical_json_bytes

D, M, P = T.ColumnClass.DETERMINISTIC, T.ColumnClass.MEASURED, T.ColumnClass.PROVENANCE
EQ, NE, INV = C.Outcome.EQUIVALENT, C.Outcome.NOT_EQUIVALENT, C.Outcome.INVALID
SAME, TOL, DIFF = C.ColumnStatus.IDENTICAL, C.ColumnStatus.WITHIN_TOLERANCE, C.ColumnStatus.DIFFERENT
TYPES = {"i": T.ColumnType.INT64, "f": T.ColumnType.FLOAT64, "b": T.ColumnType.BOOL, "s": T.ColumnType.STRING,
         "d": T.ColumnType.DATE32}
DET = T.TableSchema("cmp_det", 1, T.TableKind.DETERMINISTIC, tuple(
    T.ColumnSpec(n + suffix, t, bool(suffix), D) for n, t in TYPES.items() for suffix in ("", "_n")))
MEAS = T.TableSchema("cmp_meas", 1, T.TableKind.MEASUREMENT, (
    T.ColumnSpec("origin", T.ColumnType.INT64, False, D), T.ColumnSpec("y_hat", T.ColumnType.FLOAT64, True, D),
    T.ColumnSpec("fit_s", T.ColumnType.FLOAT64, True, M), T.ColumnSpec("pid", T.ColumnType.INT64, False, P),
    T.ColumnSpec("host", T.ColumnType.STRING, False, P)))


def det(n: int = 6) -> dict:
    values = {"i": np.arange(n, dtype=np.int64) - 2, "f": np.arange(n, dtype=np.float64) + 1.0,
              "b": np.arange(n) % 2 == 0, "s": np.array([f"r{k}" for k in range(n)], dtype=object),
              "d": np.datetime64("2019-01-01", "D") + np.arange(n)}
    out = {}
    for name, v in values.items():
        out[name] = v
        out[name + "_n"] = np.ma.MaskedArray(v.copy(), mask=np.arange(n) % 3 == 0)      # rows 0, 3, ... are null
    return out


def meas(n: int = 4) -> dict:
    host = np.empty(n, dtype=object)
    host[:] = "h"
    return {"origin": np.arange(n, dtype=np.int64),
            "y_hat": np.ma.MaskedArray(np.full(n, 0.25), mask=np.arange(n) == 0),
            "fit_s": np.ma.MaskedArray(np.full(n, 0.5), mask=np.arange(n) == 1),
            "pid": np.full(n, 100, dtype=np.int64), "host": host}


def with_value(cols: dict, name: str, row: int, value) -> dict:
    out = dict(cols)
    out[name] = cols[name].copy()
    out[name][row] = value
    return out


def with_mask(cols: dict, name: str, mask) -> dict:
    return {**cols, name: np.ma.MaskedArray(np.ma.getdata(cols[name]).copy(), mask=mask)}


def col(result: C.TableComparison, name: str) -> C.ColumnComparison:
    return next(c for c in result.columns + result.diagnostics if c.name == name)


# ------------------------------------------------------------------------------------------ equal tables
@pytest.mark.parametrize("rows", [0, 1, 6])
def test_equal_tables_are_equivalent(rows):
    r = C.compare_tables(DET, det(rows), det(rows))
    assert r.outcome is EQ and r.problems == () and r.deterministic_content_identical is True
    assert (r.rows_a, r.rows_b) == (rows, rows) and [c.name for c in r.columns] == list(DET.names())
    assert all(c.status is SAME and c.first_row is None for c in r.columns)
    assert r.diagnostics == () and r.measurement_values_differ is None
    assert r.byte_identical is None and r.sha256_a is None


def test_a_table_compared_with_itself_is_equivalent():
    for schema, cols in ((DET, det()), (MEAS, meas())):
        r = C.compare_tables(schema, cols, cols)
        assert r.outcome is EQ and r.deterministic_content_identical is True


def test_all_null_columns():
    a = det()
    b = det()
    for n in ("i_n", "f_n", "b_n", "s_n", "d_n"):
        a, b = with_mask(a, n, True), with_mask(b, n, True)
    assert C.compare_tables(DET, a, b).deterministic_content_identical is True


# ------------------------------------------------------------------------------------------ values, all types
@pytest.mark.parametrize("nullable", ["", "_n"])
@pytest.mark.parametrize("name,value", [("i", 99), ("f", 99.0), ("b", True), ("s", "other"),
                                        ("d", np.datetime64("2020-02-29", "D"))])
def test_one_changed_value_is_found(name, value, nullable):
    r = C.compare_tables(DET, det(), with_value(det(), name + nullable, 5, value))
    assert r.outcome is NE and r.deterministic_content_identical is False
    assert [c.name for c in r.columns if c.status is not SAME] == [name + nullable]
    c = col(r, name + nullable)
    assert (c.status, c.n_values_differing, c.n_mask_differences, c.first_row) == (DIFF, 1, 0, 5)
    assert len(r.problems) == 1 and f"column {name}{nullable}: 1 values" in r.problems[0] and "row 5" in r.problems[0]


def test_strings_are_compared_by_code_point():
    a, b = with_value(det(), "s", 2, "\u00e9"), with_value(det(), "s", 2, "e\u0301")
    assert C.compare_tables(DET, a, b).outcome is NE


def test_large_integers_are_compared_exactly():
    a, b = with_value(det(), "i", 0, 2 ** 53), with_value(det(), "i", 0, 2 ** 53 + 1)
    assert C.compare_tables(DET, a, b).outcome is NE


# ------------------------------------------------------------------------------------------ null masks (A-57)
@pytest.mark.parametrize("name", ["i_n", "f_n", "b_n", "s_n", "d_n"])
def test_mask_difference_in_either_direction(name):
    mask = np.arange(6) % 3 == 0
    mask[4] = True
    a, b = det(), with_mask(det(), name, mask)
    for x, y in ((a, b), (b, a)):
        r = C.compare_tables(DET, x, y)
        c = col(r, name)
        assert r.outcome is NE and (c.status, c.first_row) == (DIFF, 4)
        assert (c.n_mask_differences, c.n_values_differing) == (1, 0)
        assert "null positions differ" in r.problems[0]


def test_values_under_masks_are_never_compared():
    b = det()
    for name, junk in (("i_n", 7), ("f_n", np.nan), ("b_n", True), ("s_n", None), ("d_n", np.datetime64("NaT", "D"))):
        data, mask = np.ma.getdata(b[name]).copy(), np.ma.getmaskarray(b[name])
        data[mask] = junk
        b[name] = np.ma.MaskedArray(data, mask=mask)
    r = C.compare_tables(DET, det(), b)
    assert r.outcome is EQ and r.deterministic_content_identical is True


# ------------------------------------------------------------------------------------------ floats (A-40)
@pytest.mark.parametrize("x,y,accepted", [
    (1.0, np.nextafter(1.0, 2.0), True), (1.0, 1.0 + 5e-13, True), (1.0, 1.0 + 2e-12, False),
    (0.0, 5e-16, True), (0.0, 2e-15, False), (1e300, 1e300 * (1 + 2e-12), False), (0.0, -0.0, True)],
    ids=["1 ulp", "rel inside", "rel outside", "abs inside", "abs outside", "large outside", "signed zero"])
def test_a40_tolerance(x, y, accepted):
    a, b = with_value(det(), "f", 3, x), with_value(det(), "f", 3, y)
    for u, v in ((a, b), (b, a)):
        r = C.compare_tables(DET, u, v)
        c = col(r, "f")
        assert r.outcome is (EQ if accepted else NE) and r.deterministic_content_identical is False
        assert c.status is (TOL if accepted else DIFF) and c.first_row == 3
        assert (c.n_values_differing, c.n_outside_tolerance) == (1, 0 if accepted else 1)
        assert c.max_abs_diff == abs(x - y)


def test_first_row_points_to_the_failure_not_to_accepted_noise():
    b = with_value(with_value(det(), "f", 0, np.nextafter(1.0, 2.0)), "f", 4, 50.0)
    c = col(C.compare_tables(DET, det(), b), "f")
    assert (c.n_values_differing, c.n_outside_tolerance, c.first_row) == (2, 1, 4)


def test_only_the_existing_a40_function_decides(monkeypatch):
    from budget_adaptation.synthetic import reproducibility as R
    b = with_value(det(), "f", 1, 77.0)
    calls = []
    monkeypatch.setattr(R, "floats_agree", lambda *args, **kw: calls.append((args, kw)) or True)
    assert C.compare_tables(DET, det(), b).outcome is EQ
    assert calls == [((2.0, 77.0), {})]                                   # default tolerances, differing values only


def test_overflowing_difference_is_reported_and_json_safe():
    big = np.finfo(np.float64).max
    r = C.compare_tables(DET, with_value(det(), "f", 0, big), with_value(det(), "f", 0, -big))
    assert r.outcome is NE and col(r, "f").max_abs_diff == np.inf
    d = next(c for c in r.to_dict()["columns"] if c["name"] == "f")
    assert d["max_abs_diff"] is None and d["n_outside_tolerance"] == 1
    canonical_json_bytes(r.to_dict())


# ------------------------------------------------------------------------------------------ rows
def test_row_counts_differ():
    r = C.compare_tables(DET, det(6), det(5))
    assert r.outcome is NE and (r.rows_a, r.rows_b) == (6, 5) and r.columns == ()
    assert r.deterministic_content_identical is False and "row counts differ" in r.problems[0]


def test_row_order_matters():
    reordered = {n: v[::-1] for n, v in det().items()}
    assert C.compare_tables(DET, det(), reordered).outcome is NE


# ------------------------------------------------------------------------------------------ measurement diagnostics
def test_measurement_differences_are_reported_but_do_not_decide():
    b = with_value(with_value(with_value(meas(), "fit_s", 3, 0.75), "pid", 0, 7), "host", 2, "other")
    r = C.compare_tables(MEAS, meas(), b)
    assert r.outcome is EQ and r.problems == () and r.deterministic_content_identical is True
    assert r.measurement_values_differ is True
    assert [c.name for c in r.columns] == ["origin", "y_hat"]
    assert [(c.name, c.column_class, c.status, c.first_row) for c in r.diagnostics] == [
        ("fit_s", "measured", DIFF, 3), ("pid", "provenance", DIFF, 0), ("host", "provenance", DIFF, 2)]
    fit = col(r, "fit_s")
    assert fit.max_abs_diff == 0.25 and fit.n_outside_tolerance is None


def test_measured_columns_have_no_tolerance():
    r = C.compare_tables(MEAS, meas(), with_value(meas(), "fit_s", 3, np.nextafter(0.5, 1.0)))
    assert r.outcome is EQ and r.measurement_values_differ is True and col(r, "fit_s").status is DIFF


def test_measured_null_pattern_is_a_diagnostic():
    r = C.compare_tables(MEAS, meas(), with_mask(meas(), "fit_s", False))
    assert r.outcome is EQ and r.measurement_values_differ is True and col(r, "fit_s").n_mask_differences == 1


def test_equal_measurements_and_deterministic_difference():
    same = C.compare_tables(MEAS, meas(), meas())
    assert same.outcome is EQ and same.measurement_values_differ is False and len(same.diagnostics) == 3
    r = C.compare_tables(MEAS, meas(), with_value(meas(), "origin", 1, 9))
    assert r.outcome is NE and r.measurement_values_differ is False


# ------------------------------------------------------------------------------------------ invalid input
def _drop(cols, name):
    return {k: v for k, v in cols.items() if k != name}


@pytest.mark.parametrize("side", ["A", "B"])
@pytest.mark.parametrize("change,words", [
    (lambda c: _drop(c, "s"), "missing columns ['s']"),
    (lambda c: {**c, "extra": c["i"]}, "unexpected columns ['extra']"),
    (lambda c: {**c, "i": c["i"].astype(np.int32)}, "column i: dtype int32"),
    (lambda c: {**c, "f_n": np.ma.getdata(c["f_n"])}, "must be numpy.ma.MaskedArray"),
    (lambda c: {**c, "i": c["i"][:-1]}, "different lengths"),
    (lambda c: with_value(c, "f", 0, np.nan), "NaN"),
    (lambda c: None, "must be a mapping"),
], ids=["missing", "extra", "type", "nullability", "lengths", "NaN", "not a mapping"])
def test_nonconforming_columns_are_invalid(side, change, words):
    good, bad = det(), change(det())
    r = C.compare_tables(DET, bad, good) if side == "A" else C.compare_tables(DET, good, bad)
    assert r.outcome is INV and r.deterministic_content_identical is None and r.columns == ()
    assert len(r.problems) == 1 and r.problems[0].startswith(f"{side}: ") and words in r.problems[0]


def test_two_equally_invalid_tables_are_not_equivalent():
    r = C.compare_tables(DET, _drop(det(), "s"), _drop(det(), "s"))
    assert r.outcome is INV and [p[:3] for p in r.problems] == ["A: ", "B: "]


def test_a_bad_schema_argument_is_an_error(tmp_path):
    with pytest.raises(T.TableError, match="TableSchema"):
        C.compare_tables("cmp_det", det(), det())
    with pytest.raises(T.TableError, match="TableSchema"):
        C.compare_table_files(None, tmp_path / "a", tmp_path / "b")


# ------------------------------------------------------------------------------------------ result and imports
def test_results_are_canonical_json():
    cases = [C.compare_tables(DET, det(), det()), C.compare_tables(DET, det(6), det(5)),
             C.compare_tables(DET, det(), {}), C.compare_tables(MEAS, meas(), with_value(meas(), "fit_s", 3, 9.0))]
    for r in cases:
        assert canonical_json_bytes(r.to_dict())
    assert cases[3].to_dict()["outcome"] == "equivalent" and cases[3].to_dict()["measurement_values_differ"] is True


def test_import_loads_neither_the_probe_nor_phase_2():
    code = ("import sys, budget_adaptation.persistence.compare\n"
            "bad = [m for m in sys.modules if '.synthetic' in m or m.endswith('.determinism')]\n"
            "sys.exit(repr(bad) if bad else 0)")
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
