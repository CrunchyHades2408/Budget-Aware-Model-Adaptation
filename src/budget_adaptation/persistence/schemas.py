"""Schemas of the Phase 3 run tables, as ``TableSchema`` definitions (A-47, A-57; EXPERIMENTAL_PROTOCOL §2, §8).

``PREDICTIONS`` is the prediction store of one finished run: one row per forecast, in origin order, holding the
forecast and its outcome.

* Nulls: the two dates are null for synthetic streams, ``target_date`` also where the target belongs to the final
  test; ``config_ref`` where none was given; ``y_true`` and ``error`` where the label is unavailable;
  ``unavailable_reason`` where it was revealed.
* ``features_ref`` is the logical identity of the feature row. ``features_sha256`` is the hash of its exact values. It
  is a provenance column because synthetic features may differ in their last bits across platforms (A-40): a
  difference is reported by the comparator and never decides equivalence.

``TableSchema`` checks types and nulls per column. Rules between columns are checked where the table is built
(``streams.predictions``). Reference forecasts (P-14) are not part of version 1.
"""
from __future__ import annotations

from .tables import ColumnClass, ColumnSpec, ColumnType, TableKind, TableSchema

_DET, _PROV = ColumnClass.DETERMINISTIC, ColumnClass.PROVENANCE
_INT, _FLOAT, _STR, _DATE = ColumnType.INT64, ColumnType.FLOAT64, ColumnType.STRING, ColumnType.DATE32

PREDICTIONS = TableSchema("predictions", 1, TableKind.MEASUREMENT, (
    ColumnSpec("prediction_id", _STR, False, _DET),             # <stream_id>:<origin_idx>
    ColumnSpec("stream_id", _STR, False, _DET),
    ColumnSpec("origin_idx", _INT, False, _DET),
    ColumnSpec("origin_date", _DATE, True, _DET),
    ColumnSpec("target_idx", _INT, False, _DET),                # origin_idx + 1
    ColumnSpec("target_date", _DATE, True, _DET),
    ColumnSpec("partition", _STR, False, _DET),                 # of the origin
    ColumnSpec("delay", _INT, False, _DET),
    ColumnSpec("reveal_idx", _INT, False, _DET),                # target_idx + delay
    ColumnSpec("model_version", _STR, False, _DET),
    ColumnSpec("features_ref", _STR, False, _DET),
    ColumnSpec("config_ref", _STR, True, _DET),
    ColumnSpec("y_hat", _FLOAT, False, _DET),
    ColumnSpec("label_status", _STR, False, _DET),              # revealed | unavailable
    ColumnSpec("unavailable_reason", _STR, True, _DET),         # MISSING_LABEL | WITHHELD_FINAL_TEST
    ColumnSpec("y_true", _FLOAT, True, _DET),
    ColumnSpec("error", _FLOAT, True, _DET),                    # y_true - y_hat
    ColumnSpec("revealed_at_idx", _INT, False, _DET),
    ColumnSpec("features_sha256", _STR, False, _PROV),
))
