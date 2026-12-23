"""Phase 3 M2.4b: regression tests for the Parquet determinism probe (``persistence/determinism.py``).

The probe itself is not changed by these tests and no Parquet variant is selected. To stay fast, the battery runs at
the small sizes 0, 1 and 1,230 rows (``PROBE_SIZES`` patched for the test only); the approved sizes, including
200,000 rows, are covered by the pinned logical input digests, the generator checks and the dictionary-fallback
check. Child-process conditions run for real once (module fixture); failure handling is tested with controlled,
synthetic child results. Comparison tests use the A-58 criteria with the approved A-40 ``floats_agree`` tolerance;
when reference folders are given, ``compare`` first verifies every referenced file against its report.

Pytest's temporary folders can lie inside a Git working tree that belongs to the machine, not to the test (on the
Windows acceptance laptop, %TEMP% is inside the working tree of the home-folder repository C:\\Users\\ASUS\\.git).
Tests that run the battery therefore limit the probe's Git-worktree guard to pytest's own temporary tree
(``scoped_guard``); the guard tests themselves use the unpatched guard.
"""
from __future__ import annotations

import copy
import json
import locale
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from budget_adaptation.persistence import determinism as D
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.jsonio import read_json

REPO = Path(__file__).resolve().parents[2]
REAL_GUARD = D._inside_git_worktree                      # the production guard, before any test patches it
SCRIPT = REPO / "scripts" / "phase3_determinism_probe.py"
SMALL = (0, 1, 1230)
VARIANTS = [T.ParquetVariant.ZSTD3, T.ParquetVariant.NONE]
CONDITION_IDS = ["G01", *(f"P{i:02d}" for i in range(1, 13)), *(f"C{i:02d}" for i in range(1, 11))]

# Logical input digests at the approved sizes: identical in the Linux and Windows M2.4a runs (4a70e89).
PINNED_INPUT_DIGESTS = {
    "probe_deterministic_0": "2f3bca0e62c95fc358321e7dc9d22377650588e394f61de76cf9511a7f08f5ee",
    "probe_deterministic_1": "1bb6eea7cbfd52b6d260f68840aa38ab98d919c5098336a6ff7f79ec33a2aa96",
    "probe_deterministic_1230": "0e4a28fdd06749299c9824abede9e51f98284b61379fa4f56fb4bb8f048eb3e3",
    "probe_deterministic_200000": "b19b2e5f17937730cfbfb636f3cd4030005f656d5d62bfade2f1575e3773ef8d",
    "probe_measurement_0": "508aa2ff3876bb76fc7fc50853d4705823405a1d25498ee566fe7a28a0bc7efb",
    "probe_measurement_1": "f947786e1f84f0f8b8b3cf9e91393a3c8e6de09ef9e0ef61e592f51f20b2a059",
    "probe_measurement_1230": "c7f3dfe8f187e42fde23694fbe46c4dc7a3ac126a8677c5fdb338b8185f2f1c4",
    "probe_measurement_200000": "12d2d45d22ff4a2bfee38b556e5762ef0cba5d1c62a1987bde3684822f76019f",
}


# ------------------------------------------------------------------------------------------------ helpers
def _within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def scoped_guard(root: Path):
    """The probe's ``.git`` ancestor rule, limited to ``root`` (pytest's temporary tree)."""
    root = Path(root).resolve()

    def guard(path: Path) -> bool:
        p = Path(path)
        return any((q / ".git").exists() for q in [p, *p.parents] if _within(q, root))
    return guard


def quiet(_msg: str) -> None:
    pass


def small_inputs(tag: str = "test") -> dict:
    return {rows: D.build_inputs(rows, tag) for rows in SMALL}


def flaky_writer(monkeypatch, *, when=None):
    """Make ``T.table_bytes`` produce valid but different bytes on alternate calls (or whenever ``when()`` holds)."""
    real, opts = T.table_bytes, T.PARQUET_WRITER_OPTIONS
    alt = type(opts)({**opts, "write_statistics": False})
    calls = {"n": 0}

    def table_bytes(schema, cols, *, variant=None):
        calls["n"] += 1
        differ = when() if when is not None else calls["n"] % 2 == 0
        monkeypatch.setattr(T, "PARQUET_WRITER_OPTIONS", alt if differ else opts)
        try:
            return real(schema, cols, variant=variant)
        finally:
            monkeypatch.setattr(T, "PARQUET_WRITER_OPTIONS", opts)
    monkeypatch.setattr(T, "table_bytes", table_bytes)


def outcomes(conds: list[dict]) -> dict:
    return {c["id"]: c["outcome"] for c in conds}


def file_entry(report: dict, variant: str, key: str) -> dict:
    return next(f for f in report["variants"][variant]["files"] if f["key"] == key)


def predicted_locale(candidates) -> str:
    """Decimal point of the first candidate locale that a fresh interpreter can apply, or 'none'."""
    code = ("import locale, sys\n"
            "for c in sys.argv[1:]:\n"
            "    try:\n"
            "        locale.setlocale(locale.LC_ALL, c)\n"
            "        print(locale.localeconv()['decimal_point']); break\n"
            "    except locale.Error:\n"
            "        pass\n"
            "else:\n"
            "    print('none')\n")
    out = subprocess.run([sys.executable, "-c", code, *candidates], capture_output=True, text=True, timeout=120)
    return out.stdout.strip()


