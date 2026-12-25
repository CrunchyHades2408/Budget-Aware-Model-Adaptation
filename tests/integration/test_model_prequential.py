"""Real models driven through LabelGate to a stored prediction table (Phase 3 M3c).

``run`` is a test driver, not a run loop: refits happen at sessions fixed by the test, and there is no policy, budget,
metric or recovery logic. Streams are small invented builds and development-seed synthetic streams.
"""
from __future__ import annotations

import dataclasses
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import budget_adaptation
from budget_adaptation.experiments.config import load_models_config
from budget_adaptation.models import ModelError, ModelSpec, fit_model
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.compare import Outcome, compare_tables
from budget_adaptation.persistence.schemas import PREDICTIONS
from budget_adaptation.streams import LabelGate, load_real_streams, synthetic_stream
from budget_adaptation.streams.predictions import prediction_table_columns
from tests.fixtures.streams import SYMBOLS, MiniBuild, small_synthetic

FAMILIES = ["linear", "ridge", "random_forest", "gradient_boosting"]
DELAYS = [0, 1, 5, 20]
VARIANTS = [T.ParquetVariant.ZSTD3, T.ParquetVariant.NONE]
REPO = Path(__file__).resolve().parents[2]
CONFIG = load_models_config()
W = 80
each_family = pytest.mark.parametrize("family", FAMILIES)


def small_build() -> MiniBuild:
    """Stage [150, 190). AAA: origins 165 and 166 not forecastable, 170 without a label."""
    b = MiniBuild(pool=120, missing_feature=(("AAA", 50), ("AAA", 165), ("AAA", 166)),
                  missing_target=(("AAA", 100), ("AAA", 170)))
    for k, s in enumerate(b.symbols):                         # returns of a realistic size, still unique
        b.y[s] = np.where(np.isnan(b.y[s]), np.nan, 0.01 * b.X[s][:, 0].clip(-3, 3) + (b.y[s] % 1000) * 1e-6 + k * 1e-3)
        b.y[s][:20] = 0.001
    return b


def synthetic():
    return synthetic_stream(small_synthetic(**{"segments.initial_pool": 120}))


@pytest.fixture(scope="module")
def build():
    return small_build()


