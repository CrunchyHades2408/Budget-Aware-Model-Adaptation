"""Cleaning on the regular-session calendar (rules R4, R5, R6; B-03). Raw data are never modified.

Outputs wide frames indexed by regular session (columns = symbols) plus a long exclusion log.
* No forward-filling, no artificial sessions.
* R4: a stock row with O=H=L=C equal to the previous valid close and zero volume, on a session where other
  series traded (positive volume elsewhere, or NIFTY moved), is a data defect -> MISSING_DATA.
* R5: NIFTY close null (or invalid) on a regular session -> NIFTY missing (never imputed).
* R6: NIFTY volume is never used.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .quality import REL_TOL

FIELDS = ["open", "high", "low", "close", "adjclose", "volume"]


@dataclass
class CleanPanel:
    sessions: list                      # regular sessions (sorted)
    fields: dict[str, pd.DataFrame]     # field -> (session x stock)
    valid: pd.DataFrame                 # bool (session x stock)
    volume_valid: pd.DataFrame          # bool: volume > 0 and finite on a valid session
    reason: pd.DataFrame                # str: '' if valid else missing reason
    nifty_close: pd.Series
    nifty_valid: pd.Series
    nifty_reason: pd.Series
    exclusions: pd.DataFrame = field(default_factory=pd.DataFrame)

    @property
    def symbols(self) -> list[str]:
        return list(self.valid.columns)

    def long(self) -> pd.DataFrame:
        parts = []
        for f, df in self.fields.items():
            parts.append(df.stack(future_stack=True).rename(f))
        out = pd.concat(parts, axis=1)
        out["valid"] = self.valid.stack(future_stack=True)
        out["volume_valid"] = self.volume_valid.stack(future_stack=True)
        out["missing_reason"] = self.reason.stack(future_stack=True)
        out.index.names = ["date", "symbol"]
        return out.reset_index()


def clean_panel(series: dict, calendar: pd.DataFrame, *, benchmark: str, raw_issues: pd.DataFrame) -> CleanPanel:
    sessions = calendar.loc[calendar["is_regular"], "date"].tolist()
    stocks = [s for s in series if s != benchmark]
    err = raw_issues[raw_issues["severity"] == "error"] if len(raw_issues) else raw_issues
    err_keys = {(r.symbol, r.date): r.check for r in err.itertuples()} if len(err) else {}

    fields = {f: pd.DataFrame(index=sessions, columns=stocks, dtype=float) for f in FIELDS}
    present = pd.DataFrame(False, index=sessions, columns=stocks)
    for s in stocks:
        b = series[s].parsed.bars.drop_duplicates(subset="date", keep="first").set_index("date")
        b = b.reindex(sessions)
        for f in FIELDS:
            fields[f][s] = b[f].astype(float)
        present[s] = b["close"].notna()
    nb = series[benchmark].parsed.bars.drop_duplicates(subset="date", keep="first").set_index("date").reindex(sessions)
    nifty_close = nb["close"].astype(float)

    reason = pd.DataFrame("", index=sessions, columns=stocks)
    valid = pd.DataFrame(True, index=sessions, columns=stocks)
    log = []

    def mark(d, s, why, detail=""):
        if valid.at[d, s]:
            valid.at[d, s] = False
            reason.at[d, s] = why
            log.append({"date": d, "symbol": s, "reason": why, "detail": detail})

    # Absent / null rows and rows invalidated by raw-data errors
    for s in stocks:
        for d in sessions:
            if not present.at[d, s]:
                mark(d, s, "ROW_ABSENT_OR_NULL", "no Yahoo observation on a regular session")
            elif (s, d) in err_keys:
                mark(d, s, "INVALID_VALUES", err_keys[(s, d)])

    # NIFTY validity and its return (needed for R4's 'market moved' test)
    nifty_valid = nifty_close.notna() & (nifty_close > 0)
    nifty_reason = pd.Series(np.where(nifty_valid, "", "NIFTY_NULL_ON_REGULAR_SESSION"), index=sessions)
    for d in sessions:
        if (benchmark, d) in err_keys and nifty_valid.at[d]:
            nifty_valid.at[d] = False
            nifty_reason.at[d] = "INVALID_VALUES:" + err_keys[(benchmark, d)]
    nifty_prev = nifty_close.where(nifty_valid).shift(1)
    nifty_moved = (nifty_valid & nifty_prev.notna() & (np.abs(np.log(nifty_close / nifty_prev)) > 1e-9))

    vol = fields["volume"]
    any_volume = vol.where(valid).fillna(0).gt(0)
    # R4: stale zero-volume rows (compare with the previous *valid* close of the same stock)
    for s in stocks:
        o, h, l, c, v = (fields[f][s] for f in ("open", "high", "low", "close", "volume"))
        prev_valid_close = c.where(valid[s]).ffill().shift(1)   # lookup of an earlier observed value, not a fill
        for d in sessions:
            if not valid.at[d, s]:
                continue
            flat = (o[d] == h[d] == l[d] == c[d])
            if flat and (v[d] == 0 or pd.isna(v[d])) and pd.notna(prev_valid_close[d]) and \
                    abs(c[d] / prev_valid_close[d] - 1) < REL_TOL:
                others_traded = bool(any_volume.loc[d].drop(s).any())
                if others_traded or bool(nifty_moved.at[d]):
                    mark(d, s, "STALE_ZERO_VOLUME_DEFECT",
                         f"O=H=L=C={c[d]} vol=0 while market traded (R4)")
    volume_valid = valid & vol.gt(0) & np.isfinite(vol)
    exclusions = pd.DataFrame(log, columns=["date", "symbol", "reason", "detail"])
    for d in sessions:
        if not nifty_valid.at[d]:
            exclusions.loc[len(exclusions)] = [d, benchmark, nifty_reason.at[d], "R5: NIFTY not imputed"]
    return CleanPanel(sessions=sessions, fields=fields, valid=valid, volume_valid=volume_valid, reason=reason,
                      nifty_close=nifty_close, nifty_valid=nifty_valid, nifty_reason=nifty_reason,
                      exclusions=exclusions)
