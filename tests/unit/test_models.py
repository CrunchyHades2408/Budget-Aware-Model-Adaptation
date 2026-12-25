"""The four forecasting models: approved pipelines, seeds, refits, fingerprint and refused input (Phase 3 M3c)."""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import struct
import subprocess
import sys

import numpy as np
import pytest
import sklearn
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from budget_adaptation.experiments import config as xcfg
from budget_adaptation.models import FAMILIES, FittedModel, ModelError, ModelSpec, fit_model, make_pipeline
from budget_adaptation.streams import TrainingRows

CONFIG = xcfg.load_models_config()
SEEDED = ("random_forest", "gradient_boosting")
ESTIMATORS = {"linear": LinearRegression, "ridge": Ridge, "random_forest": RandomForestRegressor,
              "gradient_boosting": GradientBoostingRegressor}
APPROVED = {                                                  # A-44, written out independently of the YAML file
    "linear": {"fit_intercept": True}, "ridge": {"alpha": 1.0},
    "random_forest": {"n_estimators": 300, "max_depth": None, "min_samples_leaf": 20, "max_features": 0.33,
                      "bootstrap": True, "n_jobs": 1},
    "gradient_boosting": {"n_estimators": 200, "learning_rate": 0.05, "max_depth": 3, "subsample": 0.8,
                          "min_samples_leaf": 20}}
LIBRARY = {                                                   # every other scikit-learn 1.10.0 setting
    "linear": {"copy_X": True, "n_jobs": None, "positive": False, "tol": 1e-06},
    "ridge": {"copy_X": True, "fit_intercept": True, "max_iter": None, "positive": False, "random_state": None,
              "solver": "auto", "tol": 0.0001},
    "random_forest": {"categorical_features": None, "ccp_alpha": 0.0, "criterion": "squared_error",
                      "max_leaf_nodes": None, "max_samples": None, "min_impurity_decrease": 0.0,
                      "min_samples_split": 2, "min_weight_fraction_leaf": 0.0, "monotonic_cst": None,
                      "oob_score": False, "random_state": 42, "verbose": 0, "warm_start": False},
    "gradient_boosting": {"alpha": 0.9, "ccp_alpha": 0.0, "criterion": "deprecated", "init": None,
                          "loss": "squared_error", "max_features": None, "max_leaf_nodes": None,
                          "min_impurity_decrease": 0.0, "min_samples_split": 2, "min_weight_fraction_leaf": 0.0,
                          "n_iter_no_change": None, "random_state": 42, "tol": 0.0001, "validation_fraction": 0.1,
                          "verbose": 0, "warm_start": False}}
each_family = pytest.mark.parametrize("family", ["linear", "ridge", "random_forest", "gradient_boosting"])


def spec(family, seed=42, **over) -> ModelSpec:
    return ModelSpec(family, {**CONFIG.family_params(family), **over}, seed)


def make_rows(n=120, seed=5) -> TrainingRows:
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 18)) * 0.01 + 0.002
    y = 0.3 * X[:, 0] - 0.2 * X[:, 7] + rng.normal(size=n) * 0.005
    rows = TrainingRows(origin_idx=np.arange(100, 100 + n, dtype=np.int64), X=X, y=y)
    for a in (rows.origin_idx, rows.X, rows.y):
        a.flags.writeable = False
    return rows


def fit(family, rows=None, version=1, stream_id="real_AAA", delay=5, **kw) -> FittedModel:
    return fit_model(spec(family, **kw), rows or make_rows(), stream_id=stream_id, delay=delay, version=version)


TEST_ROWS = np.random.default_rng(9).normal(size=(25, 18)) * 0.01


def forecasts(model) -> list[float]:
    return [model.predict(x) for x in TEST_ROWS]


# ------------------------------------------------------------------ approved configuration
@each_family
def test_pipeline_is_the_approved_one(family):
    p = make_pipeline(spec(family))
    assert type(p) is Pipeline and [n for n, _ in p.steps] == ["scale", "model"]
    assert type(p["scale"]) is StandardScaler and type(p["model"]) is ESTIMATORS[family]
    assert p["scale"].get_params() == {"copy": True, "with_mean": True, "with_std": True}
    got = p["model"].get_params()
    assert {k: got[k] for k in APPROVED[family]} == APPROVED[family] == CONFIG.family_params(family)


