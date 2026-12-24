"""No path from the final-test period, or from an unreleased label, into a stream or its training rows (Phase 3 M3a)."""
from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest

from budget_adaptation.streams import (WITHHELD_FINAL_TEST, LabelGate, LabelGateError, data, load_real_streams,
                                       synthetic_stream)
from tests.fixtures.streams import HEADER, SYMBOLS, MiniBuild, assert_same_stream, small_synthetic, walk

DELAYS = [0, 1, 5, 20]
N_HEAD = 21                                                   # date, symbol, partition and 18 features


@pytest.fixture(scope="module")
def build():
    return MiniBuild()


@pytest.fixture(scope="module")
def clean(build, tmp_path_factory):
    return load_real_streams(build.write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


@pytest.fixture
def parse_log(monkeypatch):
    """Record every line requested from features.csv and every field given to a parser."""
    log = {"lines": [], "fields": []}
    read = data._read_line

    def logged_read(fh):
        line = read(fh)
        log["lines"].append(line)
        return line
    monkeypatch.setattr(data, "_read_line", logged_read)
    for name in ("_parse_text", "_parse_float", "_parse_bool", "_parse_date"):
        def wrap(raw, _f=getattr(data, name), _n=name):
            log["fields"].append((len(log["lines"]) - 2, _n, raw))       # row number of the current data line
            return _f(raw)
        monkeypatch.setattr(data, name, wrap)
    return log


# ------------------------------------------------------------------ Test A: the test partition is never parsed
@pytest.mark.parametrize("junk", [b"\xff\xfe\x00\x81\xfe\n", b"not a row at all\n", b"\n", b"no-commas-no-line-ending"],
                         ids=["invalid-utf8", "random-text", "empty-line", "no-line-ending"])
def test_unreadable_first_test_row_changes_nothing(build, clean, tmp_path, parse_log, junk):
    rows = build.rows()
    assert rows[build.permitted].startswith(b"2022-01-03,AAA,test")      # really the first test row
    rows[build.permitted] = junk
    got = load_real_streams(build.write(tmp_path / "b", rows=rows), SYMBOLS)     # manifest hash matches the new file
    for s in SYMBOLS:
        assert_same_stream(got[s], clean[s])
        assert got[s].source_sha256 != clean[s].source_sha256
    assert len(parse_log["lines"]) == 1 + build.permitted                # the header and the permitted rows, no more
    assert max(row for row, _, _ in parse_log["fields"]) == build.permitted - 1


def test_file_may_even_end_before_the_test_partition(build, clean, tmp_path):
    got = load_real_streams(build.write(tmp_path / "b", rows=build.rows()[:build.permitted]), SYMBOLS)
    for s in SYMBOLS:
        assert_same_stream(got[s], clean[s])


# ------------------------------------------------------------------ the withheld target of the last validation origin
@pytest.mark.parametrize("tail", [b",987654.5,2022-01-03,VERIFIED,True,", b",,,,False,TARGET_UNDEFINED",
                                  b",garbage,\xff\xfe", b",", b"", b",1,2,3,4,5,6,7,8,9"],
                         ids=["number", "missing", "garbage", "one-comma", "nothing", "extra-fields"])
def test_withheld_target_has_no_influence(build, clean, tmp_path, parse_log, tail):
    rows = build.rows()
    first = build.permitted - len(SYMBOLS)
    for i in range(first, build.permitted):
        rows[i] = b",".join(rows[i].rstrip(b"\n").split(b",")[:N_HEAD]) + tail + b"\n"
    got = load_real_streams(build.write(tmp_path / "b", rows=rows), SYMBOLS)
    for s in SYMBOLS:
        assert_same_stream(got[s], clean[s])
    per_row = [sum(n in ("_parse_float", "_parse_bool") for r, n, _ in parse_log["fields"] if r == i)
               for i in range(build.permitted)]
    assert set(per_row[:first]) == {20}                                  # 18 features, target, origin_ok
    assert set(per_row[first:]) == {18}                                  # 18 features only


def test_unused_label_columns_are_never_parsed(build, tmp_path, parse_log):
    rows = build.rows()
    for i in range(build.permitted):
        parts = rows[i].rstrip(b"\n").split(b",")
        for c in ("target_date", "target_status", "exclusion_reason"):
            parts[HEADER.index(c)] = b"\xff"
        rows[i] = b",".join(parts) + b"\n"
    load_real_streams(build.write(tmp_path / "b", rows=rows), SYMBOLS)
    assert not [f for f in parse_log["fields"] if f[2] == b"\xff"]


@pytest.mark.parametrize("delay", DELAYS)
def test_test_period_numbers_appear_nowhere(build, clean, delay):
    """Sentinels of the withheld target and of every test row are searched for in all stored and returned values."""
    banned = {float(v) for s in SYMBOLS for v in build.y[s][build.end - 1:]}
    for s, stream in clean.items():
        out = walk(LabelGate(stream, delay), stream, w=20)
        seen = [stream._X.ravel(), stream._labels._y, *(r.y for r in out["training"].values()),
                np.array([v for _, f in out["feedback"] for v in (f.y_true, f.error) if v is not None])]
        assert not banned & set(np.concatenate(seen).tolist())


# ------------------------------------------------------------------ synthetic: nothing at or beyond stage_end
class _Guarded:
    """Stands in for the stream frame: only a positional cut that ends at ``stage_end`` is possible."""

    def __init__(self, frame: pd.DataFrame, end: int):
        self._frame, self._end = frame, end

    @property
    def iloc(self):
        outer = self

        class _I:
            def __getitem__(self, key):
                if not (isinstance(key, slice) and key.start in (None, 0) and key.step is None
                        and key.stop == outer._end):
                    raise AssertionError(f"access beyond stage_end: {key!r}")
                return outer._frame.iloc[key]
        return _I()

    def __getattr__(self, name):
        raise AssertionError(f"the uncut stream was accessed: {name}")

    def __getitem__(self, key):
        raise AssertionError(f"the uncut stream was accessed: {key!r}")

    def __len__(self):
        raise AssertionError("the uncut stream was accessed: len")


class _NoAccess:
    def __getattribute__(self, name):
        raise AssertionError("ground truth was accessed")


def test_synthetic_rows_from_stage_end_and_ground_truth_are_never_accessed():
    raw = small_synthetic()
    clean = synthetic_stream(raw)
    guarded = dataclasses.replace(raw, stream=_Guarded(raw.stream, clean.stage_end), ground_truth=_NoAccess())
    assert_same_stream(synthetic_stream(guarded), clean)


def test_synthetic_values_from_stage_end_have_no_influence():
    raw = small_synthetic()
    clean = synthetic_stream(raw)
    frame = raw.stream.copy()
    late = frame.index >= clean.stage_end
    for c in frame.columns.difference(["session", "segment"]):
        frame[c] = frame[c].astype(float).mask(late, np.nan)
    frame["segment"] = frame["segment"].mask(late, "garbage")
    changed = synthetic_stream(dataclasses.replace(raw, stream=frame))
    assert_same_stream(changed, clean)
    for d in DELAYS:
        a, b = (walk(LabelGate(s, d), s, w=20) for s in (changed, clean))
        assert a["feedback"] == b["feedback"]


# ------------------------------------------------------------------ prefix invariance
@pytest.mark.parametrize("delay", DELAYS)
def test_later_data_cannot_change_earlier_output(build, clean, tmp_path, delay):
    """Everything after session u is replaced; all output up to u (forecast inputs, feedback, rows) is unchanged."""
    u = 110
    b = MiniBuild()
    for s in SYMBOLS:
        b.X[s][u + 1:] = 7.5
        b.y[s][u:] = -1e6 - np.arange(len(b.dates) - u)                  # target of origin u is session u + 1
    changed = load_real_streams(b.write(tmp_path / "b"), SYMBOLS)
    for s in SYMBOLS:
        x, y = (walk(LabelGate(st[s], delay), st[s], w=20) for st in (changed, clean))
        assert [f for f in x["feedback"] if f[0] is not None and f[0] <= u] == [
            f for f in y["feedback"] if f[0] is not None and f[0] <= u]
        for t in range(90, u + 1):
            assert (t in x["features"]) == (t in y["features"])
            if t in x["features"]:
                assert x["features"][t].tobytes() == y["features"][t].tobytes()
            assert x["training"][t].y.tobytes() == y["training"][t].y.tobytes()
            assert x["training"][t].X.tobytes() == y["training"][t].X.tobytes()


def test_removing_labels_does_not_change_the_forecast_schedule(clean, tmp_path):
    b = MiniBuild(missing_target=tuple((s, t) for s in SYMBOLS for t in range(95, 128)))
    changed = load_real_streams(b.write(tmp_path / "b"), SYMBOLS)
    for s in SYMBOLS:
        assert walk(LabelGate(changed[s], 5), changed[s])["predictions"] == walk(LabelGate(clean[s], 5), clean[s])[
            "predictions"]


# ------------------------------------------------------------------ Test B: the release ledger cannot be bypassed
T = 105                                                       # a labelled validation origin of stock CCC


def _drive(gate, until, skip=()):
    """Record every origin before ``until`` except ``skip``; stop at ``until`` with its forecast recorded."""
    while True:
        if gate.clock not in skip:
            gate.record(0.0, "v")
        if gate.clock == until:
            return gate
        gate._tracker.advance_to(gate.clock + 1)              # direct: the public advance() refuses a skipped forecast


@pytest.mark.parametrize("delay", DELAYS)
def test_control_properly_released_row_is_used(build, clean, delay):
    gate = _drive(LabelGate(clean["CCC"], delay), T + 1 + delay)
    rows = gate.training_rows(20)
    assert rows.origin_idx[-1] == T and rows.y[-1] == build.y["CCC"][T]


@pytest.mark.parametrize("delay", DELAYS)
def test_elapsed_time_without_a_prediction_is_refused(clean, delay):
    stream = clean["CCC"]
    gate = LabelGate(stream, delay)
    while gate.clock < T:
        gate.record(0.0, "v")
        gate.advance()
    with pytest.raises(LabelGateError, match="must be recorded first"):
        gate.advance()                                        # the public path is closed
    gate = _drive(LabelGate(stream, delay), T + 1 + delay, skip=(T,))
    assert T + 1 + delay <= gate.clock and stream._labels.ok(T)           # timing holds and the private label exists
    rows = gate.training_rows(20).origin_idx.tolist()
    assert T not in rows and rows[-1] == T - 1


@pytest.mark.parametrize("delay", DELAYS)
def test_pending_prediction_is_refused_even_when_its_time_has_come(clean, monkeypatch, delay):
    gate = LabelGate(clean["CCC"], delay)
    _drive(gate, T + delay)
    monkeypatch.setattr(gate._tracker, "_release_at", lambda s: [])       # the release is suppressed
    gate._tracker.advance_to(T + 1 + delay)
    gate.record(0.0, "v")
    assert gate._tracker.status(f"real_CCC:{T}") == "pending"
    rows = gate.training_rows(20).origin_idx.tolist()
    assert T not in rows and rows[-1] == T - 1


@pytest.mark.parametrize("delay", DELAYS)
def test_missing_label_is_refused(clean, delay):
    gate = _drive(LabelGate(clean["AAA"], delay), 100 + 1 + delay)        # origin 100 of AAA has no label
    assert gate._tracker.status("real_AAA:100") == "unavailable"
    rows = gate.training_rows(20).origin_idx.tolist()
    assert 100 not in rows and rows[-1] == 99


@pytest.mark.parametrize("delay", DELAYS)
def test_withheld_label_is_refused(clean, delay):
    stream = clean["CCC"]
    gate = LabelGate(stream, delay)
    walk(gate, stream)
    last = stream.stage_end - 1
    assert gate._tracker.status(f"real_CCC:{last}") == "unavailable"
    assert last not in [t for t, _ in gate._released_rows()]
    with pytest.raises(LabelGateError, match="finished"):
        gate.training_rows(1)


def test_private_labels_without_a_ledger_entry_are_refused(clean):
    """No forecast at all: whatever the clock says, only pool rows are eligible."""
    gate = LabelGate(clean["CCC"], 0)
    gate._tracker.advance_to(120)
    gate.record(0.0, "v")
    assert gate._released_rows() == []
    assert {clean["CCC"].partitions[t] for t in gate.training_rows(59).origin_idx} == {"initial_pool"}
    with pytest.raises(LabelGateError, match="only 59 eligible"):
        gate.training_rows(60)


@pytest.mark.parametrize("change", ["value-for-missing-label", "wrong-target", "early", "other-stream", "pool-origin",
                                    "withheld-origin"])
def test_contradictory_ledger_entry_is_an_error(clean, change):
    """A forged 'revealed' record is refused loudly, not skipped."""
    gate = _drive(LabelGate(clean["AAA"], 1), 110)
    tracker = gate._tracker
    pid = "real_AAA:100" if change == "value-for-missing-label" else "real_AAA:101"
    fb = tracker._released[pid]
    edit = {"value-for-missing-label": {}, "wrong-target": {"target_idx": 103}, "early": {},
            "other-stream": {"stream_id": "real_BBB"}, "pool-origin": {"origin_idx": 80, "prediction_id": "real_AAA:80",
                                                                       "target_idx": 81},
            "withheld-origin": {"origin_idx": 129, "prediction_id": "real_AAA:129", "target_idx": 130}}[change]
    tracker._released[pid] = dataclasses.replace(
        fb, label_status="revealed", y_true=1.0, error=1.0, record=dataclasses.replace(fb.record, **edit),
        revealed_at_idx=102 if change == "early" else fb.revealed_at_idx)
    with pytest.raises(LabelGateError, match="contradicts the stream"):
        gate.training_rows(20)


@pytest.mark.parametrize("delay", DELAYS)
def test_boundary_guard_runs_before_any_label_lookup(clean, monkeypatch, delay):
    stream = clean["AAA"]
    looked_up = []
    for name in ("ok", "value"):
        def spy(self, origin, _f=getattr(data.LabelStore, name)):
            looked_up.append(origin)
            return _f(self, origin)
        monkeypatch.setattr(data.LabelStore, name, spy)
    gate = LabelGate(stream, delay)
    final = walk(gate, stream)["final"]
    assert gate.unavailable_reason(final[-1]) == WITHHELD_FINAL_TEST
    assert max(looked_up) == stream.stage_end - 2             # the last origin with a stored label
    looked_up.clear()
    assert gate._label_source(stream.stream_id, stream.stage_end) is None
    assert gate._label_source(stream.stream_id, stream.stage_end + 50) is None
    assert looked_up == []


def test_label_source_refuses_early_and_foreign_requests(clean):
    gate = LabelGate(clean["AAA"], 5)
    with pytest.raises(LabelGateError, match="before its release"):
        gate._label_source("real_AAA", 90)
    with pytest.raises(LabelGateError, match="unknown stream"):
        gate._label_source("real_BBB", 50)
