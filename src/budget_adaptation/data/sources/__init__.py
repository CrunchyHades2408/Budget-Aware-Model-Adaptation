"""Source adapters. Each adapter returns the raw files exactly as received plus a parser for them."""
from .base import (EmptyResponseError, RateLimitError, SourceError, SourceResponse, SymbolNotFoundError,
                   TransientSourceError)

__all__ = ["EmptyResponseError", "RateLimitError", "SourceError", "SourceResponse", "SymbolNotFoundError",
           "TransientSourceError", "get_source"]


def get_source(method: str):
    if method == "yfinance":
        from .yfinance_source import YFinanceSource
        return YFinanceSource()
    if method == "chart_api":
        from .chart_api import ChartApiSource
        return ChartApiSource()
    raise ValueError(f"unknown acquisition method: {method}")