@pytest.fixture(scope="module")
def real(build, tmp_path_factory):
    return load_real_streams(build.write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


@pytest.fixture(scope="module")
def synth():
    return synthetic()


def spec(family) -> ModelSpec:
    return ModelSpec(family, CONFIG.family_params(family), 42)


def run(stream, family, delay, refits=(), w=W) -> dict:
    """One pass: forecast, record, feedback, optional refit, advance."""
    gate, s0 = LabelGate(stream, delay, config_ref="cfg"), stream.stage_start
    fit = {"stream_id": stream.stream_id, "delay": gate.delay}
    model = fit_model(spec(family), gate.initial_training_rows(w), version=1, **fit)
    models, used, inputs = [(s0, model)], {}, {}
    while True:
        s, x = gate.clock, gate.features()
        if x is not None:
            gate.record(model.predict(x), model.model_version)
            used[s], inputs[s] = model.version, x
        gate.take_feedback()
        if s in refits:
            model = fit_model(spec(family), gate.training_rows(w), version=model.version + 1, **fit)
            models.append((s, model))
        if not gate.advance():
            break
    gate.finish()
    return {"table": prediction_table_columns(gate), "models": models, "used": used, "inputs": inputs}


# ------------------------------------------------------------------ complete passes
@pytest.mark.parametrize("delay", DELAYS)
@pytest.mark.parametrize("kind", ["real", "synthetic"])
@each_family
def test_full_pass(real, synth, family, kind, delay):
    stream = real["AAA"] if kind == "real" else synth
    s0, refits = stream.stage_start, (160, 175)
    out = run(stream, family, delay, refits)
    table, fits = out["table"], [m for _, m in out["models"]]
    assert T.validate_columns(PREDICTIONS, table) == int(stream.forecastable.sum()) == len(out["used"])
    # initial fit: initial-pool rows only, as of stage_start; every later window ends at the latest released origin
    assert (fits[0].n_rows, fits[0].last_origin) == (W, s0 - 1 - delay)
    assert [m.last_origin for m in fits[1:]] == [s - 1 - delay for s in refits]
    assert all(m.n_rows == W and (m.stream_id, m.delay) == (stream.stream_id, delay) for m in fits)
    assert [m.model_version for m in fits] == [f"{family}-v{k}" for k in (1, 2, 3)]
    assert len({m.training_sha256 for m in fits}) == 3
    # every stored forecast is the one-row forecast of the model in use, and versions switch right after a refit
    for t, version, y_hat in zip(table["origin_idx"].tolist(), table["model_version"], table["y_hat"].tolist()):
        k = 1 + sum(t > s for s in refits)
        assert version == f"{family}-v{k}" and y_hat == fits[k - 1].predict(out["inputs"][t])
    assert set(table["config_ref"]) == {"cfg"}


@each_family
def test_initial_window_of_750_at_full_synthetic_size(family):
    """The approved W and the synthetic design [990, 1735), for the tightest delay."""
    stream = synthetic_stream(small_synthetic(**{"segments.initial_pool": 960, "segments.validation": 745,
                                                 "segments.test": 1230}))
    gate = LabelGate(stream, 20)
    model = fit_model(spec(family), gate.initial_training_rows(CONFIG.training_window.size), version=1,
                      stream_id=stream.stream_id, delay=20)
    assert gate.clock == 990 and (model.n_rows, model.first_origin, model.last_origin) == (750, 220, 969)


# ------------------------------------------------------------------ refits
@each_family
def test_refit_is_first_used_at_the_next_eligible_origin(real, family):
    """A refit at 164 is followed by two origins without forecasts, so version 2 starts at 167."""
    out = run(real["AAA"], family, 1, refits=(164,))
    assert 165 not in out["used"] and 166 not in out["used"]
    assert out["used"][164] == 1 and out["used"][167] == 2
    plain = run(real["AAA"], family, 1)
    upto = lambda o: [y for t, y in zip(o["table"]["origin_idx"].tolist(), o["table"]["y_hat"].tolist()) if t <= 164]
    assert upto(out) == upto(plain)                           # including the forecast at the refit session itself


@each_family
def test_refit_while_no_forecast_is_possible(real, family):
    out = run(real["AAA"], family, 1, refits=(165,))
    assert out["models"][1][1].last_origin == 163 and out["used"][167] == 2


@each_family
def test_failed_refit_leaves_the_callers_model_as_it_was(synth, family, monkeypatch):
    """Only what M3c guarantees: an error, no new model, no version. What a run does next is M3d."""
    gate = LabelGate(synth, 0)
    ids = {"stream_id": synth.stream_id, "delay": 0}
    old = fit_model(spec(family), gate.initial_training_rows(W), version=1, **ids)
    x = gate.features()
    y_hat = old.predict(x)
    gate.record(y_hat, old.model_version)
    rows, new = gate.training_rows(W), None
    with monkeypatch.context() as m:
        m.setattr("sklearn.preprocessing.StandardScaler.fit_transform", lambda *a, **k: 1 / 0)
        with pytest.raises(ModelError, match="fit failed"):
            new = fit_model(spec(family), rows, version=2, **ids)
    assert new is None
    assert (old.model_version, old.version, old.predict(x)) == (f"{family}-v1", 1, y_hat)


# ------------------------------------------------------------------ stored table and repeatability
@pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.value)
@each_family
def test_table_round_trip_and_repeat(real, tmp_path, family, variant):
    a, b = (run(real["AAA"], family, 5, refits=(170,))["table"] for _ in range(2))
    path = T.write_table(tmp_path / "t.parquet", PREDICTIONS, a, variant=variant)
    assert path.read_bytes() == T.table_bytes(PREDICTIONS, b, variant=variant)
    r = compare_tables(PREDICTIONS, T.read_table(path, PREDICTIONS), a)
    assert (r.outcome, r.deterministic_content_identical, r.measurement_values_differ) == (
        Outcome.EQUIVALENT, True, False)
    assert T.SELECTED_PARQUET_VARIANT is None and PREDICTIONS.version == 1 and len(PREDICTIONS.columns) == 19