@each_family
def test_every_other_library_setting_is_pinned(family):
    """A changed scikit-learn default would otherwise change the models silently."""
    got = make_pipeline(spec(family))["model"].get_params()
    assert {k: v for k, v in got.items() if k not in APPROVED[family]} == LIBRARY[family]


def test_families_and_configuration_agree():
    assert FAMILIES == tuple(xcfg.FAMILIES) == tuple(APPROVED)
    assert set(SEEDED) == set(xcfg.STOCHASTIC_FAMILIES) and CONFIG.training_window.size == 750
    assert xcfg.load_phase3_config().pilot.model_seeds.model_dump() == {"real": 42, "synthetic": 42}


# ------------------------------------------------------------------ fitting
@each_family
def test_model_equals_a_directly_fitted_pipeline(family):
    rows, seed = make_rows(), ({"random_state": 42} if family in SEEDED else {})
    direct = Pipeline([("s", StandardScaler()), ("m", ESTIMATORS[family](**APPROVED[family], **seed))])
    direct.fit(rows.X, rows.y)
    model = fit(family, rows)
    assert all(type(v) is float for v in forecasts(model))
    assert forecasts(model) == [float(direct.predict(x[None, :])[0]) for x in TEST_ROWS]


@each_family
def test_refit_on_the_same_rows_is_identical(family):
    a, b = fit(family), fit(family, version=2)
    assert forecasts(a) == forecasts(b) and a.training_sha256 == b.training_sha256
    assert (a.model_version, b.model_version) == (f"{family}-v1", f"{family}-v2")


@each_family
def test_only_the_stochastic_families_depend_on_the_seed(family):
    assert (forecasts(fit(family)) != forecasts(fit(family, seed=43))) == (family in SEEDED)


@each_family
def test_global_random_state_is_neither_used_nor_changed(family):
    np.random.seed(1)
    before = np.random.get_state()[1].tolist()
    a = forecasts(fit(family))
    assert np.random.get_state()[1].tolist() == before
    np.random.seed(2)
    assert forecasts(fit(family)) == a


def test_linear_matches_independent_least_squares():
    rows = make_rows()
    coef, *_ = np.linalg.lstsq(np.c_[np.ones(len(rows.y)), rows.X], rows.y, rcond=None)
    np.testing.assert_allclose(forecasts(fit("linear", rows)), coef[0] + TEST_ROWS @ coef[1:], rtol=1e-9, atol=1e-14)


def test_ridge_matches_the_closed_form_on_scaled_features():
    rows = make_rows()
    mean, sd = rows.X.mean(axis=0), rows.X.std(axis=0)
    Z = (rows.X - mean) / sd
    coef = np.linalg.solve(Z.T @ Z + 1.0 * np.eye(18), Z.T @ (rows.y - rows.y.mean()))
    want = rows.y.mean() + (TEST_ROWS - mean) / sd @ coef
    np.testing.assert_allclose(forecasts(fit("ridge", rows)), want, rtol=1e-9, atol=1e-14)


@each_family
def test_scaler_is_fitted_on_exactly_the_rows(family):
    for rows in (make_rows(), make_rows(n=90, seed=6)):
        scaler = fit(family, rows)._pipeline["scale"]
        assert scaler.n_samples_seen_ == len(rows.y)
        np.testing.assert_allclose(scaler.mean_, rows.X.mean(axis=0), rtol=1e-12)
        np.testing.assert_allclose(scaler.scale_, rows.X.std(axis=0), rtol=1e-12)


@each_family
def test_constant_feature(family):
    rows = make_rows()
    X = rows.X.copy()
    X[:, 4] = 0.001
    model = fit(family, dataclasses.replace(rows, X=X))
    assert np.isfinite(forecasts(model)).all()


@each_family
def test_rows_are_not_changed_and_not_kept(family):
    rows = make_rows()
    before = [a.tobytes() for a in (rows.origin_idx, rows.X, rows.y)]
    model = fit(family, rows)
    assert [a.tobytes() for a in (rows.origin_idx, rows.X, rows.y)] == before
    assert (model.n_rows, model.first_origin, model.last_origin) == (120, 100, 219)
    held = [v for v in [*vars(model).values(), *vars(model._pipeline["model"]).values()] if isinstance(v, np.ndarray)]
    assert not any(np.shares_memory(v, a) for v in held for a in (rows.X, rows.y))
    assert not any(isinstance(v, TrainingRows) for v in vars(model).values())


