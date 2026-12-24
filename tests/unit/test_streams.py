"""StreamData and its two adapters: content, boundaries, eligibility and refused inputs (Phase 3 M3a)."""
from __future__ import annotations

import dataclasses
import json

import numpy as np
import pytest

from budget_adaptation.experiments import config as xcfg
from budget_adaptation.features.core import FEATURES
from budget_adaptation.streams import LabelAccessError, StreamError, data, gate, load_real_streams, synthetic_stream
from budget_adaptation.synthetic.features import core18_frame
from tests.fixtures.streams import HEADER, SYMBOLS, MiniBuild, small_synthetic


@pytest.fixture(scope="module")
def build():
    return MiniBuild()


@pytest.fixture(scope="module")
def streams(build, tmp_path_factory):
    return load_real_streams(build.write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


@pytest.fixture(scope="module")
def synth():
    return small_synthetic()


# ------------------------------------------------------------------ real streams
def test_real_boundaries_dates_and_partitions(build, streams):
    assert list(streams) == SYMBOLS
    for sym, s in streams.items():
        assert (s.stream_id, s.data_kind) == (f"real_{sym}", "real")
        assert (s.stage_start, s.stage_end) == (build.start, build.end) == (90, 130)
        assert s.session_dates == tuple(build.dates[:build.end])
        assert s.partitions == tuple(build.partitions[:build.end])
        assert "test" not in s.partitions


def test_real_values_are_exact_and_in_feature_order(build, streams):
    for sym, s in streams.items():
        assert s._X.tobytes() == build.X[sym][:build.end].tobytes()
        ok = [build.ok(sym, t) for t in range(build.end - 1)]
        assert s._labels._ok.tolist() == ok
        assert all(s._labels.value(t) == build.y[sym][t] for t in range(build.end - 1) if ok[t])


def test_forecastable_uses_features_only(build, streams):
    for sym, s in streams.items():
        want = [t >= build.start and not np.isnan(build.X[sym][t]).any() for t in range(build.end)]
        assert s.forecastable.tolist() == want
    assert streams["AAA"].forecastable[100] and not streams["AAA"]._labels.ok(100)       # missing label
    assert not streams["BBB"].forecastable[95]                                           # missing feature


def test_warmup_rows_are_never_eligible(streams):
    s = streams["AAA"]
    assert not np.isnan(s._X[25]).any()                       # features exist late in the warm-up
    assert not s._labels._ok[:30].any() and s._labels.ok(30)


def test_withheld_origin_has_features_but_no_label_slot(build, streams):
    s = streams["AAA"]
    last = build.end - 1
    assert s.forecastable[last] and len(s._labels) == last
    for call in (s._labels.ok, s._labels.value):
        with pytest.raises(LabelAccessError):
            call(last)
        with pytest.raises(LabelAccessError):
            call(-1)


def test_no_public_label_or_eligibility_field(streams):
    public = {f.name for f in dataclasses.fields(streams["AAA"]) if not f.name.startswith("_")}
    assert public == {"stream_id", "data_kind", "stage_start", "stage_end", "partitions", "session_dates",
                      "source_sha256", "forecastable"}
    assert "1100.0625" not in repr(streams["AAA"]) and "_labels" not in repr(streams["AAA"])


def test_arrays_are_read_only(streams):
    s = streams["AAA"]
    for a in (s.forecastable, s._X, s._labels._y, s._labels._ok):
        with pytest.raises(ValueError):
            a[0] = 0


def test_approved_constants_match_the_project_configuration():
    p = data.APPROVED_PARTITIONS
    assert p["validation_start"] == xcfg.REAL_VALIDATION_START.isoformat()
    assert p["validation_end"] == xcfg.REAL_VALIDATION_END.isoformat()
    assert p["test_start"] == xcfg.REAL_TEST_START.isoformat()
    assert data.SYNTHETIC_TEST_SEEDS == xcfg.SYNTHETIC_TEST_SEEDS
    assert tuple(gate.APPROVED_DELAYS) == tuple(xcfg.APPROVED_DELAYS)
    from budget_adaptation.data.config import load_config
    cfg = load_config()
    cfg = cfg[0] if isinstance(cfg, tuple) else cfg
    assert cfg.partitions.model_dump(mode="json") == p


@pytest.mark.parametrize("name", ["features.csv", "partitions.json"])
def test_changed_file_is_refused(build, tmp_path, name):
    p = build.write(tmp_path / "b")
    (p / name).write_bytes((p / name).read_bytes() + b" ")
    with pytest.raises(StreamError, match="does not match the build manifest"):
        load_real_streams(p, SYMBOLS)


@pytest.mark.parametrize("symbols", [[], ["AAA", "AAA", "BBB"], ["AAA", "BBB"], [*SYMBOLS, "DDD"],
                                     ["AAA", "BBB", "DDD"]])
def test_wrong_universe_is_refused(build, tmp_path, symbols):
    with pytest.raises(StreamError):
        load_real_streams(build.write(tmp_path / "b"), symbols)


def _swap(rows, i, j):
    rows[i], rows[j] = rows[j], rows[i]


def _field(rows, i, name, value):
    parts = rows[i].rstrip(b"\n").split(b",")
    parts[HEADER.index(name)] = value
    rows[i] = b",".join(parts) + b"\n"


@pytest.mark.parametrize("edit, message", [
    (lambda b, r: _field(r, b.row(40, "AAA"), "origin_ok", b"False"), "origin_ok contradicts"),
    (lambda b, r: _field(r, b.row(100, "AAA"), "origin_ok", b"True"), "origin_ok contradicts"),
    (lambda b, r: _field(r, b.row(25, "AAA"), "origin_ok", b"True"), "origin_ok contradicts"),
    (lambda b, r: _field(r, b.row(40, "AAA"), "origin_ok", b"yes"), "not a boolean"),
    (lambda b, r: _field(r, b.row(40, "AAA"), "r_lag1", b"abc"), "not a number"),
    (lambda b, r: _field(r, b.row(40, "AAA"), "r_lag1", b"inf"), "not a finite number"),
    (lambda b, r: _field(r, b.row(40, "AAA"), "target", b"nan"), "not a finite number"),
    (lambda b, r: _field(r, b.row(40, "AAA"), "partition", b"validation"), "partition"),
    (lambda b, r: _field(r, b.row(40, "BBB"), "symbol", b"AAA"), "one row per stock"),
    (lambda b, r: _swap(r, b.row(40, "AAA"), b.row(41, "AAA")), "one row per stock|not increasing"),
    (lambda b, r: r.__delitem__(b.row(40, "BBB")), "one row per stock"),
    (lambda b, r: r.__setitem__(b.row(40, "AAA"), b"2018-11-12,AAA\n"), "incomplete row"),
    (lambda b, r: r.__setitem__(b.row(40, "AAA"), r[b.row(40, "AAA")].rstrip(b"\n") + b",x\n"), "number of fields"),
])
def test_malformed_permitted_rows_are_refused(build, tmp_path, edit, message):
    rows = build.rows()
    edit(build, rows)
    with pytest.raises(StreamError, match=message):
        load_real_streams(build.write(tmp_path / "b", rows=rows), SYMBOLS)


def test_wrong_header_is_refused(build, tmp_path):
    header = list(HEADER)
    _swap(header, 3, 4)
    with pytest.raises(StreamError, match="documented columns"):
        load_real_streams(build.write(tmp_path / "b", header=header), SYMBOLS)


@pytest.mark.parametrize("path, value", [
    (("config", "validation_end"), "2022-12-31"), (("config", "test_start"), "2022-06-01"),
    (("summary", "validation", "last"), "2022-01-03"), (("summary", "validation", "first"), "2018-12-31"),
    (("summary", "validation", "sessions"), 41), (("summary", "validation", "sessions"), 39),
    (("summary", "initial_pool", "sessions"), 61), (("summary", "warmup", "sessions"), 29),
    (("summary", "validation", "sessions"), True),
])
def test_wrong_stage_metadata_is_refused_without_reading_a_test_row(build, tmp_path, monkeypatch, path, value):
    parts = json.loads(json.dumps(build.partitions_json()))
    node = parts
    for k in path[:-1]:
        node = node[k]
    node[path[-1]] = value
    lines = []
    real = data._read_line
    monkeypatch.setattr(data, "_read_line", lambda fh: lines.append(1) or real(fh))
    with pytest.raises(StreamError):
        load_real_streams(build.write(tmp_path / "b", partitions=parts), SYMBOLS)
    assert len(lines) <= 1 + build.permitted


# ------------------------------------------------------------------ synthetic streams
def test_synthetic_content_and_own_boundaries(synth):
    s = synthetic_stream(synth)
    assert (s.stream_id, s.data_kind, s.session_dates) == (synth.stream_id, "synthetic", None)
    assert (s.stage_start, s.stage_end) == (90, 135)
    assert s.source_sha256 == synth.meta["config_sha256"]
    full = core18_frame(synth.stream)
    assert s._X.tobytes() == full[FEATURES].to_numpy()[:135].tobytes()
    ret = synth.stream["return"].to_numpy()
    assert s._labels._ok.tolist() == [t >= 30 for t in range(134)]
    assert all(s._labels.value(t) == ret[t + 1] for t in range(30, 134))
    assert s.forecastable.sum() == 45 and s.forecastable[90:].all()


def test_default_synthetic_design_boundaries():
    s = synthetic_stream(small_synthetic(**{"segments.initial_pool": 960, "segments.validation": 745,
                                            "segments.test": 1230}))
    assert (s.stage_start, s.stage_end) == (990, 1735)
    assert int(s.forecastable.sum()) == 745 and int(s._labels._ok[990:].sum()) == 744


def test_synthetic_test_seeds_are_refused(synth):
    for seed in (2000, 2029):
        with pytest.raises(StreamError, match="test seed"):
            synthetic_stream(dataclasses.replace(synth, meta={**synth.meta, "seed": seed}))


def test_synthetic_metadata_must_match_the_stream(synth):
    seg = synth.meta["segments"]
    for bad in ({**seg, "validation": [90, 134]}, {**seg, "initial_pool": [31, 90]}, {**seg, "validation": [90, 500]},
                {**seg, "warmup": [1, 30]}):
        if bad["validation"] == [90, 134]:                    # a shorter, still consistent stage is a valid stream
            assert synthetic_stream(dataclasses.replace(synth, meta={**synth.meta, "segments": bad})).stage_end == 134
            continue
        with pytest.raises(StreamError):
            synthetic_stream(dataclasses.replace(synth, meta={**synth.meta, "segments": bad}))
