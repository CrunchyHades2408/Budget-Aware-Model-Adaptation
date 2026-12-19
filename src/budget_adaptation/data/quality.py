"""Raw-data quality checks (structural and financial). Checks never modify data; they emit issues.

Each issue: symbol, date, check, severity (error | warning | info), action, detail.
'error' issues make the observation invalid in cleaning (MISSING_DATA); warnings are reported for review.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd

ISSUE_COLUMNS = ["symbol", "date", "check", "severity", "action", "detail"]
PRICE = ["open", "high", "low", "close"]
REL_TOL = 1e-4      # tolerance for OHLC bound checks (float32 artefacts in Yahoo prices)


def _issue(rows, symbol, date, check, severity, action, detail=""):
    rows.append({"symbol": symbol, "date": date, "check": check, "severity": severity, "action": action,
                 "detail": detail})


def structural_checks(symbol: str, bars: pd.DataFrame, start: dt.date, end: dt.date) -> list[dict]:
    rows: list[dict] = []
    b = bars
    if not pd.Series(b["date"]).is_monotonic_increasing:
        _issue(rows, symbol, None, "UNSORTED_DATES", "warning", "sorted in cleaning")
    dup = b[b["date"].duplicated(keep=False)]
    for d, g in dup.groupby("date"):
        same = len(g.drop_duplicates(subset=["open", "high", "low", "close", "adjclose", "volume"])) == 1
        _issue(rows, symbol, d, "DUPLICATE_DATE", "info" if same else "error",
               "keep first (identical rows)" if same else "observation invalid (conflicting duplicates)",
               f"{len(g)} rows")
    for _, r in b.iterrows():
        d = r["date"]
        if d < start:
            _issue(rows, symbol, d, "DATE_BEFORE_START", "info", "outside study window; ignored")
        if d > end:
            _issue(rows, symbol, d, "DATE_AFTER_END", "info", "after the build end date; ignored")
        if isinstance(d, dt.date) and d.weekday() >= 5:
            has = bool(pd.notna(r["close"]))
            _issue(rows, symbol, d, "WEEKEND_ROW", "info", "removed from regular calendar (R2a)",
                   "with data" if has else "empty")
        vals = r[PRICE + ["adjclose", "volume"]]
        nums = pd.to_numeric(vals, errors="coerce").astype(float)
        if np.isinf(nums).any():
            _issue(rows, symbol, d, "NON_FINITE_VALUE", "error", "observation invalid", str(list(vals)))
        if r[PRICE].isna().all():
            _issue(rows, symbol, d, "NULL_PRICE_ROW", "info", "no observation on this date")
        elif r[PRICE].isna().any():
            _issue(rows, symbol, d, "PARTIAL_NULL_PRICES", "error", "observation invalid",
                   ",".join(c for c in PRICE if pd.isna(r[c])))
    gaps = pd.Series(sorted(set(b["date"]))).diff().dt.days if len(b) > 1 else pd.Series(dtype=float)
    if len(gaps):
        ds = sorted(set(b["date"]))
        for i, g in enumerate(gaps):
            if pd.notna(g) and g > 5:
                _issue(rows, symbol, ds[i], "LONG_GAP", "warning", "review (unexpected frequency)",
                       f"{int(g)} calendar days since {ds[i - 1]}")
    return rows


def financial_checks(symbol: str, bars: pd.DataFrame, is_index: bool) -> list[dict]:
    rows: list[dict] = []
    b = bars.drop_duplicates(subset="date", keep="first").sort_values("date").reset_index(drop=True)
    o, h, l, c, v, ac = (b[k].astype(float) for k in ("open", "high", "low", "close", "volume", "adjclose"))
    for i, r in b.iterrows():
        d = r["date"]
        if r[PRICE].isna().any():
            continue
        if (r[PRICE] <= 0).any():
            _issue(rows, symbol, d, "NON_POSITIVE_PRICE", "error", "observation invalid", str(list(r[PRICE])))
            continue
        if h[i] < l[i] * (1 - REL_TOL):
            _issue(rows, symbol, d, "HIGH_BELOW_LOW", "error", "observation invalid", f"H={h[i]} L={l[i]}")
            continue
        if not (l[i] * (1 - REL_TOL) <= c[i] <= h[i] * (1 + REL_TOL)):
            _issue(rows, symbol, d, "CLOSE_OUTSIDE_RANGE", "error", "observation invalid",
                   f"C={c[i]} L={l[i]} H={h[i]}")
        if not (l[i] * (1 - REL_TOL) <= o[i] <= h[i] * (1 + REL_TOL)):
            _issue(rows, symbol, d, "OPEN_OUTSIDE_RANGE", "warning", "open not used by targets/features",
                   f"O={o[i]} L={l[i]} H={h[i]}")
        if not is_index:
            if pd.isna(v[i]):
                _issue(rows, symbol, d, "VOLUME_MISSING", "warning", "volume features undefined")
            elif v[i] < 0:
                _issue(rows, symbol, d, "NEGATIVE_VOLUME", "error", "observation invalid", f"V={v[i]}")
            elif v[i] == 0:
                _issue(rows, symbol, d, "ZERO_VOLUME", "warning", "investigated by rules R3/R4",
                       "O=H=L=C" if (o[i] == h[i] == l[i] == c[i]) else "prices moved")
            if pd.notna(ac[i]) and ac[i] > c[i] * (1 + 1e-6):
                _issue(rows, symbol, d, "ADJCLOSE_ABOVE_CLOSE", "warning",
                       "unexpected for backward dividend adjustment", f"AC={ac[i]} C={c[i]}")
    # stale runs: unchanged close for >= 3 consecutive rows with positive volume
    if not is_index:
        same = (c.diff() == 0) & (v > 0)
        run = 0
        for i in range(len(b)):
            run = run + 1 if same.iloc[i] else 0
            if run == 2:
                _issue(rows, symbol, b["date"].iloc[i], "STALE_CLOSE_RUN", "warning", "review",
                       "close unchanged for 3 consecutive rows with positive volume")
    return rows


def issues_frame(rows: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=ISSUE_COLUMNS)
    if len(df):
        df = df.sort_values(["symbol", "date", "check"], key=lambda s: s.astype(str)).reset_index(drop=True)
    return df
