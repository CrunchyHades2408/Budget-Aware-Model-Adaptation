"""Acceptance checks on a downloaded response (brief §4: 'check the actual response before accepting').

A response is ACCEPTED only if it is structurally usable and covers the requested range. Otherwise it is
REJECTED with reasons; its raw files are still preserved as evidence, but builds never use it.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import pandas as pd

from .schema import ACCEPTED, BAR_COLUMNS, REJECTED
from .sources.base import ParsedRaw


@dataclass
class CheckResult:
    status: str
    blocking: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


def check_response(parsed: ParsedRaw, *, symbol: str, ticker: str, start: dt.date, expected_end: dt.date,
                   max_start_gap_days: int, max_end_gap_days: int, min_rows_per_year: int,
                   is_index: bool) -> CheckResult:
    b = parsed.bars
    blocking: list[str] = []
    warnings: list[str] = list(parsed.notes)
    stats: dict = {"n_rows": int(len(b)), "columns": list(b.columns)}
    if len(b) == 0:
        return CheckResult(REJECTED, ["EMPTY_RESPONSE"], warnings, stats)
    missing_cols = [c for c in BAR_COLUMNS if c not in b.columns]
    if missing_cols:
        blocking.append(f"MISSING_COLUMNS:{missing_cols}")
        return CheckResult(REJECTED, blocking, warnings, stats)
    dates = pd.Series(b["date"])
    if dates.isna().any():
        blocking.append(f"UNPARSEABLE_DATES:{int(dates.isna().sum())}")
    d = dates.dropna()
    first, last = min(d), max(d)
    stats.update({"actual_start": first.isoformat(), "actual_end": last.isoformat(),
                  "duplicate_dates": int(d.duplicated().sum()),
                  "unsorted": bool(not d.is_monotonic_increasing),
                  "missing_values": {c: int(b[c].isna().sum()) for c in BAR_COLUMNS if c != "date"},
                  "rows_all_price_null": int(b[["open", "high", "low", "close"]].isna().all(axis=1).sum()),
                  "dividend_events": int(len(parsed.dividends)), "split_events": int(len(parsed.splits))})
    if (first - start).days > max_start_gap_days:
        blocking.append(f"START_GAP:{first.isoformat()}>{start.isoformat()}+{max_start_gap_days}d")
    if (expected_end - last).days > max_end_gap_days:
        blocking.append(f"END_GAP:{last.isoformat()}<{expected_end.isoformat()}-{max_end_gap_days}d")
    out_of_range = int(((d < start) | (d > expected_end)).sum())
    stats["rows_outside_requested_range"] = out_of_range
    if out_of_range:
        warnings.append(f"ROWS_OUTSIDE_RANGE:{out_of_range}")
    if stats["duplicate_dates"]:
        warnings.append(f"DUPLICATE_DATES:{stats['duplicate_dates']}")
    if stats["unsorted"]:
        warnings.append("UNSORTED_DATES")
    span_years = max((last - first).days / 365.25, 1 / 365.25)
    valid_close = int(b["close"].notna().sum())
    stats["valid_close_rows"] = valid_close
    stats["rows_per_year"] = round(valid_close / span_years, 1)
    if span_years >= 0.5 and valid_close / span_years < min_rows_per_year:
        blocking.append(f"LOW_COVERAGE:{stats['rows_per_year']}/yr<{min_rows_per_year}")
    meta_sym = (parsed.meta or {}).get("symbol")
    stats["meta_symbol"] = meta_sym
    if meta_sym and str(meta_sym).upper() != ticker.upper():
        blocking.append(f"SYMBOL_MISMATCH:{meta_sym}!={ticker}")
    cur = (parsed.meta or {}).get("currency")
    stats["currency"] = cur
    if cur and cur != "INR":
        warnings.append(f"UNEXPECTED_CURRENCY:{cur}")
    if not is_index and b["adjclose"].notna().sum() == 0:
        blocking.append("NO_ADJCLOSE")
    return CheckResult(ACCEPTED if not blocking else REJECTED, blocking, warnings, stats)
