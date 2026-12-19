"""Yahoo chart endpoint (v8) via the Python standard library. Raw JSON bytes are stored unchanged.

Fallback for when yfinance is unavailable or broken. Same service that yfinance wraps; same terms
(personal research use; no redistribution).
"""
from __future__ import annotations

import datetime as dt
import json
import urllib.error
import urllib.parse
import urllib.request

import pandas as pd

from .base import (EmptyResponseError, ParsedRaw, RateLimitError, SourceResponse, SymbolNotFoundError,
                   TransientSourceError)

BASE = "https://query2.finance.yahoo.com/v8/finance/chart/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0 Safari/537.36")
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def build_url(ticker: str, start: dt.date, end_exclusive: dt.date) -> str:
    p1 = int(dt.datetime.combine(start, dt.time(0, 0), IST).timestamp())
    p2 = int(dt.datetime.combine(end_exclusive, dt.time(0, 0), IST).timestamp())
    q = urllib.parse.urlencode({"period1": p1, "period2": p2, "interval": "1d", "events": "div,splits",
                                "includeAdjustedClose": "true"})
    return BASE + urllib.parse.quote(ticker) + "?" + q


class ChartApiSource:
    name = "yahoo"
    method = "chart_api"

    def fetch(self, ticker: str, start: dt.date, end_exclusive: dt.date, timeout: int) -> SourceResponse:
        url = build_url(ticker, start, end_exclusive)
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise SymbolNotFoundError(f"HTTP 404 for {ticker}") from e
            if e.code == 429:
                raise RateLimitError(f"HTTP 429 for {ticker}") from e
            raise TransientSourceError(f"HTTP {e.code} for {ticker}") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise TransientSourceError(f"{type(e).__name__}: {e}") from e
        files = {"chart.json": body}
        parsed = self.parse_raw(files)
        if len(parsed.bars) == 0:
            raise EmptyResponseError(f"{ticker}: chart response has no rows")
        return SourceResponse(raw_files=files, parsed=parsed,
                              request={"method": self.method, "ticker": ticker, "url": url,
                                       "start": start.isoformat(), "end_exclusive": end_exclusive.isoformat()})

    def parse_raw(self, files: dict[str, bytes]) -> ParsedRaw:
        doc = json.loads(files["chart.json"])
        chart = doc.get("chart") or {}
        if chart.get("error"):
            err = chart["error"]
            code = (err or {}).get("code", "")
            if str(code).lower() in ("not found", "notfound"):
                raise SymbolNotFoundError(str(err))
            raise TransientSourceError(str(err))
        res = (chart.get("result") or [None])[0]
        if not res:
            raise EmptyResponseError("chart.result empty")
        meta = res.get("meta", {})
        off = int(meta.get("gmtoffset", 19800))
        tz = dt.timezone(dt.timedelta(seconds=off))
        ts = res.get("timestamp") or []
        ind = res.get("indicators", {})
        q = (ind.get("quote") or [{}])[0]
        ac = (ind.get("adjclose") or [{}])[0].get("adjclose") or [None] * len(ts)

        def col(name):
            v = q.get(name) or [None] * len(ts)
            return pd.to_numeric(pd.Series(v, dtype="object"), errors="coerce")

        dates = [dt.datetime.fromtimestamp(t, tz).date() for t in ts]
        bars = pd.DataFrame({"date": dates, "open": col("open"), "high": col("high"), "low": col("low"),
                             "close": col("close"),
                             "adjclose": pd.to_numeric(pd.Series(ac, dtype="object"), errors="coerce"),
                             "volume": col("volume")})
        ev = res.get("events", {}) or {}
        d_rows = [(dt.datetime.fromtimestamp(int(v["date"]), tz).date(), float(v["amount"]))
                  for v in (ev.get("dividends") or {}).values()]
        s_rows = [(dt.datetime.fromtimestamp(int(v["date"]), tz).date(),
                   float(v["numerator"]) / float(v["denominator"]))
                  for v in (ev.get("splits") or {}).values()]
        dividends = pd.DataFrame(sorted(d_rows), columns=["date", "amount"])
        splits = pd.DataFrame(sorted(s_rows), columns=["date", "ratio"])
        return ParsedRaw(bars=bars, dividends=dividends, splits=splits,
                         meta={k: meta.get(k) for k in ("symbol", "currency", "exchangeName", "instrumentType",
                                                       "exchangeTimezoneName", "gmtoffset", "firstTradeDate")})
