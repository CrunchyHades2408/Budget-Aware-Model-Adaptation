"""Phase 3 M2.3b: typed Parquet table API (``persistence/tables.py``).

Every round-trip, footer, write-once and projection test runs for both compression variants (zstd level 3 and
uncompressed); no variant is selected in M2.3. All files go to pytest's temporary directories. The read-exit
regression check runs 20 child processes (10 per variant) that write, read and exit; each must exit with code 0.
"""
from __future__ import annotations

import inspect
import math
import subprocess
import sys
import textwrap

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from budget_adaptation.persistence import tables as T
from budget_adaptation.utils.hashing import sha256_bytes
from budget_adaptation.utils.io import WriteOnceError

D, M, P = T.ColumnClass.DETERMINISTIC, T.ColumnClass.MEASURED, T.ColumnClass.PROVENANCE
I, F, B, S, DT = T.ColumnType.INT64, T.ColumnType.FLOAT64, T.ColumnType.BOOL, T.ColumnType.STRING, T.ColumnType.DATE32
VARIANTS = list(T.ParquetVariant)
EXPECTED_COMPRESSION = {T.ParquetVariant.ZSTD3: "ZSTD", T.ParquetVariant.NONE: "UNCOMPRESSED"}


def schema(*cols, kind=T.TableKind.DETERMINISTIC, name="t", version=1):
    return T.TableSchema(name, version, kind, tuple(T.ColumnSpec(*c) for c in cols))


ALL_TYPES = schema(*[(f"{t.value}_n", t, True, D) for t in T.ColumnType],
                   *[(f"{t.value}_r", t, False, D) for t in T.ColumnType])
MASK = np.array([False, True, False, False])


def all_types_columns():
    return {
        "int64_n": np.ma.MaskedArray(np.array([1, 77, -(2**63), 2**63 - 1], dtype=np.int64), mask=MASK),
        "float64_n": np.ma.MaskedArray(np.array([-0.0, np.nan, 5e-324, -1.7976931348623157e308]), mask=MASK),
        "bool_n": np.ma.MaskedArray(np.array([True, True, False, True]), mask=MASK),
        "string_n": np.ma.MaskedArray(np.array(["é", None, "W_NO_ALARM", ""], dtype=object), mask=MASK),
        "date32_n": np.ma.MaskedArray(np.array(["2019-01-01", "NaT", "1969-12-31", "2021-12-31"],
                                               dtype="datetime64[D]"), mask=MASK),
        "int64_r": np.array([0, -1, 2**40, 7], dtype=np.int64),
        "float64_r": np.array([1.5, -0.0, 2.2250738585072014e-308, 1e308]),
        "bool_r": np.array([True, False, False, True]),
        "string_r": np.array(["a", "日本", "T_PERIODIC", "x" * 300], dtype=object),
        "date32_r": np.array(["1970-01-01", "2019-01-02", "2021-12-31", "2000-02-29"], dtype="datetime64[D]"),
    }


def bits(a: np.ndarray) -> list[int]:
    return np.asarray(a, dtype=np.float64).view(np.int64).tolist()


# ------------------------------------------------------------------------------------------------- schema
def test_schema_validation_errors():
    with pytest.raises(T.TableError, match="duplicate"):
        schema(("a", I, False, D), ("a", F, False, D))
    with pytest.raises(T.TableError, match="non-empty"):
        T.TableSchema("t", 1, T.TableKind.DETERMINISTIC, ())
    with pytest.raises(T.TableError, match="column name"):
        schema(("Bad-Name", I, False, D))
    with pytest.raises(T.TableError, match="table name"):
        schema(("a", I, False, D), name="Bad Name")
    with pytest.raises(T.TableError, match="version"):
        schema(("a", I, False, D), version=0)
    with pytest.raises(T.TableError, match="ColumnType"):
        T.ColumnSpec("a", "timestamp", False, D)
    with pytest.raises(T.TableError, match="nullable"):
        T.ColumnSpec("a", I, 1, D)


def test_unsupported_types_cannot_be_expressed():
    assert {t.value for t in T.ColumnType} == {"int64", "float64", "bool", "string", "date32"}


