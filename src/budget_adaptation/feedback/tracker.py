"""Delayed-feedback tracker (Phase 2; spec §6.1; EXPERIMENTAL_PROTOCOL §2; A-37).

Timing convention (one convention everywhere; A-37):

* The tracker's clock ``current_session = s`` means: session s has completed and everything observable at its end
  is known. Forecasts are made at that point (origin s).
* A forecast at origin t targets session ``target_idx`` (default t + 1). Its actual value exists once the target
  session has completed. With delay D it is revealed at the completion of session

      reveal_idx = target_idx + D          (one-step forecasts: t + 1 + D)

  D = 0 -> t + 1, D = 1 -> t + 2, D = 5 -> t + 6, D = 20 -> t + 21. Delays are counted in trading sessions
  (indices of the session calendar), never in calendar days.
* ``advance_to(s)`` moves the clock forward one session at a time and releases, at each session, every pending
  forecast with reveal_idx <= that session, in a deterministic order: (reveal_idx, origin_idx, stream_id,
  prediction_id). A label is released exactly once.

Leakage protection:

* The tracker never stores an actual value before its release: it asks the label source for the target only at
  release time, and refuses to ask for a target session later than the current session.
* No method returns an actual value or an error for a pending forecast.
* A forecast can only be recorded at its own origin (origin_idx == current_session) and the record holds no
  actual value, so no future information can enter a prediction record.

The tracker does not train, update or select models and makes no adaptation decisions (Phase 3+).
"""
from __future__ import annotations

import heapq
import math
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from ..utils.io import write_once_bytes
from ..utils.serialize import csv_bytes_from_rows

PENDING, REVEALED, UNAVAILABLE = "pending", "revealed", "unavailable"

# Label source: (stream_id, target_idx) -> actual value, or None / NaN if the label does not exist (unavailable).
LabelSource = Callable[[str, int], "float | None"]

FEEDBACK_COLUMNS = ["prediction_id", "stream_id", "origin_idx", "target_idx", "delay", "reveal_idx",
                    "origin_label", "target_label", "model_version", "features_ref", "config_ref", "y_hat",
                    "label_status", "y_true", "error", "revealed_at_idx", "release_seq"]


class FeedbackError(ValueError):
    """Invalid use of the feedback tracker (duplicate id, bad delay, bad target, early access...)."""


@dataclass(frozen=True)
class PredictionRecord:
    prediction_id: str
    stream_id: str
    origin_idx: int
    target_idx: int
    delay: int
    reveal_idx: int
    y_hat: float
    model_version: str
    features_ref: str | None = None
    config_ref: str | None = None
    origin_label: str | None = None          # e.g. the session date for real data; None for synthetic streams
    target_label: str | None = None


@dataclass(frozen=True)
class Feedback:
    """A released forecast: the record plus its actual value (or 'unavailable') and the error y_true - y_hat."""
    record: PredictionRecord
    label_status: str                         # REVEALED or UNAVAILABLE
    y_true: float | None
    error: float | None                       # y_true - y_hat (None if unavailable)
    revealed_at_idx: int
    release_seq: int                          # global release order (0, 1, 2, ...)

    @property
    def prediction_id(self) -> str:
        return self.record.prediction_id


def _check_int(name: str, v) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise FeedbackError(f"{name} must be an int (trading-session index), got {v!r}")
    return v


