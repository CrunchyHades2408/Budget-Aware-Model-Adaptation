"""The decision table of one finished run (Phase 3 M3d).

``decision_table_columns`` turns the rows the runner wrote during the run into the columns of
``persistence.schemas.DECISIONS``. It is called after ``finish`` and checks every row against the approved vocabulary,
its neighbours, the stream and the finished prediction table. It writes nothing and chooses no compression variant.
"""
from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from ..feedback.tracker import REVEALED
from ..policies.base import REASON_CODES, RETRAIN, Diagnostics
from ..streams.data import StreamData
from ..streams.predictions import _nullable, _plain


class DecisionLogError(RuntimeError):
    """The rows contradict each other, the stream or the prediction table."""


@dataclass(frozen=True)
class DecisionRow:
    """What the runner notes at one session."""
    origin_idx: int
    forecast_made: bool
    model_version_before: str
    n_revealed: int
    n_unavailable: int
    decision: str
    reason_code: str
    fit_attempted: bool
    model_version_after: str
    policy_us: float


def _check_row(r: DecisionRow, forecastable: bool, versions: dict[int, str], released: Counter) -> None:
    rules = {
        "forecast_made": r.forecast_made is forecastable is (r.origin_idx in versions),
        "model_version_before": versions.get(r.origin_idx, r.model_version_before) == r.model_version_before,
        "feedback counts": (r.n_revealed, r.n_unavailable) == (released[r.origin_idx, True],
                                                               released[r.origin_idx, False]),
        "reason_code": r.reason_code in REASON_CODES and REASON_CODES[r.reason_code] == r.decision,
        "fit_attempted": r.fit_attempted is (r.decision == RETRAIN or r.reason_code == "R_FIT_FAILED"),
        "model_version_after": (r.model_version_after != r.model_version_before) is (r.decision == RETRAIN),
        "policy_us": type(r.policy_us) is float and math.isfinite(r.policy_us) and r.policy_us >= 0,
    }
    broken = [name for name, ok in rules.items() if not ok]
    if broken:
        raise DecisionLogError(f"decision at session {r.origin_idx} is inconsistent: {', '.join(broken)}")


def decision_table_columns(stream: StreamData, rows: Sequence[DecisionRow], predictions: dict, *, delay: int,
                           policy: str, config_ref: str | None,
                           check=_check_row) -> dict[str, np.ndarray | np.ma.MaskedArray]:
    """Columns of ``DECISIONS``, one row per stage session. ``predictions``: the finished prediction columns. ``check`` is
    replaced only by version 3, which has more codes."""
    sessions = [r.origin_idx for r in rows]
    if sessions != list(range(stream.stage_start, stream.stage_end)):
        raise DecisionLogError("the decisions do not cover every session of the stage once, in order")
    versions = dict(zip(predictions["origin_idx"].tolist(), predictions["model_version"]))
    released = Counter(zip(predictions["revealed_at_idx"].tolist(),
                           (status == REVEALED for status in predictions["label_status"])))
    for r in rows:
        check(r, bool(stream.forecastable[r.origin_idx]), versions, released)
    if any(a.model_version_after != b.model_version_before for a, b in zip(rows, rows[1:])):
        raise DecisionLogError("the model version changes between two sessions without a decision")
    n, dates = len(rows), stream.session_dates
    return {
        "stream_id": _plain([stream.stream_id] * n, object),
        "origin_idx": _plain(sessions, np.int64),
        "origin_date": _nullable([None if dates is None else np.datetime64(dates[s], "D") for s in sessions],
                                 np.dtype("datetime64[D]"), np.datetime64("1970-01-01", "D")),
        "delay": _plain([delay] * n, np.int64),
        "policy": _plain([policy] * n, object),
        "config_ref": _nullable([config_ref] * n, object, ""),
        "forecast_made": _plain([r.forecast_made for r in rows], np.bool_),
        "model_version_before": _plain([r.model_version_before for r in rows], object),
        "n_revealed": _plain([r.n_revealed for r in rows], np.int64),
        "n_unavailable": _plain([r.n_unavailable for r in rows], np.int64),
        "decision": _plain([r.decision for r in rows], object),
        "reason_code": _plain([r.reason_code for r in rows], object),
        "fit_attempted": _plain([r.fit_attempted for r in rows], np.bool_),
        "model_version_after": _plain([r.model_version_after for r in rows], object),
        "policy_us": _plain([r.policy_us for r in rows], np.float64),
    }


# ------------------------------------------------------------------ version 2 (P1, P2: M3e; P3: M3f)
def _check_diagnostics(r: DecisionRow, d: Diagnostics, policy: str, elapsed: int, n_errors: int) -> None:
    """``elapsed`` and ``n_errors`` are recomputed from the rows and the prediction table."""
    p1, p2, p3 = policy == "p1_periodic", policy == "p2_error_threshold", policy == "p3_drift_detector"
    maes = d.mae_reference, d.mae_recent
    compared = p2 and r.reason_code != "W_INSUFFICIENT_FEEDBACK"
    rules = {
        "elapsed_sessions": d.elapsed_sessions == (elapsed if p1 else None),
        "n_errors": d.n_errors == (n_errors if p2 or p3 else None),
        "mae": all(type(m) is float and math.isfinite(m) and m >= 0 for m in maes) if compared
        else maes == (None, None),
    }
    broken = [name for name, ok in rules.items() if not ok]
    if broken:
        raise DecisionLogError(f"diagnostics at session {r.origin_idx} are inconsistent: {', '.join(broken)}")


def decision_table_columns_v2(stream: StreamData, rows: Sequence[DecisionRow],
                              diagnostics: Sequence[Diagnostics | None], predictions: dict, *, delay: int, policy: str,
                              config_ref: str | None) -> dict[str, np.ndarray | np.ma.MaskedArray]:
    """Columns of ``DECISIONS_V2``: version 1 and its checks, then the supporting values, one entry per row."""
    out = decision_table_columns(stream, rows, predictions, delay=delay, policy=policy, config_ref=config_ref)
    if len(diagnostics) != len(rows):
        raise DecisionLogError(f"{len(diagnostics)} diagnostics for {len(rows)} decisions")
    values = [Diagnostics() if d is None else d for d in diagnostics]
    revealed_at = Counter((at, version) for at, version, status in
                          zip(predictions["revealed_at_idx"].tolist(), predictions["model_version"],
                              predictions["label_status"]) if status == REVEALED)
    deployed_at, n_errors = stream.stage_start, 0
    for r, d in zip(rows, values):
        n_errors += revealed_at[r.origin_idx, r.model_version_before]
        _check_diagnostics(r, d, policy, r.origin_idx - deployed_at, n_errors)
        if r.decision == RETRAIN:
            deployed_at, n_errors = r.origin_idx, 0
    for name, dtype in (("elapsed_sessions", np.int64), ("n_errors", np.int64), ("mae_reference", np.float64),
                        ("mae_recent", np.float64)):
        out[name] = _nullable([getattr(d, name) for d in values], np.dtype(dtype), 0)
    return out
