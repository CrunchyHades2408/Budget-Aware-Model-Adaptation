"""Stylised facts on designated no-drift streams (SYNTHETIC_DRIFT_DESIGN §7; instructions §13).

Long streams (20,000 test sessions) and fixed seeds; thresholds from the design with wide margins observed in
development (excess kurtosis ~10-16, ACF1(|r|) ~0.16-0.19, |ACF1(r)| < 0.03), so the checks are not borderline.
"""
from __future__ import annotations

import numpy as np
import pytest

from budget_adaptation.synthetic import generate, load_synthetic_config


def _acf1(x: np.ndarray) -> float:
    x = x - x.mean()
    return float((x[1:] * x[:-1]).sum() / (x * x).sum())


@pytest.fixture(scope="module")
def long_streams():
    cfg, _ = load_synthetic_config()
    cfg = cfg.with_overrides(**{"calibration.n_steps": 100_000, "segments.test": 20_000})
    return {seed: generate(cfg.with_overrides(seed=seed)) for seed in (1000, 1001, 1002)}


@pytest.mark.parametrize("seed", [1000, 1001, 1002])
def test_stylised_facts_no_drift(long_streams, seed):
    s = long_streams[seed]
    assert s.meta["pattern"] == "none" and s.meta["change_points"] == []
    r = s.stream["return"].to_numpy()
    k = float(((r - r.mean()) ** 4).mean() / r.var() ** 2 - 3.0)
    assert k > 1.0, k                                   # heavy tails
    assert _acf1(np.abs(r)) > 0.1                       # volatility clustering
    assert abs(_acf1(r)) < 0.1                          # little linear autocorrelation in returns
    lv = np.log(s.stream["volume"].to_numpy().astype(float))
    assert np.corrcoef(lv, np.abs(r))[0, 1] > 0.1       # volume-volatility link
    m = s.stream["market_return"].to_numpy()
    assert m.std() == pytest.approx(0.0129 / np.sqrt(1 - 0.05 ** 2), rel=0.10)
