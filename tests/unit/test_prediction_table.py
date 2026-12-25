"""The predictions schema and its builder: contract, nulls, associations and refused records (Phase 3 M3b)."""
from __future__ import annotations

import dataclasses
import hashlib
import struct

import numpy as np
import pytest

from budget_adaptation.persistence.schemas import PREDICTIONS
from budget_adaptation.persistence.tables import ColumnClass, TableKind, validate_columns
from budget_adaptation.streams import (MISSING_LABEL, WITHHELD_FINAL_TEST, LabelGate, data, load_real_streams,
                                       synthetic_stream)
from budget_adaptation.streams.predictions import PredictionTableError, prediction_table_columns
from tests.fixtures.streams import SYMBOLS, MiniBuild, small_synthetic, walk

DELAYS = [0, 1, 5, 20]
D, P = "deterministic", "provenance"
APPROVED = [("prediction_id", "string", False, D), ("stream_id", "string", False, D), ("origin_idx", "int64", False, D),
            ("origin_date", "date32", True, D), ("target_idx", "int64", False, D), ("target_date", "date32", True, D),
            ("partition", "string", False, D), ("delay", "int64", False, D), ("reveal_idx", "int64", False, D),
            ("model_version", "string", False, D), ("features_ref", "string", False, D),
            ("config_ref", "string", True, D), ("y_hat", "float64", False, D), ("label_status", "string", False, D),
            ("unavailable_reason", "string", True, D), ("y_true", "float64", True, D), ("error", "float64", True, D),
            ("revealed_at_idx", "int64", False, D), ("features_sha256", "string", False, P)]
DTYPES = {"string": np.dtype(object), "int64": np.dtype(np.int64), "float64": np.dtype(np.float64),
          "date32": np.dtype("datetime64[D]")}


@pytest.fixture(scope="module")
def build():
    return MiniBuild()


