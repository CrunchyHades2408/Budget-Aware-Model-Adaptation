"""Phase 3 M2.5a: file comparison (``compare_table_files``) and parity with the M2.4 probe's ``compare``.

The probe is used here only as a test oracle on its own two tables, at 1,230 rows or fewer.
"""
from __future__ import annotations

import numpy as np
import pytest

from budget_adaptation.persistence import compare as C
from budget_adaptation.persistence import determinism as D
from budget_adaptation.persistence import tables as T

EQ, NE, INV = C.Outcome.EQUIVALENT, C.Outcome.NOT_EQUIVALENT, C.Outcome.INVALID
ZSTD, NONE = T.ParquetVariant.ZSTD3, T.ParquetVariant.NONE
DET, MEAS = D.PROBE_DETERMINISTIC, D.PROBE_MEASUREMENT
ROWS = 1230
by_variant = pytest.mark.parametrize("variant", [ZSTD, NONE], ids=lambda v: v.value)


@pytest.fixture(scope="module")
def tables():
    return D.build_inputs(ROWS, "run-a")


def edited(cols: dict, name: str, row: int, value) -> dict:
    out = dict(cols)
    out[name] = cols[name].copy()
    out[name][row] = value
    return out


def other_process(cols: dict) -> dict:
    return {**cols, **D.process_columns(ROWS, 123.5, 1, "run-b")}


# ------------------------------------------------------------------------------------------ files
@by_variant
def test_equal_files_and_a_file_with_itself(tmp_path, tables, variant):
    for schema in (DET, MEAS):
        a = T.write_table(tmp_path / schema.name / "a.parquet", schema, tables[schema.name], variant=variant)
        b = T.write_table(tmp_path / schema.name / "b.parquet", schema, tables[schema.name], variant=variant)
        before = a.read_bytes()
        for other in (b, a):                                              # b: a copy; a: the very same path
            r = C.compare_table_files(schema, a, other)
            assert r.outcome is EQ and r.byte_identical is True and r.deterministic_content_identical is True
            assert r.sha256_a == r.sha256_b == D.sha256(before) and (r.rows_a, r.rows_b) == (ROWS, ROWS)
        assert a.read_bytes() == b.read_bytes() == before                 # inputs are only read


def test_files_of_different_variants_are_equivalent(tmp_path, tables):
    for schema in (DET, MEAS):
        a = T.write_table(tmp_path / schema.name / "z.parquet", schema, tables[schema.name], variant=ZSTD)
        b = T.write_table(tmp_path / schema.name / "n.parquet", schema, tables[schema.name], variant=NONE)
        r = C.compare_table_files(schema, a, b)
        assert r.outcome is EQ and r.byte_identical is False and r.deterministic_content_identical is True
        assert r.sha256_a != r.sha256_b
    assert T.SELECTED_PARQUET_VARIANT is None


@by_variant
def test_measurement_files_with_other_process_values(tmp_path, tables, variant):
    a = T.write_table(tmp_path / "a.parquet", MEAS, tables[MEAS.name], variant=variant)
    b = T.write_table(tmp_path / "b.parquet", MEAS, other_process(tables[MEAS.name]), variant=variant)
    r = C.compare_table_files(MEAS, a, b)
    assert r.outcome is EQ and r.deterministic_content_identical is True and r.byte_identical is False
    assert r.measurement_values_differ is True
    assert {c.name: c.n_values_differing for c in r.diagnostics} == dict.fromkeys(
        ("elapsed_s", "worker_pid", "worker_tag"), ROWS)


def _corrupt_page(data: bytes) -> bytes:
    footer = int.from_bytes(data[-8:-4], "little") + 8
    return data[:4] + b"\xff" * (len(data) - footer - 4) + data[-footer:]  # valid footer, destroyed column data


@by_variant
@pytest.mark.parametrize("damage", [lambda d: b"", lambda d: b"not parquet", lambda d: d[:-9], _corrupt_page],
                         ids=["empty", "not parquet", "truncated", "column data"])
def test_damaged_files_are_invalid(tmp_path, tables, variant, damage):
    good = T.write_table(tmp_path / "good.parquet", DET, tables[DET.name], variant=variant)
    bad = tmp_path / "bad.parquet"
    bad.write_bytes(damage(good.read_bytes()))
    for a, b, sides in ((good, bad, ["B"]), (bad, good, ["A"]), (bad, bad, ["A", "B"])):
        r = C.compare_table_files(DET, a, b)
        assert r.outcome is INV and [p[0] for p in r.problems] == sides and r.deterministic_content_identical is None
    assert r.byte_identical is True                                       # identical bytes never excuse invalid files


