"""Shared fixtures: a temporary data directory, a test configuration and a fake (offline) Yahoo source."""
from __future__ import annotations

import datetime as dt
import os
from pathlib import Path

import pytest
import yaml

from budget_adaptation.data.config import load_config
from budget_adaptation.data.sources.base import EmptyResponseError, RateLimitError, TransientSourceError
from budget_adaptation.data.sources.yfinance_source import YFinanceSource
from tests.fixtures import synth

REPO = Path(__file__).resolve().parents[1]


class FakeYahoo(YFinanceSource):
    """Offline stand-in for yfinance that serves the synthetic universe in yfinance's raw-file format."""
    method = "yfinance"

    def __init__(self, universe=None, fail_plan: dict | None = None, truncate_end: dict | None = None,
                 wrong_symbol: set | None = None):
        self.universe = universe or synth.make_universe()
        self.fail_plan = dict(fail_plan or {})       # ticker -> list of exceptions to raise, in order
        self.truncate_end = truncate_end or {}       # ticker -> last date to serve
        self.wrong_symbol = wrong_symbol or set()
        self.calls: list[str] = []

    def fetch(self, ticker, start, end_exclusive, timeout):
        from budget_adaptation.data.sources.base import SourceResponse
        self.calls.append(ticker)
        plan = self.fail_plan.get(ticker)
        if plan:
            raise plan.pop(0)
        sym = next(s for s, t in synth.TICKERS.items() if t == ticker)
        end = min(end_exclusive, self.truncate_end.get(ticker, end_exclusive) + dt.timedelta(days=1))
        files = synth.yfinance_files(sym, self.universe[sym], start, end)
        if ticker in self.wrong_symbol:
            files["meta.json"] = b'{"symbol": "WRONG.NS", "currency": "INR"}'
        return SourceResponse(raw_files=files, parsed=self.parse_raw(files), request={"ticker": ticker})


def write_test_config(tmp: Path, **over) -> Path:
    raw = yaml.safe_load((REPO / "configs" / "data.yaml").read_text())
    raw["paths"]["data_dir"] = str(tmp / "data")
    raw["paths"]["artifacts_dir"] = str(tmp / "artifacts")
    raw["period"] = {"start": "2015-01-01", "end": "2015-07-31"}
    raw["acquisition"]["checks"]["min_rows_per_year"] = 200
    raw["acquisition"]["pause_between_symbols_s"] = 0
    (tmp / "cal").mkdir(exist_ok=True)
    (tmp / "cal" / "special.csv").write_text(
        "date,kind,on_exchange_holiday,source,verification,note\n2015-03-25,test_special,yes,synthetic fixture,test,\n")
    (tmp / "cal" / "holidays.csv").write_text("date,description,source,verification\n")
    raw["calendar"]["special_sessions_file"] = str(tmp / "cal" / "special.csv")
    raw["calendar"]["holidays_file"] = str(tmp / "cal" / "holidays.csv")
    (tmp / "ca.csv").write_text(
        "symbol,ex_date,action,ratio_text,entitlement_new,entitlement_held,issue_price,factor_method,reference_price,"
        "reference_price_source,discovered_price,official_adjustment_factor,source_class,evidence_status,source_ref,"
        "document_path,document_sha256,secondary_refs,notes\n"
        "LT,2015-06-15,split,2:1,2,1,,split_ratio,,,,,yahoo_event,self_referential_only,synthetic fixture,,,,\n"
        "TATASTEEL,2015-07-01,rights,1:10,1,10,50,rights_nse_fo,100,synthetic,,,secondary_press,secondary_only,"
        "synthetic fixture,,,,\n")
    raw["corporate_actions"]["registry_file"] = str(tmp / "ca.csv")
    raw["partitions"] = {"warmup_sessions": 30, "initial_pool_end": "2015-03-31", "validation_start": "2015-04-01",
                         "validation_end": "2015-05-31", "test_start": "2015-06-01"}
    for k, v in over.items():
        raw[k] = v
    p = tmp / "data.yaml"
    p.write_text(yaml.safe_dump(raw, sort_keys=False))
    return p


@pytest.fixture
def cfg(tmp_path):
    os.environ.pop("BAMA_DATA_DIR", None)
    return load_config(write_test_config(tmp_path), root=REPO)


@pytest.fixture
def fake():
    return FakeYahoo()


@pytest.fixture
def no_sleep():
    calls = []
    return calls, (lambda s: calls.append(s))


@pytest.fixture
def downloaded(cfg, fake, no_sleep, monkeypatch):
    """A complete synthetic download, with retrieval time pinned after the last fixture session."""
    from budget_adaptation.data import acquire
    fixed = dt.datetime(2015, 7, 31, 12, 0, tzinfo=dt.timezone.utc)      # 17:30 IST: same-day session complete
    monkeypatch.setattr(acquire, "utc_now", lambda: fixed)
    s = acquire.download_universe(cfg, source=fake, sleep=no_sleep[1], log=lambda *a: None)
    assert s["complete"], s["status"]
    return s
