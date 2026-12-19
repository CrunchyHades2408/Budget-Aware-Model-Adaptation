"""Core feature set ``core18_v1`` (FORECASTING_MODEL_DESIGN §1; spec §4.6). Status: implemented as proposed;
freezing the set for Phase 3 is decision P-32 (pending).

Origin t is the end of regular session t (A-05): the closes, highs, lows and volumes of session t for the
stocks, and the NIFTY 50 close of session t, are known. Every window is backward-looking and includes t.
A feature is NaN if any input inside its window is missing (no imputation, no forward-fill). Nothing is fitted
here: there are no scalers, normalisers or learned transforms in the data layer.

Target: y(i,t) = r_TR(i, t+1), the usable total return of the next regular session.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    calculation: str
    window_sessions: int         # regular sessions of input data ending at t (inclusive)
    source: str
    availability: str
    missing_treatment: str


AVAIL = "end of regular session t (NSE close 15:30 IST); usable at origin t (A-05)"
MISS = "NaN if any input in the window is missing; the origin is then excluded for every strategy"
SPECS = [
    FeatureSpec("r_lag1", "r_TR(i,t)", 2, "Yahoo close + dividends", AVAIL, MISS),
    FeatureSpec("r_lag2", "r_TR(i,t-1)", 3, "Yahoo close + dividends", AVAIL, MISS),
    FeatureSpec("r_lag5", "r_TR(i,t-4)", 6, "Yahoo close + dividends", AVAIL, MISS),
    FeatureSpec("r_lag10", "r_TR(i,t-9)", 11, "Yahoo close + dividends", AVAIL, MISS),
    FeatureSpec("r_mean5", "mean of r_TR(i,t-4..t)", 6, "Yahoo close + dividends", AVAIL, MISS),
    FeatureSpec("r_mean10", "mean of r_TR(i,t-9..t)", 11, "Yahoo close + dividends", AVAIL, MISS),
    FeatureSpec("r_mean20", "mean of r_TR(i,t-19..t)", 21, "Yahoo close + dividends", AVAIL, MISS),
    FeatureSpec("r_std5", "sample sd (ddof=1) of r_TR(i,t-4..t)", 6, "Yahoo close + dividends", AVAIL, MISS),
    FeatureSpec("r_std10", "sample sd of r_TR(i,t-9..t)", 11, "Yahoo close + dividends", AVAIL, MISS),
    FeatureSpec("r_std20", "sample sd of r_TR(i,t-19..t)", 21, "Yahoo close + dividends", AVAIL, MISS),
    FeatureSpec("ma20_gap", "ln TRI(t) - mean_{k=t-19..t} ln TRI(k) = sum_{m=1..19} (m/20) r_TR(i,t-19+m) "
                "(total-return index vs its 20-session log mean; ratio form)", 20, "Yahoo close + dividends",
                AVAIL, MISS),
    FeatureSpec("logvol_dev20", "ln V(i,t) - mean of ln V(i,t-19..t)", 20, "Yahoo volume (split-adjusted)",
                AVAIL, MISS + "; zero/missing volume counts as missing"),
    FeatureSpec("dlogvol", "ln V(i,t) - ln V(i,t-1)", 2, "Yahoo volume (split-adjusted)", AVAIL, MISS),
    FeatureSpec("hl_range", "ln(H(i,t)/L(i,t))", 1, "Yahoo high/low (split-adjusted)", AVAIL, MISS),
    FeatureSpec("mkt_r_lag1", "r_m(t), NIFTY 50 price return of session t", 2, "Yahoo ^NSEI close", AVAIL,
                MISS + "; missing NIFTY excludes the origin for all stocks (B-03, R5)"),
    FeatureSpec("mkt_r_lag2", "r_m(t-1)", 3, "Yahoo ^NSEI close", AVAIL, MISS),
    FeatureSpec("mkt_std20", "sample sd of r_m(t-19..t)", 21, "Yahoo ^NSEI close", AVAIL, MISS),
    FeatureSpec("beta_proxy20", "mean of r_TR(i,s) r_m(s), s=t-19..t", 21, "stock and ^NSEI", AVAIL, MISS),
]
FEATURES = [s.name for s in SPECS]
MAX_WINDOW = max(s.window_sessions for s in SPECS)


def spec_table() -> list[dict]:
    return [asdict(s) for s in SPECS]


def compute_features(R: pd.DataFrame, M: pd.Series, H: pd.DataFrame, L: pd.DataFrame, V: pd.DataFrame,
                     valid: pd.DataFrame, volume_valid: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """All inputs indexed by the regular-session calendar (same index), columns = stocks.

    R: usable total returns (NaN otherwise). M: usable NIFTY returns. H, L, V: cleaned high, low, volume.
    valid / volume_valid: per-session validity masks. Returns feature name -> (session x stock) frame.
    """
    idx = R.index
    M = M.reindex(idx)
    Mw = pd.DataFrame({c: M for c in R.columns}, index=idx)
    lnV = np.log(V.where(volume_valid))
    hl = np.log(H.where(valid) / L.where(valid))

    def roll_mean(x, w):
        return x.rolling(w, min_periods=w).mean()

    def roll_std(x, w):
        return x.rolling(w, min_periods=w).std(ddof=1)

    ma20 = sum((m / 20.0) * R.shift(19 - m) for m in range(1, 20))
    f = {
        "r_lag1": R, "r_lag2": R.shift(1), "r_lag5": R.shift(4), "r_lag10": R.shift(9),
        "r_mean5": roll_mean(R, 5), "r_mean10": roll_mean(R, 10), "r_mean20": roll_mean(R, 20),
        "r_std5": roll_std(R, 5), "r_std10": roll_std(R, 10), "r_std20": roll_std(R, 20),
        "ma20_gap": ma20,
        "logvol_dev20": lnV - roll_mean(lnV, 20),
        "dlogvol": lnV - lnV.shift(1),
        "hl_range": hl,
        "mkt_r_lag1": Mw, "mkt_r_lag2": Mw.shift(1), "mkt_std20": roll_std(Mw, 20),
        "beta_proxy20": roll_mean(R * Mw, 20),
    }
    assert list(f) == FEATURES
    return f


def target(R: pd.DataFrame) -> pd.DataFrame:
    """y(i,t) = usable r_TR(i, t+1) (next regular session)."""
    return R.shift(-1)


def to_long(features: dict[str, pd.DataFrame], y: pd.DataFrame) -> pd.DataFrame:
    parts = [df.stack(future_stack=True).rename(name) for name, df in features.items()]
    parts.append(y.stack(future_stack=True).rename("target"))
    out = pd.concat(parts, axis=1)
    out.index.names = ["date", "symbol"]
    return out.reset_index()
