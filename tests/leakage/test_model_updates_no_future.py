"""No later, unreleased or final-test information reaches P1, P2 or a model update (Phase 3 M3e)."""
from __future__ import annotations

import numpy as np
import pytest

from budget_adaptation.streams import LabelGate, StreamData, load_real_streams
from budget_adaptation.streams.data import LabelStore
from tests.fixtures.streams import SYMBOLS
from tests.integration.test_model_prequential import DELAYS, FAMILIES, small_build
from tests.integration.test_model_updates import go, p1, p2, same, sessions
from tests.leakage.test_run_loop_no_future import with_labels

each_family = pytest.mark.parametrize("family", FAMILIES)
each_delay = pytest.mark.parametrize("delay", DELAYS)
each_policy = pytest.mark.parametrize("make", [p1, p2])


class Watching:
    """Passes everything on to a policy and keeps what it was shown."""

    def __init__(self, policy):
        self.policy, self.name, self.seen, self.answers = policy, policy.name, [], []

    def decide(self, context):
        self.seen.append(context)
        self.answers.append(self.policy.decide(context))
        return self.answers[-1]


@pytest.fixture(scope="module")
def clean(tmp_path_factory):
    return load_real_streams(small_build().write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


def rows_until(out, last) -> list:
    """Deterministic decision columns up to session ``last``."""
    d, schema = out.decisions, out.decisions_schema
    k = last - int(d["origin_idx"][0]) + 1
    return [d[name][:k].tolist() for name in schema.projection().names()]


@each_policy
@pytest.mark.parametrize("delay", [0, 5])
@each_family
def test_later_data_cannot_change_earlier_rows(clean, tmp_path, family, delay, make):
    """Features after session u and the labels of origins from u on are replaced: nothing up to u changes."""
    u, b = 170, small_build()
    for s in SYMBOLS:
        b.X[s][u + 1:] = 7.5
        b.y[s][u:] = -50.0
    changed = load_real_streams(b.write(tmp_path / "b"), SYMBOLS)["CCC"]
    x, y = go(changed, make(), family, delay), go(clean["CCC"], make(), family, delay)
    upto = x.predictions["origin_idx"] <= u
    assert x.predictions["y_hat"][upto].tobytes() == y.predictions["y_hat"][upto].tobytes()
    assert rows_until(x, u) == rows_until(y, u)
    early = [[(s, m.training_sha256) for s, m in r.models if s <= u] for r in (x, y)]
    assert early[0] == early[1] and (make is p2 or len(early[0]) > 2)
    assert x.predictions["y_hat"][~upto].tobytes() != y.predictions["y_hat"][~upto].tobytes()


@each_policy
@each_delay
def test_a_label_has_no_effect_before_its_release(clean, delay, make):
    """Changing the label of origin 160 changes nothing before session 161 + D: no decision, no diagnostic, no model."""
    def nudge(y):
        y[160] = 77.0
    release = 161 + delay
    a, b = Watching(make()), Watching(make())
    x = go(clean["CCC"], a, delay=delay)
    y = go(with_labels(clean["CCC"], nudge), b, delay=delay)
    differ = [p.session for p, q in zip(a.seen, b.seen) if p != q]
    assert differ[0] == release                               # and there it does arrive
    assert rows_until(x, release - 1) == rows_until(y, release - 1)
    before = [[(s, m.training_sha256) for s, m in r.models if s < release] for r in (x, y)]
    assert before[0] == before[1]


@each_policy
@each_delay
def test_policies_and_models_see_released_labels_only(clean, delay, make):
    for stream in clean.values():
        policy = Watching(make())
        out = go(stream, policy, delay=delay)
        for c in policy.seen:
            assert all(fb.revealed_at_idx == fb.record.reveal_idx == c.session for fb in c.feedback)
        seen = [fb.record.origin_idx for c in policy.seen for fb in c.feedback]
        assert len(seen) == len(set(seen)) and max(seen, default=0) <= stream.stage_end - 2 - delay      # not finish()
        for s, m in out.models:
            assert m.last_origin <= s - 1 - delay and m.last_origin < stream.stage_end - 1


@each_policy
def test_training_rows_of_every_update_are_released(clean, make, monkeypatch):
    taken, original = [], LabelGate.training_rows

    def noted(self, w):
        rows = original(self, w)
        taken.append((self.clock, self.delay, rows))
        return rows
    monkeypatch.setattr(LabelGate, "training_rows", noted)
    stream = clean["AAA"]
    for delay in DELAYS:
        go(stream, make(), delay=delay)
    assert taken
    for clock, delay, rows in taken:
        assert (rows.origin_idx + 1 + delay <= clock).all()
        assert rows.y.tolist() == [stream._labels.value(int(t)) for t in rows.origin_idx]


def test_late_feedback_of_the_old_model_does_not_count(clean):
    """D = 5: labels of the old model that arrive after a deployment are changed. P2 decides as before until the next
    deployment, and its errors are those of the new model."""
    delay, stream = 5, clean["CCC"]
    base = go(stream, p2(), delay=delay)
    first = sessions(base, "T_ERROR_THRESHOLD")[0]
    late = range(first - delay, first + 1)                    # forecasts of v1, released after the deployment

    def nudge(y):
        for t in late:
            y[t] += 1000.0
    out = go(with_labels(stream, nudge), p2(), delay=delay)
    again = [s for s in sessions(base, "T_ERROR_THRESHOLD") if s > first]
    until = again[0] if again else stream.stage_end - 1
    assert until >= first + delay + 8 and rows_until(base, until) == rows_until(out, until)


@each_policy
@each_delay
def test_nothing_the_policy_holds_leads_to_the_gate_or_to_labels(clean, delay, make):
    from budget_adaptation.budget import PermissiveBudgetManager
    from budget_adaptation.models import FittedModel
    stream, policy = clean["CCC"], Watching(make())
    go(stream, policy, delay=delay)
    seen, todo = set(), [policy]
    while todo:
        obj = todo.pop()
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        assert not isinstance(obj, (LabelGate, StreamData, LabelStore, np.ndarray, PermissiveBudgetManager,
                                    FittedModel)) and not callable(obj)
        if isinstance(obj, (list, tuple, set)) or type(obj).__name__ == "deque":
            todo.extend(obj)
        elif isinstance(obj, dict):
            todo.extend(obj.values())
        elif hasattr(obj, "__dict__"):
            todo.extend(vars(obj).values())
    assert len(seen) > 40


@each_policy
@each_family
def test_final_test_content_has_no_influence(clean, tmp_path, family, make):
    b = small_build()
    rows = b.rows()
    for i in range(b.permitted - len(SYMBOLS), b.permitted):          # withheld target of the last validation origin
        rows[i] = b",".join(rows[i].rstrip(b"\n").split(b",")[:21]) + b",-777.5,x,y,z,\xff\n"
    rows[b.permitted:] = [b"\xff\xfe\n"] * 4                          # every test row
    changed = load_real_streams(b.write(tmp_path / "b", rows=rows), SYMBOLS)
    assert same(go(changed["CCC"], make(), family), go(clean["CCC"], make(), family))