def test_table_kind_rules():
    with pytest.raises(T.TableError, match="only deterministic"):
        schema(("a", I, False, D), ("t_s", F, False, M))
    with pytest.raises(T.TableError, match="at least one measured or provenance"):
        schema(("a", I, False, D), kind=T.TableKind.MEASUREMENT)
    with pytest.raises(T.TableError, match="at least one deterministic"):
        schema(("t_s", F, False, M), ("host", S, False, P), kind=T.TableKind.MEASUREMENT)
    ok = schema(("a", I, False, D), ("t_s", F, False, M), ("host", S, True, P), kind=T.TableKind.MEASUREMENT)
    proj = ok.projection()
    assert proj.kind is T.TableKind.DETERMINISTIC and proj.names() == ("a",)


def test_footer_metadata_and_arrow_schema():
    s = schema(("b", I, False, D), ("a", F, True, D), name="decisions", version=3)
    assert s.footer_metadata() == {"bama.schema_name": "decisions", "bama.schema_version": "3",
                                   "bama.table_kind": "deterministic",
                                   "bama.column_classes": '{"a":"deterministic","b":"deterministic"}'}
    assert [(f.name, f.type, f.nullable) for f in s.arrow_schema()] == [("b", pa.int64(), False),
                                                                        ("a", pa.float64(), True)]
    assert s.arrow_schema().metadata is None


# ---------------------------------------------------------------------------------------- input validation
@pytest.mark.parametrize("bad,match", [
    ({"a": np.array([1], dtype=np.int32)}, "int32"),
    ({"a": np.array([1], dtype=np.uint64)}, "uint64"),
    ({"a": np.array([[1]], dtype=np.int64)}, "1-D"),
    ({"a": np.ma.MaskedArray(np.array([1], dtype=np.int64))}, "plain numpy.ndarray"),
    ({"a": [1, 2]}, "plain numpy.ndarray"),
])
def test_int_input_rejections(bad, match):
    with pytest.raises(T.TableError, match=match):
        T.validate_columns(schema(("a", I, False, D)), bad)


@pytest.mark.parametrize("values", [[np.nan], [np.inf], [-np.inf], [1.0, np.nan]])
def test_unmasked_nan_and_infinity_rejected(values):
    with pytest.raises(T.TableError, match="NaN or infinity"):
        T.validate_columns(schema(("x", F, False, D)), {"x": np.array(values)})
    with pytest.raises(T.TableError, match="NaN or infinity"):
        T.validate_columns(schema(("x", F, True, D)),
                           {"x": np.ma.MaskedArray(np.array(values), mask=np.zeros(len(values), bool))})


def test_masked_nan_and_nat_are_ignored():
    s = schema(("x", F, True, D), ("d", DT, True, D))
    cols = {"x": np.ma.MaskedArray(np.array([np.nan, 1.0]), mask=[True, False]),
            "d": np.ma.MaskedArray(np.array(["NaT", "2019-01-01"], dtype="datetime64[D]"), mask=[True, False])}
    assert T.validate_columns(s, cols) == 2


@pytest.mark.parametrize("spec,value,match", [
    (("x", F, False, D), np.array([1.0], dtype=np.float32), "float32"),
    (("b", B, False, D), np.array([1, 0], dtype=np.int64), "int64"),
    (("s", S, False, D), np.array(["a"]), "<U1"),
    (("s", S, False, D), np.array(["a", 3], dtype=object), "int, not str"),
    (("s", S, False, D), np.array(["\ud800"], dtype=object), "UTF-8"),
    (("d", DT, False, D), np.array(["2019-01-01"], dtype="datetime64[ns]"), "datetime64"),
    (("d", DT, False, D), np.array(["NaT"], dtype="datetime64[D]"), "NaT"),
    (("x", F, True, D), np.array([1.0]), "MaskedArray"),
])
def test_type_rejections(spec, value, match):
    with pytest.raises(T.TableError, match=match):
        T.validate_columns(schema(spec), {spec[0]: value})


