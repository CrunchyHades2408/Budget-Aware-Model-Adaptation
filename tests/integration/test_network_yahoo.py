"""Optional live check of the Yahoo source (never part of the ordinary test run).

Run with:  set BAMA_NETWORK_TESTS=1  (Windows)  /  BAMA_NETWORK_TESTS=1  (bash), then pytest -m network
A successful download is NOT a data-quality test; it only shows the source is reachable.
"""
import datetime as dt
import os

import pytest

pytestmark = [pytest.mark.network,
              pytest.mark.skipif(os.environ.get("BAMA_NETWORK_TESTS") != "1", reason="network tests disabled")]


@pytest.mark.parametrize("method", ["yfinance", "chart_api"])
def test_yahoo_small_window(method):
    from budget_adaptation.data.sources import get_source
    src = get_source(method)
    r = src.fetch("INFY.NS", dt.date(2024, 10, 1), dt.date(2024, 11, 1), 30)
    b = r.parsed.bars
    assert len(b) >= 18 and b["close"].notna().sum() >= 18
    assert dt.date(2024, 10, 1) <= min(b["date"]) and max(b["date"]) <= dt.date(2024, 11, 1)
