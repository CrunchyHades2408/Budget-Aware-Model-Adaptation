"""Explicit total returns with one status per (stock, session) (A-20; FORECASTING_MODEL_DESIGN §2A.7).

    r_TR(i,t) = ln((C_s(i,t) + D(i,t)) / C_s(i,t-))      t- = previous regular session of the common calendar

C_s = Yahoo `close` (split/bonus-adjusted), D = sum of Yahoo cash dividends with ex-date t. Yahoo `adjclose`
is used only for the cross-check delta = ln(AC_t/AC_t-) - r_TR. The usable return series contains only
VERIFIED and UNVERIFIED values; every other status leaves NaN. No return spans a missing session.

Status rules with NSE evidence (P-37, P-38; DECISION_LOG):
* ordinary day:   the daily return decides (nse.return_outcome): CONFIRMS -> VERIFIED, CONTRADICTS ->
                  MISSING_SOURCE_MISMATCH, no evidence -> UNVERIFIED. Price-level/basis differences are diagnostics.
* dividend day:   a contradicted price return -> MISSING_SOURCE_MISMATCH; failed Adj Close cross-check ->
                  MISSING_DIVIDEND_INCONSISTENT; otherwise VERIFIED only if the price return is confirmed AND the
                  dividend amount is independently checked against an NSE corporate-action record; an NSE amount
                  that differs -> MISSING_DIVIDEND_INCONSISTENT; no NSE amount -> UNVERIFIED.
* share-basis ex-date: corporate_actions.event_outcome (official factor; Yahoo split ratios are never evidence):
                  CONFIRMS -> VERIFIED, CONTRADICTS -> MISSING_EVENT_MISMATCH, else MISSING_UNVERIFIED_EVENT.
Invalid rows (R4 stale/zero-volume, R5 NIFTY gaps, absent rows) are MISSING_DATA whatever NSE shows: NSE values
are never substituted (A-11).

NIFTY 50: price return of Yahoo `close` (index without dividends). Statuses: VERIFIED / UNVERIFIED /
MISSING_SOURCE_MISMATCH / MISSING_DATA.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import corporate_actions as ca
from . import nse as nse_mod
from .schema import (CASH_DIVIDEND, MISSING_DATA, MISSING_DIVIDEND_INCONSISTENT, MISSING_EVENT_MISMATCH,
                     MISSING_SOURCE_MISMATCH, MISSING_UNVERIFIED_EVENT, ORDINARY, SHARE_BASIS_EVENT,
                     UNVERIFIED, USABLE_STATUSES, VERIFIED)

RETURN_COLUMNS = ["date", "symbol", "prev_date", "close", "prev_close", "dividend", "r_price", "r_tr_raw",
                  "r_tr", "event_class", "status", "status_detail", "nse_outcome", "adjclose_delta",
                  "adjclose_tol", "adjclose_ok", "flags"]


def adjclose_tolerance(a: float, r: float, cfg) -> float:
    if a > 0:
        return cfg.tol_adjclose_div_mult * a * (abs(r) + a) + cfg.tol_adjclose_div_add
    return cfg.tol_adjclose_nondiv


def stock_returns(panel, classes: pd.DataFrame, evidence: pd.DataFrame, rcfg,
                  event_registry: dict | None = None) -> pd.DataFrame:
    """``event_registry``: (symbol, session) -> registry check row (corporate_actions.registry_checks) for
    share-basis events; events without an entry can never be VERIFIED."""
    sessions = panel.sessions
    event_registry = event_registry or {}
    tol_div = getattr(rcfg, "tol_dividend_abs", 0.005)
    tol_flog = getattr(rcfg, "tol_factor_log", 1e-3)
    cls_map = {(r.symbol, r.date): r for r in classes.itertuples()} if len(classes) else {}
    ev_map = {(r["symbol"], r["date"]): r for r in evidence.to_dict("records")} if len(evidence) else {}
    rows = []
    for s in panel.symbols:
        c = panel.fields["close"][s]
        ac = panel.fields["adjclose"][s]
        v = panel.valid[s]
        for k, d in enumerate(sessions):
            info = cls_map.get((s, d))
            ecls = info.event_class if info is not None else ORDINARY
            div = float(info.yahoo_dividend) if info is not None and info.yahoo_dividend else 0.0
            row = {"date": d, "symbol": s, "prev_date": sessions[k - 1] if k else None, "close": c[d],
                   "prev_close": c[sessions[k - 1]] if k else np.nan, "dividend": div, "r_price": np.nan,
                   "r_tr_raw": np.nan, "r_tr": np.nan, "event_class": ecls, "status": MISSING_DATA,
                   "status_detail": "", "nse_outcome": "", "adjclose_delta": np.nan, "adjclose_tol": np.nan,
                   "adjclose_ok": None, "flags": ""}
            if k == 0:
                row["status_detail"] = "first session of the window: no previous session (A-12, no backfill)"
                rows.append(row)
                continue
            p = sessions[k - 1]
            if not (v[d] and v[p]):
                why = panel.reason.at[d, s] if not v[d] else f"previous session invalid ({panel.reason.at[p, s]})"
                row["status_detail"] = why
                rows.append(row)
                continue
            r_p = math.log(c[d] / c[p])
            r_tr = math.log((c[d] + div) / c[p])
            row.update({"r_price": r_p, "r_tr_raw": r_tr})
            flags = []
            a = div / c[p] if div else 0.0
            if pd.notna(ac[d]) and pd.notna(ac[p]) and ac[d] > 0 and ac[p] > 0:
                delta = float(math.log(ac[d] / ac[p]) - r_tr)
                tol = adjclose_tolerance(a, r_tr, rcfg)
                ok = bool(abs(delta) <= tol)
                row.update({"adjclose_delta": delta, "adjclose_tol": tol, "adjclose_ok": ok})
                if not ok and ecls != SHARE_BASIS_EVENT:
                    flags.append("ADJCLOSE_INCONSISTENT" + ("_POSSIBLE_MISSING_DIVIDEND" if delta < 0 and a == 0 else ""))
            if abs(r_tr) > rcfg.extreme_abs_return:
                flags.append("EXTREME_RETURN")
            ev = ev_map.get((s, d))
            if ev is not None and "UNEXPLAINED_BASIS" in str(ev.get("diag_flags") or ""):
                flags.append("UNEXPLAINED_BASIS")
            if ecls == SHARE_BASIS_EVENT:
                yf = None if ev is None else ev.get("yahoo_price_factor")
                outcome, why, eflags = ca.event_outcome(None if yf is None or pd.isna(yf) else float(yf),
                                                        event_registry.get((s, d)), tol_flog)
                flags += eflags
                row["nse_outcome"] = outcome
                status = {"CONFIRMS": VERIFIED, "CONTRADICTS": MISSING_EVENT_MISMATCH}.get(outcome,
                                                                                         MISSING_UNVERIFIED_EVENT)
                detail = f"{info.share_basis_actions if info is not None else ''}; {why}"
            elif ecls == CASH_DIVIDEND:
                outcome, why = nse_mod.return_outcome(ev)
                row["nse_outcome"] = outcome
                adj_ok = row["adjclose_ok"]
                nse_div = info.nse_ca_dividend if info is not None else None
                nse_div = None if nse_div is None or pd.isna(nse_div) else float(nse_div)
                if outcome == "CONTRADICTS":
                    status, detail = MISSING_SOURCE_MISMATCH, f"NSE: {why}"
                elif adj_ok is False:
                    status, detail = MISSING_DIVIDEND_INCONSISTENT, (
                        f"Adj Close cross-check failed: delta={row['adjclose_delta']:+.2e} > tol={row['adjclose_tol']:.2e}")
                elif adj_ok is None:
                    status, detail = MISSING_DIVIDEND_INCONSISTENT, "Adj Close unavailable: dividend basis unchecked"
                elif nse_div is not None and abs(nse_div - div) > tol_div:
                    status, detail = MISSING_DIVIDEND_INCONSISTENT, (
                        f"Yahoo dividend {div:g} differs from NSE corporate-action amount {nse_div:g}")
                elif outcome == "CONFIRMS" and nse_div is not None:
                    status, detail = VERIFIED, (f"dividend {div:g} = NSE corporate-action amount; Adj Close "
                                                f"cross-check passed; NSE: {why}")
                else:
                    status = UNVERIFIED
                    detail = (f"dividend {div:g}; Adj Close cross-check passed; "
                              + ("dividend amount not independently checked (no NSE corporate-action record); "
                                 if nse_div is None else "") + f"NSE: {why}")
                    if outcome == "CONFIRMS":
                        flags.append("PRICE_RETURN_CONFIRMED_DIVIDEND_UNCHECKED")
            else:
                outcome, why = nse_mod.return_outcome(ev)
                row["nse_outcome"] = outcome
                status = {"CONFIRMS": VERIFIED, "CONTRADICTS": MISSING_SOURCE_MISMATCH}.get(outcome, UNVERIFIED)
                detail = f"NSE: {why}"
            row["status"], row["status_detail"], row["flags"] = status, detail, ";".join(flags)
            if status in USABLE_STATUSES:
                row["r_tr"] = r_tr
            rows.append(row)
    return pd.DataFrame(rows, columns=RETURN_COLUMNS)


def nifty_returns(panel, evidence: pd.DataFrame) -> pd.DataFrame:
    sessions = panel.sessions
    c, v = panel.nifty_close, panel.nifty_valid
    ev_map = {r["date"]: r for r in evidence.to_dict("records")} if len(evidence) else {}
    rows = []
    for k, d in enumerate(sessions):
        row = {"date": d, "close": c[d], "valid": bool(v[d]), "missing_reason": panel.nifty_reason[d],
               "r_m": np.nan, "status": MISSING_DATA, "status_detail": ""}
        if k == 0:
            row["status_detail"] = "first session of the window"
        elif not (v[d] and v[sessions[k - 1]]):
            row["status_detail"] = panel.nifty_reason[d] or f"previous session: {panel.nifty_reason[sessions[k - 1]]}"
        else:
            outcome, why = nse_mod.return_outcome(ev_map.get(d))
            row["status"] = {"CONFIRMS": VERIFIED, "CONTRADICTS": MISSING_SOURCE_MISMATCH}.get(outcome, UNVERIFIED)
            row["status_detail"] = f"price return (index has no dividends); NSE: {why}"
            if row["status"] in USABLE_STATUSES:
                row["r_m"] = math.log(c[d] / c[sessions[k - 1]])
        rows.append(row)
    return pd.DataFrame(rows)


def wide_usable(returns: pd.DataFrame, sessions: list, symbols: list[str]) -> pd.DataFrame:
    """Session x stock frame of usable total returns (NaN for every non-usable status)."""
    w = returns.pivot(index="date", columns="symbol", values="r_tr")
    return w.reindex(index=sessions, columns=symbols)