def test_fitted_model_and_spec_are_read_only():
    model, s = fit("ridge"), spec("ridge")
    with pytest.raises(dataclasses.FrozenInstanceError):
        model.version = 2
    with pytest.raises(TypeError):
        s.params["alpha"] = 2.0
    source = {"alpha": 1.0}
    held = ModelSpec("ridge", source, 42)
    source["alpha"] = 9.0
    assert held.params["alpha"] == 1.0


# ------------------------------------------------------------------ versions and failed fits
@pytest.mark.parametrize("version", [0, -1, True, 1.0, "1", None])
def test_invalid_version(version):
    with pytest.raises(ModelError, match="version"):
        fit("ridge", version=version)


@each_family
def test_failed_fit_raises_and_returns_no_model(family, monkeypatch):
    """No new model and no version; the model the caller already holds is untouched. Recovery is not M3c's job."""
    old = fit(family)
    before = (forecasts(old), old.model_version, old.training_sha256)
    result = None

    def fail(*a, **k):
        raise FloatingPointError("deliberate failure")
    with monkeypatch.context() as m:
        m.setattr(ESTIMATORS[family], "fit", fail)
        with pytest.raises(ModelError, match="fit failed: deliberate failure"):
            result = fit(family, make_rows(seed=8), version=2)
    assert result is None
    assert (forecasts(old), old.model_version, old.training_sha256) == before
    assert fit(family, make_rows(seed=8), version=2).model_version == f"{family}-v2"      # the number was not used up


def test_invalid_parameter_value_fails_the_fit():
    with pytest.raises(ModelError, match="fit failed"):
        fit("ridge", alpha=-1.0)


# ------------------------------------------------------------------ refused input
@pytest.mark.parametrize("family, params, seed", [
    ("lasso", {"alpha": 1.0}, 42), ("ridge", {}, 42), ("ridge", {"alpha": 1.0, "fit_intercept": False}, 42),
    ("ridge", {"alpha": np.float64(1.0)}, 42), ("ridge", None, 42), ("ridge", {"alpha": 1.0}, None),
    ("ridge", {"alpha": 1.0}, -1), ("ridge", {"alpha": 1.0}, True), ("ridge", {"alpha": 1.0}, 2**32),
], ids=["family", "missing", "extra", "numpy-value", "no-params", "no-seed", "negative", "bool", "too-large"])
def test_invalid_spec(family, params, seed):
    with pytest.raises(ModelError):
        ModelSpec(family, params, seed)


@pytest.mark.parametrize("change", [
    lambda r: dict(origin_idx=r.origin_idx[:0], X=r.X[:0], y=r.y[:0]), lambda r: dict(X=r.X[:, :17]),
    lambda r: dict(X=r.X.astype(np.float32)), lambda r: dict(y=r.y[:-1]),
    lambda r: dict(origin_idx=r.origin_idx[::-1]), lambda r: dict(origin_idx=np.full(120, 7, dtype=np.int64)),
    lambda r: dict(X=np.where(r.X == r.X[3, 3], np.nan, r.X)), lambda r: dict(y=np.where(r.y == r.y[3], np.inf, r.y)),
], ids=["empty", "17-features", "float32", "length", "descending", "duplicates", "nan", "infinity"])
def test_invalid_rows(change):
    rows = make_rows()
    with pytest.raises(ModelError):
        fit("ridge", dataclasses.replace(rows, **change(rows)))


def test_rows_must_come_from_the_gate_type():
    rows = make_rows()
    with pytest.raises(ModelError, match="TrainingRows"):
        fit_model(spec("ridge"), (rows.X, rows.y), stream_id="s", delay=0, version=1)


@pytest.mark.parametrize("x", [
    TEST_ROWS[:1], TEST_ROWS[0, :17], np.zeros(19), np.r_[TEST_ROWS[0, :17], np.nan], np.r_[TEST_ROWS[0, :17], np.inf],
    TEST_ROWS[0].astype(np.float32), TEST_ROWS[0].tolist(),
], ids=["2d", "17", "19", "nan", "infinity", "float32", "list"])
def test_invalid_prediction_input(x):
    with pytest.raises(ModelError, match="predict needs"):
        fit("ridge").predict(x)


