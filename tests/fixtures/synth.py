"""Deterministic synthetic 'Yahoo-like' raw data for tests (no network). NOT real market data.

Injected anomalies (all dates in 2015):
* 02-28 (Sat)  empty weekend row in every series                      -> R2a
* 03-06        holiday filler: all stocks frozen, volume 0, NIFTY null  -> R3
* 03-25        listed special session (low volume) in every series     -> R2b (listed in the test special file)
* 04-15        INFY frozen at previous close with zero volume          -> R4 defect (MISSING_DATA)
* 05-04        NIFTY close null while stocks trade                     -> R5
* 05-20        SUNPHARMA cash dividend 5.0 (consistent Adj Close)      -> cash_dividend, UNVERIFIED
* 05-27        HINDUNILVR cash dividend 4.0 with corrupted Adj Close   -> MISSING_DIVIDEND_INCONSISTENT
* 06-15        LT 2:1 split (Yahoo split event; close split-adjusted)  -> share_basis_event (NSE decides)
* 07-01        TATASTEEL rights (registry only)                        -> MISSING_UNVERIFIED_EVENT
* 04-22        MARUTI high below low                                   -> INVALID_VALUES
* 04-29        TITAN duplicated identical row                          -> info only
"""
from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pandas as pd

STOCKS = ["ICICIBANK", "INFY", "RELIANCE", "MARUTI", "SUNPHARMA", "HINDUNILVR", "BHARTIARTL", "TATASTEEL", "LT", "TITAN"]
BENCH = "NIFTY50"
TICKERS = {**{s: f"{s}.NS" for s in STOCKS}, BENCH: "^NSEI"}
START, END = dt.date(2015, 1, 1), dt.date(2015, 7, 31)
D = dt.date
WEEKEND_EMPTY = D(2015, 2, 28)
FILLER = D(2015, 3, 6)
SPECIAL = D(2015, 3, 25)
DEFECT = (D(2015, 4, 15), "INFY")
NIFTY_NULL = D(2015, 5, 4)
DIV_OK = (D(2015, 5, 20), "SUNPHARMA", 5.0)
DIV_BAD = (D(2015, 5, 27), "HINDUNILVR", 4.0)
SPLIT = (D(2015, 6, 15), "LT", 2.0)
RIGHTS = (D(2015, 7, 1), "TATASTEEL")
HBL = (D(2015, 4, 22), "MARUTI")
DUP = (D(2015, 4, 29), "TITAN")


def weekdays(a: dt.date, b: dt.date) -> list[dt.date]:
    return [d.date() for d in pd.bdate_range(a, b)]


def make_universe(seed: int = 7) -> dict[str, dict]:
    """symbol -> {'bars': DataFrame(date, open, high, low, close, adjclose, volume), 'dividends', 'splits'}"""
    rng = np.random.default_rng(seed)
    dates = sorted(set(weekdays(START, END)) | {WEEKEND_EMPTY})
    n = len(dates)
    mkt = rng.normal(0.0003, 0.01, n)
    out = {}
    for k, sym in enumerate(STOCKS + [BENCH]):
        is_idx = sym == BENCH
        eps = rng.normal(0, 0.012, n)
        r = mkt + (0 if is_idx else eps)
        level = 8000.0 if is_idx else 100.0 + 50 * k
        close = level * np.exp(np.cumsum(r))
        hi = close * np.exp(np.abs(rng.normal(0, 0.006, n)))
        lo = close * np.exp(-np.abs(rng.normal(0, 0.006, n)))
        op = np.clip(close * np.exp(rng.normal(0, 0.004, n)), lo, hi)
        vol = np.round(rng.lognormal(14, 0.3, n)) if not is_idx else np.round(rng.lognormal(12, 0.2, n))
        b = pd.DataFrame({"date": dates, "open": op, "high": hi, "low": lo, "close": close, "volume": vol})
        divs, splits = [], []
        out[sym] = {"bars": b, "dividends": divs, "splits": splits}
    # ---- anomalies
    for sym, o in out.items():
        b = o["bars"]
        i = b.index[b["date"] == WEEKEND_EMPTY][0]
        b.loc[i, ["open", "high", "low", "close", "volume"]] = np.nan
        j = b.index[b["date"] == FILLER][0]
        if sym == BENCH:
            b.loc[j, ["open", "high", "low", "close", "volume"]] = np.nan
        else:
            pc = b.loc[j - 1, "close"]
            b.loc[j, ["open", "high", "low", "close"]] = pc
            b.loc[j, "volume"] = 0
        s = b.index[b["date"] == SPECIAL][0]
        b.loc[s, "volume"] = np.round(b.loc[s, "volume"] * 0.05)
    b = out[DEFECT[1]]["bars"]; i = b.index[b["date"] == DEFECT[0]][0]
    b.loc[i, ["open", "high", "low", "close"]] = b.loc[i - 1, "close"]; b.loc[i, "volume"] = 0
    b = out[BENCH]["bars"]; i = b.index[b["date"] == NIFTY_NULL][0]
    b.loc[i, ["open", "high", "low", "close", "volume"]] = np.nan
    b = out[HBL[1]]["bars"]; i = b.index[b["date"] == HBL[0]][0]
    b.loc[i, "high"], b.loc[i, "low"] = b.loc[i, "low"] * 0.99, b.loc[i, "high"]
    # split: raw price halves on the ex-date; Yahoo 'close' is split-adjusted, so it is continuous; volume scaled
    out[SPLIT[1]]["splits"].append((SPLIT[0], SPLIT[2]))
    # dividends
    out[DIV_OK[1]]["dividends"].append((DIV_OK[0], DIV_OK[2]))
    out[DIV_BAD[1]]["dividends"].append((DIV_BAD[0], DIV_BAD[2]))
    # adjclose: Yahoo-style backward multiplicative factor (1 - D/C_prev) applied before each ex-date
    for sym, o in out.items():
        b = o["bars"]
        ac = b["close"].copy()
        for d, amt in o["dividends"]:
            i = b.index[b["date"] == d][0]
            prev = b.loc[:i - 1, "close"].dropna().iloc[-1]
            f = 1 - amt / prev
            if sym == DIV_BAD[1]:
                f = 1 - 3 * amt / prev          # corrupted adjustment
            ac.loc[:i - 1] = ac.loc[:i - 1] * f
        b["adjclose"] = ac
    # duplicate identical row
    b = out[DUP[1]]["bars"]; i = b.index[b["date"] == DUP[0]][0]
    out[DUP[1]]["bars"] = pd.concat([b.loc[:i], b.loc[[i]], b.loc[i + 1:]]).reset_index(drop=True)
    return out


