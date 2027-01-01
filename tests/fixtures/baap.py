"""Streams and settings for the BAAP-v1 tests. Invented numbers; nothing here is a result."""
from __future__ import annotations

import numpy as np

from budget_adaptation.experiments.phase4_config import load_baap
from budget_adaptation.features.core import FEATURES
from budget_adaptation.models import ModelSpec
from budget_adaptation.policies.baap import BaapPolicy
from budget_adaptation.streams.data import _build_stream

W = 120
RIDGE = ModelSpec("ridge", {"alpha": 1.0}, 42)
START = 20 + 200                                            # first session of the stage


def changing_stream(flip: int = 120, n: int = 420, seed: int = 3, missing=(), quiet=None, stream_id="made_up"):
    """The return follows one feature; ``flip`` sessions into the stage the relation changes its sign."""
    rng = np.random.default_rng(seed)
    total = START + n
    X = rng.normal(size=(total, len(FEATURES)))
    X[:, FEATURES.index("r_std20")] = 0.01 * (1 + 0.1 * rng.random(total))
    sign = np.where(np.arange(total - 1) < START + flip, 1.0, -1.0)
    y = 0.01 * sign * X[:-1, 0] + 0.004 * rng.normal(size=total - 1)
    for t in missing:
        y[t] = np.nan
    if quiet is not None:
        y[quiet] = 0.0
    return _build_stream(stream_id=stream_id, data_kind="synthetic", counts=(20, 200, n), X=X, y=y, session_dates=None,
                         source_sha256="f" * 64)


def baap(**changes) -> BaapPolicy:
    import dataclasses
    return BaapPolicy(dataclasses.replace(load_baap(), **changes))
