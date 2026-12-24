"""No later, unreleased or final-test information reaches a fitted model or its forecasts (Phase 3 M3c)."""
from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from budget_adaptation.models import fit_model
from budget_adaptation.streams import LabelGate, load_real_streams, synthetic_stream
from tests.fixtures.streams import SYMBOLS, small_synthetic
from tests.integration.test_model_prequential import DELAYS, FAMILIES, W, run, small_build, spec

REFITS = (160, 170, 178)
each_family = pytest.mark.parametrize("family", FAMILIES)


@pytest.fixture(scope="module")
def clean(tmp_path_factory):
    return load_real_streams(small_build().write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


def upto(out, u):
    """Forecasts with origin <= u and models fitted at sessions <= u."""
    t = out["table"]
    return ([(o, v, y) for o, v, y in zip(t["origin_idx"].tolist(), t["model_version"], t["y_hat"].tolist()) if o <= u],
            [(s, m.model_version, m.training_sha256, m.last_origin) for s, m in out["models"] if s <= u])


@pytest.mark.parametrize("delay", [0, 5])
@each_family
def test_later_data_cannot_change_earlier_models_or_forecasts(clean, tmp_path, family, delay):
    """Everything after session u = 170 is replaced; a refit at u itself uses only what is known at u."""
    u, b = 170, small_build()
    for s in SYMBOLS:
        b.X[s][u + 1:] = 7.5
        b.y[s][u:] = -50.0 - np.arange(len(b.dates) - u)      # the target of origin u is session u + 1
    changed = load_real_streams(b.write(tmp_path / "b"), SYMBOLS)
    x, y = (run(st["CCC"], family, delay, REFITS) for st in (changed, clean))
    assert upto(x, u) == upto(y, u) and len(upto(x, u)[1]) == 3
    assert upto(x, 189) != upto(y, 189)                       # the replacement does matter afterwards


@pytest.mark.parametrize("delay", DELAYS)
@each_family
def test_training_uses_exactly_the_released_window(clean, family, delay):
    """The first unreleased label may change freely; the last released one may not."""
    stream, s = clean["CCC"], 170
    first_hidden = s - delay                                  # t + 1 + D = s + 1: released one session later

    def fitted(origin):
        y = stream._labels._y.copy()
        y[origin] += 0.5
        other = dataclasses.replace(stream, _labels=type(stream._labels)(y, stream._labels._ok))
        return run(other, family, delay, refits=(s,))["models"][1][1]
    base = run(stream, family, delay, refits=(s,))["models"][1][1]
    x = stream._X[175]
    hidden, shown = fitted(first_hidden), fitted(first_hidden - 1)
    assert (hidden.training_sha256, hidden.predict(x)) == (base.training_sha256, base.predict(x))
    assert shown.training_sha256 != base.training_sha256


@each_family
def test_scaler_sees_the_training_window_only(clean, family):
    """Not the current row, not the rest of the stream; refitted at each refit."""
    stream = clean["CCC"]
    out = run(stream, family, 1, REFITS)
    for s, m in out["models"]:
        rows = np.arange(m.first_origin, m.last_origin + 1)
        rows = rows[[stream._labels.ok(int(t)) for t in rows]]
        assert len(rows) == W and m.last_origin == s - 2
        scaler = m._pipeline["scale"]
        assert scaler.n_samples_seen_ == W
        np.testing.assert_allclose(scaler.mean_, stream._X[rows].mean(axis=0), rtol=1e-9, atol=1e-15)
        np.testing.assert_allclose(scaler.scale_, stream._X[rows].std(axis=0), rtol=1e-9)
    means = [m._pipeline["scale"].mean_.tobytes() for _, m in out["models"]]
    assert len(set(means)) == 4


@each_family
def test_final_test_content_has_no_influence(clean, tmp_path, family):
    b = small_build()
    rows = b.rows()
    for i in range(b.permitted - len(SYMBOLS), b.permitted):          # withheld target of the last validation origin
        rows[i] = b",".join(rows[i].rstrip(b"\n").split(b",")[:21]) + b",-777.5,x,y,z,\xff\n"
    rows[b.permitted:] = [b"\xff\xfe\n"] * 4                          # every test row
    changed = load_real_streams(b.write(tmp_path / "b", rows=rows), SYMBOLS)
    assert upto(run(changed["CCC"], family, 5, REFITS), 10**6) == upto(run(clean["CCC"], family, 5, REFITS), 10**6)


@each_family
def test_synthetic_sessions_from_stage_end_have_no_influence(family):
    raw = small_synthetic(**{"segments.initial_pool": 120})
    frame = raw.stream.copy()
    late = frame.index >= 195
    for c in frame.columns.difference(["session", "segment"]):
        frame[c] = frame[c].astype(float).mask(late, 99.0)
    a, b = (run(synthetic_stream(dataclasses.replace(raw, stream=f)), family, 5, (170,)) for f in (frame, raw.stream))
    assert upto(a, 10**6) == upto(b, 10**6)


def test_a_fitted_model_holds_no_route_to_labels(clean):
    stream = clean["CCC"]
    gate = LabelGate(stream, 5)
    model = fit_model(spec("random_forest"), gate.initial_training_rows(W), version=1, stream_id=stream.stream_id,
                      delay=5)
    seen, todo = set(), [model]
    while todo:
        obj = todo.pop()
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        assert obj is not gate and obj is not stream and obj is not stream._labels
        if isinstance(obj, np.ndarray):
            assert not np.shares_memory(obj, stream._labels._y) and not np.shares_memory(obj, stream._X)
        elif isinstance(obj, (list, tuple, set)):
            todo.extend(obj)
        elif isinstance(obj, dict):
            todo.extend(obj.values())
        elif hasattr(obj, "__dict__") and not isinstance(obj, type):
            todo.extend(vars(obj).values())
    assert len(seen) > 300                                    # the walk did reach the trees