def test_column_set_and_lengths():
    s = schema(("a", I, False, D), ("b", I, False, D))
    with pytest.raises(T.TableError, match="missing columns"):
        T.validate_columns(s, {"a": np.array([1], dtype=np.int64)})
    with pytest.raises(T.TableError, match="unexpected columns"):
        T.validate_columns(s, {"a": np.array([1], np.int64), "b": np.array([1], np.int64), "c": np.array([1])})
    with pytest.raises(T.TableError, match="different lengths"):
        T.validate_columns(s, {"a": np.array([1], np.int64), "b": np.array([1, 2], np.int64)})


# ------------------------------------------------------------------------------------------- round trips
@pytest.mark.parametrize("variant", VARIANTS)
def test_round_trip_all_types(variant):
    cols = all_types_columns()
    out = T.read_table_bytes(T.table_bytes(ALL_TYPES, cols, variant=variant), ALL_TYPES)
    assert list(out) == list(ALL_TYPES.names())
    for spec in ALL_TYPES.columns:
        got, src = out[spec.name], cols[spec.name]
        assert got.dtype == src.dtype, spec.name
        if spec.nullable:
            assert type(got) is np.ma.MaskedArray and got.mask.shape == got.shape
            assert got.mask.tolist() == MASK.tolist()
            keep = ~MASK
            g, e = np.ma.getdata(got)[keep], np.ma.getdata(src)[keep]
        else:
            assert type(got) is np.ndarray
            g, e = got, src
        if spec.type is F:
            assert bits(g) == bits(e), spec.name                      # bit-exact: -0.0, subnormals, extremes
        else:
            assert g.tolist() == e.tolist(), spec.name


@pytest.mark.parametrize("variant", VARIANTS)
def test_nullable_int_and_float_never_become_nan_or_zero(variant):
    s = schema(("i", I, True, D), ("x", F, True, D))
    cols = {"i": np.ma.MaskedArray(np.array([5, 0, 7], np.int64), mask=[False, True, False]),
            "x": np.ma.MaskedArray(np.array([0.25, 0.0, -0.0], np.float64), mask=[False, True, False])}
    out = T.read_table_bytes(T.table_bytes(s, cols, variant=variant), s)
    assert out["i"].dtype == np.int64 and out["i"].mask.tolist() == [False, True, False]
    assert out["i"].compressed().tolist() == [5, 7]
    assert out["x"].mask.tolist() == [False, True, False]
    assert not np.isnan(np.ma.getdata(out["x"])).any()
    assert bits(out["x"].compressed()) == bits(np.array([0.25, -0.0]))
    assert math.copysign(1.0, out["x"][2]) == -1.0


@pytest.mark.parametrize("variant", VARIANTS)
def test_placeholders_under_the_mask(variant):
    out = T.read_table_bytes(T.table_bytes(ALL_TYPES, all_types_columns(), variant=variant), ALL_TYPES)
    for t in T.ColumnType:
        col = out[f"{t.value}_n"]
        assert np.ma.getdata(col)[1] == T.PLACEHOLDERS[t]
        assert np.ma.getmaskarray(col) is col.mask or np.array_equal(np.ma.getmaskarray(col), col.mask)
        assert col.mask is not np.ma.nomask


@pytest.mark.parametrize("variant", VARIANTS)
def test_all_null_and_no_null_nullable_columns(variant):
    s = schema(("i", I, True, D), ("s", S, True, D), ("x", F, True, D))
    cols = {"i": np.ma.MaskedArray(np.zeros(3, np.int64), mask=np.ones(3, bool)),
            "s": np.ma.MaskedArray(np.array(["a", "b", "c"], dtype=object), mask=np.ones(3, bool)),
            "x": np.ma.MaskedArray(np.array([1.0, 2.0, 3.0]))}                     # no nulls, nomask on input
    out = T.read_table_bytes(T.table_bytes(s, cols, variant=variant), s)
    assert out["i"].mask.tolist() == [True] * 3 and out["s"].mask.tolist() == [True] * 3
    assert type(out["x"]) is np.ma.MaskedArray and out["x"].mask.tolist() == [False] * 3   # full mask array
    assert out["x"].compressed().tolist() == [1.0, 2.0, 3.0]


