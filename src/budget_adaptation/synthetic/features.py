"""Adapter: synthetic stream -> the approved ``core18_v1`` features, via ``features.core.compute_features``.

No second implementation of the 18 features: this module only arranges the synthetic columns into the inputs that
``compute_features`` expects (session-indexed, one column per series) and calls it. ``core18_v1`` is not changed.

Mapping (synthetic has no corporate actions, so the log return is the total return):

    R   = stream.return            (r_TR)           H, L, V = stream.high, low, volume
    M   = stream.market_return     (NIFTY return)   valid / volume_valid = True (no missing sessions; V > 0)

Timing is the Phase 1 one: features at origin n use sessions <= n; the target is r_{n+1} (``core.target``).
Ground-truth columns (oracle mean, regime, theta) are never read here.
"""
from __future__ import annotations

import pandas as pd

from ..features import core


def core18_frame(stream: pd.DataFrame, symbol: str = "SYN") -> pd.DataFrame:
    """Session-indexed frame with the 18 ``core18_v1`` features, ``target`` and ``segment``."""
    idx = pd.Index(stream["session"].to_numpy(), name="session")

    def wide(col: str) -> pd.DataFrame:
        return pd.DataFrame({symbol: stream[col].to_numpy()}, index=idx)

    R, H, L, V = wide("return"), wide("high"), wide("low"), wide("volume").astype(float)
    M = pd.Series(stream["market_return"].to_numpy(), index=idx)
    valid = pd.DataFrame({symbol: True}, index=idx)
    volume_valid = V > 0
    feats = core.compute_features(R, M, H, L, V, valid, volume_valid)
    out = pd.DataFrame({name: df[symbol] for name, df in feats.items()}, index=idx)
    out["target"] = core.target(R)[symbol]
    out["segment"] = stream["segment"].to_numpy()
    return out
