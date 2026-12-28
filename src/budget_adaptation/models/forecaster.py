"""Fit and use one forecasting model (Phase 3 M3c; A-44, A-48, A-53, A-86).

Every family is ``Pipeline([("scale", StandardScaler()), ("model", estimator)])``, fitted on exactly the rows it is
given, so the scaler never sees anything outside the training window.

* **Input.** ``fit_model`` takes the ``TrainingRows`` handed out by ``LabelGate``; ``predict`` takes one feature row.
  This module never sees a gate, a stream or a label store, and a fitted model keeps no training rows.
* **Parameters** come from the caller (``configs/models.yaml``). A family needs exactly its approved parameter names;
  there are no defaults here. The seed goes to the two stochastic families, the same one for every fit of a run.
* **Versions.** ``model_version`` is ``<family>-v<version>``. The caller passes 1 for the first fit and the current
  version + 1 for a refit. A failed fit raises ``ModelError`` and returns no model, so no version is assigned. What to
  do then (for example keep the old model) is the caller's decision, not made here.
* **Training-window mean (M3g, A-45).** ``train_mean`` is ``math.fsum(y) / n`` over the same rows, taken before the fit.
  It is a reference value for evaluation: it does not enter the pipeline, the fingerprint or any forecast of the model.
* **One row per prediction.** Batch and one-row predictions of the linear families can differ in the last bits.

Training fingerprint (``training_sha256``), SHA-256 over these bytes in this order:

1. the length of the header as an 8-byte little-endian unsigned integer;
2. the header: canonical JSON (keys sorted, separators ``,`` and ``:``, ASCII, no NaN or infinity) with the fingerprint
   schema, the feature set, stream, delay, family, every parameter of the estimator and the scaler (library defaults
   included), the seed, the scikit-learn version, and the name, dtype and shape of each array;
3. the ordered origin indices as ``<i8``, X as ``<f8`` in row order and y as ``<f8``: exact values, not rounded.

The model version is not part of it: a refit on the same rows has the same fingerprint.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from types import MappingProxyType

import numpy as np
import sklearn
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ..features.core import FEATURES
from ..streams.gate import FEATURE_SET, TrainingRows
from ..utils.environment import single_thread

FINGERPRINT_SCHEMA = "bama.training_fingerprint/1"
_MAX_SEED = 2**32 - 1                                       # largest random_state scikit-learn accepts

# family -> (estimator, approved parameter names, receives the seed)
_FAMILIES = {
    "linear": (LinearRegression, ("fit_intercept",), False),
    "ridge": (Ridge, ("alpha",), False),
    "random_forest": (RandomForestRegressor, ("n_estimators", "max_depth", "min_samples_leaf", "max_features",
                                              "bootstrap", "n_jobs"), True),
    "gradient_boosting": (GradientBoostingRegressor, ("n_estimators", "learning_rate", "max_depth", "subsample",
                                                      "min_samples_leaf"), True),
}
FAMILIES = tuple(_FAMILIES)


class ModelError(ValueError):
    """Invalid specification or input, a failed fit, or a forecast that is not a finite number."""


def _require_int(name: str, value: object, low: int, high: int | None = None) -> None:
    if type(value) is not int or value < low or (high is not None and value > high):
        raise ModelError(f"{name} must be an int >= {low}" + (f" and <= {high}" if high else "") + f", got {value!r}")


@dataclass(frozen=True)
class ModelSpec:
    """What stays fixed for every fit of a run: family, parameters and seed."""
    family: str
    params: Mapping[str, object]
    seed: int

    def __post_init__(self) -> None:
        if self.family not in _FAMILIES:
            raise ModelError(f"unknown family {self.family!r}, expected one of {list(FAMILIES)}")
        names = _FAMILIES[self.family][1]
        if not isinstance(self.params, Mapping) or set(self.params) != set(names):
            raise ModelError(f"{self.family} needs exactly the parameters {list(names)}, got {self.params!r}")
        for name, value in self.params.items():
            if value is not None and type(value) not in (bool, int, float):
                raise ModelError(f"parameter {name} must be a plain bool, int, float or None, got {value!r}")
        _require_int("seed", self.seed, 0, _MAX_SEED)
        object.__setattr__(self, "params", MappingProxyType(dict(self.params)))


def make_pipeline(spec: ModelSpec) -> Pipeline:
    """A new, unfitted pipeline."""
    estimator, _, seeded = _FAMILIES[spec.family]
    seed = {"random_state": spec.seed} if seeded else {}
    return Pipeline([("scale", StandardScaler()), ("model", estimator(**spec.params, **seed))])


@dataclass(frozen=True, eq=False)
class FittedModel:
    """One fitted model and the record of what it was trained on. Created by ``fit_model``."""
    spec: ModelSpec
    stream_id: str
    delay: int
    version: int
    n_rows: int
    first_origin: int
    last_origin: int
    training_sha256: str
    train_mean: float                                       # mean target of the training rows (A-45); evaluation only
    _pipeline: Pipeline = field(repr=False)

    @property
    def model_version(self) -> str:
        return f"{self.spec.family}-v{self.version}"

    def predict(self, x: np.ndarray) -> float:
        """The forecast for one row of the 18 features."""
        if not isinstance(x, np.ndarray) or x.dtype != np.float64 or x.shape != (len(FEATURES),):
            raise ModelError(f"predict needs one float64 row of {len(FEATURES)} features")
        if not np.isfinite(x).all():
            raise ModelError("predict needs finite features")
        y_hat = float(self._pipeline.predict(x.reshape(1, -1))[0])
        if not math.isfinite(y_hat):
            raise ModelError(f"{self.model_version} gave a forecast that is not finite: {y_hat}")
        return y_hat


def _check_rows(rows: TrainingRows) -> None:
    if not isinstance(rows, TrainingRows):
        raise ModelError(f"rows must be TrainingRows from LabelGate, got {type(rows).__name__}")
    n = len(rows.origin_idx)
    for name, a, dtype, shape in (("origin_idx", rows.origin_idx, np.int64, (n,)),
                                  ("X", rows.X, np.float64, (n, len(FEATURES))), ("y", rows.y, np.float64, (n,))):
        if a.dtype != dtype or a.shape != shape:
            raise ModelError(f"{name}: expected {np.dtype(dtype)} {shape}, got {a.dtype} {a.shape}")
    if n < 1:
        raise ModelError("no training rows")
    if (np.diff(rows.origin_idx) <= 0).any():
        raise ModelError("training origins must be strictly increasing")
    if not (np.isfinite(rows.X).all() and np.isfinite(rows.y).all()):
        raise ModelError("training rows must be finite")


def _train_mean(y: np.ndarray) -> float:
    """Mean of the checked training targets, summed exactly. Never replaced by another value."""
    try:
        return math.fsum(y.tolist()) / len(y)
    except OverflowError as e:
        raise ModelError("the mean of the training targets is not finite") from e


def _fingerprint(spec: ModelSpec, pipeline: Pipeline, rows: TrainingRows, stream_id: str, delay: int) -> str:
    """See the module docstring. ``pipeline`` is the unfitted pipeline, read for its complete parameters."""
    arrays = [("origin_idx", rows.origin_idx, "<i8"), ("X", rows.X, "<f8"), ("y", rows.y, "<f8")]
    header = json.dumps({
        "schema": FINGERPRINT_SCHEMA, "feature_set": FEATURE_SET, "stream_id": stream_id, "delay": delay,
        "family": spec.family, "params": pipeline.named_steps["model"].get_params(),
        "scaler": pipeline.named_steps["scale"].get_params(), "seed": spec.seed,
        "sklearn_version": sklearn.__version__,
        "arrays": [{"name": name, "dtype": dtype, "shape": list(a.shape)} for name, a, dtype in arrays],
    }, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
    digest = hashlib.sha256(len(header).to_bytes(8, "little") + header)
    for _, a, dtype in arrays:
        digest.update(a.astype(dtype).tobytes(order="C"))
    return digest.hexdigest()


def fit_model(spec: ModelSpec, rows: TrainingRows, *, stream_id: str, delay: int, version: int,
              fit_timer: AbstractContextManager | None = None) -> FittedModel:
    """Fit a new pipeline on exactly ``rows``. Raises ``ModelError`` and returns nothing if the fit fails.

    ``fit_timer`` is entered immediately around ``Pipeline.fit`` and nothing else (the ``pipeline_fit`` interval)."""
    _require_int("version", version, 1)
    _require_int("delay", delay, 0)
    if not isinstance(stream_id, str) or not stream_id:
        raise ModelError("stream_id must be a non-empty string")
    _check_rows(rows)
    pipeline = make_pipeline(spec)
    fingerprint, train_mean = _fingerprint(spec, pipeline, rows, stream_id, delay), _train_mean(rows.y)
    try:
        with single_thread(), nullcontext() if fit_timer is None else fit_timer:
            pipeline.fit(rows.X, rows.y)
    except Exception as e:
        raise ModelError(f"the {spec.family} fit failed: {e}") from e
    return FittedModel(spec=spec, stream_id=stream_id, delay=delay, version=version, n_rows=len(rows.y),
                       first_origin=int(rows.origin_idx[0]), last_origin=int(rows.origin_idx[-1]),
                       training_sha256=fingerprint, train_mean=train_mean, _pipeline=pipeline)