@pytest.mark.parametrize("variant", VARIANTS)
def test_zero_row_tables(variant):
    cols = {k: (np.ma.MaskedArray(v[:0], mask=np.zeros(0, bool)) if isinstance(v, np.ma.MaskedArray) else v[:0])
            for k, v in all_types_columns().items()}
    data = T.table_bytes(ALL_TYPES, cols, variant=variant)
    out = T.read_table_bytes(data, ALL_TYPES)
    assert all(len(v) == 0 and v.dtype == cols[k].dtype for k, v in out.items())
    summary = T.footer_summary(data)
    assert summary["num_rows"] == 0 and summary["num_row_groups"] in (0, 1)     # pyarrow 26.0.1 writes 1


# ----------------------------------------------------------------------------------- footer and options
@pytest.mark.parametrize("variant", VARIANTS)
def test_footer(variant):
    data = T.table_bytes(ALL_TYPES, all_types_columns(), variant=variant)
    f = T.footer_summary(data)
    assert set(f["metadata"]) == set(T.FOOTER_KEYS) and "ARROW:schema" not in f["metadata"]
    assert f["created_by"].startswith("parquet-cpp-arrow version 26.0.1")
    assert f["num_rows"] == 4 and f["num_row_groups"] == 1
    assert {c["compression"] for c in f["columns"]} == {EXPECTED_COMPRESSION[variant]}
    assert all(c["has_statistics"] for c in f["columns"])


def test_writer_options_cover_both_pyarrow_writer_apis():
    structural = {"table", "where", "schema", "self", "kwargs", "options"}
    params = (set(inspect.signature(pq.write_table).parameters)
              | set(inspect.signature(pq.ParquetWriter.__init__).parameters)) - structural
    covered = set(T.PARQUET_WRITER_OPTIONS) | {"compression", "compression_level", "row_group_size"}
    assert params == covered, f"uncovered: {sorted(params - covered)}, unknown: {sorted(covered - params)}"
    for opts in T.PARQUET_VARIANT_OPTIONS.values():
        assert set(opts) == {"compression", "compression_level"}
    assert T.PARQUET_WRITER_OPTIONS["store_schema"] is False and T.ROW_GROUP_SIZE == 1_048_576


def test_the_approved_variant_is_the_default(monkeypatch):
    """zstd level 3 (A-98). Without a selection no variant is assumed."""
    assert T.SELECTED_PARQUET_VARIANT is T.ParquetVariant.ZSTD3
    s = schema(("a", I, False, D))
    x = {"a": np.array([1], np.int64)}
    assert T.table_bytes(s, x) == T.table_bytes(s, x, variant=T.ParquetVariant.ZSTD3)
    assert T.deterministic_digest(s, x) == T.deterministic_digest(s, x, variant=T.ParquetVariant.ZSTD3)
    monkeypatch.setattr(T, "SELECTED_PARQUET_VARIANT", None)
    with pytest.raises(T.VariantSelectionPending):
        T.table_bytes(s, {"a": np.array([1], np.int64)})
    with pytest.raises(T.VariantSelectionPending):
        T.deterministic_digest(s, {"a": np.array([1], np.int64)})
    with pytest.raises(T.TableError):
        T.table_bytes(s, {"a": np.array([1], np.int64)}, variant="zstd3")       # must be a ParquetVariant


def test_reads_are_single_threaded(monkeypatch):
    calls = []
    original = pq.ParquetFile.read

    def spy(self, *args, **kwargs):
        calls.append(kwargs.get("use_threads"))
        return original(self, *args, **kwargs)
    monkeypatch.setattr(pq.ParquetFile, "read", spy)
    s = schema(("a", I, False, D))
    T.read_table_bytes(T.table_bytes(s, {"a": np.array([1], np.int64)}, variant=T.ParquetVariant.NONE), s)
    assert calls == [False]


def test_read_path_avoids_the_dataset_reader():
    """The intermittent exit aborts were observed with pq.read_table(use_threads=True) (dataset reader) on Linux;
    the module reads only through ParquetFile.read(use_threads=False). Checked on the syntax tree, so docstrings and
    comments that mention the finding do not count."""
    import ast
    tree = ast.parse(inspect.getsource(T))
    attrs = {(n.value.id, n.attr) for n in ast.walk(tree)
             if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
    assert ("pq", "read_table") not in attrs and ("pq", "ParquetDataset") not in attrs
    imports = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert "pyarrow.dataset" not in imports | modules
    reads = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "read"]
    assert len(reads) == 1
    kw = {k.arg: k.value for k in reads[0].keywords}
    assert isinstance(kw.get("use_threads"), ast.Constant) and kw["use_threads"].value is False


