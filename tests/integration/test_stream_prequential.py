"""From a stream through LabelGate to a stored prediction table and back (Phase 3 M3b).

Every write names its Parquet variant; none is selected as a default. Forecasts are fixture values, not a model.
"""
from __future__ import annotations

import dataclasses
import os
import struct
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import budget_adaptation
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.compare import ColumnStatus, Outcome, compare_table_files, compare_tables
from budget_adaptation.persistence.schemas import PREDICTIONS
from budget_adaptation.streams import MISSING_LABEL, WITHHELD_FINAL_TEST, LabelGate, load_real_streams, synthetic_stream
from budget_adaptation.streams.predictions import prediction_table_columns
from budget_adaptation.utils.io import WriteOnceError
from tests.fixtures.streams import SYMBOLS, MiniBuild, small_synthetic, walk

DELAYS = [0, 1, 5, 20]
VARIANTS = [T.ParquetVariant.ZSTD3, T.ParquetVariant.NONE]
REPO = Path(__file__).resolve().parents[2]
by_variant = pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.value)


@pytest.fixture(scope="module")
def build():
    return MiniBuild()


@pytest.fixture(scope="module")
def real(build, tmp_path_factory):
    return load_real_streams(build.write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


@pytest.fixture(scope="module")
def synth():
    return synthetic_stream(small_synthetic())


def table(stream, delay, y_hat=None, config_ref="cfg") -> dict:
    """Columns after a full pass. ``y_hat``: origin -> forecast (default: a unique number per origin)."""
    gate = LabelGate(stream, delay, config_ref=config_ref)
    while True:
        t = gate.clock
        if gate.features() is not None:
            gate.record((y_hat or (lambda s: 1.0 + s / 4096))(t), "fixture-v0")
        gate.take_feedback()
        if not gate.advance():
            break
    gate.finish()
    return prediction_table_columns(gate)


def assert_identical(a: dict, b: dict) -> None:
    """Same dtypes, masks and observed values, bit for bit."""
    assert list(a) == list(b) == list(PREDICTIONS.names())
    for c in PREDICTIONS.columns:
        x, y = a[c.name], b[c.name]
        assert type(x) is type(y) and x.dtype == y.dtype and len(x) == len(y), c.name
        if c.nullable:
            assert type(x) is np.ma.MaskedArray and x.mask.shape == y.mask.shape == (len(x),), c.name
            assert x.mask.tolist() == y.mask.tolist(), c.name
            x, y = x.compressed(), y.compressed()
        assert (x.tolist() == y.tolist() if x.dtype == object else x.tobytes() == y.tobytes()), c.name


# ------------------------------------------------------------------ round trip
@by_variant
@pytest.mark.parametrize("delay", DELAYS)
def test_round_trip(real, synth, tmp_path, delay, variant):
    for stream in (*real.values(), synth):
        for ref in (None, "cfg"):                             # config_ref: only nulls, or none
            cols = table(stream, delay, config_ref=ref)
            path = T.write_table(tmp_path / f"{stream.stream_id}_{ref}.parquet", PREDICTIONS, cols, variant=variant)
            assert_identical(T.read_table(path, PREDICTIONS), cols)


@by_variant
def test_stored_outcomes_and_schema(real, tmp_path, variant):
    path = T.write_table(tmp_path / "t.parquet", PREDICTIONS, table(real["AAA"], 5), variant=variant)
    got = T.read_table(path, PREDICTIONS)
    outcomes = {}
    for i, t in enumerate(got["origin_idx"].tolist()):
        reason = None if got["unavailable_reason"].mask[i] else got["unavailable_reason"][i]
        assert got["y_true"].mask[i] == got["error"].mask[i] == (got["label_status"][i] == "unavailable")
        outcomes.setdefault((got["label_status"][i], reason), []).append(t)
    assert outcomes == {("revealed", None): [t for t in range(90, 129) if t != 100],
                        ("unavailable", MISSING_LABEL): [100], ("unavailable", WITHHELD_FINAL_TEST): [129]}
    facts = T.footer_summary(path)
    assert facts["metadata"] == PREDICTIONS.footer_metadata() and facts["num_rows"] == 40
    assert facts["metadata"]["bama.table_kind"] == "measurement"
    assert {c["compression"] for c in facts["columns"]} == {"ZSTD" if variant.value == "zstd3" else "UNCOMPRESSED"}


@by_variant
def test_empty_table(tmp_path, variant):
    b = MiniBuild(missing_feature=tuple((s, t) for s in SYMBOLS for t in range(90, 130)), missing_target=())
    cols = table(load_real_streams(b.write(tmp_path / "b"), SYMBOLS)["AAA"], 1)
    path = T.write_table(tmp_path / "t.parquet", PREDICTIONS, cols, variant=variant)
    assert_identical(T.read_table(path, PREDICTIONS), cols)
    assert len(cols["y_hat"]) == 0


# ------------------------------------------------------------------ selected variant, write once
def test_without_a_selected_variant_none_is_assumed(real, tmp_path, monkeypatch):
    assert T.SELECTED_PARQUET_VARIANT is T.ParquetVariant.ZSTD3
    monkeypatch.setattr(T, "SELECTED_PARQUET_VARIANT", None)
    cols = table(real["AAA"], 0)
    for call in (lambda: T.write_table(tmp_path / "t.parquet", PREDICTIONS, cols),
                 lambda: T.table_bytes(PREDICTIONS, cols),
                 lambda: T.deterministic_digest(PREDICTIONS, cols)):
        with pytest.raises(T.VariantSelectionPending):
            call()
    assert list(tmp_path.iterdir()) == []


@by_variant
def test_existing_file_is_not_overwritten(real, tmp_path, variant):
    path = T.write_table(tmp_path / "t.parquet", PREDICTIONS, table(real["AAA"], 0), variant=variant)
    before = path.read_bytes()
    with pytest.raises(WriteOnceError):
        T.write_table(path, PREDICTIONS, table(real["AAA"], 1), variant=variant)
    assert path.read_bytes() == before


# ------------------------------------------------------------------ repeatability
@by_variant
@pytest.mark.parametrize("delay", DELAYS)
def test_repeat_runs_are_byte_identical(real, synth, delay, variant):
    for stream in (real["AAA"], synth):
        a, b = table(stream, delay), table(stream, delay)
        assert T.table_bytes(PREDICTIONS, a, variant=variant) == T.table_bytes(PREDICTIONS, b, variant=variant)
        assert T.deterministic_digest(PREDICTIONS, a, variant=variant) == T.deterministic_digest(
            PREDICTIONS, b, variant=variant)


CHILD = """
import sys
from pathlib import Path
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.schemas import PREDICTIONS
from budget_adaptation.streams import load_real_streams, synthetic_stream
from tests.fixtures.streams import SYMBOLS, MiniBuild, small_synthetic
from tests.integration.test_stream_prequential import table
out = Path(sys.argv[1])
streams = [load_real_streams(MiniBuild().write(out / "build"), SYMBOLS)["AAA"], synthetic_stream(small_synthetic())]
for k, stream in enumerate(streams):
    for v in T.ParquetVariant:
        T.write_table(out / f"{k}_{v.value}.parquet", PREDICTIONS, table(stream, 5), variant=v)
"""


def test_separate_processes_write_identical_files(real, synth, tmp_path):
    """Everything is rebuilt from scratch in two new processes with different hash seeds and time zones."""
    src = str(Path(budget_adaptation.__file__).resolve().parents[1])
    for name, seed, tz in (("p1", "1", "UTC"), ("p2", "4242", "Asia/Kolkata")):
        env = {**os.environ, "PYTHONHASHSEED": seed, "TZ": tz, "PYTHONPATH": os.pathsep.join([src, str(REPO)])}
        r = subprocess.run([sys.executable, "-B", "-c", CHILD, str(tmp_path / name)], cwd=tmp_path, env=env,
                           capture_output=True, text=True, timeout=600)
        assert r.returncode == 0, r.stderr
    for k, stream in enumerate((real["AAA"], synth)):
        for v in VARIANTS:
            files = [(tmp_path / p / f"{k}_{v.value}.parquet").read_bytes() for p in ("p1", "p2")]
            assert files[0] == files[1] == T.table_bytes(PREDICTIONS, table(stream, 5), variant=v)


def test_variants_hold_the_same_content(real, tmp_path):
    cols = table(real["AAA"], 5)
    a, b = (T.write_table(tmp_path / f"{v.value}.parquet", PREDICTIONS, cols, variant=v) for v in VARIANTS)
    r = compare_table_files(PREDICTIONS, a, b)
    assert (r.outcome, r.deterministic_content_identical, r.measurement_values_differ, r.byte_identical) == (
        Outcome.EQUIVALENT, True, False, False)


# ------------------------------------------------------------------ comparator: A-40 and provenance diagnostics
def _files(tmp_path, a, b, variant):
    return compare_table_files(PREDICTIONS, *(T.write_table(tmp_path / f"{n}.parquet", PREDICTIONS, c, variant=variant)
                                              for n, c in (("a", a), ("b", b))))


@by_variant
def test_last_bit_feature_difference_is_only_a_diagnostic(synth, tmp_path, variant):
    """What another platform may do to synthetic features: the hash differs, the logical reference does not."""
    X = synth._X.copy()
    X[100, 0] = np.nextafter(X[100, 0], np.inf)
    r = _files(tmp_path, table(synth, 5), table(dataclasses.replace(synth, _X=X), 5), variant)
    assert (r.outcome, r.deterministic_content_identical, r.measurement_values_differ, r.byte_identical) == (
        Outcome.EQUIVALENT, True, True, False)
    assert [(c.name, c.status, c.n_values_differing, c.first_row) for c in r.diagnostics] == [
        ("features_sha256", ColumnStatus.DIFFERENT, 1, 10)]
    a, b = (T.read_table(tmp_path / f"{n}.parquet", PREDICTIONS) for n in "ab")
    assert T.deterministic_digest(PREDICTIONS, a, variant=variant) == T.deterministic_digest(
        PREDICTIONS, b, variant=variant)


@by_variant
def test_last_bit_forecast_difference_is_within_a40(real, tmp_path, variant):
    a = table(real["AAA"], 5)
    b = table(real["AAA"], 5, y_hat=lambda s: float(np.nextafter(1.0 + s / 4096, 2.0)))
    r = _files(tmp_path, a, b, variant)
    assert (r.outcome, r.deterministic_content_identical, r.measurement_values_differ) == (
        Outcome.EQUIVALENT, False, False)
    status = {c.name: c.status for c in r.columns}
    assert status["y_hat"] is ColumnStatus.WITHIN_TOLERANCE and status["y_true"] is ColumnStatus.IDENTICAL


def test_forecast_difference_beyond_a40_is_not_equivalent(real):
    r = compare_tables(PREDICTIONS, table(real["AAA"], 5), table(real["AAA"], 5, y_hat=lambda s: 1.0 + s / 4096 + 1e-9))
    assert r.outcome is Outcome.NOT_EQUIVALENT and any("y_hat" in p for p in r.problems)


def _set(cols, name, i, value):
    out = {k: v.copy() for k, v in cols.items()}
    out[name][i] = value
    return out


@pytest.mark.parametrize("name, row, value", [
    ("label_status", 0, "unavailable"), ("unavailable_reason", 10, WITHHELD_FINAL_TEST),
    ("unavailable_reason", 39, MISSING_LABEL), ("unavailable_reason", 0, MISSING_LABEL), ("y_true", 10, 0.0),
    ("y_true", 0, np.ma.masked), ("error", 10, 0.0), ("target_date", 39, np.datetime64("2022-01-03", "D")),
    ("target_idx", 0, 92), ("prediction_id", 0, "real_AAA:91"), ("features_ref", 0, "core18_v1@91"),
])
def test_any_changed_outcome_or_association_is_not_equivalent(real, name, row, value):
    cols = table(real["AAA"], 5)
    r = compare_tables(PREDICTIONS, cols, _set(cols, name, row, value))
    assert r.outcome is Outcome.NOT_EQUIVALENT and len(r.problems) == 1 and f"column {name}:" in r.problems[0]


# ------------------------------------------------------------------ final-test isolation
@pytest.mark.parametrize("delay", DELAYS)
def test_final_test_numbers_are_not_in_the_table_or_its_file(build, real, delay):
    banned = {float(v) for s in SYMBOLS for v in build.y[s][build.end - 1:]}
    late = [str(d) for d in build.dates[build.end:]]
    for stream in real.values():
        cols = table(stream, delay, y_hat=lambda s: 0.0)      # error = y_true, so a leaked label shows up twice
        data = T.table_bytes(PREDICTIONS, cols, variant=T.ParquetVariant.NONE)
        assert not [v for v in banned if struct.pack("<d", v) in data]
        assert struct.pack("<d", float(cols["y_true"][0])) in data        # the search does find stored labels
        for got in (cols, T.read_table_bytes(data, PREDICTIONS)):
            assert not banned & set(np.concatenate([got[n].compressed() for n in ("y_true", "error")]).tolist())
            assert not set(late) & {str(d) for n in ("origin_date", "target_date") for d in got[n].compressed()}
            assert set(got["partition"]) == {"validation"}


@by_variant
def test_final_test_content_cannot_change_the_file(build, real, tmp_path, variant):
    rows = build.rows()
    for i in range(build.permitted - len(SYMBOLS), build.permitted):
        rows[i] = b",".join(rows[i].rstrip(b"\n").split(b",")[:21]) + b",-777.5,x,y,z,\xff\n"
    rows[build.permitted:] = [b"\xff\xfe\n"] * 5
    changed = load_real_streams(build.write(tmp_path / "b", rows=rows), SYMBOLS)
    for s in SYMBOLS:
        assert T.table_bytes(PREDICTIONS, table(changed[s], 5), variant=variant) == T.table_bytes(
            PREDICTIONS, table(real[s], 5), variant=variant)


# ------------------------------------------------------------------ complete prequential pass
@pytest.mark.parametrize("delay", DELAYS)
def test_table_agrees_with_the_feedback_seen_during_the_run(real, synth, delay):
    for stream in (*real.values(), synth):
        gate = LabelGate(stream, delay)
        out = walk(gate, stream, w=20)
        cols = prediction_table_columns(gate)
        seen = [fb for _, fb in out["feedback"]]
        assert cols["prediction_id"].tolist() == out["predictions"] == [fb.prediction_id for fb in seen]
        assert cols["y_hat"].tolist() == [fb.record.y_hat for fb in seen]
        assert cols["y_true"].tolist() == [fb.y_true for fb in seen]      # masked entries become None
        assert cols["error"].tolist() == [fb.error for fb in seen]
        scored = cols["origin_idx"][~cols["y_true"].mask].tolist()
        for s, rows in out["training"].items():                           # rows used for training are stored outcomes
            used = [t for t in rows.origin_idx.tolist() if t >= stream.stage_start]
            assert set(used) <= set(scored) and all(t + 1 + delay <= s for t in used)


def test_builder_does_not_load_the_persistence_package():
    code = ("import sys, budget_adaptation.streams.predictions; "
            "print([m for m in sys.modules if m.startswith('budget_adaptation.persistence')])")
    env = {**os.environ, "PYTHONPATH": str(Path(budget_adaptation.__file__).resolve().parents[1])}
    r = subprocess.run([sys.executable, "-B", "-c", code], env=env, capture_output=True, text=True, timeout=600)
    assert (r.returncode, r.stdout.strip()) == (0, "[]"), r.stderr