# ------------------------------------------------------------------------------------------------ fixtures
@pytest.fixture(scope="module")
def probe_run(tmp_path_factory):
    """One complete probe run (both variants, all 23 conditions, 10 real child processes) at the small sizes."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(D, "PROBE_SIZES", SMALL)
        mp.setattr(D, "_inside_git_worktree", scoped_guard(tmp_path_factory.getbasetemp()))
        out = tmp_path_factory.mktemp("probe") / "run"
        code, report = D.run_probe(out, VARIANTS, [], log=quiet)
    return {"out": out, "code": code, "report": report}


@pytest.fixture(scope="module")
def approved_inputs():
    return {rows: D.build_inputs(rows, "approved") for rows in D.PROBE_SIZES}


@pytest.fixture
def fast_probe(monkeypatch, tmp_path):
    """Patch the probe for quick in-process CLI runs: small sizes, guard scoped to tmp, baseline child only."""
    monkeypatch.setattr(D, "PROBE_SIZES", SMALL)
    monkeypatch.setattr(D, "_inside_git_worktree", scoped_guard(tmp_path))
    monkeypatch.setattr(D, "CHILD_CONDITIONS", {"C01": D.CHILD_CONDITIONS["C01"]})
    return tmp_path


# ============================================================================== 1. deterministic input identity
def test_pinned_logical_input_digests_at_approved_sizes(approved_inputs):
    assert D.PROBE_SIZES == (0, 1, 1230, 200_000) and D.PROBE_SEED == 20261224
    got = {f"{s.name}_{rows}": D.input_record(s, by_table[s.name])["deterministic"]["sha256"]
           for rows, by_table in approved_inputs.items() for s in D.PROBE_TABLES}
    assert got == PINNED_INPUT_DIGESTS


def test_inputs_rebuild_identically_and_have_exact_types(approved_inputs):
    for rows in SMALL:
        again = D.build_inputs(rows, "other-tag")
        for s in D.PROBE_TABLES:
            assert (D.input_record(s, again[s.name])["deterministic"]
                    == D.input_record(s, approved_inputs[rows][s.name])["deterministic"])
            assert T.validate_columns(s, approved_inputs[rows][s.name]) == rows
            assert list(approved_inputs[rows][s.name]) == list(s.names())


def test_generator_covers_special_values_nulls_and_cardinality(approved_inputs):
    det = approved_inputs[200_000][D.PROBE_DETERMINISTIC.name]
    f = det["f64"]
    bits = f.view(np.int64)
    assert bits[0] == np.float64(-0.0).view(np.int64)                         # negative zero, sign bit kept
    for h in D.FLOAT_SPECIALS_HEX:                                         # every special value, bit for bit
        assert (bits == np.float64(float.fromhex(h)).view(np.int64)).any(), h
    specials = [abs(float.fromhex(h)) for h in D.FLOAT_SPECIALS_HEX]
    assert any(1e299 < x < 1e301 for x in specials) and any(1e-301 < x < 1e-299 for x in specials)
    assert 1.7976931348623157e308 in specials and 5e-324 in specials
    assert np.isfinite(f).all() and (np.abs(f[f != 0]) < 2.2250738585072014e-308).sum() > 2   # subnormals
    assert det["i64"][0] == np.iinfo(np.int64).min and np.iinfo(np.int64).max in det["i64"]
    for name in ("i64_n", "f64_n", "flag_n", "s_n", "d_n"):
        m = np.ma.getmaskarray(det[name])
        assert m[0] and 0.07 < m.mean() < 0.13
    assert len(set(det["s_rep"].tolist())) == len(D.REASON_VOCABULARY)
    assert len(set(det["s_hi"].tolist())) > 199_000
    assert {"", "नमस्ते", "😀🚀", "\u00e9", "e\u0301"} <= set(det["s_hi"].tolist())
    one = approved_inputs[1][D.PROBE_DETERMINISTIC.name]
    assert all(np.ma.getmaskarray(one[n]).all() for n in ("i64_n", "f64_n", "flag_n", "s_n", "d_n"))


def test_high_cardinality_strings_exercise_dictionary_fallback(approved_inputs):
    """At 200,000 rows the s_hi dictionary page reaches the 1 MiB limit, so the writer falls back to plain pages.

    Checked on the uncompressed variant, where page sizes are visible in the footer offsets (encoding happens before
    compression, so the zstd3 variant takes the same path).
    """
    s = D.PROBE_DETERMINISTIC
    data = T.table_bytes(s, approved_inputs[200_000][s.name], variant=T.ParquetVariant.NONE)
    rg = pq.read_metadata(pa.BufferReader(data)).row_group(0)
    cols = {rg.column(i).path_in_schema: rg.column(i) for i in range(rg.num_columns)}
    dict_size = {n: c.data_page_offset - c.dictionary_page_offset for n, c in cols.items() if c.has_dictionary_page}
    limit = T.PARQUET_WRITER_OPTIONS["dictionary_pagesize_limit"]
    assert limit <= dict_size["s_hi"] < limit + 65_536                     # dictionary full: fallback to plain
    assert cols["s_hi"].total_uncompressed_size > 4 * limit                # most values stored outside the dictionary
    assert dict_size["s_rep"] < 1_024                                      # 8 repeated strings: small dictionary


# ============================================================================== 2. masked values and digests
@pytest.mark.parametrize("column,junk", [("i64_n", 987654321), ("f64_n", float("nan")), ("flag_n", True),
                                        ("s_n", "JUNK"), ("d_n", np.datetime64("NaT", "D"))])
def test_logical_digest_ignores_values_under_masks(column, junk):
    s = D.PROBE_DETERMINISTIC
    spec = next(c for c in s.columns if c.name == column)
    cols = D.deterministic_columns(s, 1230)
    v = cols[column]
    data, mask = np.ma.getdata(v).copy(), np.ma.getmaskarray(v).copy()
    data[mask] = junk
    assert D.column_digest(spec, np.ma.MaskedArray(data, mask=mask)) == D.column_digest(spec, v)
    flipped = mask.copy()
    flipped[np.argmax(~mask)] = True                                       # mask one more observed value
    assert D.column_digest(spec, np.ma.MaskedArray(data, mask=flipped)) != D.column_digest(spec, v)


def test_logical_digest_detects_unmasked_changes_and_negative_zero():
    s = D.PROBE_DETERMINISTIC
    spec = next(c for c in s.columns if c.name == "f64")
    v = D.deterministic_columns(s, 10)["f64"]
    w = v.copy()
    w[0] = 0.0                                                             # -0.0 -> +0.0 is a change
    assert D.column_digest(spec, w) != D.column_digest(spec, v)
    sspec = next(c for c in s.columns if c.name == "s_hi")
    strings = D.deterministic_columns(s, 10)["s_hi"]
    other = strings.copy()
    other[8] = "e\u0301" if strings[8] != "e\u0301" else "\u00e9"         # Unicode normalisation forms differ
    assert D.column_digest(sspec, other) != D.column_digest(sspec, strings)


@pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.value)
def test_writer_ignores_values_under_masks(variant):
    for s in D.PROBE_TABLES:
        cols = D.build_inputs(1230, "x")[s.name]
        junk = D._junk_under_masks(s, cols)
        assert T.table_bytes(s, junk, variant=variant) == T.table_bytes(s, cols, variant=variant)


# ============================================================================== 3. measurement identity
def test_measurement_input_identity_excludes_process_values():
    s = D.PROBE_MEASUREMENT
    a = D.build_inputs(1230, "process-a")[s.name]
    b = dict(a)
    b.update(D.process_columns(1230, 9.5, os.getpid() + 7, "process-b"))
    ra, rb = D.input_record(s, a), D.input_record(s, b)
    assert ra["deterministic"] == rb["deterministic"]
    assert set(ra["deterministic"]["columns"]) == {c.name for c in s.deterministic_columns()}
    assert ra["process_values_sha256"] != rb["process_values_sha256"]
    assert "process_values_sha256" not in D.input_record(D.PROBE_DETERMINISTIC,
                                                         D.build_inputs(1, "x")[D.PROBE_DETERMINISTIC.name])


@pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.value)
@pytest.mark.parametrize("rows", SMALL)
def test_measurement_digest_ignores_measured_and_provenance_columns(variant, rows):
    s = D.PROBE_MEASUREMENT
    a = D.build_inputs(rows, "a")[s.name]
    b = dict(a)
    b.update(D.process_columns(rows, 123.25, os.getpid() + 1, "b"))
    assert T.deterministic_digest(s, a, variant=variant) == T.deterministic_digest(s, b, variant=variant)
    full_equal = T.table_bytes(s, a, variant=variant) == T.table_bytes(s, b, variant=variant)
    assert full_equal == (rows == 0)                       # whole files differ once there are process values


# ============================================================================== 4. in-process conditions
@pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.value)
def test_in_process_battery_passes(tmp_path, variant):
    stats = {}
    res = D._run_variant(variant, small_inputs(), tmp_path / "out", tmp_path / "scratch", quiet, stats)
    got = outcomes(res["conditions"])
    assert list(got) == [f"P{i:02d}" for i in range(1, 13)]
    assert set(got.values()) == {D.PASS}, got
    assert len(res["files"]) == 2 * len(SMALL)
    assert not any((tmp_path / "scratch").rglob("*.parquet"))             # scratch files were discarded
    assert stats["scratch_folder_max_bytes"] > 0


def test_nondeterministic_writer_is_detected(tmp_path, monkeypatch):
    flaky_writer(monkeypatch)
    res = D._run_variant(T.ParquetVariant.ZSTD3, small_inputs(), tmp_path / "out", tmp_path / "scratch", quiet, {})
    failed = {c["id"] for c in res["conditions"] if c["outcome"] == D.FAIL}
    assert {"P01", "P02", "P04", "P05", "P06"} <= failed
    assert "P03" not in failed and "P10" not in failed     # content still round-trips; pq.write_table not patched


def test_environment_dependent_writer_is_detected_by_leak_check(tmp_path, monkeypatch):
    flaky_writer(monkeypatch, when=lambda: bool(os.environ.get(D.SENTINEL_ENV)))
    monkeypatch.delenv(D.SENTINEL_ENV, raising=False)
    res = D._run_variant(T.ParquetVariant.NONE, small_inputs(), tmp_path / "out", tmp_path / "scratch", quiet, {})
    got = outcomes(res["conditions"])
    assert got["P12"] == D.FAIL and got["P01"] == D.PASS
    assert any("bytes differ with a sentinel environment" in p for p in
               next(c for c in res["conditions"] if c["id"] == "P12")["details"]["problems"])
    assert D.SENTINEL_ENV not in os.environ                                # environment restored


def test_leak_search_finds_needles_in_raw_bytes():
    assert D._search(b"xx" + "BAMASNTLabc".encode("utf-16-le") + b"yy", ["BAMASNTLabc"]) == ["utf-16-le:11-char needle"]
    assert D._search(b"BAMASNTLabc", ["BAMASNTLabc"]) == ["utf-8:11-char needle"]
    assert D._search(b"nothing here", ["BAMASNTLabc"]) == []


@pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.value)
def test_footer_contract_detects_violations(tmp_path, variant):
    s = D.PROBE_DETERMINISTIC
    cols = D.build_inputs(1230, "x")[s.name]
    good = T.table_bytes(s, cols, variant=variant)
    assert D._footer_problems(s, variant, good, 1230) == []
    other = T.ParquetVariant.NONE if variant is T.ParquetVariant.ZSTD3 else T.ParquetVariant.ZSTD3
    assert any("compression" in p for p in D._footer_problems(s, other, good, 1230))
    table = T._arrow_table(s, cols)
    for label, kwargs, extra in (("extra key", {}, {"bama.extra": "1"}),
                                 ("two row groups", {"row_group_size": 1000}, {})):
        sink = pa.BufferOutputStream()
        w = pq.ParquetWriter(sink, s.arrow_schema(), **T.PARQUET_WRITER_OPTIONS, **T.PARQUET_VARIANT_OPTIONS[variant])
        w.write_table(table, row_group_size=kwargs.get("row_group_size", T.ROW_GROUP_SIZE))
        w.add_key_value_metadata({**s.footer_metadata(), **extra})
        w.close()
        assert D._footer_problems(s, variant, sink.getvalue().to_pybytes(), 1230), label


def test_arrow_threads_restored_after_exception_and_nesting():
    before = (pa.cpu_count(), pa.io_thread_count())
    with pytest.raises(RuntimeError):
        with D.arrow_threads(1, 1) as inside:
            assert inside == {"cpu_count": 1, "io_thread_count": 1}
            with D.arrow_threads(3, 2):
                assert (pa.cpu_count(), pa.io_thread_count()) == (3, 2)
            assert (pa.cpu_count(), pa.io_thread_count()) == (1, 1)
            raise RuntimeError("boom")
    assert (pa.cpu_count(), pa.io_thread_count()) == before


# ============================================================================== 5. full run (real child processes)
def test_full_run_report_structure_and_outcomes(probe_run):
    r = probe_run["report"]
    assert probe_run["code"] == 0
    assert r["schema"] == D.REPORT_SCHEMA and r["inputs"]["sizes"] == list(SMALL)
    assert r["writer"]["selected_variant"] is None and r["summary"]["selected_variant"] is None
    assert T.SELECTED_PARQUET_VARIANT is None
    for v in ("zstd3", "none"):
        got = outcomes(r["variants"][v]["conditions"])
        assert list(got) == CONDITION_IDS
        assert not [c for c, o in got.items() if o == D.FAIL]
        assert all(got[c] == D.PASS for c in CONDITION_IDS if c not in ("C06", "C07")), got
    assert read_json(probe_run["out"] / "report.json") == r
    ref = probe_run["out"] / "reference"
    assert sorted(p.relative_to(ref).as_posix() for p in ref.rglob("*.parquet")) == sorted(
        f"{v}/{s.name}_{n}.parquet" for v in ("zstd3", "none") for s in D.PROBE_TABLES for n in SMALL)


def test_child_processes_apply_each_requested_change(probe_run):
    conds = {c["id"]: c for c in probe_run["report"]["variants"]["zstd3"]["conditions"]}
    eff = {cid: conds[cid]["details"]["effective"] for cid in ("C01", "C02", "C03", "C04", "C05", "C10")}
    assert eff["C01"]["hash"]["PYTHONHASHSEED"] == "0" and eff["C01"]["hash"]["hash_randomization"] == 0
    assert eff["C02"]["hash"]["PYTHONHASHSEED"] == "1"
    assert eff["C02"]["hash"]["hash_of_probe_string"] != eff["C01"]["hash"]["hash_of_probe_string"]
    assert eff["C03"]["hash"]["PYTHONHASHSEED"] is None and eff["C03"]["hash"]["hash_randomization"] == 1
    assert eff["C04"]["timezone"]["utc_offset_at_1700000000"] == "+0530"
    assert eff["C05"]["timezone"]["utc_offset_at_1700000000"] == "-0500"
    assert eff["C10"]["arrow_pools_inside"] == {"cpu_count": 1, "io_thread_count": 1}
    for cid in ("C02", "C03", "C04", "C05", "C08", "C09", "C10"):        # one change only: rest is baseline
        e = conds[cid]["details"]["effective"]
        if cid not in ("C04", "C05"):
            assert e["timezone"]["timezone_s"] == 0
        if cid not in ("C02", "C03"):
            assert e["hash"]["PYTHONHASHSEED"] == "0"
        assert e["locale_applied"] == "C"
    assert all(c["exit_code"] == 0 for c in probe_run["report"]["measurements"]["children"])


@pytest.mark.parametrize("cid,candidates", [("C06", D.LOCALE_DE), ("C07", D.LOCALE_TR)])
def test_locale_conditions_exercised_exactly_when_the_locale_exists(probe_run, cid, candidates):
    decimal = predicted_locale(candidates)
    for v in ("zstd3", "none"):
        c = next(x for x in probe_run["report"]["variants"][v]["conditions"] if x["id"] == cid)
        e = c["details"]["effective"]
        if decimal == ",":
            assert c["outcome"] == D.PASS and e["locale_applied"] in candidates and e["locale"]["decimal_point"] == ","
        else:
            assert c["outcome"] == D.NOT_EXERCISED and e["locale_applied"] is None
            assert any(cid in x for x in probe_run["report"]["summary"]["limitations"])


# ============================================================================== 6. child-condition evaluation
def synthetic_child(report: dict, cid: str, variant: str = "zstd3", **over) -> dict:
    files = report["variants"][variant]["files"]
    res = {"context": {"timezone": {"timezone_s": 0, "utc_offset_at_1700000000": "+0000"},
                       "locale": {"decimal_point": "."},
                       "hash": {"PYTHONHASHSEED": "0", "hash_randomization": 0, "hash_of_probe_string": 11},
                       "arrow_pools": {"cpu_count": 2, "io_thread_count": 8}},
           "arrow_pools_after": {"cpu_count": 2, "io_thread_count": 8}, "arrow_pools_inside": None,
           "locale_applied": "C", "locale_requested": ["C"], "same_package": True, "sentinel_in_env": True,
           "cwd_as_requested": True,
           "inputs": {k: x["deterministic"]["sha256"] for k, x in report["inputs"]["digests"].items()},
           "variants": {variant: {f["key"]: {"sha256": f["sha256"],
                                             "deterministic_identity": f["deterministic_identity"],
                                             "decoded": f["decoded"]["sha256"], "leaks": []} for f in files}}}
    res.update(over)
    return {"id": cid, "description": "synthetic", "exit_code": 0, "stderr_tail": "", "result": res}


def evaluate(report: dict, *children, variant: str = "zstd3") -> dict:
    inputs = {k: x["deterministic"]["sha256"] for k, x in report["inputs"]["digests"].items()}
    return outcomes(D._child_conditions(T.ParquetVariant(variant), list(children),
                                        report["variants"][variant]["files"], inputs))


def _first(report, table="probe_deterministic"):
    return next(f["key"] for f in report["variants"]["zstd3"]["files"] if f["key"].startswith(table) and f["rows"] > 0)


def _mutate(child, path, value):
    target = child["result"]
    for k in path[:-1]:
        target = target[k]
    target[path[-1]] = value
    return child


def _set(path, value):
    return lambda r, c: _mutate(c, path, value)


def _set_file(field, value, table="probe_deterministic"):
    return lambda r, c: _mutate(c, ["variants", "zstd3", _first(r, table), field], value)


def _both(*fns):
    def apply(r, c):
        for fn in fns:
            c = fn(r, c)
        return c
    return apply


def _drop_file(r, c):
    c["result"]["variants"]["zstd3"].pop(_first(r))
    return c


ONE_THREAD = {"cpu_count": 1, "io_thread_count": 1}
CHILD_CASES = [
    # (case, condition id, mutation of a synthetic child result, expected outcome)
    ("untampered", "C01", lambda r, c: c, D.PASS),
    ("decoded content differs", "C01", _set_file("decoded", "0" * 64), D.FAIL),
    ("file bytes differ", "C02", _set_file("sha256", "1" * 64), D.FAIL),
    ("measurement identity differs", "C02", _set_file("deterministic_identity", "2" * 64, "probe_measurement"), D.FAIL),
    ("measurement full-file bytes differ only", "C08", _set_file("sha256", "3" * 64, "probe_measurement"), D.PASS),
    ("leak found", "C03", _set_file("leaks", ["utf-8:24-char needle"]), D.FAIL),
    ("missing file", "C02", _drop_file, D.FAIL),
    ("input digest differs", "C02", lambda r, c: _mutate(c, ["inputs", _first(r)], "4" * 64), D.FAIL),
    ("different package", "C02", _set(["same_package"], False), D.FAIL),
    ("sentinel variable missing", "C02", _set(["sentinel_in_env"], False), D.FAIL),
    ("Arrow pools not restored", "C02", _set(["arrow_pools_after"], ONE_THREAD), D.FAIL),
    ("child exit 134", "C04", lambda r, c: {**c, "exit_code": 134}, D.FAIL),
    ("child timed out", "C04", lambda r, c: {**c, "exit_code": None, "result": None}, D.FAIL),
    ("baseline settings not in effect", "C01", _set(["context", "hash", "hash_randomization"], 1), D.FAIL),
    ("time zone not applied", "C04", lambda r, c: c, D.NOT_EXERCISED),
    ("time zone applied", "C04", _set(["context", "timezone", "timezone_s"], -19800), D.PASS),
    ("hash seed same as baseline", "C02",
     _both(_set(["context", "hash", "PYTHONHASHSEED"], "1"), _set(["context", "hash", "hash_randomization"], 1)),
     D.NOT_EXERCISED),
    ("locale not installed", "C06", _both(_set(["locale_applied"], None), _set(["locale_requested"], ["de-DE"])),
     D.NOT_EXERCISED),
    ("locale applied with decimal comma", "C06",
     _both(_set(["locale_applied"], "de-DE"), _set(["context", "locale", "decimal_point"], ",")), D.PASS),
    ("locale applied without decimal comma", "C07", _set(["locale_applied"], "tr-TR"), D.NOT_EXERCISED),
    ("not exercised but content differs", "C06",
     _both(_set(["locale_applied"], None), _set_file("decoded", "5" * 64)), D.FAIL),
    ("Arrow pools at 1 inside", "C10", _set(["arrow_pools_inside"], ONE_THREAD), D.PASS),
    ("Arrow pools not limited", "C10", lambda r, c: c, D.NOT_EXERCISED),
    ("working directory not as requested", "C08", _set(["cwd_as_requested"], False), D.NOT_EXERCISED),
]


@pytest.mark.parametrize("label,cid,mutate,expected", CHILD_CASES, ids=[c[0] for c in CHILD_CASES])
def test_child_condition_evaluation(probe_run, label, cid, mutate, expected):
    r = probe_run["report"]
    baseline = synthetic_child(r, "C01")
    child = mutate(r, synthetic_child(r, cid))
    got = evaluate(r, child) if cid == "C01" else evaluate(r, baseline, child)
    assert got[cid] == expected, label


def test_crashing_child_exits_nonzero(tmp_path):
    proc = subprocess.run([sys.executable, "-P", "-m", "budget_adaptation.persistence.determinism", "child",
                           str(tmp_path / "missing-spec.json")], capture_output=True, text=True, timeout=300,
                          cwd=str(tmp_path))
    assert proc.returncode == 2 and "Traceback" in proc.stderr


# ============================================================================== 7. output-folder guard (unpatched)
def test_output_guard_refuses_unsafe_folders(tmp_path, monkeypatch):
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    (tmp_path / "repo" / "sub").mkdir()
    with pytest.raises(D.ProbeUsageError, match="Git worktree"):
        D._check_out_dir(tmp_path / "repo" / "sub" / "x")
    (tmp_path / "wt").mkdir()
    (tmp_path / "wt" / ".git").write_text("gitdir: elsewhere\n")             # a worktree's .git is a file
    with pytest.raises(D.ProbeUsageError, match="Git worktree"):
        D._check_out_dir(tmp_path / "wt" / "x")
    (tmp_path / "OneDrive" / "Desktop").mkdir(parents=True)
    monkeypatch.setattr(D, "_inside_git_worktree", scoped_guard(tmp_path))
    with pytest.raises(D.ProbeUsageError, match="OneDrive"):
        D._check_out_dir(tmp_path / "OneDrive" / "Desktop" / "x")
    with pytest.raises(D.ProbeUsageError, match="already exists"):
        D._check_out_dir(tmp_path / "wt")
    with pytest.raises(D.ProbeUsageError, match="parent folder does not exist"):
        D._check_out_dir(tmp_path / "missing" / "x")
    assert D._check_out_dir(tmp_path / "fresh") == tmp_path.resolve() / "fresh"


def test_guard_scoping_keeps_test_git_folders_visible(tmp_path):
    (tmp_path / "a" / ".git").mkdir(parents=True)
    guard = scoped_guard(tmp_path)
    assert guard((tmp_path / "a" / "b").resolve()) and not guard((tmp_path / "c").resolve())


# ============================================================================== 8. command line and exit codes
def test_cli_run_exit_0_and_report(fast_probe, capsys):
    out = fast_probe / "run"
    assert D.main(["run", "--out", str(out), "--variant", "none"]) == 0
    r = read_json(out / "report.json")
    assert list(r["variants"]) == ["none"] and r["summary"]["all_required_passed"] is True
    assert "selected variant: None" in capsys.readouterr().out


def test_cli_required_but_not_exercised_exits_1(fast_probe, monkeypatch):
    monkeypatch.setattr(D, "CHILD_CONDITIONS", {"C01": D.CHILD_CONDITIONS["C01"],
                                                "C06": ("locale that does not exist", {"locale": ("xx-NOPE.none",)})})
    assert D.main(["run", "--out", str(fast_probe / "a"), "--variant", "none"]) == 0
    a = read_json(fast_probe / "a" / "report.json")
    assert a["summary"]["not_exercised"] == {"none": ["C06"]}
    assert a["variants"]["none"]["outcome"] == "pass_with_not_exercised"
    assert D.main(["run", "--out", str(fast_probe / "b"), "--variant", "none", "--require-exercised", "C06"]) == 1
    b = read_json(fast_probe / "b" / "report.json")
    assert b["summary"]["required_but_not_exercised"] == {"none": ["C06"]}
    assert b["summary"]["all_required_passed"] is False


def test_cli_failed_condition_exits_1(fast_probe, monkeypatch):
    flaky_writer(monkeypatch)
    assert D.main(["run", "--out", str(fast_probe / "run"), "--variant", "zstd3"]) == 1
    r = read_json(fast_probe / "run" / "report.json")
    assert "P01" in r["summary"]["failed"]["zstd3"] and r["variants"]["zstd3"]["outcome"] == D.FAIL


@pytest.mark.parametrize("case", ["pyarrow version", "unknown condition", "existing folder", "git worktree"])
def test_cli_usage_and_environment_errors_exit_2(fast_probe, monkeypatch, case):
    args = ["run", "--out", str(fast_probe / "x")]
    if case == "pyarrow version":
        monkeypatch.setattr(D, "EXPECTED_PYARROW", "0.0.0")
    elif case == "unknown condition":
        args += ["--require-exercised", "C99"]
    elif case == "existing folder":
        (fast_probe / "x").mkdir()
    else:
        (fast_probe / ".git").mkdir()
    assert D.main(args) == 2
    assert not (fast_probe / "x" / "report.json").exists()


def test_wrapper_script_runs_as_a_program(probe_run, tmp_path):
    rep = str(probe_run["out"] / "report.json")
    ok = subprocess.run([sys.executable, str(SCRIPT), "compare", rep, rep], capture_output=True, text=True,
                        timeout=300, cwd=str(tmp_path))
    assert ok.returncode == 0 and "outcome: equivalent" in ok.stdout
    bad = subprocess.run([sys.executable, str(SCRIPT), "run", "--out", str(probe_run["out"])], capture_output=True,
                         text=True, timeout=300, cwd=str(tmp_path))
    assert bad.returncode == 2 and "already exists" in bad.stderr
    noargs = subprocess.run([sys.executable, str(SCRIPT), "run"], capture_output=True, text=True, timeout=300)
    assert noargs.returncode == 2


# ============================================================================== 9. report comparison (A-58 with A-40)
def test_self_comparison_is_equivalent(probe_run):
    r = probe_run["report"]
    c = D.compare_reports(r, r, probe_run["out"], probe_run["out"])
    assert c["valid"] and c["outcome"] == "equivalent" and c["common_variants"] == ["zstd3", "none"]
    for v in ("zstd3", "none"):
        assert c["variants"][v]["deterministic_tables_byte_identical"] == [3, 3]
        assert c["variants"][v]["measurement_deterministic_identity_equal"] == [3, 3]


@pytest.mark.parametrize("change", ["schema", "probe version", "writer option", "pyarrow version", "seed", "sizes",
                                    "table definition", "input digest"])
def test_incomparable_reports_are_invalid(probe_run, change):
    a = probe_run["report"]
    b = copy.deepcopy(a)
    key = _first(a)
    {"schema": lambda: b.update(schema="other/1"),
     "probe version": lambda: b.update(probe_version=2),
     "writer option": lambda: b["writer"]["options"].update(data_page_size=1),
     "pyarrow version": lambda: b["pyarrow_build"].update(version="25.0.0"),
     "seed": lambda: b["inputs"].update(seed=1),
     "sizes": lambda: b["inputs"].update(sizes=[0]),
     "table definition": lambda: b["inputs"]["tables"]["probe_deterministic"]["columns"].pop(),
     "input digest": lambda: b["inputs"]["digests"][key]["deterministic"].update(sha256="6" * 64)}[change]()
    c = D.compare_reports(a, b)
    assert not c["valid"] and c["outcome"] == "invalid" and c["problems"]


def _tamper(report, variant, key, fn):
    b = copy.deepcopy(report)
    fn(file_entry(b, variant, key))
    return b


@pytest.mark.parametrize("label,fn,expected", [
    ("discrete column", lambda e: e["decoded"]["columns"].update(s_hi="7" * 64), "not_equivalent"),
    ("null mask of an int column", lambda e: e["decoded"]["columns"].update(i64_n="7" * 64), "not_equivalent"),
    ("date column", lambda e: e["decoded"]["columns"].update(d="7" * 64), "not_equivalent"),
    ("schema fields", lambda e: e["schema_fields"][0].__setitem__(1, "int32"), "not_equivalent"),
    ("footer metadata", lambda e: e["footer"]["metadata"].update({"bama.schema_version": "2"}), "not_equivalent"),
    ("row groups", lambda e: e["footer"].update(num_row_groups=2), "not_equivalent"),
    ("float column without files", lambda e: e["decoded"]["columns"].update(f64="7" * 64), "undetermined"),
    ("bytes only", lambda e: e.update(sha256="7" * 64), "equivalent"),
    ("measurement projection bytes only", None, "equivalent"),
])
def test_comparison_criteria(probe_run, label, fn, expected):
    a = probe_run["report"]
    if fn is None:
        key = _first(a, "probe_measurement")
        b = _tamper(a, "zstd3", key, lambda e: e.update(sha256="8" * 64, deterministic_identity="8" * 64))
    else:
        key = "probe_deterministic_1230"
        b = _tamper(a, "zstd3", key, fn)
    c = D.compare_reports(a, b)
    entry = next(f for f in c["variants"]["zstd3"]["files"] if f["key"] == key)
    assert entry["outcome"] == expected, label
    assert c["variants"]["zstd3"]["outcome"] == expected and c["variants"]["none"]["outcome"] == "equivalent"
    if label == "bytes only":
        assert entry["byte_identical"] is False
        assert c["variants"]["zstd3"]["deterministic_tables_byte_identical"] == [2, 3]


def test_missing_file_entry_and_missing_variant(probe_run):
    a = probe_run["report"]
    b = copy.deepcopy(a)
    b["variants"]["zstd3"]["files"] = [f for f in b["variants"]["zstd3"]["files"] if f["key"] != "probe_measurement_1"]
    c = D.compare_reports(a, b)
    assert c["variants"]["zstd3"]["outcome"] == "not_equivalent" and c["outcome"] == "not_equivalent"
    b = copy.deepcopy(a)
    del b["variants"]["zstd3"]
    c = D.compare_reports(a, b)
    assert c["common_variants"] == ["none"] and c["outcome"] == "equivalent"
    del b["variants"]["none"]
    assert D.compare_reports(a, b)["outcome"] == "undetermined"


def _float_case(probe_run, tmp_path, edit):
    """A copy of the run folder whose zstd3 1,230-row deterministic file has edited float columns."""
    a, src = probe_run["report"], probe_run["out"]
    dst = tmp_path / "b"
    shutil.copytree(src / "reference", dst / "reference")
    s, v, key = D.PROBE_DETERMINISTIC, T.ParquetVariant.ZSTD3, "probe_deterministic_1230"
    cols = dict(T.read_table_bytes((src / "reference" / "zstd3" / f"{key}.parquet").read_bytes(), s))
    edit(cols)
    path = dst / "reference" / "zstd3" / f"{key}.parquet"
    path.unlink()
    T.write_table(path, s, cols, variant=v)
    data = path.read_bytes()
    record = {"sha256": D.sha256(data), "bytes": len(data), "deterministic_identity": D.sha256(data),
              "footer": T.footer_summary(data), "decoded": D.table_digest(s, cols, deterministic_only=True)}
    b = _tamper(a, "zstd3", key, lambda e: e.update(record))
    c = D.compare_reports(a, b, src, dst)
    return next(f for f in c["variants"]["zstd3"]["files"] if f["key"] == key), c


def _normal_index(x: np.ndarray) -> int:
    return int(next(i for i in range(20, len(x)) if 1e-200 < abs(x[i]) < 1e200))


def _edit_float(col, index, fn):
    def edit(cols):
        v = np.ma.getdata(cols[col]).copy()
        i = index(v)
        v[i] = fn(v[i])
        cols[col] = np.ma.MaskedArray(v, mask=np.ma.getmaskarray(cols[col])) if np.ma.isMaskedArray(cols[col]) else v
    return edit


@pytest.mark.parametrize("label,edit,agree", [
    ("1 ULP", _edit_float("f64", _normal_index, lambda x: np.nextafter(x, np.inf)), True),
    ("relative 5e-13", _edit_float("f64", _normal_index, lambda x: x * (1 + 5e-13)), True),
    ("relative 2e-12", _edit_float("f64", _normal_index, lambda x: x * (1 + 2e-12)), False),
    ("relative 1e-9", _edit_float("f64", _normal_index, lambda x: x * (1 + 1e-9)), False),
    ("absolute 5e-16 at zero", _edit_float("f64", lambda v: 1, lambda x: 5e-16), True),
    ("absolute 2e-15 at zero", _edit_float("f64", lambda v: 1, lambda x: 2e-15), False),
    ("nullable float 1 ULP", _edit_float("f64_n", _normal_index, lambda x: np.nextafter(x, -np.inf)), True),
])
def test_float_columns_use_the_a40_tolerance(probe_run, tmp_path, label, edit, agree):
    entry, c = _float_case(probe_run, tmp_path, edit)
    col = "f64_n" if label.startswith("nullable") else "f64"
    detail = entry["columns"][col]
    assert detail["differing_bit_patterns"] == 1 and detail["a40_agree"] is agree, (label, detail)
    assert entry["outcome"] == ("equivalent" if agree else "not_equivalent")
    assert entry["byte_identical"] is False


def test_float_null_mask_difference_is_not_equivalent(probe_run, tmp_path):
    def unmask_one(cols):
        v = cols["f64_n"]
        m = np.ma.getmaskarray(v).copy()
        i = int(np.argmax(m[1:])) + 1                                      # a masked position other than row 0
        data = np.ma.getdata(v).copy()
        data[i] = 1.5
        m[i] = False
        cols["f64_n"] = np.ma.MaskedArray(data, mask=m)
    entry, _ = _float_case(probe_run, tmp_path, unmask_one)
    assert entry["columns"]["f64_n"]["a40_agree"] is False and entry["outcome"] == "not_equivalent"


def test_a40_tolerance_is_the_approved_function():
    from budget_adaptation.synthetic import reproducibility as R
    assert (R.REL_TOL, R.ABS_TOL) == (1e-12, 1e-15)
    assert R.floats_agree(1.0, 1.0 + 5e-13) and not R.floats_agree(1.0, 1.0 + 2e-12)
    assert R.floats_agree(0.0, 5e-16) and not R.floats_agree(0.0, 2e-15)


def _flip_byte(path: Path) -> None:
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 0xFF                                           # same size, different content
    path.unlink()
    path.write_bytes(bytes(data))


def _truncate(path: Path) -> None:
    data = path.read_bytes()[:-1]
    path.unlink()
    path.write_bytes(data)


EVIDENCE_CASES = [
    # (case, change to B's folder, change to report B, expected words in the problem)
    ("missing file", lambda d: (d / "reference/zstd3/probe_deterministic_1230.parquet").unlink(), None, "file missing"),
    ("altered bytes, same size", lambda d: _flip_byte(d / "reference/none/probe_deterministic_1230.parquet"), None,
     "SHA-256"),
    ("wrong size", lambda d: _truncate(d / "reference/zstd3/probe_measurement_1230.parquet"), None, "size"),
    ("report refers to another file", None,
     lambda b: file_entry(b, "zstd3", "probe_deterministic_1230").update(
         path="reference/zstd3/probe_deterministic_1.parquet"),
     "report refers to"),
    ("report path outside its folder", None,
     lambda b: file_entry(b, "none", "probe_deterministic_1").update(path="../report.json"), "report refers to"),
    ("recorded footer does not match the file", None,
     lambda b: file_entry(b, "none", "probe_deterministic_1230")["footer"].update(num_rows=7), "footer"),
]


@pytest.mark.parametrize("label,folder_change,report_change,words", EVIDENCE_CASES, ids=[c[0] for c in EVIDENCE_CASES])
def test_reference_evidence_is_verified_before_comparison(probe_run, tmp_path, label, folder_change, report_change,
                                                          words):
    a, src = probe_run["report"], probe_run["out"]
    dst = tmp_path / "b"
    shutil.copytree(src / "reference", dst / "reference")
    b = copy.deepcopy(a)
    if folder_change:
        folder_change(dst)
    if report_change:
        report_change(b)
    c = D.compare_reports(a, b, src, dst)
    assert c["valid"] is False and c["outcome"] == "invalid" and c["variants"] == {}, label
    assert len(c["problems"]) == 1 and c["problems"][0].startswith("report B, ") and words in c["problems"][0]
    assert c["files_verified"]["a"] == 2 * len(D.PROBE_TABLES) * len(SMALL)        # every file of A verified
    rb = tmp_path / "b.json"
    rb.write_bytes(json.dumps(b).encode("utf-8"))
    assert D.main(["compare", str(src / "report.json"), str(rb), "--files-a", str(src), "--files-b", str(dst)]) == 2


def test_one_sided_and_empty_reference_folders_are_verified(probe_run, tmp_path):
    a, src = probe_run["report"], probe_run["out"]
    c = D.compare_reports(a, a, None, src)
    assert c["outcome"] == "equivalent" and c["files_verified"] == {"b": 2 * len(D.PROBE_TABLES) * len(SMALL)}
    c = D.compare_reports(a, a, tmp_path / "empty", None)
    assert c["outcome"] == "invalid" and len(c["problems"]) == 2 * len(D.PROBE_TABLES) * len(SMALL)
    assert all(p.startswith("report A, ") and "file missing" in p for p in c["problems"])


def test_reference_files_must_match_their_report(probe_run, tmp_path):
    """M2.4b finding (fixed): a reference folder whose files do not match the report can never give 'equivalent'."""
    a = probe_run["report"]
    b = _tamper(a, "zstd3", "probe_deterministic_1230", lambda e: e["decoded"]["columns"].update(f64="9" * 64))
    c = D.compare_reports(a, b, probe_run["out"], probe_run["out"])      # B's folder is really A's run folder
    assert c["outcome"] == "invalid" and c["outcome"] != "equivalent"
    assert c["problems"] == [p for p in c["problems"] if p.startswith("report B, zstd3/probe_deterministic_1230: ")]
    assert "decoded content differs" in c["problems"][0]


def test_cli_compare_exit_codes_and_write_once(probe_run, tmp_path):
    out, rep = probe_run["out"], str(probe_run["out"] / "report.json")
    a = probe_run["report"]
    paths = {}
    for name, fn in (("discrete", lambda e: e["decoded"]["columns"].update(s_hi="7" * 64)),
                     ("float", lambda e: e["decoded"]["columns"].update(f64="7" * 64))):
        paths[name] = tmp_path / f"{name}.json"
        paths[name].write_bytes(json.dumps(_tamper(a, "zstd3", "probe_deterministic_1230", fn)).encode("utf-8"))
    invalid = copy.deepcopy(a)
    invalid["probe_version"] = 9
    paths["invalid"] = tmp_path / "invalid.json"
    paths["invalid"].write_bytes(json.dumps(invalid).encode("utf-8"))
    target = tmp_path / "cmp.json"
    assert D.main(["compare", rep, rep, "--out", str(target)]) == 0
    assert read_json(target)["outcome"] == "equivalent"
    assert D.main(["compare", rep, rep, "--out", str(target)]) == 2       # write-once: never overwritten
    assert D.main(["compare", rep, str(paths["discrete"])]) == 1
    assert D.main(["compare", rep, str(paths["float"])]) == 1             # undetermined without files
    # B's report records an f64 digest that its files do not have: invalid evidence, never "equivalent"
    assert D.main(["compare", rep, str(paths["float"]), "--files-a", str(out), "--files-b", str(out)]) == 2
    assert D.main(["compare", rep, rep, "--files-a", str(out), "--files-b", str(out)]) == 0
    assert D.main(["compare", rep, str(paths["invalid"])]) == 2
    assert D.main(["compare", rep, str(tmp_path / "missing.json")]) == 2


def test_production_guard_is_never_left_patched(tmp_path):
    """The pytest-only guard scoping is applied through monkeypatch and undone; the probe's own guard is unchanged."""
    assert D._inside_git_worktree is REAL_GUARD and REAL_GUARD.__module__ == D.__name__
    deep = tmp_path / "r" / "a" / "b" / "c"
    deep.mkdir(parents=True)
    (tmp_path / "r" / ".git").mkdir()
    assert REAL_GUARD(deep) is True                                         # any .git ancestor, at any depth
    with pytest.raises(D.ProbeUsageError, match="Git worktree"):
        D._check_out_dir(deep / "out")


def test_probe_leaves_selection_and_locale_untouched(probe_run):
    assert T.SELECTED_PARQUET_VARIANT is None
    assert locale.setlocale(locale.LC_ALL) == probe_run["report"]["process_context"]["locale"]["LC_ALL"]
