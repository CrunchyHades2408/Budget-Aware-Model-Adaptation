"""LabelGate: chronology, delays, training eligibility, the target-to-origin mapping and finish (Phase 3 M3a)."""
from __future__ import annotations

import math

import numpy as np
import pytest

from budget_adaptation.feedback import REVEALED, UNAVAILABLE, FeedbackError
from budget_adaptation.streams import (MISSING_LABEL, WITHHELD_FINAL_TEST, LabelGate, LabelGateError, load_real_streams,
                                       synthetic_stream)
from tests.fixtures.streams import SYMBOLS, MiniBuild, small_synthetic, walk

DELAYS = [0, 1, 5, 20]


@pytest.fixture(scope="module")
def build():
    return MiniBuild()


@pytest.fixture(scope="module")
def real(build, tmp_path_factory):
    return load_real_streams(build.write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


@pytest.fixture(scope="module")
def synth():
    s = small_synthetic()
    return s, synthetic_stream(s)


# ------------------------------------------------------------------ mandatory indexing invariant
@pytest.mark.parametrize("delay", DELAYS)
def test_every_released_label_belongs_to_its_forecast_origin(build, real, delay):
    """Targets are unique sentinels per stock and origin, so an off-by-one mapping cannot go unnoticed."""
    everything = [v for s in SYMBOLS for v in build.y[s] if not np.isnan(v)]
    assert len(set(everything)) == len(everything)
    for sym, stream in real.items():
        out = walk(LabelGate(stream, delay), stream, w=20)
        assert len(out["feedback"]) == int(stream.forecastable.sum())
        for _, fb in out["feedback"]:
            t = fb.record.origin_idx
            assert fb.record.target_idx == t + 1
            if build.ok(sym, t) and t < build.end - 1:
                assert (fb.label_status, fb.y_true) == (REVEALED, build.y[sym][t])
                assert fb.error == build.y[sym][t] - fb.record.y_hat
            else:
                assert (fb.label_status, fb.y_true, fb.error) == (UNAVAILABLE, None, None)
        for rows in out["training"].values():
            assert rows.y.tolist() == [build.y[sym][t] for t in rows.origin_idx]
            assert rows.X.tobytes() == build.X[sym][rows.origin_idx].tobytes()


@pytest.mark.parametrize("delay", DELAYS)
def test_synthetic_labels_are_the_next_session_return(synth, delay):
    raw, stream = synth
    ret = raw.stream["return"].to_numpy()
    assert len(set(ret[1:])) == len(ret) - 1
    out = walk(LabelGate(stream, delay), stream, w=20)
    revealed = [fb for _, fb in out["feedback"] if fb.label_status == REVEALED]
    assert len(revealed) == 44
    assert all(fb.y_true == ret[fb.record.origin_idx + 1] for fb in revealed)
    assert all(rows.y.tolist() == ret[rows.origin_idx + 1].tolist() for rows in out["training"].values())


# ------------------------------------------------------------------ initial fit
@pytest.mark.parametrize("delay", DELAYS)
def test_initial_rows_end_at_stage_start_minus_one_minus_delay(build, real, synth, delay):
    for stream, start in [(real["AAA"], build.start), (synth[1], 90)]:
        gate = LabelGate(stream, delay)
        assert gate.clock == start == stream.stage_start
        rows = gate.initial_training_rows(20)
        assert rows.origin_idx[-1] == start - 1 - delay
        assert {stream.partitions[t] for t in rows.origin_idx} == {"initial_pool"}
        assert len(rows.origin_idx) == 20 and rows.X.shape == (20, 18)


@pytest.mark.parametrize("pool, validation", [(47, 23), (61, 1), (35, 58)])
@pytest.mark.parametrize("delay", DELAYS)
def test_boundaries_come_from_the_stream(tmp_path, pool, validation, delay):
    b = MiniBuild(pool=pool, validation=validation, missing_feature=(), missing_target=())
    stream = load_real_streams(b.write(tmp_path / "b"), SYMBOLS)["BBB"]
    gate = LabelGate(stream, delay)
    start, end = 30 + pool, 30 + pool + validation
    assert gate.clock == start
    assert gate.initial_training_rows(10).origin_idx.tolist() == list(range(start - 10 - delay, start - delay))
    out = walk(gate, stream)
    assert gate.clock == end + delay
    assert sum(fb.label_status == REVEALED for _, fb in out["feedback"]) == validation - 1


def test_initial_rows_skip_ineligible_pool_origins(build, real):
    got = LabelGate(real["CCC"], 0).initial_training_rows(59).origin_idx.tolist()
    assert got == [t for t in range(30, 90) if t != 60]        # 60: missing target
    got = LabelGate(real["AAA"], 0).initial_training_rows(59).origin_idx.tolist()
    assert got == [t for t in range(30, 90) if t != 50]        # 50: missing feature


def test_too_few_rows_is_an_error_not_a_shorter_window(real):
    gate = LabelGate(real["AAA"], 20)
    with pytest.raises(LabelGateError, match="only 39 eligible"):
        gate.initial_training_rows(40)
    assert len(gate.initial_training_rows(39).y) == 39


@pytest.mark.parametrize("w", [0, -1, True, 5.0, "5", None])
def test_invalid_window(real, w):
    with pytest.raises(LabelGateError, match="positive int"):
        LabelGate(real["AAA"], 0).initial_training_rows(w)


def test_initial_rows_once_and_only_before_the_first_forecast(real):
    gate = LabelGate(real["AAA"], 0)
    gate.initial_training_rows(20)
    with pytest.raises(LabelGateError, match="once"):
        gate.initial_training_rows(20)
    gate = LabelGate(real["AAA"], 0)
    gate.record(0.0, "v")
    with pytest.raises(LabelGateError, match="once"):
        gate.initial_training_rows(20)


# ------------------------------------------------------------------ chronology
@pytest.mark.parametrize("delay", DELAYS)
def test_feedback_arrives_exactly_at_origin_plus_one_plus_delay(real, synth, delay):
    for stream in (real["AAA"], synth[1]):
        out = walk(LabelGate(stream, delay), stream)
        for s, fb in out["feedback"]:
            due = fb.record.origin_idx + 1 + delay
            assert fb.revealed_at_idx == fb.record.reveal_idx == due
            assert s == (due if due < stream.stage_end else None)       # None: released by finish
        ids = [fb.prediction_id for _, fb in out["feedback"]]
        assert ids == out["predictions"] and len(set(ids)) == len(ids)


@pytest.mark.parametrize("delay", DELAYS)
def test_training_rows_at_every_session(build, real, delay):
    """Exact expected window at each clock value, from the fixture alone."""
    for sym, stream in real.items():
        out = walk(LabelGate(stream, delay), stream, w=25)
        for s, rows in out["training"].items():
            want = [t for t in range(30, build.end - 1) if build.ok(sym, t) and t + 1 + delay <= s][-25:]
            assert rows.origin_idx.tolist() == want


def test_pool_labels_mature_without_any_forecast(build, tmp_path):
    """First validation sessions not forecastable (as in the real build): the pool still matures by the same rule."""
    b = MiniBuild(missing_feature=tuple((s, t) for s in SYMBOLS for t in range(90, 97)), missing_target=())
    stream = load_real_streams(b.write(tmp_path / "b"), SYMBOLS)["AAA"]
    gate = LabelGate(stream, 5)
    last = []
    for s in range(90, 97):
        assert gate.clock == s and gate.features() is None and gate.take_feedback() == []
        last.append(int(gate.training_rows(10).origin_idx[-1]))
        assert gate.advance()
    assert last == [84, 85, 86, 87, 88, 89, 89]
    assert gate.features() is not None


def test_order_is_enforced(real):
    gate = LabelGate(real["AAA"], 0)
    for call in (gate.take_feedback, gate.advance, lambda: gate.training_rows(5)):
        with pytest.raises(LabelGateError, match="must be recorded first"):
            call()
    assert gate.clock == 90
    assert gate.record(0.0, "v") == "real_AAA:90"
    with pytest.raises(FeedbackError, match="duplicate"):
        gate.record(0.0, "v")
    assert gate.advance() and gate.clock == 91
    with pytest.raises(LabelGateError, match="must be recorded first"):
        gate.take_feedback()                                  # origin 90 is due, but the forecast at 91 comes first
    gate.record(0.0, "v")
    assert [fb.record.origin_idx for fb in gate.take_feedback()] == [90]
    assert gate.take_feedback() == []


def test_unforecastable_origin_cannot_be_recorded(real):
    gate = LabelGate(real["BBB"], 0)
    while gate.clock < 95:
        gate.record(0.0, "v")
        gate.advance()
    assert gate.features() is None
    with pytest.raises(LabelGateError, match="not forecastable"):
        gate.record(0.0, "v")
    assert gate.advance()


def test_one_clock_and_no_public_way_to_set_it(real):
    gate = LabelGate(real["AAA"], 1)
    with pytest.raises(AttributeError):
        gate.clock = 100
    assert gate.clock == gate._tracker.current_session
    assert not [k for k, v in vars(gate).items() if type(v) is int]                # no second counter
    public = {n for n in dir(gate) if not n.startswith("_")}
    assert public == {"clock", "delay", "initial_training_rows", "features", "record", "take_feedback",
                      "training_rows", "advance", "finish", "unavailable_reason"}


@pytest.mark.parametrize("delay", [2, -1, 21, True, 1.0])
def test_only_approved_delays(real, delay):
    with pytest.raises(FeedbackError):
        LabelGate(real["AAA"], delay)


def test_record_contents(build, real):
    gate = LabelGate(real["AAA"], 5, config_ref="cfg")
    gate.record(0.25, "m0")
    r = gate._tracker.pending()[0]
    assert (r.origin_idx, r.target_idx, r.delay, r.reveal_idx, r.y_hat) == (90, 91, 5, 96, 0.25)
    assert (r.model_version, r.features_ref, r.config_ref) == ("m0", "core18_v1@90", "cfg")
    assert (r.origin_label, r.target_label) == ("2019-01-01", "2019-01-02")


def test_returned_arrays_are_read_only_copies(real):
    gate = LabelGate(real["AAA"], 0)
    rows = gate.initial_training_rows(5)
    for a in (rows.X, rows.y, rows.origin_idx, gate.features()):
        with pytest.raises(ValueError):
            a[0] = 0
        assert not np.shares_memory(a, real["AAA"]._X) and not np.shares_memory(a, real["AAA"]._labels._y)


def test_streams_are_independent(real):
    a, b = LabelGate(real["AAA"], 0), LabelGate(real["CCC"], 0)
    a.record(0.0, "v")
    a.advance()
    assert (a.clock, b.clock) == (91, 90) and len(b._tracker) == 0


# ------------------------------------------------------------------ finish
@pytest.mark.parametrize("delay", DELAYS)
def test_finish_releases_the_rest_for_scoring_and_closes(build, real, synth, delay):
    for stream in (real["AAA"], synth[1]):
        gate = LabelGate(stream, delay)
        final = walk(gate, stream)["final"]
        end = stream.stage_end
        assert gate.clock == end + delay
        assert [fb.record.origin_idx for fb in final] == list(range(end - 1 - delay, end))
        assert [fb.label_status for fb in final] == [REVEALED] * delay + [UNAVAILABLE]
        assert final[-1].record.target_label is None
        assert gate.unavailable_reason(final[-1]) == WITHHELD_FINAL_TEST
        assert gate._tracker.pending() == []
        for call in (gate.features, gate.take_feedback, gate.advance, gate.finish, lambda: gate.record(0.0, "v"),
                     lambda: gate.training_rows(1), lambda: gate.initial_training_rows(1)):
            with pytest.raises(LabelGateError, match="finished"):
                call()
        assert gate.clock == end + delay


def test_finish_only_at_the_last_session_and_after_its_forecast(real):
    stream = real["AAA"]
    gate = LabelGate(stream, 0)
    gate.record(0.0, "v")
    with pytest.raises(LabelGateError, match="only at session 129"):
        gate.finish()
    while gate.advance() and gate.clock < 129:
        gate.record(0.0, "v")
    with pytest.raises(LabelGateError, match="must be recorded first"):
        gate.finish()
    gate.record(0.0, "v")
    assert gate.advance() is False and gate.clock == 129
    assert len(gate.finish()) == 40                           # feedback that was never taken is not lost


@pytest.mark.parametrize("delay", DELAYS)
def test_missing_and_withheld_labels_have_different_reasons(real, delay):
    stream = real["AAA"]
    gate = LabelGate(stream, delay)
    got = {fb.record.origin_idx: gate.unavailable_reason(fb) for _, fb in walk(gate, stream)["feedback"]}
    assert {t: r for t, r in got.items() if r} == {100: MISSING_LABEL, 129: WITHHELD_FINAL_TEST}


def test_scored_set_is_the_same_for_every_delay(real):
    for stream in real.values():
        sets = {tuple(fb.record.origin_idx for _, fb in walk(LabelGate(stream, d), stream)["feedback"]
                      if fb.y_true is not None and math.isfinite(fb.y_true)) for d in DELAYS}
        assert len(sets) == 1
