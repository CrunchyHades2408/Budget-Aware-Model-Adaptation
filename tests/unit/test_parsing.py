"""Date parsing and raw-file parsing for both Yahoo methods and the NSE formats."""
import datetime as dt
import io
import zipfile

import pandas as pd

from budget_adaptation.data.nse import _parse_date, parse_nse_file
from budget_adaptation.data.sources.chart_api import ChartApiSource
from budget_adaptation.data.sources.yfinance_source import YFinanceSource
from tests.fixtures import synth


def test_yfinance_dates_are_exchange_local_calendar_dates():
    u = synth.make_universe()
    files = synth.yfinance_files("INFY", u["INFY"], dt.date(2015, 1, 1), dt.date(2015, 2, 1))
    p = YFinanceSource().parse_raw(files)
    assert p.bars["date"].iloc[0] == dt.date(2015, 1, 1)          # 2015-01-01 00:00+05:30 is NOT 2014-12-31
    assert all(isinstance(d, dt.date) for d in p.bars["date"])
    assert list(p.bars.columns) == ["date", "open", "high", "low", "close", "adjclose", "volume"]


def test_yfinance_utc_index_converted_to_ist():
    csv = b"Date,Open,High,Low,Close,Adj Close,Volume\n2015-01-01 18:45:00+00:00,1,1,1,1,1,10\n"
    p = YFinanceSource().parse_raw({"bars.csv": csv})
    assert p.bars["date"].iloc[0] == dt.date(2015, 1, 2)          # 18:45 UTC = 00:15 IST next day


def test_chart_api_parse_and_events():
    u = synth.make_universe()
    p = ChartApiSource().parse_raw({"chart.json": synth.chart_json("LT", u["LT"])})
    assert p.bars["date"].iloc[0] == dt.date(2015, 1, 1)
    assert list(p.splits["ratio"]) == [2.0] and p.splits["date"].iloc[0] == dt.date(2015, 6, 15)
    assert p.meta["symbol"] == "LT.NS"


def test_nse_date_formats():
    assert _parse_date("2024-10-28") == _parse_date("28-Oct-2024") == _parse_date("28-10-2024") == dt.date(2024, 10, 28)


def _zip(name, text):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(name, text)
    return b.getvalue()


def test_nse_formats(tmp_path):
    udiff = ("TradDt,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,TtlTradgVol\n"
             "2024-10-28,RELIANCE,EQ,1,2,1,1330.5,1331,2661.0,100\n2024-10-28,RELIANCE,BE,1,2,1,9,9,9,1\n")
    p = tmp_path / "BhavCopy_NSE_CM_0_0_0_20241028_F_0000.csv.zip"
    p.write_bytes(_zip("x.csv", udiff))
    fmt, recs = parse_nse_file(p, ["RELIANCE"], "NIFTY50")
    assert fmt == "udiff_cm_bhavcopy" and len(recs) == 1 and recs[0]["close"] == 1330.5 and recs[0]["prev"] == 2661.0
    legacy = ("SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP\n"
              "INFY,EQ,1,2,1,1000.5,1000,1990,5,5,15-JUN-2015\n")
    p2 = tmp_path / "cm15JUN2015bhav.csv.zip"
    p2.write_bytes(_zip("cm15JUN2015bhav.csv", legacy))
    fmt, recs = parse_nse_file(p2, ["INFY"], "NIFTY50")
    assert fmt == "legacy_cm_bhavcopy" and recs[0]["date"] == dt.date(2015, 6, 15)
    idx = ("Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,Closing Index Value,Volume\n"
           "Nifty 50,12-08-2016,1,1,1,8672.15,0\nNifty Bank,12-08-2016,1,1,1,1,0\n")
    p3 = tmp_path / "ind_close_all_12082016.csv"
    p3.write_text(idx)
    fmt, recs = parse_nse_file(p3, [], "NIFTY50")
    assert fmt == "ind_close_all" and recs[0]["key"] == "NIFTY50" and recs[0]["close"] == 8672.15