# ----------------------------------------------------------------------------------------- read validation
def _foreign(table: pa.Table, metadata: dict | None, row_group_size=None) -> bytes:
    sink = pa.BufferOutputStream()
    w = pq.ParquetWriter(sink, table.schema, store_schema=False, compression="none")
    w.write_table(table, row_group_size=row_group_size)
    if metadata:
        w.add_key_value_metadata(metadata)
    w.close()
    return sink.getvalue().to_pybytes()


BASE = schema(("a", I, False, D), ("x", F, True, D), name="base", version=2)
BASE_COLS = {"a": np.array([1, 2], np.int64), "x": np.ma.MaskedArray(np.array([0.5, 1.0]), mask=[False, True])}


@pytest.mark.parametrize("other,match", [
    (schema(("a", I, False, D), ("x", F, True, D), name="other", version=2), "bama.schema_name"),
    (schema(("a", I, False, D), ("x", F, True, D), name="base", version=3), "bama.schema_version"),
    (schema(("a", I, False, D), ("x", F, True, M), name="base", version=2, kind=T.TableKind.MEASUREMENT),
     "bama.table_kind"),
    (schema(("a", I, False, D), ("x", F, False, D), name="base", version=2), "columns"),
    (schema(("a", I, False, D), ("x", I, True, D), name="base", version=2), "columns"),
    (schema(("x", F, True, D), ("a", I, False, D), name="base", version=2), "columns"),
])
def test_read_rejects_schema_mismatch(other, match):
    data = T.table_bytes(BASE, BASE_COLS, variant=T.ParquetVariant.NONE)
    with pytest.raises(T.SchemaMismatchError, match=match):
        T.read_table_bytes(data, other)


def test_read_rejects_column_class_mismatch():
    other = schema(("a", I, False, D), ("x", F, True, P), name="base", version=2, kind=T.TableKind.MEASUREMENT)
    data = T.table_bytes(BASE, BASE_COLS, variant=T.ParquetVariant.NONE)
    with pytest.raises(T.SchemaMismatchError):
        T.read_table_bytes(data, other)


def test_read_rejects_foreign_footers_and_row_groups():
    table = T._arrow_table(BASE, BASE_COLS)
    meta = BASE.footer_metadata()
    with pytest.raises(T.SchemaMismatchError, match="footer keys"):
        T.read_table_bytes(_foreign(table, None), BASE)                                # plain Parquet, no footer
    with pytest.raises(T.SchemaMismatchError, match="footer keys"):
        T.read_table_bytes(_foreign(table, {**meta, "extra": "1"}), BASE)
    with pytest.raises(T.SchemaMismatchError, match="footer keys"):
        T.read_table_bytes(_foreign(table, {k: v for k, v in meta.items() if k != "bama.table_kind"}), BASE)
    with pytest.raises(T.SchemaMismatchError, match="row groups"):
        T.read_table_bytes(_foreign(table, meta, row_group_size=1), BASE)
    with pytest.raises(T.SchemaMismatchError, match="not a readable Parquet"):
        T.read_table_bytes(b"not parquet at all", BASE)


# ---------------------------------------------------------------------------------- write-once, projection
@pytest.mark.parametrize("variant", VARIANTS)
def test_write_once(tmp_path, variant):
    p = tmp_path / "nested" / "t.parquet"
    T.write_table(p, BASE, BASE_COLS, variant=variant)
    first = p.read_bytes()
    assert first == T.table_bytes(BASE, BASE_COLS, variant=variant)
    with pytest.raises(WriteOnceError):
        T.write_table(p, BASE, {"a": np.array([9, 9], np.int64), "x": BASE_COLS["x"]}, variant=variant)
    assert p.read_bytes() == first
    out = T.read_table(p, BASE)
    assert out["a"].tolist() == [1, 2] and out["x"].mask.tolist() == [False, True]


