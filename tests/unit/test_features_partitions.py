"""Feature calculations against naive reference implementations; chronological partitions."""
import datetime as dt
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from budget_adaptation.data import partitions as P
from budget_adaptation.features import core as F

rng = np.random.default_rng(0)
N = 80
IDX = pd.RangeIndex(N)


def inputs(missing=()):
    R = pd.DataFrame({"A": rng.normal(0, 0.02, N), "B": rng.normal(0, 0.02, N)}, index=IDX)
    M = pd.Series(rng.normal(0, 0.01, N), index=IDX)
    H = pd.DataFrame(100 * np.exp(rng.normal(0.01, 0.002, (N, 2))), index=IDX, columns=["A", "B"])
    L = pd.DataFrame(100 * np.exp(-rng.normal(0.01, 0.002, (N, 2))), index=IDX, columns=["A", "B"])
    V = pd.DataFrame(rng.lognormal(14, 0.3, (N, 2)), index=IDX, columns=["A", "B"])
    valid = pd.DataFrame(True, index=IDX, columns=["A", "B"])
    for i in missing:
        R.loc[i, "A"] = np.nan
    return R, M, H, L, V, valid, valid.copy()


def test_features_equal_reference_implementation():
    R, M, H, L, V, valid, vv = inputs()
    f = F.compute_features(R, M, H, L, V, valid, vv)
    t, a = 50, R["A"].values
    m = M.values
    lnv = np.log(V["A"].values)
    ref = {
        "r_lag1": a[t], "r_lag2": a[t - 1], "r_lag5": a[t - 4], "r_lag10": a[t - 9],
        "r_mean5": a[t - 4:t + 1].mean(), "r_mean10": a[t - 9:t + 1].mean(), "r_mean20": a[t - 19:t + 1].mean(),
        "r_std5": a[t - 4:t + 1].std(ddof=1), "r_std10": a[t - 9:t + 1].std(ddof=1), "r_std20": a[t - 19:t + 1].std(ddof=1),
        "logvol_dev20": lnv[t] - lnv[t - 19:t + 1].mean(), "dlogvol": lnv[t] - lnv[t - 1],
        "hl_range": np.log(H["A"].values[t] / L["A"].values[t]),
        "mkt_r_lag1": m[t], "mkt_r_lag2": m[t - 1], "mkt_std20": m[t - 19:t + 1].std(ddof=1),
        "beta_proxy20": (a[t - 19:t + 1] * m[t - 19:t + 1]).mean(),
    }
    # ma20_gap: ln TRI(t) - mean ln TRI(t-19..t), with ln TRI = cumulative sum of returns
    tri = np.cumsum(a)
    ref["ma20_gap"] = tri[t] - tri[t - 19:t + 1].mean()
    for k, v in ref.items():
        assert f[k].loc[t, "A"] == pytest.approx(v, rel=1e-10, abs=1e-14), k
    assert list(f) == F.FEATURES and len(F.FEATURES) == 18


def test_missing_input_propagates_to_every_window_containing_it():
    R, M, H, L, V, valid, vv = inputs(missing=[40])
    f = F.compute_features(R, M, H, L, V, valid, vv)
    assert np.isnan(f["r_mean20"].loc[40:59, "A"]).all() and not np.isnan(f["r_mean20"].loc[60, "A"])
    assert np.isnan(f["r_lag10"].loc[49, "A"]) and not np.isnan(f["r_lag10"].loc[50, "A"])
    assert np.isnan(f["ma20_gap"].loc[40:58, "A"]).all() and not np.isnan(f["ma20_gap"].loc[59, "A"])
    assert not np.isnan(f["r_mean20"].loc[50, "B"])                     # other stock unaffected


def test_missing_market_return_affects_all_stocks():
    R, M, H, L, V, valid, vv = inputs()
    M.loc[45] = np.nan
    f = F.compute_features(R, M, H, L, V, valid, vv)
    assert np.isnan(f["mkt_r_lag1"].loc[45]).all() and np.isnan(f["mkt_std20"].loc[50]).all()
    assert np.isnan(f["beta_proxy20"].loc[50]).all()


def test_target_is_next_session_return():
    R, *_ = inputs()
    y = F.target(R)
    assert y.loc[10, "A"] == R.loc[11, "A"] and np.isnan(y.loc[N - 1, "A"])


def test_feature_specs_document_every_feature():
    t = F.spec_table()
    assert [x["name"] for x in t] == F.FEATURES
    for x in t:
        assert x["calculation"] and x["availability"] and x["missing_treatment"] and x["window_sessions"] >= 1


def test_partitions_are_chronological_disjoint_and_complete():
    cfg = SimpleNamespace(warmup_sessions=30, initial_pool_end=dt.date(2018, 12, 31),
                          validation_start=dt.date(2019, 1, 1), validation_end=dt.date(2021, 12, 31),
                          test_start=dt.date(2022, 1, 1))
    sessions = [d.date() for d in pd.bdate_range("2015-01-01", "2026-12-17")]
    part = P.assign(sessions, cfg)
    assert (part.iloc[:30] == "warmup").all() and part.iloc[30] == "initial_pool"
    order = [P.ORDER.index(x) for x in part]
    assert order == sorted(order)                                    # never goes backwards in time
    assert part[dt.date(2018, 12, 31)] == "initial_pool" and part[dt.date(2019, 1, 1)] == "validation"
    assert part[dt.date(2021, 12, 31)] == "validation" and part[dt.date(2022, 1, 3)] == "test"
    s = P.summary(part)
    assert sum(v["sessions"] for v in s.values()) == len(sessions)


def test_partition_gap_is_an_error():
    cfg = SimpleNamespace(warmup_sessions=2, initial_pool_end=dt.date(2018, 12, 31),
                          validation_start=dt.date(2019, 1, 2), validation_end=dt.date(2021, 12, 31),
                          test_start=dt.date(2022, 1, 1))
    with pytest.raises(ValueError):
        P.assign([dt.date(2018, 12, 28), dt.date(2018, 12, 31), dt.date(2019, 1, 1)], cfg)
