"""Descriptive diagnostics for a build (brief §11). Descriptive only: not evidence about BAAP-v1, and no model,
feature, threshold or policy choice may be based on the test-period portion (A-21; shaded in the charts).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..utils.io import write_once_json, write_once_text

ANNUAL = 247.0
PART_COLORS = {"initial_pool": "#f2f2f2", "validation": "#e3ecf7", "test": "#fbe9e7"}


def _load(build_dir: Path):
    rets = pd.read_csv(build_dir / "returns.csv", parse_dates=["date"])
    nifty = pd.read_csv(build_dir / "nifty.csv", parse_dates=["date"])
    feats = pd.read_csv(build_dir / "features.csv", usecols=["date", "symbol", "partition"], parse_dates=["date"])
    part = feats.drop_duplicates("date").set_index("date")["partition"]
    return rets, nifty, part


def _shade(ax, part: pd.Series):
    for p, col in PART_COLORS.items():
        ds = part[part == p].index
        if len(ds):
            ax.axvspan(ds.min(), ds.max(), color=col, zorder=0, lw=0)


def make_diagnostics(build_dir: Path, banner: str | None = None) -> Path:
    """Write the charts into a new ``diagnostics`` folder of the build. ``banner`` is stamped on every chart
    (used to mark synthetic-fixture demonstrations so they cannot be mistaken for market data)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    build_dir = Path(build_dir)
    out = build_dir / "diagnostics"
    k = 1
    while out.exists():
        k += 1
        out = build_dir / f"diagnostics-{k}"
    out.mkdir()
    rets, nifty, part = _load(build_dir)
    R = rets.pivot(index="date", columns="symbol", values="r_tr")
    C = rets.pivot(index="date", columns="symbol", values="close")
    M = nifty.set_index("date")["r_m"]
    stocks = list(R.columns)
    plt.rcParams.update({"figure.dpi": 110, "font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    files = []

    def stamp(fig):
        if banner:
            fig.text(0.5, 0.5, banner, ha="center", va="center", fontsize=22, color="#c0392b", alpha=0.25,
                     rotation=20, transform=fig.transFigure, zorder=100)

    # 1. price history (split/bonus-adjusted close, normalised) + NIFTY
    fig, ax = plt.subplots(figsize=(10, 5.2))
    _shade(ax, part)
    for s in stocks:
        x = C[s].dropna()
        ax.plot(x.index, x / x.iloc[0], lw=0.9, label=s)
    n = nifty.set_index("date")["close"].dropna()
    ax.plot(n.index, n / n.iloc[0], color="black", lw=1.6, label="NIFTY 50")
    ax.set_yscale("log")
    ax.set_ylabel("close / first close (log scale)")
    ax.set_title("Split/bonus-adjusted close (Yahoo), normalised; dividends excluded. Shading: pool / validation / test")
    ax.legend(ncol=6, fontsize=7, frameon=False, loc="upper left")
    fig.tight_layout(); stamp(fig); fig.savefig(out / "01_price_history.png"); plt.close(fig); files.append("01_price_history.png")

    # 2. return distributions
    fig, axes = plt.subplots(2, 6, figsize=(13, 4.6), sharex=True)
    series = {**{s: R[s].dropna() for s in stocks}, "NIFTY 50": M.dropna()}
    for ax, (name, x) in zip(axes.ravel(), series.items()):
        ax.hist(x.clip(-0.12, 0.12), bins=80, color="#4a6fa5", alpha=0.85)
        sd = x.std()
        grid = np.linspace(-0.12, 0.12, 200)
        ax.plot(grid, len(x) * (0.24 / 80) * np.exp(-0.5 * (grid / sd) ** 2) / (sd * np.sqrt(2 * np.pi)),
                color="#c0392b", lw=0.8)
        ax.set_title(name, fontsize=8)
        ax.set_yticks([])
    for ax in axes.ravel()[len(series):]:
        ax.axis("off")
    fig.suptitle("Daily log total returns (usable statuses; clipped at ±0.12 for display) with normal curve of equal sd")
    fig.tight_layout(); stamp(fig); fig.savefig(out / "02_return_distributions.png"); plt.close(fig)
    files.append("02_return_distributions.png")

    # 3. rolling volatility (60 sessions, annualised)
    fig, ax = plt.subplots(figsize=(10, 4.6))
    _shade(ax, part)
    for s in stocks:
        ax.plot(R.index, R[s].rolling(60, min_periods=60).std() * np.sqrt(ANNUAL), lw=0.7, alpha=0.8, label=s)
    ax.plot(M.index, M.rolling(60, min_periods=60).std() * np.sqrt(ANNUAL), color="black", lw=1.5, label="NIFTY 50")
    ax.set_ylabel("annualised sd (60-session window)")
    ax.set_title("Rolling volatility (windows with any missing return are blank)")
    ax.legend(ncol=6, fontsize=7, frameon=False)
    fig.tight_layout(); stamp(fig); fig.savefig(out / "03_rolling_volatility.png"); plt.close(fig)
    files.append("03_rolling_volatility.png")

    # 4. missing data / statuses
    st = rets.groupby(["symbol", "status"]).size().unstack(fill_value=0)
    miss = st.drop(columns=[c for c in ("VERIFIED", "UNVERIFIED") if c in st.columns], errors="ignore")
    fig, ax = plt.subplots(figsize=(9, 4))
    bottom = np.zeros(len(miss))
    for c in miss.columns:
        ax.bar(miss.index, miss[c], bottom=bottom, label=c)
        bottom += miss[c].values
    ax.set_ylabel("sessions without a usable return")
    ax.set_title("Non-usable returns by stock and status")
    ax.legend(fontsize=7, frameon=False)
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right")
    fig.tight_layout(); stamp(fig); fig.savefig(out / "04_missing_data.png"); plt.close(fig); files.append("04_missing_data.png")

    # 5. correlation (pairwise complete, usable returns)
    J = R.join(M.rename("NIFTY50"))
    corr = J.corr(min_periods=250)
    fig, ax = plt.subplots(figsize=(6.6, 5.6))
    im = ax.imshow(corr.values, vmin=-1, vmax=1, cmap="RdBu_r")
    ax.set_xticks(range(len(corr)), corr.columns, rotation=60, ha="right", fontsize=7)
    ax.set_yticks(range(len(corr)), corr.index, fontsize=7)
    for i in range(len(corr)):
        for j in range(len(corr)):
            ax.text(j, i, f"{corr.values[i, j]:.2f}", ha="center", va="center", fontsize=6)
    fig.colorbar(im, ax=ax, shrink=0.8)
    ax.set_title("Correlation of daily returns (whole window, descriptive)")
    fig.tight_layout(); stamp(fig); fig.savefig(out / "05_correlation.png"); plt.close(fig); files.append("05_correlation.png")

    # 6. stock vs NIFTY
    fig, axes = plt.subplots(2, 5, figsize=(13, 5.2), sharex=True, sharey=True)
    betas = {}
    for ax, s in zip(axes.ravel(), stocks):
        d = pd.concat([R[s], M], axis=1, keys=["r", "m"]).dropna()
        b = float(np.cov(d["r"], d["m"])[0, 1] / np.var(d["m"], ddof=1))
        betas[s] = b
        ax.scatter(d["m"], d["r"], s=2, alpha=0.25, color="#4a6fa5")
        g = np.array([d["m"].min(), d["m"].max()])
        ax.plot(g, d["r"].mean() + b * (g - d["m"].mean()), color="#c0392b", lw=1)
        ax.set_title(f"{s}  β={b:.2f}", fontsize=8)
    fig.supxlabel("NIFTY 50 return"); fig.supylabel("stock total return")
    fig.suptitle("Stock vs NIFTY 50 daily returns (OLS slope, descriptive)")
    fig.tight_layout(); stamp(fig); fig.savefig(out / "06_stock_vs_nifty.png"); plt.close(fig); files.append("06_stock_vs_nifty.png")

    # stats by partition
    stats = []
    for name in [*stocks, "NIFTY50"]:
        x = (M if name == "NIFTY50" else R[name]).rename("r").to_frame().join(part)
        for p, g in [("all", x), *x.groupby("partition")]:
            r = g["r"].dropna()
            if len(r) < 3:
                continue
            stats.append({"series": name, "partition": p, "n": int(len(r)), "mean": float(r.mean()),
                          "sd": float(r.std()), "skew": float(r.skew()), "excess_kurtosis": float(r.kurt()),
                          "min": float(r.min()), "max": float(r.max()),
                          "acf1": float(r.autocorr(1)) if len(r) > 3 else None,
                          "acf1_abs": float(r.abs().autocorr(1)) if len(r) > 3 else None})
    summary = {"build": build_dir.name, "files": files, "betas_whole_window": betas,
               "stats": stats, "status_counts": st.to_dict(orient="index"),
               "note": "Descriptive diagnostics only. They are not forecasting results and do not test any hypothesis."}
    write_once_json(out / "diagnostics_summary.json", summary)
    pd.DataFrame(stats).to_csv(out / "descriptive_stats.csv", index=False)
    write_once_text(out / "README.md", "# Diagnostics\n\n" + summary["note"] + "\n\n" +
                    "\n".join(f"* `{f}`" for f in files) + "\n")
    return out