def test_invalid_table_writes_nothing(tmp_path):
    p = tmp_path / "bad.parquet"
    with pytest.raises(T.TableError):
        T.write_table(p, BASE, {"a": np.array([1.0, 2.0]), "x": BASE_COLS["x"]}, variant=T.ParquetVariant.NONE)
    assert not p.exists()


MEAS = schema(("origin", I, False, D), ("decision", S, False, D), ("charged_s", F, False, M), ("host", S, True, P),
              kind=T.TableKind.MEASUREMENT, name="budget_events")
MEAS_COLS = {"origin": np.array([10, 11], np.int64), "decision": np.array(["WAIT", "RETRAIN"], dtype=object),
             "charged_s": np.array([0.012, 0.034]),
             "host": np.ma.MaskedArray(np.array(["h1", "h2"], dtype=object), mask=[False, True])}


@pytest.mark.parametrize("variant", VARIANTS)
def test_deterministic_digest(variant):
    assert T.deterministic_digest(BASE, BASE_COLS, variant=variant) == \
        sha256_bytes(T.table_bytes(BASE, BASE_COLS, variant=variant))               # deterministic table: file hash
    d0 = T.deterministic_digest(MEAS, MEAS_COLS, variant=variant)
    timing = {**MEAS_COLS, "charged_s": np.array([9.9, 8.8]),
              "host": np.ma.MaskedArray(np.array(["x", "y"], dtype=object), mask=[False, False])}
    assert T.deterministic_digest(MEAS, timing, variant=variant) == d0             # measured/provenance ignored
    changed = {**MEAS_COLS, "decision": np.array(["WAIT", "REJECT"], dtype=object)}
    assert T.deterministic_digest(MEAS, changed, variant=variant) != d0            # deterministic change detected
    proj = T.read_table_bytes(T.deterministic_projection_bytes(MEAS, MEAS_COLS, variant=variant), MEAS.projection())
    assert list(proj) == ["origin", "decision"]


@pytest.mark.parametrize("variant", VARIANTS)
def test_in_process_repeat_writes_identical(variant):
    """Smoke check only; the determinism battery (processes, file vs buffer, conditions) is M2.4."""
    a = T.table_bytes(ALL_TYPES, all_types_columns(), variant=variant)
    b = T.table_bytes(ALL_TYPES, all_types_columns(), variant=variant)
    assert a == b


# --------------------------------------------------------------------------------- read-exit regression
CHILD = textwrap.dedent("""
    import sys, numpy as np
    from pathlib import Path
    from budget_adaptation.persistence import tables as T
    variant, out = T.ParquetVariant(sys.argv[1]), Path(sys.argv[2])
    s = T.TableSchema("exit_check", 1, T.TableKind.DETERMINISTIC, (
        T.ColumnSpec("i", T.ColumnType.INT64, True, T.ColumnClass.DETERMINISTIC),
        T.ColumnSpec("x", T.ColumnType.FLOAT64, False, T.ColumnClass.DETERMINISTIC),
        T.ColumnSpec("s", T.ColumnType.STRING, False, T.ColumnClass.DETERMINISTIC)))
    n = 5000
    cols = {"i": np.ma.MaskedArray(np.arange(n, dtype=np.int64), mask=(np.arange(n) % 7 == 0)),
            "x": np.linspace(-1.0, 1.0, n), "s": np.array([f"code_{k % 13}" for k in range(n)], dtype=object)}
    T.write_table(out, s, cols, variant=variant)
    back = T.read_table(out, s)
    assert back["i"].mask.sum() == (np.arange(n) % 7 == 0).sum()
    print("ok")
""")


def test_read_exit_regression_20_processes(tmp_path):
    """Write, read single-threaded and exit, 20 times (10 per variant): every process must exit with code 0."""
    codes = []
    for k in range(20):
        variant = VARIANTS[k % 2].value
        r = subprocess.run([sys.executable, "-c", CHILD, variant, str(tmp_path / f"t{k}.parquet")],
                           capture_output=True, text=True, timeout=120)
        codes.append((variant, r.returncode, r.stdout.strip(), r.stderr.strip()[-300:]))
    bad = [c for c in codes if c[1] != 0 or c[2] != "ok"]
    assert not bad, bad
    assert sorted(v for v, *_ in codes) == ["none"] * 10 + ["zstd3"] * 10
