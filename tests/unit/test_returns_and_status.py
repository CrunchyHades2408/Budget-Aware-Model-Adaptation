"""Total-return formula, status rules (A-20) and the Adj Close cross-check."""
import datetime as dt
import math
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from budget_adaptation.data import nse as nse_mod
from budget_adaptation.data.clean import CleanPanel
from budget_adaptation.data.returns import adjclose_tolerance, nifty_returns, stock_returns
from budget_adaptation.data.schema import (MISSING_DATA, MISSING_DIVIDEND_INCONSISTENT, MISSING_EVENT_MISMATCH,
                                           MISSING_SOURCE_MISMATCH, MISSING_UNVERIFIED_EVENT, UNVERIFIED, VERIFIED)

D = dt.date
RC = SimpleNamespace(tol_adjclose_nondiv=1e-4, tol_adjclose_div_mult=1.5, tol_adjclose_div_add=1e-4,
                     extreme_abs_return=0.15)
S = [D(2020, 1, 1), D(2020, 1, 2), D(2020, 1, 3), D(2020, 1, 6), D(2020, 1, 7)]


def panel(close, adj=None, valid=None, nifty=None):
    close = pd.DataFrame({"A": close}, index=S, dtype=float)
    adj = pd.DataFrame({"A": adj if adj is not None else close["A"].values}, index=S, dtype=float)
    valid = pd.DataFrame({"A": valid if valid is not None else [True] * len(S)}, index=S)
    ones = pd.DataFrame({"A": [1.0] * len(S)}, index=S)
    nc = pd.Series(nifty if nifty is not None else [100, 101, 102, 103, 104], index=S, dtype=float)
    return CleanPanel(sessions=S, fields={"close": close, "adjclose": adj, "high": ones, "low": ones,
                                          "open": ones, "volume": ones * 10}, valid=valid, volume_valid=valid,
                      reason=pd.DataFrame({"A": ["" if v else "ROW_ABSENT_OR_NULL" for v in valid["A"]]}, index=S),
                      nifty_close=nc, nifty_valid=nc.notna(),
                      nifty_reason=pd.Series(["" if pd.notna(x) else "NIFTY_NULL" for x in nc], index=S))


def classes(rows):
    return pd.DataFrame(rows, columns=["symbol", "date", "event_class", "yahoo_dividend", "yahoo_split_ratio",
                                       "share_basis_actions", "nse_ca_dividend", "sources", "mapped_to_next_session"])


NO_EV = pd.DataFrame(columns=nse_mod.EVIDENCE_COLUMNS)


def test_hand_computed_total_and_price_returns():
    close = [100, 102, 98, 99, 101]
    # dividend 2.0 ex on S[2]; Yahoo-style adjclose: factor (1 - 2/102) before S[2]
    f = 1 - 2 / 102
    adj = [100 * f, 102 * f, 98, 99, 101]
    r = stock_returns(panel(close, adj), classes([("A", S[2], "cash_dividend", 2.0, None, "", None, "yahoo", False)]),
                      NO_EV, RC).set_index("date")
    assert r.loc[S[0], "status"] == MISSING_DATA and np.isnan(r.loc[S[0], "r_tr"])        # first session
    assert r.loc[S[1], "r_tr"] == pytest.approx(math.log(102 / 100), abs=1e-15)
    assert r.loc[S[2], "r_price"] == pytest.approx(math.log(98 / 102), abs=1e-15)
    assert r.loc[S[2], "r_tr"] == pytest.approx(math.log((98 + 2) / 102), abs=1e-15)         # explicit total return
    assert r.loc[S[2], "status"] == UNVERIFIED and bool(r.loc[S[2], "adjclose_ok"])
    a = 2 / 102
    assert abs(r.loc[S[2], "adjclose_delta"]) <= 1.5 * a * (abs(r.loc[S[2], "r_tr"]) + a) + 1e-4
    # the delta is NOT zero: Adj Close and the explicit total return are not identical (A-20 §2A.2)
    assert abs(r.loc[S[2], "adjclose_delta"]) > 1e-6


def test_no_return_across_a_missing_session():
    r = stock_returns(panel([100, 101, 102, 103, 104], valid=[True, True, False, True, True]), classes([]), NO_EV,
                      RC).set_index("date")
    assert r.loc[S[2], "status"] == MISSING_DATA and r.loc[S[3], "status"] == MISSING_DATA
    assert np.isnan(r.loc[S[2], "r_tr"]) and np.isnan(r.loc[S[3], "r_tr"])                  # no two-session return
    assert r.loc[S[4], "status"] == UNVERIFIED


def test_dividend_with_inconsistent_adjclose_is_missing():
    adj = [90, 91, 98, 99, 101]           # jump inconsistent with a 2.0 dividend
    r = stock_returns(panel([100, 102, 98, 99, 101], adj),
                      classes([("A", S[2], "cash_dividend", 2.0, None, "", None, "yahoo", False)]), NO_EV, RC)
    assert r.set_index("date").loc[S[2], "status"] == MISSING_DIVIDEND_INCONSISTENT


def test_share_basis_event_without_nse_is_missing():
    r = stock_returns(panel([100, 101, 102, 103, 104]),
                      classes([("A", S[3], "share_basis_event", 0.0, 2.0, "split[yahoo]", None, "yahoo", False)]),
                      NO_EV, RC).set_index("date")
    assert r.loc[S[3], "status"] == MISSING_UNVERIFIED_EVENT and np.isnan(r.loc[S[3], "r_tr"])
    assert not np.isnan(r.loc[S[3], "r_tr_raw"])                                           # audit trail kept


def ev(date, **kw):
    row = {c: None for c in nse_mod.EVIDENCE_COLUMNS}
    row.update({"symbol": "A", "date": date}, **kw)
    return pd.DataFrame([row])


@pytest.mark.parametrize("kw,expected", [
    ({"return_ok": True, "r_nse_method": "nse_file_pair"}, VERIFIED),
    # P-37: a price-level (basis) difference no longer decides anything when the return matches
    ({"return_ok": True, "price_level_ok": False, "price_rel_diff": -0.0857, "r_nse_method": "nse_file_pair"},
     VERIFIED),
    ({"return_ok": False, "r_yahoo": 0.0, "r_nse": 0.0317, "r_nse_method": "nse_file_pair"}, MISSING_SOURCE_MISMATCH),
    ({"price_level_ok": True}, UNVERIFIED),                        # no return evidence
    ({"price_level_ok": False, "price_rel_diff": 0.01}, UNVERIFIED),  # price level alone is never evidence
])
def test_ordinary_day_with_nse_evidence(kw, expected):
    r = stock_returns(panel([100, 101, 102, 103, 104]), classes([]), ev(S[2], **kw), RC).set_index("date")
    assert r.loc[S[2], "status"] == expected


def test_adjclose_tolerance_formula():
    assert adjclose_tolerance(0.0, 0.03, RC) == 1e-4
    assert adjclose_tolerance(0.01, 0.03, RC) == pytest.approx(1.5 * 0.01 * 0.04 + 1e-4)


def test_nifty_price_returns_and_missing():
    p = panel([100, 101, 102, 103, 104], nifty=[100, 101, np.nan, 103, 104])
    n = nifty_returns(p, NO_EV).set_index("date")
    assert n.loc[S[1], "r_m"] == pytest.approx(math.log(1.01))
    assert np.isnan(n.loc[S[2], "r_m"]) and np.isnan(n.loc[S[3], "r_m"])     # not imputed, no 2-session return
    assert n.loc[S[2], "status"] == MISSING_DATA
