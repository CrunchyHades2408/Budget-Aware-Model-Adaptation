"""No unreleased, later or final-test information reaches the policy or changes a P0 run (Phase 3 M3d)."""
from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.schemas import DECISIONS
from budget_adaptation.streams import LabelGate, StreamData, load_real_streams
from budget_adaptation.streams.data import LabelStore
from tests.fixtures.streams import SYMBOLS
from tests.integration.test_model_prequential import DELAYS, FAMILIES, small_build
from tests.integration.test_run_loop import Watching, p0, same

each_family = pytest.mark.parametrize("family", FAMILIES)
each_delay = pytest.mark.parametrize("delay", DELAYS)
NONE = T.ParquetVariant.NONE


@pytest.fixture(scope="module")
def clean(tmp_path_factory):
    return load_real_streams(small_build().write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


def with_labels(stream, change) -> StreamData:
    y = stream._labels._y.copy()
    change(y)
    return dataclasses.replace(stream, _labels=LabelStore(y, stream._labels._ok))


@each_delay
@each_family
def test_validation_labels_cannot_change_p0(clean, family, delay):
    """P0 receives the feedback and never uses it: other returns, same forecasts and same decisions."""
    def other(y):
        y[150:] = 3.0 - 40 * y[150:]
    a, b = p0(clean["AAA"], family, delay), p0(with_labels(clean["AAA"], other), family, delay)
    assert a.model.training_sha256 == b.model.training_sha256
    assert a.predictions["y_hat"].tobytes() == b.predictions["y_hat"].tobytes()
    assert T.deterministic_projection_bytes(DECISIONS, a.decisions, variant=NONE) == \
        T.deterministic_projection_bytes(DECISIONS, b.decisions, variant=NONE)
    assert not np.array_equal(a.predictions["error"], b.predictions["error"])      # the labels did change


@each_delay
def test_pool_labels_do_reach_the_initial_model(clean, delay):
    """The counterpart: the last label known at stage_start matters, the next one does not."""
    last = 150 - 1 - delay

    def fitted(origin):
        def nudge(y):
            y[origin] += 0.5
        return p0(with_labels(clean["CCC"], nudge), delay=delay).model.training_sha256
    base = p0(clean["CCC"], delay=delay).model.training_sha256
    assert fitted(last) != base and fitted(last + 1) == base


@pytest.mark.parametrize("delay", [0, 5])
@each_family
def test_later_data_cannot_change_earlier_rows(clean, tmp_path, family, delay):
    u, b = 170, small_build()
    for s in SYMBOLS:
        b.X[s][u + 1:] = 7.5
        b.y[s][u:] = -50.0
    changed = load_real_streams(b.write(tmp_path / "b"), SYMBOLS)["CCC"]
    x, y = p0(changed, family, delay), p0(clean["CCC"], family, delay)
    assert x.model.training_sha256 == y.model.training_sha256
    upto = u - 150 + 1
    assert x.predictions["y_hat"][:upto].tobytes() == y.predictions["y_hat"][:upto].tobytes()
    assert x.predictions["y_hat"][upto:].tobytes() != y.predictions["y_hat"][upto:].tobytes()
    for name in DECISIONS.projection().names():
        assert x.decisions[name][:upto].tolist() == y.decisions[name][:upto].tolist(), name


@each_delay
def test_the_policy_sees_a_label_only_from_its_release_on(clean, delay):
    """Changing the label of origin 160 changes nothing the policy sees before session 161 + D."""
    def nudge(y):
        y[160] = 77.0
    a, b = Watching(), Watching()
    p0(clean["CCC"], delay=delay, policy=a)
    p0(with_labels(clean["CCC"], nudge), delay=delay, policy=b)
    differ = [x.session for x, y in zip(a.seen, b.seen) if x != y]
    assert differ == ([161 + delay] if delay < 20 else [181])
    for c in a.seen:
        assert all(fb.record.reveal_idx <= c.session and fb.revealed_at_idx <= c.session for fb in c.feedback)


@each_delay
def test_nothing_the_policy_holds_leads_to_the_gate_or_to_labels(clean, delay):
    stream, policy = clean["CCC"], Watching()
    p0(stream, delay=delay, policy=policy)
    seen, todo = set(), [policy]
    while todo:
        obj = todo.pop()
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        assert not isinstance(obj, (LabelGate, StreamData, LabelStore, np.ndarray)) and not callable(obj)
        if isinstance(obj, (list, tuple, set)):
            todo.extend(obj)
        elif isinstance(obj, dict):
            todo.extend(obj.values())
        elif hasattr(obj, "__dict__"):
            todo.extend(vars(obj).values())
    assert len(seen) > 40                                     # the walk did reach every context


@each_family
def test_final_test_content_has_no_influence(clean, tmp_path, family):
    b = small_build()
    rows = b.rows()
    for i in range(b.permitted - len(SYMBOLS), b.permitted):          # withheld target of the last validation origin
        rows[i] = b",".join(rows[i].rstrip(b"\n").split(b",")[:21]) + b",-777.5,x,y,z,\xff\n"
    rows[b.permitted:] = [b"\xff\xfe\n"] * 4                          # every test row
    changed = load_real_streams(b.write(tmp_path / "b", rows=rows), SYMBOLS)
    assert same(p0(changed["CCC"], family), p0(clean["CCC"], family))
