"""Configuration matches the approved decisions; data directory guard (A-03)."""
import datetime as dt

import pytest

from budget_adaptation.data.config import load_config
from budget_adaptation.utils.paths import is_onedrive_path, resolve_data_dir


def test_repo_config_matches_approved_decisions():
    cfg = load_config()
    assert [s.symbol for s in cfg.universe.stocks] == ["ICICIBANK", "INFY", "RELIANCE", "MARUTI", "SUNPHARMA",
                                                       "HINDUNILVR", "BHARTIARTL", "TATASTEEL", "LT", "TITAN"]  # A-10
    assert cfg.universe.benchmark.yahoo == "^NSEI"
    assert "NTPC" not in [s.symbol for s in cfg.universe.all]
    assert cfg.period.start == dt.date(2015, 1, 1) and cfg.period.end == "latest"                      # A-12
    p = cfg.partitions                                                                                  # A-21
    assert (p.warmup_sessions, p.initial_pool_end, p.validation_start, p.validation_end, p.test_start) == (
        30, dt.date(2018, 12, 31), dt.date(2019, 1, 1), dt.date(2021, 12, 31), dt.date(2022, 1, 1))
    assert cfg.acquisition.method == "yfinance"


def test_partition_boundaries_must_be_ordered(tmp_path):
    from tests.conftest import REPO, write_test_config
    p = write_test_config(tmp_path, partitions={"warmup_sessions": 30, "initial_pool_end": "2019-06-01",
                                                "validation_start": "2019-01-01", "validation_end": "2021-12-31",
                                                "test_start": "2022-01-01"})
    with pytest.raises(Exception):
        load_config(p, root=REPO)


def test_onedrive_guard(tmp_path, monkeypatch):
    monkeypatch.delenv("BAMA_DATA_DIR", raising=False)
    od = tmp_path / "OneDrive" / "Desktop" / "x"
    assert is_onedrive_path(od)
    with pytest.raises(ValueError):
        resolve_data_dir(str(od), tmp_path)
    assert resolve_data_dir(str(od), tmp_path, allow_onedrive=True) == od.resolve()
    assert resolve_data_dir("data", tmp_path) == (tmp_path / "data").resolve()
    monkeypatch.setenv("BAMA_DATA_DIR", str(tmp_path / "elsewhere"))
    assert resolve_data_dir("data", tmp_path) == (tmp_path / "elsewhere").resolve()