CHILD = """
import sys
from pathlib import Path
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.schemas import PREDICTIONS
from budget_adaptation.streams import load_real_streams
from tests.fixtures.streams import SYMBOLS
from tests.integration.test_model_prequential import FAMILIES, run, small_build, synthetic
out = Path(sys.argv[1])
streams = [load_real_streams(small_build().write(out / "build"), SYMBOLS)["AAA"], synthetic()]
for k, stream in enumerate(streams):
    for f in FAMILIES:
        r = run(stream, f, 5, refits=(170,))
        (out / f"{k}_{f}.parquet").write_bytes(T.table_bytes(PREDICTIONS, r["table"], variant=T.ParquetVariant.NONE))
        (out / f"{k}_{f}.txt").write_text(" ".join(m.training_sha256 for _, m in r["models"]))
"""


def test_separate_processes_give_identical_tables_and_fingerprints(real, synth, tmp_path):
    """Same machine and environment: byte identity (A-49), with other hash seeds, time zones and thread settings."""
    src = str(Path(budget_adaptation.__file__).resolve().parents[1])
    for name, seed, tz, threads in (("p1", "1", "UTC", "1"), ("p2", "4242", "Asia/Kolkata", "2")):
        env = {**os.environ, "PYTHONHASHSEED": seed, "TZ": tz, "OMP_NUM_THREADS": threads,
               "OPENBLAS_NUM_THREADS": threads, "PYTHONPATH": os.pathsep.join([src, str(REPO)])}
        r = subprocess.run([sys.executable, "-B", "-c", CHILD, str(tmp_path / name)], cwd=tmp_path, env=env,
                           capture_output=True, text=True, timeout=900)
        assert r.returncode == 0, r.stderr
    for k, stream in enumerate((real["AAA"], synth)):
        for f in FAMILIES:
            here = run(stream, f, 5, refits=(170,))
            files = [(tmp_path / p / f"{k}_{f}.parquet").read_bytes() for p in ("p1", "p2")]
            assert files[0] == files[1] == T.table_bytes(PREDICTIONS, here["table"], variant=T.ParquetVariant.NONE)
            prints = [(tmp_path / p / f"{k}_{f}.txt").read_text() for p in ("p1", "p2")]
            assert prints[0] == prints[1] == " ".join(m.training_sha256 for _, m in here["models"])


@each_family
def test_runs_that_differ_only_in_refits_share_the_initial_model(real, family):
    """The fairness condition later policies rely on: same stream, family, delay and seed, same first model."""
    a, b = run(real["CCC"], family, 5), run(real["CCC"], family, 5, refits=(155, 180))
    assert a["models"][0][1].training_sha256 == b["models"][0][1].training_sha256
    first = [t <= 155 for t in a["table"]["origin_idx"].tolist()]
    assert a["table"]["y_hat"][first].tobytes() == b["table"]["y_hat"][first].tobytes()


@each_family
def test_last_bit_differences_in_synthetic_inputs_stay_within_a40(synth, family):
    """What another platform may do to a synthetic stream; checked with the unchanged A-40 comparator."""
    rng = np.random.default_rng(3)

    def nudge(a):
        return np.where(np.isnan(a), a, np.nextafter(a, np.where(rng.random(a.shape) < 0.5, np.inf, -np.inf)))
    labels = type(synth._labels)(nudge(synth._labels._y), synth._labels._ok)
    other = dataclasses.replace(synth, _X=nudge(synth._X), _labels=labels)
    a, b = run(synth, family, 5, refits=(170,)), run(other, family, 5, refits=(170,))
    r = compare_tables(PREDICTIONS, a["table"], b["table"])
    assert r.outcome is Outcome.EQUIVALENT and r.measurement_values_differ, r.problems
    assert a["models"][0][1].training_sha256 != b["models"][0][1].training_sha256       # exact values: not a tolerance
