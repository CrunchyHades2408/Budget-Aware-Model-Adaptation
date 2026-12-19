"""Synthetic streams through the approved core18_v1 features: same definitions, no future data (instructions §5E, §13.13)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from budget_adaptation.features import core
from budget_adaptation.synthetic import generate, load_synthetic_config
from budget_adaptation.synthetic.features import core18_frame


@pytest.fixture(scope="module")
def stream():
    cfg, _ = load_synthetic_config()
    cfg = cfg.with_overrides(**{"calibration.n_steps": 100_000, "drift.mechanism": "concept",
                                "drift.pattern": "abrupt", "drift.severity": "medium", "seed": 2001})
    return generate(cfg)


def test_uses_core18_v1_definitions(stream):
    f = core18_frame(stream.stream)
    assert list(f.columns) == core.FEATURES + ["target", "segment"]
    st = stream.stream
    r, m = st["return"], st["market_return"]
    np.testing.assert_array_equal(f["r_lag1"], r)
    np.testing.assert_array_equal(f["mkt_r_lag1"], m)
    np.testing.assert_allclose(f["r_mean5"][4:], r.rolling(5).mean()[4:], rtol=0, atol=1e-16)
    np.testing.assert_allclose(f["hl_range"], np.log(st["high"] / st["low"]), rtol=0, atol=0)
    np.testing.assert_array_equal(f["target"][:-1], r[1:])
    assert np.isnan(f["target"].iloc[-1])
    warm = f.iloc[core.MAX_WINDOW - 1:]                          # every feature defined after the longest window
    assert not warm[core.FEATURES].isna().any().any()
    assert core.MAX_WINDOW <= stream.meta["segments"]["warmup"][1]


def test_oracle_is_a_function_of_core18_features(stream):
    """E[r_{n+1} | F_n] = c + a r_lag1 + b mkt_r_lag1 + kappa tanh(r_mean5 / s0): the concept is learnable from
    the pipeline's own backward-looking inputs."""
    f, gt = core18_frame(stream.stream), stream.ground_truth
    s0 = stream.meta["config"]["signal"]["s0"]
    g = gt["c"] + gt["a"] * f["r_lag1"] + gt["b"] * f["mkt_r_lag1"] + gt["kappa"] * np.tanh(f["r_mean5"] / s0)
    np.testing.assert_allclose(g[25:], gt["oracle_mean"][25:], rtol=0, atol=1e-15)


@pytest.mark.parametrize("n", [40, 990, 1999, 2500])
def test_features_at_origin_ignore_later_sessions(stream, n):
    full = core18_frame(stream.stream)
    trunc = core18_frame(stream.stream.iloc[:n + 1].copy())
    pd.testing.assert_series_equal(full.loc[n, core.FEATURES], trunc.loc[n, core.FEATURES], check_names=False)
    pert = stream.stream.copy()
    rng = np.random.Generator(np.random.PCG64(n))
    later = pert.index > n
    for c in ("return", "market_return"):
        pert.loc[later, c] = rng.normal(0, 0.05, later.sum())
    pert.loc[later, "volume"] = rng.integers(1, 10**7, later.sum())
    pert.loc[later, "high"] = pert.loc[later, "high"] * 1.5
    perturbed = core18_frame(pert)
    pd.testing.assert_frame_equal(full.loc[:n, core.FEATURES], perturbed.loc[:n, core.FEATURES])


def test_core18_module_unchanged():
    """Guard: Phase 2 must not alter core18_v1 (18 features, same names and windows)."""
    assert len(core.FEATURES) == 18 and core.MAX_WINDOW == 21
    assert core.FEATURES[:4] == ["r_lag1", "r_lag2", "r_lag5", "r_lag10"]
