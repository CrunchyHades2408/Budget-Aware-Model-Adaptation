"""Yahoo Finance via yfinance (brief §4: 'use yfinance where available').

Request: ``Ticker.history(start, end, interval='1d', auto_adjust=False, actions=True, back_adjust=False,
repair=False, keepna=True, rounding=False, raise_errors=True)``. These options keep Yahoo's values as
delivered: no yfinance price repair, no auto-adjustment, NaN rows kept, no rounding.

Raw files stored verbatim:
* ``bars.csv``      the DataFrame yfinance returned (Open, High, Low, Close, Adj Close, Volume, Dividends,
                    Stock Splits), written with full float precision and its timezone-aware Date index;
* ``dividends.csv`` / ``splits.csv``  the event series yfinance parsed from the same response (cross-check);
* ``meta.json``     yfinance's history metadata (symbol, exchange, timezone, currency, ...).

Note: yfinance parses Yahoo's JSON before we see it, so ``bars.csv`` is 'as returned by yfinance <version>',
not Yahoo's raw bytes. The ``chart_api`` method keeps Yahoo's raw JSON instead.
"""
from __future__ import annotations

import datetime as dt
import io
import json

import pandas as pd

from .base import (EmptyResponseError, ParsedRaw, RateLimitError, SourceResponse, SymbolNotFoundError,
                   TransientSourceError)

EXCHANGE_TZ = "Asia/Kolkata"
REQUIRED = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]


def _local_dates(idx) -> list[dt.date]:
    ts = pd.to_datetime(pd.Index(idx).astype(str), utc=True)
    return list(ts.tz_convert(EXCHANGE_TZ).date)


class YFinanceSource:
    name = "yahoo"
    method = "yfinance"

    def fetch(self, ticker: str, start: dt.date, end_exclusive: dt.date, timeout: int) -> SourceResponse:
        try:
            import yfinance as yf
            from yfinance import exceptions as yfe
        except ImportError as e:  # pragma: no cover - environment problem
            raise TransientSourceError("yfinance is not installed (pip install -e .[data])") from e
        request = {"method": self.method, "ticker": ticker, "start": start.isoformat(),
                   "end_exclusive": end_exclusive.isoformat(), "interval": "1d", "auto_adjust": False,
                   "actions": True, "back_adjust": False, "repair": False, "keepna": True, "rounding": False,
                   "yfinance_version": getattr(yf, "__version__", None)}
        t = yf.Ticker(ticker)
        try:
            df = t.history(start=start.isoformat(), end=end_exclusive.isoformat(), interval="1d",
                           auto_adjust=False, actions=True, back_adjust=False, repair=False, keepna=True,
                           rounding=False, timeout=timeout, raise_errors=True)
        except yfe.YFRateLimitError as e:
            raise RateLimitError(str(e)) from e
        except (yfe.YFTzMissingError, yfe.YFPricesMissingError, yfe.YFTickerMissingError) as e:
            raise SymbolNotFoundError(str(e)) from e
        except Exception as e:  # network, JSON, Yahoo outage ...
            raise TransientSourceError(f"{type(e).__name__}: {e}") from e
        if df is None or len(df) == 0:
            raise EmptyResponseError(f"{ticker}: yfinance returned no rows")
        # Events and metadata from the SAME response (no second request): yfinance merges the response's dividend
        # and split events into the 'Dividends'/'Stock Splits' columns and keeps the parsed event series on its
        # price-history object. (Ticker.get_dividends() would trigger a separate period='max' request.)
        ph = t._lazy_load_price_history() if hasattr(t, "_lazy_load_price_history") else None
        divs = getattr(ph, "_dividends", None)
        splits = getattr(ph, "_splits", None)
        meta = dict(getattr(ph, "_history_metadata", None) or {})
        divs = divs if isinstance(divs, pd.Series) else pd.Series(dtype=float)
        splits = splits if isinstance(splits, pd.Series) else pd.Series(dtype=float)
        files = {
            "bars.csv": df.to_csv(lineterminator="\n").encode("utf-8"),
            "dividends.csv": pd.Series(divs, name="Dividends").rename_axis("Date").to_csv(
                lineterminator="\n").encode("utf-8"),
            "splits.csv": pd.Series(splits, name="Stock Splits").rename_axis("Date").to_csv(
                lineterminator="\n").encode("utf-8"),
            "meta.json": json.dumps(meta, default=str, indent=1).encode("utf-8"),
        }
        return SourceResponse(raw_files=files, parsed=self.parse_raw(files), request=request)

    def parse_raw(self, files: dict[str, bytes]) -> ParsedRaw:
        notes: list[str] = []
        raw = pd.read_csv(io.BytesIO(files["bars.csv"]))
        date_col = raw.columns[0]
        missing = [c for c in REQUIRED if c not in raw.columns]
        if missing:
            raise ValueError(f"bars.csv lacks required columns: {missing}")
        bars = pd.DataFrame({
            "date": _local_dates(raw[date_col]),
            "open": pd.to_numeric(raw["Open"], errors="coerce"),
            "high": pd.to_numeric(raw["High"], errors="coerce"),
            "low": pd.to_numeric(raw["Low"], errors="coerce"),
            "close": pd.to_numeric(raw["Close"], errors="coerce"),
            "adjclose": pd.to_numeric(raw["Adj Close"], errors="coerce"),
            "volume": pd.to_numeric(raw["Volume"], errors="coerce"),
        })

        def events(name: str, col: str, out: str) -> pd.DataFrame:
            if name not in files or not files[name].strip():
                return pd.DataFrame({"date": [], out: []})
            e = pd.read_csv(io.BytesIO(files[name]))
            if len(e) == 0:
                return pd.DataFrame({"date": [], out: []})
            vals = pd.to_numeric(e[e.columns[-1]], errors="coerce")
            return pd.DataFrame({"date": _local_dates(e[e.columns[0]]), out: vals})

        def from_bars(col: str, out: str) -> pd.DataFrame:
            if col not in raw.columns:
                return pd.DataFrame({"date": [], out: []})
            v = pd.to_numeric(raw[col], errors="coerce").fillna(0)
            m = v != 0
            return pd.DataFrame({"date": _local_dates(raw.loc[m, date_col]), out: v[m].astype(float).values})

        # Union of the events merged into the bars and the event series of the same response (dedup by date)
        dividends, splits = [], []
        for out, col, fname, store in (("amount", "Dividends", "dividends.csv", dividends),
                                       ("ratio", "Stock Splits", "splits.csv", splits)):
            a, b = from_bars(col, out), events(fname, col, out)
            u = pd.concat([a, b], ignore_index=True).drop_duplicates(subset=["date"], keep="first")
            u = u.dropna().sort_values("date").reset_index(drop=True)
            only_series = set(b["date"]) - set(a["date"])
            if only_series:
                notes.append(f"{col}: {len(only_series)} event(s) in the event series but not merged into bars "
                             f"(kept): {sorted(d.isoformat() for d in only_series)[:5]}")
            conflict = a.merge(b, on="date", suffixes=("_bars", "_series"))
            conflict = conflict[(conflict[out + "_bars"] - conflict[out + "_series"]).abs() > 1e-9]
            if len(conflict):
                notes.append(f"{col}: {len(conflict)} amount conflict(s) between bars and event series (bars kept)")
            store.append(u)
        dividends, splits = dividends[0], splits[0]
        meta = json.loads(files.get("meta.json", b"{}") or b"{}")
        return ParsedRaw(bars=bars, dividends=dividends, splits=splits, meta=meta, notes=notes)