def test_missing_paths_and_wrong_schema_are_invalid(tmp_path, tables):
    good = T.write_table(tmp_path / "good.parquet", DET, tables[DET.name], variant=ZSTD)
    r = C.compare_table_files(DET, good, tmp_path / "absent.parquet")
    assert r.outcome is INV and "B: file missing" in r.problems[0] and r.byte_identical is None
    assert r.sha256_a is not None and r.sha256_b is None
    assert C.compare_table_files(DET, tmp_path, good).problems[0].startswith("A: file cannot be read")
    newer = T.TableSchema(DET.name, 2, DET.kind, DET.columns)
    fewer = T.TableSchema(DET.name, 1, DET.kind, DET.columns[:-1])
    for schema in (newer, fewer, MEAS):                                   # version, column set, another table
        r = C.compare_table_files(schema, good, good)
        assert r.outcome is INV and len(r.problems) == 2


# ------------------------------------------------------------------------------------------ parity with the probe
def _probe_report(folder, schema, cols, variant) -> dict:
    """The parts of a probe report that its ``compare`` reads, for one table file."""
    key = f"{schema.name}_{ROWS}"
    path = f"reference/{variant.value}/{key}.parquet"
    data = T.write_table(folder / path, schema, cols, variant=variant).read_bytes()
    entry = {"key": key, "table": schema.name, "rows": ROWS, "path": path, "sha256": D.sha256(data), "bytes": len(data),
             "deterministic_identity": D._identity(schema, cols, variant, data), "footer": T.footer_summary(data),
             "schema_fields": D._schema_fields(data),
             "decoded": D.table_digest(schema, T.read_table_bytes(data, schema), deterministic_only=True)}
    return {"schema": D.REPORT_SCHEMA, "probe_version": D.PROBE_VERSION, "writer": D.writer_record(),
            "pyarrow_build": {"version": D.EXPECTED_PYARROW},
            "inputs": {"seed": D.PROBE_SEED, "sizes": [ROWS], "tables": {}, "digests": {}},
            "variants": {variant.value: {"files": [entry]}}}


def _null_row(cols, name):
    return int(np.flatnonzero(np.ma.getmaskarray(cols[name]))[1])


PARITY = {
    "unchanged": (DET, lambda c: c, EQ),
    "float 1 ulp": (DET, lambda c: edited(c, "f64", 10, np.nextafter(c["f64"][10], np.inf)), EQ),
    "signed zero": (DET, lambda c: edited(c, "f64", 0, 0.0), EQ),
    "float outside": (DET, lambda c: edited(c, "f64", 10, c["f64"][10] * (1 + 1e-9)), NE),
    "integer": (DET, lambda c: edited(c, "i64", 40, 5), NE),
    "boolean": (DET, lambda c: edited(c, "flag", 40, not c["flag"][40]), NE),
    "string": (DET, lambda c: edited(c, "s_hi", 40, "changed"), NE),
    "date": (DET, lambda c: edited(c, "d", 40, np.datetime64("1999-09-09", "D")), NE),
    "integer mask": (DET, lambda c: edited(c, "i64_n", _null_row(c, "i64_n"), 5), NE),
    "float mask": (DET, lambda c: edited(c, "f64_n", _null_row(c, "f64_n"), 5.0), NE),
    "process values": (MEAS, other_process, EQ),
    "measurement table, deterministic column": (MEAS, lambda c: edited(c, "i64", 40, 5), NE),
}


@pytest.mark.parametrize("case", PARITY)
def test_same_verdict_as_the_probe(tmp_path, tables, case):
    schema, change, expected = PARITY[case]
    cols_a = tables[schema.name]
    a = _probe_report(tmp_path / "a", schema, cols_a, ZSTD)
    b = _probe_report(tmp_path / "b", schema, change(cols_a), ZSTD)
    probe = D.compare_reports(a, b, tmp_path / "a", tmp_path / "b")
    entry = probe["variants"]["zstd3"]["files"][0]
    path = a["variants"]["zstd3"]["files"][0]["path"]
    r = C.compare_table_files(schema, tmp_path / "a" / path, tmp_path / "b" / path)
    assert probe["valid"] and r.outcome is expected and r.outcome.value == entry["outcome"]
    assert r.byte_identical == entry["byte_identical"]
    assert r.deterministic_content_identical == entry["deterministic_identity_equal"]
    for c in r.columns:
        verdict = entry["columns"][c.name]
        assert (c.status is C.ColumnStatus.IDENTICAL) == (verdict == "identical")
        if isinstance(verdict, dict) and c.n_mask_differences == 0:
            assert (c.n_values_differing, c.n_outside_tolerance) == (verdict["differing_bit_patterns"],
                                                                     verdict["outside_tolerance"])