@pytest.fixture(scope="module")
def real(build, tmp_path_factory):
    return load_real_streams(build.write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


@pytest.fixture(scope="module")
def synth():
    raw = small_synthetic()
    return raw, synthetic_stream(raw)


def finished(stream, delay, config_ref=None):
    gate = LabelGate(stream, delay, config_ref=config_ref)
    return gate, walk(gate, stream)


def nulls(col) -> list[int]:
    return np.flatnonzero(np.ma.getmaskarray(col)).tolist()


# ------------------------------------------------------------------ schema
def test_schema_is_exactly_the_approved_one():
    assert (PREDICTIONS.name, PREDICTIONS.version, PREDICTIONS.kind) == ("predictions", 1, TableKind.MEASUREMENT)
    assert [(c.name, c.type.value, c.nullable, c.column_class.value) for c in PREDICTIONS.columns] == APPROVED
    assert [c.name for c in PREDICTIONS.columns if c.column_class is not ColumnClass.DETERMINISTIC] == [
        "features_sha256"]


# ------------------------------------------------------------------ the M2 array contract
def assert_contract(cols, rows):
    assert list(cols) == [c[0] for c in APPROVED]
    for name, kind, nullable, _ in APPROVED:
        col = cols[name]
        assert col.dtype == DTYPES[kind] and col.shape == (rows,), name
        if nullable:
            assert type(col) is np.ma.MaskedArray, name
            assert col.mask is not np.ma.nomask and type(col.mask) is np.ndarray, name
            assert col.mask.dtype == bool and col.mask.shape == (rows,), name
        else:
            assert type(col) is np.ndarray, name
        if kind == "float64":
            assert np.isfinite(np.ma.getdata(col)).all(), name           # no NaN, not even under a mask
        if kind == "date32":
            assert not np.isnat(np.ma.getdata(col)).any(), name
    assert validate_columns(PREDICTIONS, cols) == rows


@pytest.mark.parametrize("delay", DELAYS)
@pytest.mark.parametrize("config_ref", [None, "cfg"])
def test_array_contract(real, synth, delay, config_ref):
    for stream in (*real.values(), synth[1]):
        gate, out = finished(stream, delay, config_ref)
        assert_contract(prediction_table_columns(gate), len(out["predictions"]))


def test_masks_that_are_all_false_or_all_true(tmp_path, synth):
    """Full boolean masks also where a column has no null at all, or only nulls."""
    cols = prediction_table_columns(finished(synth[1], 1)[0])
    n = len(cols["origin_idx"])
    for name in ("origin_date", "target_date", "config_ref"):
        assert cols[name].mask.tolist() == [True] * n
    cols = prediction_table_columns(finished(synth[1], 1, "cfg")[0])
    assert cols["config_ref"].mask.tolist() == [False] * n and set(cols["config_ref"].data) == {"cfg"}
    b = MiniBuild(missing_feature=(), missing_target=())
    stream = load_real_streams(b.write(tmp_path / "b"), SYMBOLS)["AAA"]
    assert prediction_table_columns(finished(stream, 0)[0])["origin_date"].mask.tolist() == [False] * 40


def test_no_forecastable_origin_gives_an_empty_table(tmp_path):
    b = MiniBuild(missing_feature=tuple((s, t) for s in SYMBOLS for t in range(90, 130)), missing_target=())
    gate, out = finished(load_real_streams(b.write(tmp_path / "b"), SYMBOLS)["AAA"], 5)
    assert out["predictions"] == []
    assert_contract(prediction_table_columns(gate), 0)


# ------------------------------------------------------------------ associations
@pytest.mark.parametrize("delay", DELAYS)
def test_every_row_holds_its_own_forecast_target_label_and_error(build, real, delay):
    """Targets are unique sentinels and forecasts are unique per row, so any mix-up is visible."""
    for sym, stream in real.items():
        gate = LabelGate(stream, delay, config_ref="cfg")
        marker = {t: 5.0 + t / 1024 + SYMBOLS.index(sym) for t in range(90, 130)}
        while True:
            if gate.features() is not None:
                gate.record(marker[gate.clock], f"v{gate.clock // 10}")
            gate.take_feedback()
            if not gate.advance():
                break
        gate.finish()
        c = prediction_table_columns(gate)
        origins = [t for t in range(90, 130) if not np.isnan(build.X[sym][t]).any()]
        assert c["origin_idx"].tolist() == origins
        for i, t in enumerate(origins):
            assert c["prediction_id"][i] == f"real_{sym}:{t}" and c["stream_id"][i] == f"real_{sym}"
            assert (c["target_idx"][i], c["delay"][i], c["reveal_idx"][i], c["revealed_at_idx"][i]) == (
                t + 1, delay, t + 1 + delay, t + 1 + delay)
            assert c["partition"][i] == "validation"
            assert c["model_version"][i] == f"v{t // 10}" and c["features_ref"][i] == f"core18_v1@{t}"
            assert c["config_ref"][i] == "cfg" and c["y_hat"][i] == marker[t]
            assert c["origin_date"][i].item() == build.dates[t]
            if t == 129:
                want = ("unavailable", WITHHELD_FINAL_TEST)
            elif np.isnan(build.y[sym][t]):
                want = ("unavailable", MISSING_LABEL)
            else:
                want = ("revealed", None)
            reason = None if c["unavailable_reason"].mask[i] else c["unavailable_reason"][i]
            assert (c["label_status"][i], reason) == want
            assert c["y_true"].mask[i] == c["error"].mask[i] == (want[0] == "unavailable")
            if want[0] == "revealed":
                assert c["y_true"][i] == build.y[sym][t] and c["error"][i] == build.y[sym][t] - marker[t]
            assert c["target_date"].mask[i] == (t == 129)
            if t < 129:
                assert c["target_date"][i].item() == build.dates[t + 1]


@pytest.mark.parametrize("delay", DELAYS)
def test_null_pattern_of_the_three_label_outcomes(real, synth, delay):
    c = prediction_table_columns(finished(real["AAA"], delay)[0])         # origins 90..129; 100 has no label
    assert nulls(c["y_true"]) == nulls(c["error"]) == [10, 39]
    assert nulls(c["unavailable_reason"]) == [i for i in range(40) if i not in (10, 39)]
    assert c["unavailable_reason"].compressed().tolist() == [MISSING_LABEL, WITHHELD_FINAL_TEST]
    assert nulls(c["target_date"]) == [39] and nulls(c["origin_date"]) == []
    raw, stream = synth
    c = prediction_table_columns(finished(stream, delay)[0])
    assert nulls(c["y_true"]) == [44] and c["unavailable_reason"].compressed().tolist() == [WITHHELD_FINAL_TEST]
    assert c["y_true"].compressed().tolist() == raw.stream["return"].tolist()[91:135]


@pytest.mark.parametrize("delay", DELAYS)
def test_feature_hash_is_of_the_row_the_gate_handed_out(real, synth, delay):
    for stream in (*real.values(), synth[1]):
        gate, out = finished(stream, delay)
        c = prediction_table_columns(gate)
        want = [hashlib.sha256(struct.pack("<18d", *out["features"][t])).hexdigest() for t in c["origin_idx"].tolist()]
        assert c["features_sha256"].tolist() == want and len(set(want)) == len(want)


def test_feature_hash_sees_every_bit_and_the_column_order(real):
    stream = real["AAA"]
    base = prediction_table_columns(finished(stream, 0)[0])["features_sha256"]
    for k in range(18):
        X = stream._X.copy()
        X[95, k] = np.nextafter(X[95, k], np.inf)
        got = prediction_table_columns(finished(dataclasses.replace(stream, _X=X), 0)[0])["features_sha256"]
        assert np.flatnonzero(got != base).tolist() == [5]
    got = prediction_table_columns(finished(dataclasses.replace(stream, _X=stream._X[:, ::-1].copy()), 0)[0])
    assert (got["features_sha256"] != base).all()


# ------------------------------------------------------------------ the builder only reads the release history
def test_complete_history_is_used_whatever_the_caller_collected(real):
    """finish() returns 21 rows here, or all 40 if nothing was collected; the table has 40 either way."""
    a, out = finished(real["AAA"], 20)
    b = LabelGate(real["AAA"], 20)
    while True:
        b.record(float(b.features()[0]) * 0.01, "fixture-v0")
        if not b.advance():
            break
    assert (len(out["final"]), len(b.finish())) == (21, 40)
    x, y = prediction_table_columns(a), prediction_table_columns(b)
    assert all(np.array_equal(np.ma.getdata(x[n]), np.ma.getdata(y[n])) for n in x) and len(x["y_hat"]) == 40


def test_private_labels_are_never_read_and_the_tracker_is_not_changed(real, monkeypatch):
    gate, _ = finished(real["AAA"], 5)
    tracker = gate._tracker
    before = (tracker.rows(), tracker.current_session, len(tracker), list(tracker._undelivered))

    def refuse(*a, **k):
        raise AssertionError("not allowed while building the table")
    for name in ("_check", "ok", "value", "__len__"):
        monkeypatch.setattr(data.LabelStore, name, refuse)
    for name in ("record", "advance_to", "release", "take_new"):
        monkeypatch.setattr(tracker, name, refuse)
    monkeypatch.setattr(gate, "_label_source", refuse)
    first = prediction_table_columns(gate)
    monkeypatch.setattr(gate, "_stream", dataclasses.replace(real["AAA"], _labels=None))      # no label store at all
    second = prediction_table_columns(gate)
    assert (tracker.rows(), tracker.current_session, len(tracker), list(tracker._undelivered)) == before
    for n in first:
        assert np.array_equal(np.ma.getdata(first[n]), np.ma.getdata(second[n]))
        assert not np.shares_memory(np.ma.getdata(first[n]), np.ma.getdata(second[n]))


def test_only_after_finish(real):
    gate = LabelGate(real["AAA"], 0)
    with pytest.raises(PredictionTableError, match="only after finish"):
        prediction_table_columns(gate)
    while True:
        gate.record(0.0, "v")
        if not gate.advance():
            break
    with pytest.raises(PredictionTableError, match="only after finish"):
        prediction_table_columns(gate)                        # last session, but not finished
    gate.finish()
    assert len(prediction_table_columns(gate)["y_hat"]) == 40


# ------------------------------------------------------------------ altered records are refused
def _alter(gate, pid, record=None, **feedback):
    tracker = gate._tracker
    fb = tracker._released[pid]
    changed = dataclasses.replace(fb.record, **(record or {}))
    tracker._released[pid] = dataclasses.replace(fb, record=changed, **feedback)


@pytest.mark.parametrize("record, feedback, rule", [
    ({"prediction_id": "real_AAA:92"}, {}, "prediction_id"),
    ({"stream_id": "real_BBB"}, {}, "prediction_id"),
    ({"target_idx": 93}, {}, "target"),
    ({"delay": 5}, {}, "timing"),
    ({"reveal_idx": 94}, {}, "timing"),
    ({}, {"revealed_at_idx": 92}, "timing"),
    ({"features_ref": "core18_v1@92"}, {}, "features_ref"),
    ({"features_ref": None}, {}, "features_ref"),
    ({"origin_label": "2019-01-03"}, {}, "dates"),
    ({"target_label": None}, {}, "dates"),
    ({"y_hat": 9.0}, {}, "label"),
    ({}, {"y_true": 9.0}, "label"),
    ({}, {"error": 9.0}, "label"),
    ({}, {"y_true": None}, "label"),
    ({}, {"label_status": "unavailable"}, "label"),
    ({}, {"label_status": "pending", "y_true": None, "error": None}, "label"),
])
def test_altered_record_is_refused(real, record, feedback, rule):
    gate, _ = finished(real["AAA"], 1)
    _alter(gate, "real_AAA:91", record, **feedback)
    with pytest.raises(PredictionTableError, match=rf"inconsistent: .*{rule}"):
        prediction_table_columns(gate)


@pytest.mark.parametrize("pid", ["real_AAA:100", "real_AAA:129"])
def test_a_value_for_an_unavailable_label_is_refused(real, pid):
    gate, _ = finished(real["AAA"], 1)
    y_hat = gate._tracker._released[pid].record.y_hat
    _alter(gate, pid, y_true=1.0)
    with pytest.raises(PredictionTableError, match="label"):
        prediction_table_columns(gate)
    if pid.endswith("129"):                                   # a consistent 'revealed' record is still refused there
        _alter(gate, pid, label_status="revealed", y_true=1.0, error=1.0 - y_hat)
        with pytest.raises(PredictionTableError, match="label"):
            prediction_table_columns(gate)


def test_missing_pending_or_duplicated_forecasts_are_refused(real):
    pid = "real_AAA:91"
    gate, _ = finished(real["AAA"], 1)
    del gate._tracker._released[pid], gate._tracker._records[pid]
    gate._tracker._release_order.remove(pid)                  # gone without a trace
    with pytest.raises(PredictionTableError, match="exactly the forecastable origins"):
        prediction_table_columns(gate)

    gate, _ = finished(real["AAA"], 1)
    gate._tracker._release_order.remove(pid)                  # recorded, but not in the release history
    with pytest.raises(PredictionTableError, match="40 forecasts but 39 released"):
        prediction_table_columns(gate)

    gate, _ = finished(real["AAA"], 1)
    gate._tracker._queue.append((93, 91, "real_AAA", pid))    # still pending
    with pytest.raises(PredictionTableError, match="1 pending"):
        prediction_table_columns(gate)

    gate, _ = finished(real["AAA"], 1)
    _alter(gate, pid, {"origin_idx": 92})                     # two rows for one origin, none for another
    with pytest.raises(PredictionTableError, match="exactly the forecastable origins"):
        prediction_table_columns(gate)


def test_rows_are_in_origin_order_even_if_the_history_is_not(real):
    gate, _ = finished(real["CCC"], 5)
    want = prediction_table_columns(gate)
    gate._tracker._release_order.reverse()
    got = prediction_table_columns(gate)
    assert all(np.array_equal(np.ma.getdata(got[n]), np.ma.getdata(want[n])) for n in want)
    assert got["origin_idx"].tolist() == list(range(90, 130))
