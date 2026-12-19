"""Leakage tests (A-20 §2A.5 mandatory point-in-time test; spec §6.3).

1. As-of adjustment: rebuild the dataset from data as it would have looked at origin s (rows <= s only, prices
   on the share basis of that day, i.e. not yet adjusted for later splits, and without later dividends and
   events). Features at s must equal those computed from the fully adjusted history.
2. Future perturbation: changing any data after s must not change any feature, return or status at <= s.
3. Target alignment: the target of origin t is exactly the usable return of the next regular session.
4. The data layer fits nothing (no scalers or learned transforms).
"""
from __future__ import annotations

import copy
import datetime as dt
import pathlib

import numpy as np
import pandas as pd
import pytest

from budget_adaptation.data import acquire
from budget_adaptation.data.config import load_config
from budget_adaptation.data.pipeline import build
from budget_adaptation.features.core import FEATURES
from tests.conftest import REPO, FakeYahoo, write_test_config
from tests.fixtures import synth


def run_build(tmp: pathlib.Path, universe, retrieved: dt.datetime, end: dt.date) -> pd.DataFrame:
    tmp.mkdir(parents=True, exist_ok=True)
    p = write_test_config(tmp)
    cfg = load_config(p, root=REPO)
    cfg.period.end = end
    old = acquire.utc_now
    acquire.utc_now = lambda: retrieved
    try:
        s = acquire.download_universe(cfg, source=FakeYahoo(universe=universe), sleep=lambda x: None,
                                      log=lambda *a: None)
    finally:
        acquire.utc_now = old
    assert s["complete"], s["status"]
    res = build(cfg, log=lambda *a: None)
    return pd.read_csv(res.build_dir / "features.csv", parse_dates=["date"]), \
        pd.read_csv(res.build_dir / "returns.csv", parse_dates=["date"])


def asof_universe(u: dict, s: dt.date) -> dict:
    out = copy.deepcopy(u)
    for sym, o in out.items():
        b = o["bars"]
        later_splits = [(d, r) for d, r in o["splits"] if d > s]
        f = float(np.prod([r for _, r in later_splits])) if later_splits else 1.0
        later_divs = [(d, a) for d, a in o["dividends"] if d > s]
        keep = b["date"] <= s
        b = b.loc[keep].copy()
        for c in ("open", "high", "low", "close"):
            b[c] = b[c] * f                                    # price on that day's share basis
        b["volume"] = b["volume"] / f
        # Adj Close as of s: undo the adjustment for dividends that had not yet happened
        ac = b["adjclose"] * f
        for d, amt in later_divs:
            i = u[sym]["bars"].index[u[sym]["bars"]["date"] == d][0]
            prev = u[sym]["bars"].loc[:i - 1, "close"].dropna().iloc[-1]
            fac = 1 - (3 if sym == synth.DIV_BAD[1] else 1) * amt / prev
            ac = ac / fac
        b["adjclose"] = ac
        o["bars"] = b
        o["dividends"] = [(d, a) for d, a in o["dividends"] if d <= s]
        o["splits"] = [(d, r) for d, r in o["splits"] if d <= s]
    return out


ORIGINS = [dt.date(2015, 5, 22), dt.date(2015, 6, 12), dt.date(2015, 7, 15)]
LATE = dt.datetime(2015, 8, 1, 12, 0, tzinfo=dt.timezone.utc)


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    u = synth.make_universe()
    return u, run_build(tmp_path_factory.mktemp("full"), u, LATE, dt.date(2015, 7, 31))


@pytest.mark.parametrize("s", ORIGINS)
def test_point_in_time_adjustment(full, tmp_path, s):
    u, (feat_full, _) = full
    ret = dt.datetime.combine(s, dt.time(12, 0), dt.timezone.utc)       # 17:30 IST on day s: session s complete
    feat_asof, _ = run_build(tmp_path, asof_universe(u, s), ret, s)
    a = feat_full[feat_full["date"] == pd.Timestamp(s)].set_index("symbol")[FEATURES]
    b = feat_asof[feat_asof["date"] == pd.Timestamp(s)].set_index("symbol")[FEATURES]
    assert len(a) == 10 and len(b) == 10
    assert a.notna().sum().sum() > 100, "test must compare real values, not only NaNs"
    pd.testing.assert_frame_equal(a.sort_index(), b.sort_index(), rtol=1e-9, atol=1e-12)


@pytest.mark.parametrize("s", ORIGINS)
def test_future_perturbation_does_not_change_the_past(full, tmp_path, s):
    u, (feat_full, ret_full) = full
    v = copy.deepcopy(u)
    rng = np.random.default_rng(1)
    for o in v.values():
        b = o["bars"]
        later = b["date"] > s
        k = np.exp(rng.normal(0, 0.05, later.sum()))
        for c in ("open", "high", "low", "close", "adjclose"):
            b.loc[later, c] = b.loc[later, c] * k
        b.loc[later, "volume"] = b.loc[later, "volume"] * 3
    feat_p, ret_p = run_build(tmp_path, v, LATE, dt.date(2015, 7, 31))
    past = lambda df: df[df["date"] <= pd.Timestamp(s)].sort_values(["date", "symbol"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(past(feat_full)[["date", "symbol"] + FEATURES], past(feat_p)[["date", "symbol"] + FEATURES])
    cols = ["date", "symbol", "r_tr", "status"]
    pd.testing.assert_frame_equal(past(ret_full)[cols], past(ret_p)[cols])
    # ... while the target of origin s (next session) does change: the test would detect a leak
    t_full = feat_full[feat_full["date"] == pd.Timestamp(s)]["target"].to_numpy()
    t_p = feat_p[feat_p["date"] == pd.Timestamp(s)]["target"].to_numpy()
    assert not np.allclose(t_full, t_p, equal_nan=True)


def test_target_is_next_regular_session_usable_return(full):
    _, (feat, ret) = full
    r = ret.set_index(["date", "symbol"])["r_tr"]
    f = feat.dropna(subset=["target_date"])
    for row in f.sample(200, random_state=0).itertuples():
        nxt = r.get((pd.Timestamp(row.target_date), row.symbol))
        assert (np.isnan(row.target) and (nxt is None or np.isnan(nxt))) or row.target == pytest.approx(nxt, abs=0)
        assert pd.Timestamp(row.target_date) > row.date


def test_data_layer_fits_nothing():
    src = (REPO / "src" / "budget_adaptation")
    text = "\n".join(p.read_text() for d in ("data", "features") for p in (src / d).rglob("*.py"))
    for forbidden in ("sklearn", "StandardScaler", ".fit(", "fit_transform"):
        assert forbidden not in text, forbidden
