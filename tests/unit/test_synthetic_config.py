"""configs/synthetic_drift.yaml: approved values present; invalid settings rejected."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from budget_adaptation.synthetic import load_synthetic_config


@pytest.fixture(scope="module")
def cfg():
    return load_synthetic_config()[0]


def test_approved_and_design_values(cfg):
    assert cfg.signal.target_r2 == 0.05 and cfg.signal.approved_r2_levels == [0.02, 0.05, 0.10]   # A-36
    assert cfg.feedback.delays == [0, 1, 5, 20] and cfg.feedback.primary == [0, 5]               # A-37
    assert cfg.innovations.t_df == 5 and cfg.garch.alpha == 0.08 and cfg.garch.beta == 0.90
    assert cfg.garch.long_run_sd == 0.0195 and cfg.market.s == 0.0129 and cfg.market.rho == 0.05
    assert cfg.drift.gradual_width == 120
    seg = cfg.segments
    assert (seg.warmup, seg.initial_pool, seg.validation, seg.test) == (30, 960, 745, 1230)
    assert seg.bounds()["test"] == (1735, 2965)
    assert cfg.severity.concept_delta == {"low": 0.01, "medium": 0.03, "high": 0.06}
    assert cfg.severity.volatility_ratio == {"low": 1.5, "medium": 2.5, "high": 4.0}
    assert cfg.shocks.enabled is False
    assert (cfg.drift.mechanism, cfg.drift.pattern, cfg.drift.severity) == ("none", "none", "none")


@pytest.mark.parametrize("over", [
    {"drift.mechanism": "concept"},                                            # pattern none with drift
    {"drift.pattern": "abrupt"},                                               # drift pattern without mechanism
    {"drift.mechanism": "concept", "drift.pattern": "abrupt"},                 # severity none with drift
    {"garch.beta": 0.95},                                                      # alpha + beta >= 1
    {"innovations.t_df": 4},                                                   # fourth moment needed
    {"feedback.primary": [0, 2]},                                              # primary not in delays
    {"feedback.delays": [0, -1]},
    {"output.stream_symbol": "INFY"},                                          # looks like an NSE symbol
    {"drift.mechanism": "concept", "drift.pattern": "abrupt", "drift.severity": "medium",
     "drift.placement.mode": "explicit"},                                      # no change points
    {"drift.mechanism": "concept", "drift.pattern": "recurring", "drift.severity": "medium",
     "drift.placement.mode": "explicit", "drift.placement.change_points": [2000, 1900]},
])
def test_invalid_settings_rejected(cfg, over):
    with pytest.raises(ValidationError):
        cfg.with_overrides(**over)


def test_unknown_keys_rejected(cfg, tmp_path):
    with pytest.raises(KeyError):
        cfg.with_overrides(**{"garch.gamma": 0.1})
    raw = cfg.model_dump(mode="json")
    raw["market"]["extra"] = 1
    with pytest.raises(ValidationError):
        type(cfg).model_validate(raw)


def test_config_hash_is_content_based(cfg, tmp_path):
    from budget_adaptation.synthetic.config import default_config_path
    text = default_config_path().read_bytes()
    lf, crlf = tmp_path / "lf.yaml", tmp_path / "crlf.yaml"
    lf.write_bytes(text.replace(b"\r\n", b"\n"))
    crlf.write_bytes(text.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    (c1, h1), (c2, h2) = load_synthetic_config(lf), load_synthetic_config(crlf)
    assert h1 == h2 and c1.sha256() == c2.sha256() == cfg.sha256()             # A-38
    assert cfg.with_overrides(seed=1001).sha256() != cfg.sha256()