def test_nse_parser_agrees_with_standalone_tool(tmp_path):
    """src/ re-implements the tool's parser (tools/ is not imported by src/); both must agree."""
    import importlib.util
    from tests.conftest import REPO
    spec = importlib.util.spec_from_file_location("nse_validate", REPO / "tools" / "nse_validation" / "nse_validate.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    udiff = ("TradDt,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,TtlTradgVol\n"
             "2022-07-28,TATASTEEL,EQ,100,108,99,107.6,107.5,100.35,123456\n")
    p = tmp_path / "BhavCopy_NSE_CM_0_0_0_20220728_F_0000.csv.zip"
    p.write_bytes(_zip("x.csv", udiff))
    f1, r1 = tool.parse_nse_file(p)
    f2, r2 = parse_nse_file(p, tool.SYMBOLS, tool.INDEX_KEY)
    assert f1 == f2
    keys = ["key", "date", "open", "high", "low", "close", "last", "prev", "volume"]
    assert [{k: r[k] for k in keys} for r in r1] == [{k: r[k] for k in keys} for r in r2]


def test_yfinance_events_union_and_notes():
    bars = (b"Date,Open,High,Low,Close,Adj Close,Volume,Dividends,Stock Splits\n"
            b"2015-06-15 00:00:00+05:30,1,1,1,1,1,10,0.0,2.0\n2015-06-16 00:00:00+05:30,1,1,1,1,1,10,0.0,0.0\n")
    divs = b"Date,Dividends\n2015-06-20 00:00:00+05:30,3.5\n"
    p = YFinanceSource().parse_raw({"bars.csv": bars, "dividends.csv": divs, "splits.csv": b"Date,Stock Splits\n"})
    assert list(p.splits["ratio"]) == [2.0] and list(p.dividends["amount"]) == [3.5]
    assert any("not merged into bars" in n for n in p.notes)


def test_yfinance_fetch_makes_one_request_and_maps_errors(monkeypatch):
    import sys
    import types
    import pytest
    from budget_adaptation.data.sources.base import RateLimitError, SymbolNotFoundError

    class E(Exception):
        pass

    exc = types.SimpleNamespace(YFRateLimitError=type("YFRateLimitError", (E,), {}),
                                YFTzMissingError=type("YFTzMissingError", (E,), {}),
                                YFPricesMissingError=type("YFPricesMissingError", (E,), {}),
                                YFTickerMissingError=type("YFTickerMissingError", (E,), {}))
    calls = []
    behaviour = {"raise": None}

    class T:
        def __init__(self, sym):
            self.sym = sym

        def history(self, **kw):
            calls.append(kw)
            if behaviour["raise"]:
                raise behaviour["raise"]
            idx = pd.DatetimeIndex(["2015-01-01"]).tz_localize("Asia/Kolkata").rename("Date")
            return pd.DataFrame({"Open": [1.0], "High": [1.0], "Low": [1.0], "Close": [1.0], "Adj Close": [1.0],
                                 "Volume": [5], "Dividends": [0.0], "Stock Splits": [0.0]}, index=idx)

        def _lazy_load_price_history(self):
            return types.SimpleNamespace(_dividends=pd.Series(dtype=float), _splits=pd.Series(dtype=float),
                                         _history_metadata={"symbol": self.sym, "currency": "INR"})

    fake = types.ModuleType("yfinance")
    fake.Ticker, fake.exceptions, fake.__version__ = T, exc, "test"
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    monkeypatch.setitem(sys.modules, "yfinance.exceptions", exc)
    r = YFinanceSource().fetch("INFY.NS", dt.date(2015, 1, 1), dt.date(2015, 1, 2), 30)
    assert len(calls) == 1 and calls[0]["auto_adjust"] is False and calls[0]["repair"] is False and calls[0]["keepna"]
    assert r.parsed.meta["symbol"] == "INFY.NS" and len(r.parsed.bars) == 1
    behaviour["raise"] = exc.YFRateLimitError("slow down")
    with pytest.raises(RateLimitError):
        YFinanceSource().fetch("INFY.NS", dt.date(2015, 1, 1), dt.date(2015, 1, 2), 30)
    behaviour["raise"] = exc.YFTzMissingError("delisted")
    with pytest.raises(SymbolNotFoundError):
        YFinanceSource().fetch("XX.NS", dt.date(2015, 1, 1), dt.date(2015, 1, 2), 30)
