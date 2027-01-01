"""Two fitted models on the same held-back rows (Phase 4 M4d; A-87, A-109).

Both are asked in one batch each, by the same routine: single and batch forecasts can differ in the last digits for the
linear families, so mixing them would compare the routines too. Runs in the parent; its time is measured, never charged.
"""
from __future__ import annotations

import math

import numpy as np

from ..streams.gate import TrainingRows
from ..utils.environment import single_thread
from .forecaster import FittedModel, ModelError, _check_rows


def split_holdout(rows: TrainingRows, h: int) -> tuple[TrainingRows, TrainingRows]:
    """(training rows, the last ``h`` rows). Both are views of read-only arrays."""
    if type(h) is not int or not 0 < h < len(rows.y):
        raise ModelError(f"cannot keep back {h!r} of {len(rows.y)} rows")
    return (TrainingRows(rows.origin_idx[:-h], rows.X[:-h], rows.y[:-h]),
            TrainingRows(rows.origin_idx[-h:], rows.X[-h:], rows.y[-h:]))


def absolute_errors(model: FittedModel, rows: TrainingRows) -> list[float]:
    """|y - forecast| for every row. The model must not have been trained on any of them."""
    _check_rows(rows)
    if rows.origin_idx[0] <= model.last_origin:
        raise ModelError(f"{model.model_version} was trained up to session {model.last_origin}; the holdout begins at "
                         f"{rows.origin_idx[0]}")
    with single_thread():
        errors = np.abs(rows.y - model._pipeline.predict(rows.X))
    if not np.isfinite(errors).all():
        raise ModelError(f"{model.model_version} gave a forecast that is not finite")
    return errors.tolist()


def mae(errors: list[float]) -> float:
    return math.fsum(errors) / len(errors)
