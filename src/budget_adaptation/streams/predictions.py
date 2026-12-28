"""The prediction table of one finished ``LabelGate`` (Phase 3 M3b).

``prediction_table_columns`` turns the gate's release history into the columns of ``persistence.schemas.PREDICTIONS``:
plain arrays for non-nullable columns, ``numpy.ma.MaskedArray`` with a full mask for nullable ones. It writes nothing
and chooses no compression variant; callers pass the columns to ``persistence.tables.write_table``.

``prediction_table_columns_v2`` adds the two reference forecasts of A-45 (M3g), which the runner notes at each origin in
``ReferenceRow``s. They are kept apart from the tracker because its release records are what a policy receives.

Access to the gate's internals is read-only and limited to ``_open_history`` below:

* ``_finished``: the table exists only once every label has been released;
* ``_tracker``: its complete release history (``revealed(include_unavailable=True)``), its number of forecasts and its
  pending list. What ``finish`` returned is only the part nobody had collected yet, so it is never used here;
* ``_stream``: public fields, and ``_X`` for the feature hash.

Labels come only from the release records. The stream's private label store is never read.
"""
from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from ..feedback.tracker import REVEALED, UNAVAILABLE, Feedback
from .data import VALIDATION, StreamData
from .gate import FEATURE_SET, MISSING_LABEL, WITHHELD_FINAL_TEST, LabelGate

ZERO_FORECAST = 0.0


@dataclass(frozen=True)
class ReferenceRow:
    """The reference forecasts of one origin, noted when the model forecast is made (A-45). Never shown to a policy."""
    origin_idx: int
    model_version: str                                      # the model that made the forecast at this origin
    train_mean: float                                       # its ``train_mean``
    zero: float = ZERO_FORECAST


class PredictionTableError(RuntimeError):
    """The gate is not finished, or its records contradict each other or the stream."""


def _open_history(gate: LabelGate) -> tuple[StreamData, np.ndarray, list[Feedback]]:
    """(stream, its feature matrix, every released forecast). The only place that touches the gate's internals."""
    if not gate._finished:
        raise PredictionTableError("the prediction table is available only after finish()")
    tracker, stream = gate._tracker, gate._stream
    history = tracker.revealed(include_unavailable=True)
    if tracker.pending() or len(history) != len(tracker):
        raise PredictionTableError(f"{len(tracker)} forecasts but {len(history)} released, "
                                   f"{len(tracker.pending())} pending")
    return stream, stream._X, history


def _check(gate: LabelGate, stream: StreamData, fb: Feedback) -> None:
    """One forecast and its release must agree with each other, the stream and the timing rule."""
    r, t = fb.record, fb.record.origin_idx
    dates, last = stream.session_dates, stream.stage_end - 1
    reason = gate.unavailable_reason(fb)
    rules = {
        "prediction_id": r.stream_id == stream.stream_id and r.prediction_id == f"{stream.stream_id}:{t}",
        "partition": stream.partitions[t] == VALIDATION,
        "target": r.target_idx == t + 1,
        "timing": r.delay == gate.delay and r.reveal_idx == t + 1 + gate.delay == fb.revealed_at_idx,
        "features_ref": r.features_ref == f"{FEATURE_SET}@{t}",
        "dates": (r.origin_label, r.target_label) == (
            (None, None) if dates is None else (dates[t].isoformat(), dates[t + 1].isoformat() if t < last else None)),
    }
    if fb.label_status == REVEALED:
        rules["label"] = (t < last and reason is None and type(fb.y_true) is float
                          and fb.error == fb.y_true - r.y_hat)
    else:
        rules["label"] = (fb.label_status == UNAVAILABLE and fb.y_true is None and fb.error is None
                          and reason == (WITHHELD_FINAL_TEST if t == last else MISSING_LABEL))
    broken = [name for name, ok in rules.items() if not ok]
    if broken:
        raise PredictionTableError(f"forecast {r.prediction_id!r} is inconsistent: {', '.join(broken)}")


def _plain(values: list, dtype) -> np.ndarray:
    out = np.empty(len(values), dtype=dtype)
    out[:] = values
    return out


