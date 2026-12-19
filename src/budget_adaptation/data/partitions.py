"""Chronological partitions (A-21). Assigned by forecast-origin session; no shuffling, no random splits.

warmup        first ``warmup_sessions`` regular sessions of the window (no forecasts, no training rows)
initial_pool  end of warm-up -> initial_pool_end (2018-12-31)
validation    validation_start -> validation_end (2019-01-01 -> 2021-12-31)
test          test_start -> last complete verified session (2022-01-01 ->); reserved from all selection

An origin's target is the next session's return, so the last origin of a partition has its label in the next
partition. Label availability (t+1+D <= s) is enforced by the Phase 2 feedback tracker, not here.
"""
from __future__ import annotations

import pandas as pd

ORDER = ["warmup", "initial_pool", "validation", "test"]


def assign(sessions: list, cfg) -> pd.Series:
    lab = []
    for k, d in enumerate(sessions):
        if k < cfg.warmup_sessions:
            lab.append("warmup")
        elif d <= cfg.initial_pool_end:
            lab.append("initial_pool")
        elif cfg.validation_start <= d <= cfg.validation_end:
            lab.append("validation")
        elif d >= cfg.test_start:
            lab.append("test")
        else:
            raise ValueError(f"session {d} falls between partitions")
    return pd.Series(lab, index=sessions, name="partition")


def summary(part: pd.Series) -> dict:
    out = {}
    for p in ORDER:
        ds = part[part == p].index
        out[p] = {"first": ds.min().isoformat() if len(ds) else None,
                  "last": ds.max().isoformat() if len(ds) else None, "sessions": int(len(ds))}
    return out
