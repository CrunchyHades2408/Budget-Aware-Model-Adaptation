"""End-to-end Phase 2 (instructions §13 integration): synthetic stream -> fixture forecast -> feedback tracker ->
delayed reveal -> error, checked against the stream's ground truth. No forecasting algorithm is involved."""
from __future__ import annotations

import numpy as np
import pytest

from budget_adaptation.feedback import FeedbackTracker, series_label_source
from budget_adaptation.synthetic import generate, load_synthetic_config
from budget_adaptation.synthetic.features import core18_frame
from budget_adaptation.synthetic.io import serialise


@pytest.mark.parametrize("D", [0, 5, 20])
def test_stream_to_delayed_feedback(D):
    cfg, h = load_synthetic_config()
    cfg = cfg.with_overrides(**{"calibration.n_steps": 100_000, "seed": 2000, "drift.mechanism": "concept",
                                "drift.pattern": "abrupt", "drift.severity": "medium",
                                "drift.placement.mode": "explicit", "drift.placement.change_points": [1800]})
    s = generate(cfg, config_file_sha256=h)
    assert serialise(s) == serialise(generate(cfg, config_file_sha256=h))      # deterministic stream
    feats = core18_frame(s.stream)
    labels = series_label_source({s.stream_id: s.stream["return"].tolist()})   # observable returns only
    start, stop = 1735, 1900                                     # test segment start, across the change point
    tr = FeedbackTracker.from_config(D, labels, cfg.feedback, start_session=start)
    released = []
    for t in range(start, stop):
        released += tr.advance_to(t)
        y_hat = 0.1 * feats.at[t, "r_lag1"]                      # fixture "model": uses origin-t features only
        tr.record(f"{s.stream_id}:{t}", s.stream_id, t, y_hat, "fixture-0",
                  features_ref=f"core18_v1@{t}", config_ref=s.meta["config_sha256"][:12])
    released += tr.advance_to(stop + 30)
    assert len(released) == stop - start and len(tr.pending()) == 0
    gt = s.ground_truth
    for f in released:
        t = f.record.origin_idx
        assert f.revealed_at_idx == t + 1 + D                     # A-37 timing
        assert f.y_true == s.stream.at[t + 1, "return"] == feats.at[t, "target"]
        assert f.error == pytest.approx(f.y_true - 0.1 * feats.at[t, "r_lag1"], abs=0)
        # ground truth: actual = oracle mean at the origin + the next innovation
        assert f.y_true == pytest.approx(gt.at[t, "oracle_mean"] + gt.at[t + 1, "innovation"], abs=1e-15)
    regimes = {gt.at[f.record.origin_idx, "regime"] for f in released}
    assert regimes == {"A", "B"} and s.meta["change_points"] == [1800]
    first_b = min(f.record.origin_idx for f in released if gt.at[f.record.origin_idx, "regime"] == "B")
    assert first_b == 1800
    fb_b = [f for f in released if f.record.origin_idx == 1800][0]
    assert fb_b.revealed_at_idx == 1801 + D                       # post-drift error first observable at n0+1+D
    assert np.isfinite([f.error for f in released]).all()
