"""Regular-session calendar (rules R1–R3, B-03). One calendar for all 10 stocks and NIFTY 50.

R1  incomplete current session: a row dated on the retrieval day (IST) is kept only if retrieval happened after
    ``complete_after_ist``; later-dated rows are dropped. The common end is the earliest per-series last
    complete row (so every series covers the whole calendar).
R2a every Saturday/Sunday row is removed (with or without data).
R2b rows listed in the special-sessions file (e.g. Muhurat on an exchange holiday) are removed.
    Rows on dates in the official holiday list are removed as well.
R3  a date on which no stock has positive volume and NIFTY's close is null is an exchange holiday ('filler').
Detected (not removed): weekday sessions with very low relative volume -> SUSPECTED_SPECIAL_SESSION.

Returns between adjacent regular sessions absorb any removed special session's price change.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
CAL_COLUMNS = ["date", "is_regular", "reason", "detail"]


def read_date_list(path: Path) -> pd.DataFrame:
    p = Path(path)
    if not p.exists():
        return pd.DataFrame(columns=["date"])
    df = pd.read_csv(p, dtype=str, comment=None).fillna("")
    if len(df) == 0:
        return pd.DataFrame(columns=list(df.columns) or ["date"])
    df["date"] = pd.to_datetime(df["date"]).dt.date
    return df


def last_complete_date(rows_dates: list[dt.date], retrieved_utc: dt.datetime, complete_after_ist: str) -> dt.date | None:
    r_ist = retrieved_utc.astimezone(IST)
    hh, mm = (int(x) for x in complete_after_ist.split(":"))
    cutoff = r_ist.date() if (r_ist.hour, r_ist.minute) >= (hh, mm) else r_ist.date() - dt.timedelta(days=1)
    ok = [d for d in rows_dates if d <= cutoff]
    return max(ok) if ok else None


def build_calendar(series: dict, *, benchmark: str, start: dt.date, end_cap: dt.date | None,
                   complete_after_ist: str, special_sessions: pd.DataFrame, holidays: pd.DataFrame,
                   suspect_low_volume_ratio: float) -> tuple[pd.DataFrame, dict]:
    """``series``: symbol -> LoadedSeries (parsed bars with retrieval time). Returns (calendar, info)."""
    # R1: per-series last complete row; common end = min over series
    last_complete = {}
    for sym, s in series.items():
        b = s.parsed.bars
        has_data = b.loc[b["close"].notna(), "date"].tolist()
        last_complete[sym] = last_complete_date(has_data, s.retrieved_utc, complete_after_ist)
    if any(v is None for v in last_complete.values()):
        raise ValueError(f"series without complete rows: {[k for k, v in last_complete.items() if v is None]}")
    common_end = min(last_complete.values())
    if end_cap is not None:
        common_end = min(common_end, end_cap)
    all_dates = sorted({d for s in series.values() for d in s.parsed.bars["date"] if start <= d <= common_end})
    special = {r["date"]: r for _, r in special_sessions.iterrows()} if len(special_sessions) else {}
    hol = {r["date"]: r for _, r in holidays.iterrows()} if len(holidays) else {}

    def frame(col: str, only_stocks: bool) -> pd.DataFrame:
        d = {}
        for sym, s in series.items():
            if only_stocks and sym == benchmark:
                continue
            b = s.parsed.bars.drop_duplicates(subset="date", keep="first").set_index("date")
            d[sym] = b[col].astype(float)
        return pd.DataFrame(d).reindex(all_dates)

    vol = frame("volume", only_stocks=True)
    nifty_close = series[benchmark].parsed.bars.drop_duplicates("date").set_index("date")["close"].reindex(all_dates)
    rows = []
    for d in all_dates:
        if d.weekday() >= 5:
            has = bool(vol.loc[d].fillna(0).gt(0).any())
            rows.append((d, False, "WEEKEND_ROW", "special session with data" if has else "empty row"))
        elif d in special:
            r = special[d]
            rows.append((d, False, "SPECIAL_SESSION_LISTED", f"{r.get('kind', '')}; {r.get('verification', '')}"))
        elif d in hol:
            has = bool(vol.loc[d].fillna(0).gt(0).any())
            rows.append((d, False, "SPECIAL_SESSION_ON_HOLIDAY" if has else "HOLIDAY_OFFICIAL_LIST",
                         str(hol[d].get("description", ""))))
        elif (not vol.loc[d].fillna(0).gt(0).any()) and pd.isna(nifty_close.loc[d]):
            rows.append((d, False, "HOLIDAY_FILLER", "no stock volume and NIFTY null (R3)"))
        else:
            rows.append((d, True, "REGULAR", ""))
    cal = pd.DataFrame(rows, columns=CAL_COLUMNS)
    # Suspected special sessions among regular weekdays: median relative volume across stocks
    reg = cal.loc[cal["is_regular"], "date"].tolist()
    v = vol.reindex(reg).where(lambda x: x > 0)
    rel = v / v.rolling(21, min_periods=10).median().shift(1)
    med = rel.median(axis=1)
    suspects = med[med < suspect_low_volume_ratio]
    cal["suspected_special_session"] = cal["date"].isin(set(suspects.index))
    cal.loc[cal["suspected_special_session"], "detail"] = cal.loc[cal["suspected_special_session"], "date"].map(
        lambda d: f"median relative volume {med.loc[d]:.3f} < {suspect_low_volume_ratio}")
    info = {"last_complete_by_series": {k: v.isoformat() for k, v in last_complete.items()},
            "common_end": common_end.isoformat(), "start": start.isoformat(),
            "n_rows_union": len(all_dates), "n_regular": int(cal["is_regular"].sum()),
            "removed_by_reason": cal.loc[~cal["is_regular"], "reason"].value_counts().to_dict(),
            "suspected_special_sessions": [d.isoformat() for d in suspects.index]}
    return cal, info
