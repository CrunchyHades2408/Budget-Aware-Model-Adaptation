"""Delayed-feedback tracker (A-37; instructions §13 feedback tests 1-12; TESTING §2 P2 rows)."""
from __future__ import annotations

import math
import random

import pytest

from budget_adaptation.feedback import (FEEDBACK_COLUMNS, PENDING, REVEALED, UNAVAILABLE, FeedbackError,
                                        FeedbackTracker, series_label_source)
from budget_adaptation.synthetic import load_synthetic_config

N = 120
VALUES = {"s1": [0.001 * k for k in range(N)], "s2": [-0.002 * k for k in range(N)]}


class SpySource:
    """Label source that records every request and the tracker clock at that moment."""
    def __init__(self, values, tracker_ref):
        self.values, self.calls, self.ref = values, [], tracker_ref

    def __call__(self, stream_id, target_idx):
        self.calls.append((stream_id, target_idx, self.ref[0].current_session))
        return self.values[stream_id][target_idx]


def make(delay, values=VALUES, start=0):
    ref = []
    src = SpySource(values, ref)
    t = FeedbackTracker(delay, src, start_session=start)
    ref.append(t)
    return t, src


# 1-4: reveal sessions for D = 0, 1, 5, 20 ------------------------------------------------------------
@pytest.mark.parametrize("D", [0, 1, 5, 20])
def test_reveal_at_completion_of_t_plus_1_plus_D(D):
    t, src = make(D, start=10)
    rec = t.record("p", "s1", 10, 0.5, "m0")
    assert rec.target_idx == 11 and rec.reveal_idx == 11 + D and rec.delay == D
    for s in range(11, 11 + D):                                  # target done (s >= 11) but delay not elapsed
        assert t.advance_to(s) == [] and t.status("p") == PENDING
        assert t.revealed() == [] and src.calls == []
    out = t.advance_to(11 + D)
    assert [f.prediction_id for f in out] == ["p"] and out[0].revealed_at_idx == 11 + D
    assert out[0].y_true == VALUES["s1"][11] and t.status("p") == REVEALED
    assert src.calls == [("s1", 11, 11 + D)]                    # asked once, only after completion of t+1+D


def test_configured_delays(tmp_path):
    fb = load_synthetic_config()[0].feedback
    assert fb.delays == [0, 1, 5, 20] and fb.primary == [0, 5]
    for D in fb.delays:
        FeedbackTracker.from_config(D, series_label_source(VALUES), fb)
    with pytest.raises(FeedbackError):
        FeedbackTracker.from_config(3, series_label_source(VALUES), fb)


# 5-7: nothing early, pending stays pending, everything eligible revealed --------------------------------
@pytest.mark.parametrize("D", [0, 1, 5, 20])
def test_no_label_visible_early_property(D):
    rnd = random.Random(1000 + D)
    t, src = make(D)
    made = {}
    for s in range(0, 80):
        t.advance_to(s)
        for f in t.take_new():
            assert f.revealed_at_idx == f.record.target_idx + D == f.record.origin_idx + 1 + D
            assert f.revealed_at_idx <= t.current_session
        for j in range(rnd.randint(0, 3)):
            pid = f"p{s}_{j}"
            t.record(pid, rnd.choice(["s1", "s2"]), s, rnd.uniform(-1, 1), "m0")
            made[pid] = s
        for rec in t.pending():                                  # pending exactly when reveal_idx > now
            assert rec.reveal_idx > t.current_session
        for pid, origin in made.items():
            due = origin + 1 + D <= t.current_session
            assert (t.status(pid) == REVEALED) == due
    for stream, target, clock in src.calls:
        assert target <= clock and clock >= target + D            # source never asked for an unfinished session
    released = {f.prediction_id for f in t.revealed()}
    assert released == {p for p, o in made.items() if o + 1 + D <= 79}


def test_pending_records_hold_no_actuals():
    t, _ = make(5)
    t.record("p", "s1", 0, 0.1, "m0")
    (rec,) = t.pending()
    assert not hasattr(rec, "y_true") and not hasattr(rec, "error")
    row = t.rows()[0]
    assert row[FEEDBACK_COLUMNS.index("label_status")] == PENDING
    assert row[FEEDBACK_COLUMNS.index("y_true")] is None and row[FEEDBACK_COLUMNS.index("error")] is None


