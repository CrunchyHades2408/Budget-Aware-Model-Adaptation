"""LabelGate: the only path from a stream's labels to training rows and feedback (Phase 3 M3a).

One clock. The gate owns one Phase 2 ``FeedbackTracker``; its ``current_session`` is the clock, and only ``advance``
and ``finish`` move it, one stage at a time. No public method accepts a session number.

Order at each session s: ``features`` -> ``record`` (if s is forecastable) -> ``take_feedback`` -> ``training_rows``
(optional) -> ``advance``. Everything after ``record`` is refused until the forecast at s exists.

Indexing. The tracker asks for a label by ``target_idx``; labels are stored by origin. ``_label_source`` therefore maps
``origin_idx = target_idx - 1`` before it checks ``label_ok`` or reads the value.

Which labels may enter training:

* Initial pool: ``label_ok``, partition ``initial_pool`` and t + 1 + D <= clock. No forecast exists for these origins.
* Validation: only forecasts the tracker has released as ``revealed``, with the value from that release. Timing alone
  never admits a validation row; it is only a cross-check on the ledger.

``finish`` releases the remaining validation labels for scoring. The last validation origin is released as
``unavailable`` because its target belongs to the final-test period. Nothing else is possible after ``finish``.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..feedback.tracker import REVEALED, UNAVAILABLE, Feedback, FeedbackError, FeedbackTracker
from .data import INITIAL_POOL, VALIDATION, StreamData

APPROVED_DELAYS = (0, 1, 5, 20)                             # A-37
FEATURE_SET = "core18_v1"                                   # A-48
MISSING_LABEL = "MISSING_LABEL"                             # the validation return is undefined
WITHHELD_FINAL_TEST = "WITHHELD_FINAL_TEST"                 # the target session belongs to the final test


class LabelGateError(RuntimeError):
    """A call out of order, or a release record that contradicts the stream."""


@dataclass(frozen=True, eq=False)
class TrainingRows:
    """The most recent eligible rows, oldest first. Arrays are read-only copies."""
    origin_idx: np.ndarray                                  # int64 (n,)
    X: np.ndarray                                           # float64 (n, 18), columns = FEATURES
    y: np.ndarray                                           # float64 (n,)


class LabelGate:
    def __init__(self, stream: StreamData, delay: int, config_ref: str | None = None):
        self._stream = stream
        self._config_ref = config_ref
        self._tracker = FeedbackTracker(delay, self._label_source, start_session=stream.stage_start,
                                        allowed_delays=APPROVED_DELAYS)
        self._initial_taken = False
        self._finished = False

    # ------------------------------------------------------------------ clock and state
    @property
    def clock(self) -> int:
        """The last completed session."""
        return self._tracker.current_session

    @property
    def delay(self) -> int:
        return self._tracker.delay

    def _prediction_id(self, origin: int) -> str:
        return f"{self._stream.stream_id}:{origin}"

    def _has_prediction(self, origin: int) -> bool:
        try:
            self._tracker.status(self._prediction_id(origin))
        except FeedbackError:
            return False
        return True

    def _require_open(self) -> None:
        if self._finished:
            raise LabelGateError("the stream is finished; its remaining labels are for scoring only")

    def _require_forecast(self) -> None:
        self._require_open()
        if self._stream.forecastable[self.clock] and not self._has_prediction(self.clock):
            raise LabelGateError(f"the forecast at session {self.clock} must be recorded first")

    # ------------------------------------------------------------------ labels
    def _label_source(self, stream_id: str, target_idx: int) -> float | None:
        """Called by the tracker at release time. The boundary guard runs before any label lookup."""
        if stream_id != self._stream.stream_id:
            raise LabelGateError(f"unknown stream {stream_id!r}")
        if target_idx >= self._stream.stage_end:
            return None
        if target_idx + self.delay > self.clock:
            raise LabelGateError(f"label of session {target_idx} requested before its release")
        origin = target_idx - 1                             # labels are stored by origin
        return self._stream._labels.value(origin) if self._stream._labels.ok(origin) else None

    def _pool_rows(self) -> list[tuple[int, float]]:
        """Initial-pool rows by the delay rule t + 1 + D <= clock."""
        labels, parts = self._stream._labels, self._stream.partitions
        return [(t, labels.value(t)) for t in range(self.clock - self.delay)
                if parts[t] == INITIAL_POOL and labels.ok(t)]

    def _released_rows(self) -> list[tuple[int, float]]:
        """Validation rows, from the tracker's release ledger only."""
        out = []
        for fb in self._tracker.revealed():
            rec = fb.record
            t = rec.origin_idx
            if not (rec.stream_id == self._stream.stream_id and rec.prediction_id == self._prediction_id(t)
                    and self._stream.stage_start <= t < self._stream.stage_end - 1
                    and self._stream.partitions[t] == VALIDATION
                    and fb.label_status == REVEALED and fb.y_true is not None and self._stream._labels.ok(t)
                    and rec.target_idx == t + 1 and t + 1 + self.delay <= fb.revealed_at_idx <= self.clock):
                raise LabelGateError(f"release record {rec.prediction_id!r} contradicts the stream")
            out.append((t, fb.y_true))
        return out

    def _latest(self, rows: list[tuple[int, float]], w: int) -> TrainingRows:
        if isinstance(w, bool) or not isinstance(w, int) or w < 1:
            raise LabelGateError(f"w must be a positive int, got {w!r}")
        if len(rows) < w:
            raise LabelGateError(f"only {len(rows)} eligible training rows, {w} required")
        rows = sorted(rows)[-w:]
        idx = np.array([t for t, _ in rows], dtype=np.int64)
        out = TrainingRows(origin_idx=idx, X=self._stream._X[idx].copy(),
                           y=np.array([v for _, v in rows], dtype=np.float64))
        for a in (out.origin_idx, out.X, out.y):
            a.flags.writeable = False
        return out

    # ------------------------------------------------------------------ public steps
    def initial_training_rows(self, w: int) -> TrainingRows:
        """The last ``w`` initial-pool rows available at ``stage_start``. Once, before any forecast."""
        self._require_open()
        if self._initial_taken or self.clock != self._stream.stage_start or len(self._tracker):
            raise LabelGateError("the initial training rows are available once, at the start of the stage")
        rows = self._latest(self._pool_rows(), w)
        self._initial_taken = True
        return rows

    def features(self) -> np.ndarray | None:
        """The 18 features of the current origin, or None if any is missing (no forecast is made then)."""
        self._require_open()
        if not self._stream.forecastable[self.clock]:
            return None
        x = self._stream._X[self.clock].copy()
        x.flags.writeable = False
        return x

    def record(self, y_hat: float, model_version: str) -> str:
        """Record the forecast of the current origin and return its prediction_id."""
        self._require_open()
        t, dates = self.clock, self._stream.session_dates
        if not self._stream.forecastable[t]:
            raise LabelGateError(f"session {t} is not forecastable")
        pid = self._prediction_id(t)
        self._tracker.record(pid, self._stream.stream_id, t, y_hat, model_version, target_idx=t + 1,
                             features_ref=f"{FEATURE_SET}@{t}", config_ref=self._config_ref,
                             origin_label=dates[t].isoformat() if dates else None,
                             target_label=dates[t + 1].isoformat() if dates and t + 1 < len(dates) else None)
        return pid

    def take_feedback(self) -> list[Feedback]:
        """Feedback released since the last call. Requires the current forecast first."""
        self._require_forecast()
        return self._tracker.take_new()

    def training_rows(self, w: int) -> TrainingRows:
        """The last ``w`` eligible rows for an update at the current session. Requires the current forecast first."""
        self._require_forecast()
        return self._latest(self._pool_rows() + self._released_rows(), w)

    def advance(self) -> bool:
        """Complete the next session. Returns False, without moving, at the last session of the stage."""
        self._require_forecast()
        if self.clock == self._stream.stage_end - 1:
            return False
        self._tracker.advance_to(self.clock + 1)
        return True

    def finish(self) -> list[Feedback]:
        """At the last session: release everything still pending, for scoring only, and close the gate."""
        self._require_forecast()
        if self.clock != self._stream.stage_end - 1:
            raise LabelGateError(f"finish is allowed only at session {self._stream.stage_end - 1}, not {self.clock}")
        self._finished = True
        self._tracker.advance_to(self._stream.stage_end + self.delay)
        return self._tracker.take_new()

    def unavailable_reason(self, feedback: Feedback) -> str | None:
        """Why a released label is unavailable (None if it was revealed). Decided by position, not by any value."""
        if feedback.label_status != UNAVAILABLE:
            return None
        return WITHHELD_FINAL_TEST if feedback.record.target_idx >= self._stream.stage_end else MISSING_LABEL
