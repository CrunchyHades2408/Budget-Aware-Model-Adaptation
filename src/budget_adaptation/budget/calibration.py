"""``tau_ref``: the reference fit time of one stream, family and environment (Phase 4 M4c; D-06, A-106).

Seven valid fits, each from a fresh worker after its own uncharged warm-up; ``tau_ref`` is their median. An invalid fit is
recorded and repeated once with a new worker; a second one stops the calibration. Nothing is ever replaced silently.

The result is written before the experiment and shared by every policy, delay and profile of its stream and family.
"""
from __future__ import annotations

import statistics
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from ..persistence.jsonio import canonical_json_bytes
from ..utils.hashing import sha256_bytes
from . import worker as W
from .profiles import N_CALIBRATION_FITS, RETRIES_PER_FIT
from .protocol import FitJob

SCHEMA = "bama.calibration/1"


class CalibrationError(RuntimeError):
    """No valid reference time. ``record`` holds what was measured."""

    def __init__(self, message: str, record: dict | None = None):
        super().__init__(message)
        self.record = record


@dataclass(frozen=True)
class Calibration:
    record: dict

    @property
    def tau_ref_s(self) -> float:
        return self.record["tau_ref_s"]

    @property
    def sha256(self) -> str:
        return sha256_bytes(canonical_json_bytes(self.record))

    @classmethod
    def from_json(cls, record: Mapping) -> "Calibration":
        """A stored calibration, checked: seven valid fits, and the median is theirs."""
        try:
            valid = [f["fit_s"] for f in record["fits"] if f["valid"]]
            ok = (record["schema"] == SCHEMA and len(valid) == N_CALIBRATION_FITS and all(type(x) is float and x > 0 for x in valid)
                  and record["tau_ref_s"] == statistics.median(valid))
        except (KeyError, TypeError) as e:
            raise CalibrationError(f"not a calibration: {e!r}") from e
        if not ok:
            raise CalibrationError("the calibration does not hold seven valid fits with their median")
        return cls(dict(record))


def calibrate(job: FitJob, stream_id: str, *, make_worker: Callable[[FitJob, str], W.FitWorker] = W.FitWorker) -> Calibration:
    """Seven fits of ``job``, the initial training rows of the stream."""
    fits = []

    def record(tau: float | None) -> dict:
        spec, identity = job.spec, W.code_identity()
        return {"schema": SCHEMA, "stream_id": stream_id, "family": spec.family, "params": dict(spec.params), "seed": spec.seed,
                "n_rows": len(job.rows.y), "first_origin": int(job.rows.origin_idx[0]), "last_origin": int(job.rows.origin_idx[-1]),
                "environment": {k: identity[k] for k in ("python", "packages_sha256", "source_sha256")}, "fits": fits,
                "tau_ref_s": tau}
    for number in range(1, N_CALIBRATION_FITS + 1):
        for attempt in range(1, RETRIES_PER_FIT + 2):
            row = {"number": number, "attempt": attempt, "valid": False, "fit_s": None, "warm_up_fit_s": None, "startup_s": None,
                   "error": None}
            fits.append(row)
            worker = make_worker(job, stream_id)
            try:
                start = worker.start()
                row |= {"warm_up_fit_s": start.warm_up_fit_s, "startup_s": start.startup_s}
                fit = worker.fit(job, None)
                row["fit_s"] = fit.fit_s
                row["valid"] = fit.outcome == W.COMPLETED and fit.fit_s > 0
                row["error"] = None if row["valid"] else f"{fit.outcome}: {fit.error}"
            except W.WorkerError as e:
                row["error"] = str(e)
            finally:
                worker.close()
            if row["valid"]:
                break
        else:
            raise CalibrationError(f"{stream_id}, {job.spec.family}: calibration fit {number} failed twice: {row['error']}", record(None))
    return Calibration.from_json(record(statistics.median(f["fit_s"] for f in fits if f["valid"])))
