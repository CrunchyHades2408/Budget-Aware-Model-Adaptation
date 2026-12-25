"""The optional ``fit_timer`` of ``fit_model``: what it encloses, and that it changes nothing else (Phase 3 M3d)."""
from __future__ import annotations

import inspect
import pickle
import time

import numpy as np
import pytest
import threadpoolctl
from sklearn.pipeline import Pipeline

from budget_adaptation.experiments.config import load_models_config
from budget_adaptation.features.core import FEATURES
from budget_adaptation.models import FAMILIES, ModelError, ModelSpec, fit_model, forecaster
from budget_adaptation.streams import TrainingRows

CONFIG = load_models_config()
IDS = {"stream_id": "s", "delay": 0, "version": 1}
each_family = pytest.mark.parametrize("family", FAMILIES)


class Recorder:
    """A context manager that notes when it is entered and left. It is false on purpose: only ``None`` means no timer."""

    def __init__(self, log):
        self.log = log

    def __bool__(self):
        return False

    def __enter__(self):
        self.log.append("enter")
        self.pools = [p["num_threads"] for p in threadpoolctl.threadpool_info()]

    def __exit__(self, kind, value, traceback):
        self.log.append(("exit", kind))


def rows(n=120) -> TrainingRows:
    rng = np.random.default_rng(5)
    X = rng.normal(size=(n, len(FEATURES)))
    return TrainingRows(origin_idx=np.arange(n), X=X, y=0.01 * X[:, 0] + 0.001 * rng.normal(size=n))


def spec(family) -> ModelSpec:
    return ModelSpec(family, CONFIG.family_params(family), 42)


@each_family
def test_timer_encloses_exactly_the_pipeline_fit(family, monkeypatch):
    log, r = [], rows()
    for name in ("_check_rows", "make_pipeline", "_fingerprint"):
        def noted(*a, _f=getattr(forecaster, name), _n=name, **k):
            log.append(_n)
            return _f(*a, **k)
        monkeypatch.setattr(forecaster, name, noted)
    fit = Pipeline.fit

    def noted_fit(self, X, y):
        log.append("fit starts")
        out = fit(self, X, y)
        log.append("fit ends")
        return out
    monkeypatch.setattr(Pipeline, "fit", noted_fit)
    timer = Recorder(log)
    fit_model(spec(family), r, **IDS, fit_timer=timer)
    assert log == ["_check_rows", "make_pipeline", "_fingerprint", "enter", "fit starts", "fit ends", ("exit", None)]
    assert timer.pools and set(timer.pools) == {1}            # the thread limits are already in force


@each_family
def test_timer_changes_no_model_fingerprint_or_forecast(family):
    r = rows()
    a, b = fit_model(spec(family), r, **IDS), fit_model(spec(family), r, **IDS, fit_timer=Recorder([]))
    assert a.training_sha256 == b.training_sha256
    assert pickle.dumps(a._pipeline) == pickle.dumps(b._pipeline)
    assert [a.predict(x) for x in r.X[:20]] == [b.predict(x) for x in r.X[:20]]
    assert vars(a).keys() == vars(b).keys()                   # the model does not keep the timer


@each_family
def test_a_failed_fit_is_timed_and_reported_as_before(family, monkeypatch):
    class Clock:
        def __enter__(self):
            self.start = time.perf_counter()

        def __exit__(self, *exc):
            self.seconds, self.kind = time.perf_counter() - self.start, exc[0]

    def broken(*a, **k):
        time.sleep(0.02)
        raise ZeroDivisionError("broken")
    monkeypatch.setattr("sklearn.preprocessing.StandardScaler.fit_transform", broken)
    clock = Clock()
    with pytest.raises(ModelError, match="fit failed: broken"):
        fit_model(spec(family), rows(), **IDS, fit_timer=clock)
    assert clock.kind is ZeroDivisionError and clock.seconds >= 0.015


def test_timer_is_not_started_when_the_input_is_refused():
    for bad in ({"version": 0}, {"delay": -1}, {"stream_id": ""}):
        log = []
        with pytest.raises(ModelError):
            fit_model(spec("ridge"), rows(), **{**IDS, **bad}, fit_timer=Recorder(log))
        assert log == []


def test_timer_is_optional_and_keyword_only():
    p = inspect.signature(fit_model).parameters
    assert p["fit_timer"].default is None and p["fit_timer"].kind is inspect.Parameter.KEYWORD_ONLY
    assert list(p) == ["spec", "rows", "stream_id", "delay", "version", "fit_timer"]