def test_forecast_that_is_not_finite_is_refused():
    model = fit("linear")
    broken = copy.deepcopy(model._pipeline)
    broken["model"].coef_ = np.full(18, 1e308)
    with pytest.raises(ModelError, match="not finite"), np.errstate(all="ignore"):
        dataclasses.replace(model, _pipeline=broken).predict(np.full(18, 1.0))


# ------------------------------------------------------------------ training fingerprint
def _bump(a, i):
    out = a.copy()
    out[i] = np.nextafter(out[i], np.inf)
    return out


@pytest.mark.parametrize("what", ["stream", "delay", "origins", "x-last-bit", "y-last-bit", "parameter", "seed",
                                  "sklearn", "feature-set", "library-default"])
@pytest.mark.parametrize("family", ["ridge", "random_forest"])
def test_fingerprint_sees_every_input(family, what, monkeypatch):
    rows = make_rows()
    base = fit(family, rows).training_sha256
    if what == "stream":
        other = fit(family, rows, stream_id="real_BBB")
    elif what == "delay":
        other = fit(family, rows, delay=1)
    elif what == "origins":
        idx = rows.origin_idx.copy()
        idx[0] -= 1
        other = fit(family, dataclasses.replace(rows, origin_idx=idx))
    elif what == "x-last-bit":
        other = fit(family, dataclasses.replace(rows, X=_bump(rows.X, (60, 17))))
    elif what == "y-last-bit":
        other = fit(family, dataclasses.replace(rows, y=_bump(rows.y, 60)))
    elif what == "parameter":
        other = fit(family, rows, **({"alpha": 2.0} if family == "ridge" else {"min_samples_leaf": 21}))
    elif what == "seed":
        other = fit(family, rows, seed=43)
    elif what == "sklearn":
        monkeypatch.setattr(sklearn, "__version__", "9.9.9")
        other = fit(family, rows)
    elif what == "feature-set":
        monkeypatch.setattr("budget_adaptation.models.forecaster.FEATURE_SET", "core18_v2")
        other = fit(family, rows)
    else:
        full = ESTIMATORS[family].get_params
        monkeypatch.setattr(ESTIMATORS[family], "get_params", lambda self, deep=True: {**full(self, deep), "new": 1})
        other = fit(family, rows)
    assert other.training_sha256 != base


@each_family
def test_fingerprint_follows_the_documented_bytes(family):
    """Rebuilt here from the specification alone."""
    rows = make_rows()
    header = {"schema": "bama.training_fingerprint/1", "feature_set": "core18_v1", "stream_id": "real_AAA", "delay": 5,
              "family": family, "params": {**APPROVED[family], **LIBRARY[family]},
              "scaler": {"copy": True, "with_mean": True, "with_std": True}, "seed": 42, "sklearn_version": "1.10.0",
              "arrays": [{"name": "origin_idx", "dtype": "<i8", "shape": [120]},
                         {"name": "X", "dtype": "<f8", "shape": [120, 18]},
                         {"name": "y", "dtype": "<f8", "shape": [120]}]}
    text = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("ascii")
    data = (struct.pack("<Q", len(text)) + text + struct.pack("<120q", *rows.origin_idx.tolist())
            + struct.pack("<2160d", *rows.X.ravel().tolist()) + struct.pack("<120d", *rows.y.tolist()))
    assert fit(family, rows).training_sha256 == hashlib.sha256(data).hexdigest()


def test_fingerprint_ignores_memory_layout_and_parameter_order():
    rows, p = make_rows(), APPROVED["random_forest"]
    base = fit("random_forest", rows).training_sha256
    assert fit("random_forest", dataclasses.replace(rows, X=np.asfortranarray(rows.X))).training_sha256 == base
    turned = ModelSpec("random_forest", dict(reversed(p.items())), 42)
    assert fit_model(turned, rows, stream_id="real_AAA", delay=5, version=3).training_sha256 == base


# ------------------------------------------------------------------ boundaries of the module
def test_models_load_neither_experiments_nor_persistence():
    code = ("import sys, budget_adaptation.models; print([m for m in sys.modules if m.startswith(("
            "'budget_adaptation.experiments', 'budget_adaptation.persistence', 'river'))])")
    r = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=600)
    assert (r.returncode, r.stdout.strip()) == (0, "[]"), r.stderr
