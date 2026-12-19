"""Common types for source adapters."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Protocol

import pandas as pd


class SourceError(Exception):
    """Base class for acquisition failures. A failure is never treated as an empty dataset."""
    kind = "error"


class TransientSourceError(SourceError):
    kind = "transient"


class RateLimitError(SourceError):
    kind = "rate_limit"


class SymbolNotFoundError(SourceError):
    kind = "symbol_not_found"


class EmptyResponseError(SourceError):
    kind = "empty_response"


@dataclass
class ParsedRaw:
    """Raw files parsed into canonical frames (no cleaning, no reordering, no de-duplication)."""
    bars: pd.DataFrame          # schema.BAR_COLUMNS (date = exchange-local calendar date)
    dividends: pd.DataFrame     # schema.DIVIDEND_COLUMNS
    splits: pd.DataFrame        # schema.SPLIT_COLUMNS (ratio = numerator/denominator, e.g. 2.0 for 1:1 bonus)
    meta: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


@dataclass
class SourceResponse:
    """What a source returned: raw files (bytes, stored verbatim) + their parsed view."""
    raw_files: dict[str, bytes]
    parsed: ParsedRaw
    request: dict


class Source(Protocol):
    name: str
    method: str

    def fetch(self, ticker: str, start: dt.date, end_exclusive: dt.date, timeout: int) -> SourceResponse: ...

    def parse_raw(self, files: dict[str, bytes]) -> ParsedRaw: ...
