"""Phase 0 pilot: model fit-time measurements (decision D-06).

FEASIBILITY SCRIPT ONLY. Not part of the research engine. Results are pilot
measurements for budget calibration, NOT experimental results.

Data
----
The cloud workspace cannot download market data (see ../d01_d03_data/NETWORK_LOG.md).
The script therefore builds a *representative* design matrix:
  * a return series drawn from a Student-t(4) distribution scaled to sd = 0.0195
    (about the median daily sd of the candidate stocks, see probe_results.json),
    with a simple GARCH(1,1)-style volatility so rolling-volatility features vary;
  * a market series correlated with it, and a log-volume AR(1) series;
  * the 18 candidate features proposed in FORECASTING_MODEL_DESIGN.md, computed with
    backward-looking windows only.
Fit time depends mainly on (n_rows, n_features, estimator settings); this matrix
matches the real shape and approximate value distribution. It is NOT real NSE data.

Measurement
-----------
* Thread pools pinned to 1 (OMP/MKL/OpenBLAS) and n_jobs=1, so timings reflect a
  single core and are comparable across machines.
* Timed interval = sklearn Pipeline(StandardScaler -> estimator).fit(X, y), timed with
  time.perf_counter(). This is the proposed "charged fit time" core (see
  ADAPTATION_POLICY_DESIGN.md §6).
* Each (model, window) cell: WARMUP untimed fits, then REPS timed fits, each with a fresh
  pipeline object and the same random_state (deterministic work per repetition).
* The candidate-evaluation cost (predict on a 40-row holdout) is timed separately.

Usage:  python pilot_fit_time.py --out results_<machine>.json [--quick]
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import json
import platform
import statistics
import sys
import time
from datetime import datetime, timezone

import numpy as np
import sklearn
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

SEED = 20261218


def make_design(n_rows: int, seed: int = SEED) -> tuple[np.ndarray, np.ndarray]:
    """Build an (n_rows, 18) leakage-free feature matrix and next-step target."""
    rng = np.random.default_rng(seed)
    burn = 60
    n = n_rows + burn + 1
    # GARCH(1,1)-like conditional variance, Student-t(4) shocks standardised to unit var
    omega, alpha, beta = 0.0195**2 * 0.05, 0.08, 0.87
    z = rng.standard_t(4, size=n) / np.sqrt(4 / (4 - 2))
    zm = rng.standard_t(4, size=n) / np.sqrt(2)
    h = np.empty(n); r = np.empty(n)
    h[0] = 0.0195**2
    for t in range(n):
        if t > 0:
            h[t] = omega + alpha * r[t - 1] ** 2 + beta * h[t - 1]
        r[t] = np.sqrt(h[t]) * z[t]
    m = 0.6 * r * (0.0129 / 0.0195) + 0.8 * 0.0129 * zm * 0.5  # market return proxy
    lv = np.empty(n); lv[0] = 15.5
    eps_v = rng.normal(0, 0.35, size=n)
    for t in range(1, n):
        lv[t] = 15.5 + 0.6 * (lv[t - 1] - 15.5) + eps_v[t] + 8 * abs(r[t])
    rng_hl = np.abs(r) + np.abs(rng.normal(0, 0.008, size=n))  # log(H/L) proxy >= |r|

    def roll(x, w, f):
        out = np.full(n, np.nan)
        for t in range(w - 1, n):
            out[t] = f(x[t - w + 1 : t + 1])
        return out

    feats = {
        "r_lag1": r, "r_lag2": np.r_[np.nan, r[:-1]],
        "r_lag5": np.r_[[np.nan] * 4, r[:-4]], "r_lag10": np.r_[[np.nan] * 9, r[:-9]],
        "r_mean5": roll(r, 5, np.mean), "r_mean10": roll(r, 10, np.mean), "r_mean20": roll(r, 20, np.mean),
        "r_std5": roll(r, 5, np.std), "r_std10": roll(r, 10, np.std), "r_std20": roll(r, 20, np.std),
        "price_ma20_gap": roll(r, 20, lambda w: np.sum(w) - np.mean(np.cumsum(w))),
        "logvol_dev20": lv - roll(lv, 20, np.mean), "dlogvol": np.r_[np.nan, np.diff(lv)],
        "hl_range": rng_hl, "mkt_r_lag1": m, "mkt_r_lag2": np.r_[np.nan, m[:-1]],
        "mkt_std20": roll(m, 20, np.std), "beta_proxy20": roll(r * m, 20, np.mean),
    }
    X = np.column_stack(list(feats.values()))
    y = np.r_[r[1:], np.nan]  # target at origin t is r_{t+1}
    X, y = X[burn : burn + n_rows], y[burn : burn + n_rows]
    assert not np.isnan(X).any() and not np.isnan(y).any()
    return X, y


def models() -> dict[str, object]:
    """Proposed initial defaults (D-11, awaiting approval)."""
    return {
        "linear": LinearRegression(),
        "ridge": Ridge(alpha=1.0),
        "random_forest": RandomForestRegressor(
            n_estimators=300, max_depth=None, min_samples_leaf=20, max_features=0.33,
            bootstrap=True, n_jobs=1, random_state=SEED),
        "gradient_boosting": GradientBoostingRegressor(
            n_estimators=200, learning_rate=0.05, max_depth=3, subsample=0.8,
            min_samples_leaf=20, random_state=SEED),
    }


def env_info() -> dict:
    info = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.version.split()[0], "platform": platform.platform(),
        "machine": platform.machine(), "processor": platform.processor(),
        "cpu_count_os": os.cpu_count(), "numpy": np.__version__, "sklearn": sklearn.__version__,
        "thread_env": {k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS")},
        "timer": "time.perf_counter", "perf_counter_resolution_s": time.get_clock_info("perf_counter").resolution,
    }
    try:
        with open("/proc/cpuinfo") as f:
            info["cpu_model"] = next(l.split(":", 1)[1].strip() for l in f if l.startswith("model name"))
    except Exception:  # non-Linux
        info["cpu_model"] = platform.processor()
    return info


def summarise(xs: list[float]) -> dict:
    xs_sorted = sorted(xs)
    q = lambda p: float(np.quantile(xs_sorted, p))
    med = statistics.median(xs)
    return {"n": len(xs), "median_s": med, "mean_s": statistics.fmean(xs), "sd_s": statistics.pstdev(xs),
            "min_s": xs_sorted[0], "p25_s": q(0.25), "p75_s": q(0.75), "p90_s": q(0.90), "max_s": xs_sorted[-1],
            "iqr_over_median": (q(0.75) - q(0.25)) / med if med > 0 else None,
            "max_over_median": xs_sorted[-1] / med if med > 0 else None}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--quick", action="store_true", help="fewer reps/windows (smoke test)")
    ap.add_argument("--windows", type=str, default=None,
                    help="comma-separated window sizes (used to split runs on machines whose shell "
                         "calls are time-limited; measurement protocol unchanged)")
    args = ap.parse_args()
    windows = [250, 750] if args.quick else [250, 500, 750, 1000, 1500, 2500]
    if args.windows:
        windows = [int(w) for w in args.windows.split(",")]
    reps = {"linear": 30, "ridge": 30, "random_forest": 12, "gradient_boosting": 15}
    if args.quick:
        reps = {k: 3 for k in reps}
    warmup = 2
    result = {"env": env_info(), "seed": SEED, "n_features": 18, "warmup": warmup, "reps": reps,
              "timed_interval": "Pipeline(StandardScaler, estimator).fit", "cells": []}
    for w in windows:
        X, y = make_design(w + 40)
        Xtr, ytr, Xho = X[:w], y[:w], X[w:]
        for name in models():
            times, pred_times = [], []
            for i in range(warmup + reps[name]):
                pipe = Pipeline([("scale", StandardScaler()), ("model", models()[name])])
                t0 = time.perf_counter(); pipe.fit(Xtr, ytr); t1 = time.perf_counter()
                p0 = time.perf_counter(); pipe.predict(Xho); p1 = time.perf_counter()
                if i >= warmup:
                    times.append(t1 - t0); pred_times.append(p1 - p0)
            cell = {"model": name, "window": w, "fit": summarise(times),
                    "predict_holdout40": summarise(pred_times), "raw_fit_s": times}
            result["cells"].append(cell)
            print(f"{name:18s} W={w:5d} median={cell['fit']['median_s']*1000:9.2f} ms "
                  f"p90={cell['fit']['p90_s']*1000:9.2f} ms max/med={cell['fit']['max_over_median']:.2f}", flush=True)
    with open(args.out, "w") as f:
        json.dump(result, f, indent=1)


if __name__ == "__main__":
    main()
