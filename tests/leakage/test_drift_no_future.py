"""No later, unreleased or final-test information reaches P3, its detector or its updates (Phase 3 M3f)."""
from __future__ import annotations

import numpy as np
import pytest

from budget_adaptation.budget import PermissiveBudgetManager
from budget_adaptation.drift import ErrorDetector
from budget_adaptation.models import FittedModel
from budget_adaptation.streams import LabelGate, StreamData, load_real_streams
from budget_adaptation.streams.data import LabelStore
from tests.fixtures.streams import SYMBOLS
from tests.integration.test_drift_updates import QUICK, loud, quick
from tests.integration.test_model_prequential import DELAYS, FAMILIES, small_build
from tests.integration.test_model_updates import go, same, sessions
from tests.leakage.test_model_updates_no_future import Watching, rows_until
from tests.leakage.test_run_loop_no_future import with_labels

each_detector = pytest.mark.parametrize("kind", sorted(QUICK))
each_family = pytest.mark.parametrize("family", FAMILIES)
each_delay = pytest.mark.parametrize("delay", DELAYS)


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    return load_real_streams(small_build().write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


@pytest.fixture(scope="module")
def clean(plain):
    return {k: loud(s) for k, s in plain.items()}


def fed(monkeypatch) -> list:
    """Every error any detector is given, in order."""
    taken, original = [], ErrorDetector.update
    monkeypatch.setattr(ErrorDetector, "update", lambda self, e: taken.append(e) or original(self, e))
    return taken


@pytest.mark.parametrize("delay", [0, 5])
@each_family
@each_detector
def test_later_data_cannot_change_earlier_rows(clean, tmp_path, kind, family, delay):
    """Features after session u and the labels of origins from u on are replaced: nothing up to u changes."""
    u, b = 175, small_build()
    for s in SYMBOLS:
        b.X[s][u + 1:] = 7.5

    def later(y):
        y[u:] = -5000.0
    changed = with_labels(loud(load_real_streams(b.write(tmp_path / "b"), SYMBOLS)["CCC"]), later)
    x, y = go(changed, quick(kind), family, delay), go(clean["CCC"], quick(kind), family, delay)
    upto = x.predictions["origin_idx"] <= u
    assert x.predictions["y_hat"][upto].tobytes() == y.predictions["y_hat"][upto].tobytes()
    assert rows_until(x, u) == rows_until(y, u)
    early = [[(s, m.training_sha256) for s, m in r.models if s <= u] for r in (x, y)]
    assert early[0] == early[1] and len(early[0]) >= 2        # an update lies before u
    assert x.predictions["y_hat"][~upto].tobytes() != y.predictions["y_hat"][~upto].tobytes()


@each_delay
@each_detector
def test_a_label_has_no_effect_before_its_release(clean, kind, delay):
    def nudge(y):
        y[160] = 77777.0
    release = 161 + delay
    a, b = Watching(quick(kind)), Watching(quick(kind))
    x, y = go(clean["CCC"], a, delay=delay), go(with_labels(clean["CCC"], nudge), b, delay=delay)
    assert [p.session for p, q in zip(a.seen, b.seen) if p != q][0] == release
    assert rows_until(x, release - 1) == rows_until(y, release - 1)
    before = [[(s, m.training_sha256) for s, m in r.models if s < release] for r in (x, y)]
    assert before[0] == before[1]


@each_delay
@each_detector
def test_the_detector_gets_exactly_the_released_errors_of_the_current_model(clean, kind, delay, monkeypatch):
    """In release order, and never the labels released by finish()."""
    for stream in clean.values():
        with monkeypatch.context() as m:
            taken = fed(m)
            out = go(stream, quick(kind), delay=delay)
        p, starts, expected = out.predictions, [s for s, _ in out.models], []
        for t, at, status, e in zip(p["origin_idx"].tolist(), p["revealed_at_idx"].tolist(), p["label_status"],
                                    np.ma.filled(p["error"], np.nan).tolist()):
            made_by = max(k for k, s in enumerate(starts) if k == 0 or s < t)
            in_use = max(k for k, s in enumerate(starts) if k == 0 or s < at)
            if status == "revealed" and at < stream.stage_end and made_by == in_use:
                expected.append(abs(e))
        assert taken == expected and taken
        last = p["origin_idx"][p["revealed_at_idx"] < stream.stage_end].max()
        assert last <= stream.stage_end - 2 - delay


@each_delay
@each_detector
def test_labels_released_by_finish_reach_nothing(clean, kind, delay, monkeypatch):
    """Labels that are released after the last session are replaced: the run is the same, apart from their scoring."""
    stream = clean["CCC"]
    first_late = stream.stage_end - 1 - delay                 # released at stage_end or later

    def nudge(y):
        y[first_late:] = 1e6
    with monkeypatch.context() as m:
        taken = fed(m)
        a = go(stream, quick(kind), delay=delay)
        n = len(taken)
        b = go(with_labels(stream, nudge), quick(kind), delay=delay)
    assert taken[:n] == taken[n:]
    assert rows_until(a, stream.stage_end - 1) == rows_until(b, stream.stage_end - 1)
    assert a.predictions["y_hat"].tobytes() == b.predictions["y_hat"].tobytes()
    assert [m.training_sha256 for _, m in a.models] == [m.training_sha256 for _, m in b.models]


@each_detector
def test_training_rows_of_every_model_are_released(clean, kind, monkeypatch):
    taken, original = [], LabelGate.training_rows

    def noted(self, w):
        rows = original(self, w)
        taken.append((self.clock, self.delay, rows))
        return rows
    monkeypatch.setattr(LabelGate, "training_rows", noted)
    stream = clean["CCC"]
    for delay in DELAYS:
        out = go(stream, quick(kind), delay=delay)
        assert all(m.last_origin <= s - 1 - delay for s, m in out.models)      # the initial model included
    assert {d for _, d, _ in taken} == set(DELAYS)
    for clock, delay, rows in taken:
        assert (rows.origin_idx + 1 + delay <= clock).all()
        assert rows.y.tolist() == [stream._labels.value(int(t)) for t in rows.origin_idx]


@each_detector
def test_late_feedback_of_the_old_model_does_not_count(clean, kind):
    """D = 5: labels of the old model that arrive after a deployment are changed. P3 decides as before until the next
    deployment, whose training rows hold them."""
    delay, stream = 5, clean["CCC"]
    base = go(stream, quick(kind), delay=delay)
    first, *later = sessions(base, "T_DRIFT_ALARM")

    def nudge(y):
        y[first - delay:first + 1] += 1e6                     # forecasts of v1, released after the deployment
    out = go(with_labels(stream, nudge), quick(kind), delay=delay)
    until = later[0] if later else stream.stage_end - 1
    assert until > first + delay + 1 and rows_until(base, until) == rows_until(out, until)


@each_delay
@each_detector
def test_nothing_the_policy_holds_leads_to_the_gate_or_to_labels(clean, kind, delay):
    """River's own object is part of what P3 holds; it was given nothing but numbers."""
    stream, policy = clean["CCC"], Watching(quick(kind))
    go(stream, policy, delay=delay)
    seen, todo, met = set(), [policy], []
    while todo:
        obj = todo.pop()
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        met.append(obj)
        assert not isinstance(obj, (LabelGate, StreamData, LabelStore, np.ndarray, PermissiveBudgetManager,
                                    FittedModel))
        if callable(obj):                                     # only River's choice of its own test
            assert obj.__self__ is policy.policy._monitor._river
        elif isinstance(obj, (list, tuple, set)):
            todo.extend(obj)
        elif isinstance(obj, dict) or type(obj).__name__ == "mappingproxy":
            todo.extend(obj.values())
        elif hasattr(obj, "__dict__"):
            todo.extend(vars(obj).values())
    assert policy.policy._monitor._river in met and len(seen) > 40


@each_family
@each_detector
def test_final_test_content_has_no_influence(plain, clean, tmp_path, kind, family):
    b = small_build()
    rows = b.rows()
    for i in range(b.permitted - len(SYMBOLS), b.permitted):          # withheld target of the last validation origin
        rows[i] = b",".join(rows[i].rstrip(b"\n").split(b",")[:21]) + b",-777.5,x,y,z,\xff\n"
    rows[b.permitted:] = [b"\xff\xfe\n"] * 4                          # every test row
    changed = load_real_streams(b.write(tmp_path / "b", rows=rows), SYMBOLS)
    assert same(go(loud(changed["CCC"]), quick(kind), family), go(clean["CCC"], quick(kind), family))