# 8: deterministic order ----------------------------------------------------------------------------------
def test_same_session_releases_are_ordered_deterministically():
    def run(order):
        t, _ = make(5, start=3)
        for pid, stream in order:
            t.record(pid, stream, 3, 0.0, "m0")
        return [f.prediction_id for f in t.advance_to(9)]
    a = run([("b", "s2"), ("a", "s2"), ("c", "s1")])
    b = run([("c", "s1"), ("a", "s2"), ("b", "s2")])
    assert a == b == ["c", "a", "b"]                              # (reveal, origin, stream_id, prediction_id)
    t, _ = make(0)
    t.record("x", "s1", 0, 0.0, "m0")
    t.advance_to(1)
    t.record("y", "s1", 1, 0.0, "m0")
    out = t.advance_to(5)
    assert [f.release_seq for f in t.revealed()] == [0, 1] and [f.prediction_id for f in out] == ["y"]


# 9-10: invalid input ---------------------------------------------------------------------------------------
def test_duplicate_ids_rejected():
    t, _ = make(1)
    t.record("p", "s1", 0, 0.0, "m0")
    with pytest.raises(FeedbackError):
        t.record("p", "s2", 0, 0.0, "m0")


@pytest.mark.parametrize("delay", [-1, 1.5, "5", True])
def test_invalid_delays_rejected(delay):
    with pytest.raises(FeedbackError):
        FeedbackTracker(delay, series_label_source(VALUES))


def test_invalid_records_rejected():
    t, _ = make(1, start=5)
    bad = [dict(origin_idx=4),                        # back-dated forecast (after more data is known)
           dict(origin_idx=6),                        # forecast for a future origin
           dict(target_idx=5), dict(target_idx=4),    # target not after origin
           dict(target_idx=6.0), dict(y_hat=math.nan), dict(y_hat=math.inf), dict(y_hat="x"),
           dict(model_version=""), dict(stream_id="")]
    for b in bad:
        args = {"prediction_id": "p", "stream_id": "s1", "origin_idx": 5, "y_hat": 0.0, "model_version": "m0", **b}
        with pytest.raises(FeedbackError):
            t.record(**args)
    with pytest.raises(FeedbackError):
        t.advance_to(4)                               # clock never goes backwards
    with pytest.raises(TypeError):
        t.record("p", "s1", 5, 0.0, "m0", y_true=0.1)  # no way to pass an actual value
    assert len(t) == 0


# 11-12: exactly once, error ------------------------------------------------------------------------------
def test_label_revealed_exactly_once():
    t, src = make(1)
    t.record("p", "s1", 0, 0.3, "m0")
    first = t.advance_to(2)
    assert len(first) == 1
    assert t.advance_to(2) == [] and t.release() == [] and t.advance_to(50) == []
    assert len(src.calls) == 1 and len(t.revealed()) == 1
    assert [f.prediction_id for f in t.take_new()] == ["p"] and t.take_new() == []


def test_error_after_reveal_and_unavailable_labels():
    vals = {"s1": [0.0, 0.010, float("nan"), 0.0]}
    t = FeedbackTracker(0, series_label_source(vals))
    t.record("a", "s1", 0, 0.004, "m1", features_ref="f0", config_ref="c0")
    (fa,) = t.advance_to(1)
    assert fa.error == pytest.approx(0.010 - 0.004, abs=1e-15) and fa.label_status == REVEALED
    t.record("b", "s1", 1, 0.002, "m1")
    (fb,) = t.advance_to(2)
    assert fb.label_status == UNAVAILABLE and fb.y_true is None and fb.error is None
    t.record("c", "s1", 2, 0.0, "m1")
    (fc,) = t.advance_to(3)
    assert fc.y_true == 0.0 and fc.error == 0.0                   # zero is a real label, not missing
    assert [f.prediction_id for f in t.revealed()] == ["a", "c"]
    assert [f.prediction_id for f in t.revealed(include_unavailable=True)] == ["a", "b", "c"]
    assert t.revealed(model_version="other") == []


def test_feedback_csv_schema(tmp_path):
    t, _ = make(1)
    t.record("p0", "s1", 0, 0.25, "m0", features_ref="f", config_ref="c")
    t.advance_to(1)
    t.record("p1", "s1", 1, -0.5, "m0")
    t.advance_to(2)
    t.record("p2", "s2", 2, 0.0, "m0")
    text = t.to_csv_bytes().decode()
    lines = text.splitlines()
    assert lines[0] == ",".join(FEEDBACK_COLUMNS) and len(lines) == 4 and "\r" not in text
    assert lines[1].startswith("p0,s1,0,1,1,2,,,m0,f,c,0.25,revealed,0.001,")
    assert lines[3].endswith(",pending,,,,")
    p = t.write_csv(tmp_path / "feedback.csv")
    with pytest.raises(FileExistsError):
        t.write_csv(p)
