"""Small Phase 1-style builds for the stream tests. Invented numbers, NOT market data.

Every target is a unique sentinel that encodes its stock and origin, so a label attached to the wrong origin, or one
that should never be read, is recognisable wherever it appears.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from budget_adaptation.features.core import FEATURES

SYMBOLS = ["AAA", "BBB", "CCC"]
HEADER = ["date", "symbol", "partition", *FEATURES, "target", "target_date", "target_status", "origin_ok",
          "exclusion_reason"]
PARTITION_CONFIG = {"warmup_sessions": 30, "initial_pool_end": "2018-12-31", "validation_start": "2019-01-01",
                    "validation_end": "2021-12-31", "test_start": "2022-01-01"}


def sentinel(k: int, t: int) -> float:
    """Target stored at origin t of stock k (the return of session t + 1)."""
    return (k + 1) * 1000 + t + 0.0625


@dataclass
class MiniBuild:
    pool: int = 60
    validation: int = 40
    test: int = 4
    missing_feature: tuple = (("BBB", 95), ("AAA", 50))      # (stock, origin)
    missing_target: tuple = (("AAA", 100), ("CCC", 60))
    symbols: list = field(default_factory=lambda: list(SYMBOLS))

    def __post_init__(self):
        d, day = dt.date, dt.timedelta(days=1)
        self.start = 30 + self.pool                           # first validation session
        self.end = self.start + self.validation               # one past the last validation session
        last = d(2021, 12, 31)
        self.dates = ([d(2015, 1, 1) + day * i for i in range(30)]
                      + [d(2018, 12, 31) - day * (self.pool - 1 - i) for i in range(self.pool)]
                      + [d(2019, 1, 1) + day * i for i in range(self.validation - 1)] + [last]
                      + [d(2022, 1, 3) + day * i for i in range(self.test)])
        self.partitions = (["warmup"] * 30 + ["initial_pool"] * self.pool + ["validation"] * self.validation
                           + ["test"] * self.test)
        rng = np.random.default_rng(20261224)
        self.X = {s: rng.normal(size=(len(self.dates), len(FEATURES))) for s in self.symbols}
        for s, t in self.missing_feature:
            self.X[s][t, 3] = np.nan
        for s in self.symbols:
            self.X[s][:20] = np.nan                           # rolling windows fill up during warm-up
        self.y = {s: np.array([sentinel(k, t) for t in range(len(self.dates))])
                  for k, s in enumerate(self.symbols)}
        for s, t in self.missing_target:
            self.y[s][t] = np.nan

    def ok(self, s: str, t: int) -> bool:
        return self.partitions[t] != "warmup" and not np.isnan(self.X[s][t]).any() and not np.isnan(self.y[s][t])

    def rows(self) -> list[bytes]:
        """Data lines in file order (session, then stock), each with its line ending."""
        out = []
        for t, day in enumerate(self.dates):
            for s in self.symbols:
                x = ["" if np.isnan(v) else repr(float(v)) for v in self.X[s][t]]
                y = self.y[s][t]
                nxt = self.dates[t + 1].isoformat() if t + 1 < len(self.dates) else ""
                ok = self.ok(s, t)
                out.append((",".join([day.isoformat(), s, self.partitions[t], *x, "" if np.isnan(y) else repr(float(y)),
                                      nxt, "VERIFIED", str(ok), "" if ok else "EXCLUDED"]) + "\n").encode())
        return out

    def row(self, t: int, s: str) -> int:
        """Position of a row in ``rows()``."""
        return t * len(self.symbols) + self.symbols.index(s)

    @property
    def permitted(self) -> int:
        return self.end * len(self.symbols)

    def partitions_json(self) -> dict:
        summary, at = {}, 0
        for name, n in zip(["warmup", "initial_pool", "validation", "test"],
                           [30, self.pool, self.validation, self.test]):
            block = self.dates[at:at + n]
            summary[name] = {"first": block[0].isoformat(), "last": block[-1].isoformat(), "sessions": n}
            at += n
        return {"config": dict(PARTITION_CONFIG), "summary": summary, "rule": "fixture"}

    def write(self, path: Path, *, rows: list[bytes] | None = None, partitions: dict | None = None,
              header: list[str] | None = None) -> Path:
        """Write a build whose manifest hashes match its files."""
        path.mkdir(parents=True)
        features = ((",".join(header or HEADER)) + "\n").encode() + b"".join(self.rows() if rows is None else rows)
        parts = json.dumps(partitions or self.partitions_json()).encode()
        (path / "features.csv").write_bytes(features)
        (path / "partitions.json").write_bytes(parts)
        files = {"features.csv": hashlib.sha256(features).hexdigest(),
                 "partitions.json": hashlib.sha256(parts).hexdigest()}
        (path / "build_manifest.json").write_text(json.dumps({"files": files}))
        return path


def small_synthetic(seed: int = 7, **over):
    """In-memory Phase 2 stream with a development seed and short segments."""
    from budget_adaptation.synthetic import generate, load_synthetic_config
    cfg, _ = load_synthetic_config()
    return generate(cfg.with_overrides(**{"calibration.n_steps": 100_000, "seed": seed, "drift.mechanism": "none",
                                          "segments.initial_pool": 60, "segments.validation": 45,
                                          "segments.test": 20, **over}))


def assert_same_stream(a, b) -> None:
    """Everything except the source hash is identical, private labels included."""
    assert (a.stream_id, a.stage_start, a.stage_end, a.partitions, a.session_dates) == (
        b.stream_id, b.stage_start, b.stage_end, b.partitions, b.session_dates)
    for x, y in ((a.forecastable, b.forecastable), (a._X, b._X), (a._labels._y, b._labels._y),
                 (a._labels._ok, b._labels._ok)):
        assert x.dtype == y.dtype and x.tobytes() == y.tobytes()


def walk(gate, stream, *, w: int | None = None, on_session=None) -> dict:
    """Drive a gate through the whole stage with a fixture forecast (not a model). Returns what the gate gave out."""
    out = {"feedback": [], "predictions": [], "training": {}, "features": {}}
    while True:
        s = gate.clock
        x = gate.features()
        if x is not None:
            out["features"][s] = x
            out["predictions"].append(gate.record(float(x[0]) * 0.01, "fixture-v0"))
        for fb in gate.take_feedback():
            out["feedback"].append((s, fb))
        if w is not None:
            out["training"][s] = gate.training_rows(w)
        if on_session:
            on_session(s, out)
        if not gate.advance():
            break
    out["final"] = gate.finish()
    out["feedback"] += [(None, fb) for fb in out["final"]]
    return out