def yfinance_files(sym: str, o: dict, start: dt.date, end_excl: dt.date) -> dict[str, bytes]:
    b = o["bars"]
    b = b[(b["date"] >= start) & (b["date"] < end_excl)]
    idx = pd.DatetimeIndex(pd.to_datetime(b["date"])).tz_localize("Asia/Kolkata")
    dv = {d: a for d, a in o["dividends"]}
    sp = {d: r for d, r in o["splits"]}
    df = pd.DataFrame({"Open": b["open"].values, "High": b["high"].values, "Low": b["low"].values,
                       "Close": b["close"].values, "Adj Close": b["adjclose"].values, "Volume": b["volume"].values,
                       "Dividends": [dv.get(d, 0.0) for d in b["date"]],
                       "Stock Splits": [sp.get(d, 0.0) for d in b["date"]]}, index=idx.rename("Date"))
    def ev(rows, name):
        s = pd.Series([v for _, v in rows], index=pd.DatetimeIndex(pd.to_datetime([d for d, _ in rows]))
                      .tz_localize("Asia/Kolkata").rename("Date"), name=name, dtype=float)
        return s.to_csv(lineterminator="\n").encode()
    return {"bars.csv": df.to_csv(lineterminator="\n").encode(), "dividends.csv": ev(o["dividends"], "Dividends"),
            "splits.csv": ev(o["splits"], "Stock Splits"),
            "meta.json": json.dumps({"symbol": TICKERS[sym], "currency": "INR"}).encode()}


def chart_json(sym: str, o: dict) -> bytes:
    b = o["bars"].drop_duplicates("date")
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    ts = [int(dt.datetime.combine(d, dt.time(9, 15), ist).timestamp()) for d in b["date"]]
    nz = lambda s: [None if pd.isna(x) else float(x) for x in s]
    doc = {"chart": {"error": None, "result": [{
        "meta": {"symbol": TICKERS[sym], "currency": "INR", "gmtoffset": 19800, "exchangeTimezoneName": "Asia/Kolkata"},
        "timestamp": ts,
        "events": {"dividends": {str(t): {"amount": a, "date": int(dt.datetime.combine(d, dt.time(9, 15), ist).timestamp())}
                                 for (d, a), t in zip(o["dividends"], range(len(o["dividends"])))},
                   "splits": {str(t): {"date": int(dt.datetime.combine(d, dt.time(9, 15), ist).timestamp()),
                                       "numerator": r, "denominator": 1.0, "splitRatio": f"{r}:1"}
                              for (d, r), t in zip(o["splits"], range(len(o["splits"])))}},
        "indicators": {"quote": [{"open": nz(b["open"]), "high": nz(b["high"]), "low": nz(b["low"]),
                                  "close": nz(b["close"]), "volume": nz(b["volume"])}],
                       "adjclose": [{"adjclose": nz(b["adjclose"])}]}}]}}
    return json.dumps(doc).encode()