def _nullable(values: list, dtype, placeholder) -> np.ma.MaskedArray:
    """``None`` becomes a masked entry. The mask is always a full boolean array."""
    mask = np.array([v is None for v in values], dtype=bool)
    return np.ma.MaskedArray(_plain([placeholder if v is None else v for v in values], dtype), mask=mask)


def prediction_table_columns(gate: LabelGate) -> dict[str, np.ndarray | np.ma.MaskedArray]:
    """Columns of ``PREDICTIONS`` for a finished gate, one row per forecast in origin order."""
    stream, X, history = _open_history(gate)
    rows = sorted(history, key=lambda fb: fb.record.origin_idx)
    if [fb.record.origin_idx for fb in rows] != np.flatnonzero(stream.forecastable).tolist():
        raise PredictionTableError("the forecasts do not cover exactly the forecastable origins, once each")
    for fb in rows:
        _check(gate, stream, fb)
    rec = [fb.record for fb in rows]
    day, epoch = np.dtype("datetime64[D]"), np.datetime64("1970-01-01", "D")

    def date(label: str | None):
        return None if label is None else np.datetime64(label, "D")

    return {
        "prediction_id": _plain([r.prediction_id for r in rec], object),
        "stream_id": _plain([r.stream_id for r in rec], object),
        "origin_idx": _plain([r.origin_idx for r in rec], np.int64),
        "origin_date": _nullable([date(r.origin_label) for r in rec], day, epoch),
        "target_idx": _plain([r.target_idx for r in rec], np.int64),
        "target_date": _nullable([date(r.target_label) for r in rec], day, epoch),
        "partition": _plain([stream.partitions[r.origin_idx] for r in rec], object),
        "delay": _plain([r.delay for r in rec], np.int64),
        "reveal_idx": _plain([r.reveal_idx for r in rec], np.int64),
        "model_version": _plain([r.model_version for r in rec], object),
        "features_ref": _plain([r.features_ref for r in rec], object),
        "config_ref": _nullable([r.config_ref for r in rec], object, ""),
        "y_hat": _plain([r.y_hat for r in rec], np.float64),
        "label_status": _plain([fb.label_status for fb in rows], object),
        "unavailable_reason": _nullable([gate.unavailable_reason(fb) for fb in rows], object, ""),
        "y_true": _nullable([fb.y_true for fb in rows], np.float64, 0.0),
        "error": _nullable([fb.error for fb in rows], np.float64, 0.0),
        "revealed_at_idx": _plain([fb.revealed_at_idx for fb in rows], np.int64),
        "features_sha256": _plain([hashlib.sha256(X[r.origin_idx].astype("<f8").tobytes()).hexdigest() for r in rec],
                                  object),
    }


def prediction_table_columns_v2(gate: LabelGate, references: Sequence[ReferenceRow]
                                ) -> dict[str, np.ndarray | np.ma.MaskedArray]:
    """Columns of ``PREDICTIONS_V2``: version 1 and its checks, then the reference forecasts, one entry per row."""
    out = prediction_table_columns(gate)
    if [(r.origin_idx, r.model_version) for r in references] != list(zip(out["origin_idx"].tolist(),
                                                                         out["model_version"])):
        raise PredictionTableError("the reference forecasts do not match the model forecasts in origin and version")
    means: dict[str, float] = {}
    for r in references:
        if type(r.zero) is not float or r.zero != 0.0 or math.copysign(1.0, r.zero) < 0:
            raise PredictionTableError(f"origin {r.origin_idx}: the zero forecast is {r.zero!r}, not 0.0")
        if type(r.train_mean) is not float or not math.isfinite(r.train_mean):
            raise PredictionTableError(f"origin {r.origin_idx}: the training mean is not finite: {r.train_mean!r}")
        if means.setdefault(r.model_version, r.train_mean) != r.train_mean:
            raise PredictionTableError(f"origin {r.origin_idx}: the training-window mean of {r.model_version} changed")
    out["y_hat_zero"] = _plain([r.zero for r in references], np.float64)
    out["y_hat_train_mean"] = _plain([r.train_mean for r in references], np.float64)
    return out