class FeedbackTracker:
    """Prediction store and pending-label queue for one delay setting (see module docstring)."""

    def __init__(self, delay: int, label_source: LabelSource, *, start_session: int = 0,
                 allowed_delays: Iterable[int] | None = None):
        _check_int("delay", delay)
        if delay < 0:
            raise FeedbackError(f"delay must be >= 0, got {delay}")
        if allowed_delays is not None and delay not in set(allowed_delays):
            raise FeedbackError(f"delay {delay} is not one of the configured delays {sorted(allowed_delays)}")
        self.delay = delay
        self._labels = label_source
        self._now = _check_int("start_session", start_session)
        self._records: dict[str, PredictionRecord] = {}
        self._queue: list[tuple[int, int, str, str]] = []      # (reveal_idx, origin_idx, stream_id, prediction_id)
        self._released: dict[str, Feedback] = {}
        self._release_order: list[str] = []
        self._undelivered: list[str] = []

    @classmethod
    def from_config(cls, delay: int, label_source: LabelSource, feedback_cfg, **kw) -> "FeedbackTracker":
        """Tracker restricted to the configured delays (``configs/synthetic_drift.yaml`` ``feedback``; A-37)."""
        return cls(delay, label_source, allowed_delays=feedback_cfg.delays, **kw)

    # ------------------------------------------------------------------ clock
    @property
    def current_session(self) -> int:
        return self._now

    def advance_to(self, session: int) -> list[Feedback]:
        """Complete sessions up to ``session`` (inclusive), releasing labels session by session. Returns the
        feedback released by this call, in release order."""
        _check_int("session", session)
        if session < self._now:
            raise FeedbackError(f"the clock cannot go backwards ({self._now} -> {session})")
        out: list[Feedback] = []
        out += self._release_at(self._now)                     # anything due now (idempotent)
        while self._now < session:
            self._now += 1
            out += self._release_at(self._now)
        return out

    def release(self) -> list[Feedback]:
        """Release every label due at the current session (reveal_idx <= current_session)."""
        return self._release_at(self._now)

    # ------------------------------------------------------------------ recording
    def record(self, prediction_id: str, stream_id: str, origin_idx: int, y_hat: float, model_version: str, *,
               target_idx: int | None = None, features_ref: str | None = None, config_ref: str | None = None,
               origin_label: str | None = None, target_label: str | None = None) -> PredictionRecord:
        """Store a forecast made at the end of session ``origin_idx`` (must equal the current session)."""
        if not isinstance(prediction_id, str) or not prediction_id:
            raise FeedbackError("prediction_id must be a non-empty string")
        if prediction_id in self._records:
            raise FeedbackError(f"duplicate prediction_id {prediction_id!r}")
        if not isinstance(stream_id, str) or not stream_id:
            raise FeedbackError("stream_id must be a non-empty string")
        if not isinstance(model_version, str) or not model_version:
            raise FeedbackError("model_version must be a non-empty string")
        _check_int("origin_idx", origin_idx)
        if origin_idx != self._now:
            raise FeedbackError(f"a forecast can only be recorded at its origin: origin_idx {origin_idx} != current "
                                f"session {self._now}")
        target = origin_idx + 1 if target_idx is None else _check_int("target_idx", target_idx)
        if target <= origin_idx:
            raise FeedbackError(f"target_idx {target} must be after origin_idx {origin_idx}")
        try:
            yh = float(y_hat)
        except (TypeError, ValueError) as e:
            raise FeedbackError(f"y_hat must be a number, got {y_hat!r}") from e
        if not math.isfinite(yh):
            raise FeedbackError("y_hat must be finite")
        rec = PredictionRecord(prediction_id=prediction_id, stream_id=stream_id, origin_idx=origin_idx,
                               target_idx=target, delay=self.delay, reveal_idx=target + self.delay, y_hat=yh,
                               model_version=model_version, features_ref=features_ref, config_ref=config_ref,
                               origin_label=origin_label, target_label=target_label)
        self._records[prediction_id] = rec
        heapq.heappush(self._queue, (rec.reveal_idx, rec.origin_idx, rec.stream_id, rec.prediction_id))
        return rec

    # ------------------------------------------------------------------ release
    def _release_at(self, s: int) -> list[Feedback]:
        out = []
        while self._queue and self._queue[0][0] <= s:
            reveal_idx, _, stream_id, pid = heapq.heappop(self._queue)
            if pid in self._released:                          # defensive: never release twice
                raise FeedbackError(f"label for {pid!r} already released")
            rec = self._records[pid]
            if rec.target_idx > s or reveal_idx > s:
                raise FeedbackError("internal error: label requested before its target session completed")
            y = self._labels(stream_id, rec.target_idx)
            y = None if y is None or (isinstance(y, float) and math.isnan(y)) else float(y)
            status = UNAVAILABLE if y is None else REVEALED
            fb = Feedback(record=rec, label_status=status, y_true=y, error=None if y is None else y - rec.y_hat,
                          revealed_at_idx=s, release_seq=len(self._release_order))
            self._released[pid] = fb
            self._release_order.append(pid)
            self._undelivered.append(pid)
            out.append(fb)
        return out

    # ------------------------------------------------------------------ inspection
    def take_new(self) -> list[Feedback]:
        """Feedback released since the last call to ``take_new`` (each item is delivered once), in release order."""
        out = [self._released[p] for p in self._undelivered]
        self._undelivered = []
        return out

    def pending(self) -> list[PredictionRecord]:
        """Forecasts whose labels are not released yet (records only; no actual values), in release order."""
        return [self._records[p] for _, _, _, p in sorted(self._queue)]

    def revealed(self, *, model_version: str | None = None, stream_id: str | None = None,
                 include_unavailable: bool = False) -> list[Feedback]:
        """Released feedback in release order, optionally filtered."""
        out = []
        for p in self._release_order:
            fb = self._released[p]
            if not include_unavailable and fb.label_status != REVEALED:
                continue
            if model_version is not None and fb.record.model_version != model_version:
                continue
            if stream_id is not None and fb.record.stream_id != stream_id:
                continue
            out.append(fb)
        return out

    def status(self, prediction_id: str) -> str:
        if prediction_id not in self._records:
            raise FeedbackError(f"unknown prediction_id {prediction_id!r}")
        fb = self._released.get(prediction_id)
        return PENDING if fb is None else fb.label_status

    def __len__(self) -> int:
        return len(self._records)

    # ------------------------------------------------------------------ persistence
    def rows(self) -> list[list]:
        """One row per forecast (FEEDBACK_COLUMNS): released ones in release order, then pending ones in their
        future release order. Pending rows have empty y_true, error, revealed_at_idx and release_seq."""
        out = []
        for p in self._release_order:
            fb = self._released[p]
            r = asdict(fb.record)
            out.append([*(r[c] for c in FEEDBACK_COLUMNS[:12]), fb.label_status, fb.y_true, fb.error,
                        fb.revealed_at_idx, fb.release_seq])
        for rec in self.pending():
            r = asdict(rec)
            out.append([*(r[c] for c in FEEDBACK_COLUMNS[:12]), PENDING, None, None, None, None])
        return out

    def to_csv_bytes(self) -> bytes:
        return csv_bytes_from_rows(FEEDBACK_COLUMNS, self.rows())

    def write_csv(self, path: str | Path) -> Path:
        """Write the feedback table (write-once; schema in DATA_SCHEMA §7)."""
        return write_once_bytes(Path(path), self.to_csv_bytes())


def series_label_source(values: dict[str, "list[float] | object"]) -> LabelSource:
    """Label source over per-stream value sequences indexed by session: label(stream, k) = values[stream][k].
    For a return series r, the target of origin t is r[t + 1]. Out-of-range or NaN -> unavailable (None)."""
    def get(stream_id: str, target_idx: int):
        seq = values[stream_id]
        if target_idx < 0 or target_idx >= len(seq):
            return None
        v = float(seq[target_idx])
        return None if math.isnan(v) else v
    return get
