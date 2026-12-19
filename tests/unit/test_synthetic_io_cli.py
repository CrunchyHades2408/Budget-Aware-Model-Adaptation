"""Synthetic outputs: write-once files, round-trip, provenance; CLI."""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import pytest

from budget_adaptation.synthetic import generate, load_synthetic_config
from budget_adaptation.synthetic.cli import main
from budget_adaptation.synthetic.generator import STREAM_COLUMNS, TRUTH_COLUMNS
from budget_adaptation.synthetic.io import (DETERMINISTIC_FILES, read_ground_truth_csv, read_stream_csv, serialise,
                                            write_stream)
from budget_adaptation.utils.hashing import sha256_file


@pytest.fixture(scope="module")
def s():
    cfg, h = load_synthetic_config()
    cfg = cfg.with_overrides(**{"calibration.n_steps": 100_000, "drift.mechanism": "volatility",
                                "drift.pattern": "gradual", "drift.severity": "low", "seed": 1015})
    return generate(cfg, config_file_sha256=h)


def test_write_once_and_round_trip(s, tmp_path):
    d = write_stream(s, tmp_path)
    assert sorted(p.name for p in d.iterdir()) == sorted([*DETERMINISTIC_FILES, "provenance.json"])
    st, gt = read_stream_csv(d / "stream.csv"), read_ground_truth_csv(d / "ground_truth.csv")
    assert list(st.columns) == STREAM_COLUMNS and list(gt.columns) == TRUTH_COLUMNS
    pd.testing.assert_frame_equal(st, s.stream, check_dtype=False)       # exact float round trip
    np.testing.assert_array_equal(gt["oracle_mean"], s.ground_truth["oracle_mean"])
    assert np.isnan(gt["cond_var_next"].iloc[-1])
    meta = json.loads((d / "ground_truth.json").read_text())
    assert meta["stream_id"] == s.stream_id and meta["config_sha256"] == s.meta["config_sha256"]
    for k in ("seed", "generator_version", "config", "mechanism", "pattern", "severity", "change_points",
              "transitions", "segments", "regime_parameters", "calibration", "events"):
        assert k in meta, k
    prov = json.loads((d / "provenance.json").read_text())
    for name in DETERMINISTIC_FILES:
        assert prov["files_sha256"][name] == sha256_file(d / name)
    with pytest.raises(FileExistsError):
        write_stream(s, tmp_path)                                        # never overwritten
    assert serialise(s)["stream.csv"] == (d / "stream.csv").read_bytes()


def test_no_timestamps_in_deterministic_files(s):
    b = serialise(s)
    for name, data in b.items():
        text = data.decode()
        assert "utc" not in text.lower() and "captured" not in text, name


def test_cli_generate_and_calibrate(tmp_path, capsys):
    assert main(["generate", "--mechanism", "concept", "--pattern", "abrupt", "--severity", "low", "--seed", "1017",
                 "--change-points", "2100", "--out", str(tmp_path)]) == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out["change_points"] == [2100] and out["mechanism"] == "concept"
    assert (tmp_path / out["stream_id"] / "ground_truth.json").exists()
    assert main(["calibrate", "--r2", "0.05"]) == 0
    cal = json.loads(capsys.readouterr().out.strip())
    assert cal["approved"] is True and abs(cal["population"]["r2"] - 0.05) < 1e-9
