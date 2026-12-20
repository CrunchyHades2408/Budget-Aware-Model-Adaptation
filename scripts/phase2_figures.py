"""Phase 2 documentation figures: synthetic streams only (no NSE data, no real market events).

Usage (from the repository root):

    python scripts/phase2_figures.py                      # writes docs/phase2_figures/*.png (refuses to overwrite)
    python scripts/phase2_figures.py --out <dir> --seed 2000

Figures (seed 2000, a test seed: drift is placed in the test segment, A-39):

* ``p2_drift_patterns.png``      none / abrupt / gradual / recurring, shown with high-severity volatility drift so the
                                  pattern is visible in the returns; returns, 21-session rolling volatility against the
                                  true long-run sd, and the schedule weight w(n).
* ``p2_distribution_drift.png``  covariate, volatility and combined drift (abrupt, medium): returns, the market
                                  factor's rolling sd against its true sd, the returns' rolling sd against the true noise sd.
* ``p2_concept_drift.png``       concept drift (abrupt, medium): true coefficients over time, the own-history and market
                                  parts of the true conditional mean before and after the change, and the rolling volatility
                                  next to the no-drift stream with the same seed.

Fonts: DejaVu Sans (bundled with matplotlib). Two runs with the same matplotlib give byte-identical PNGs.

Every value shown comes from the generator's output: stream columns or ground-truth columns. Plain matplotlib only.
"""
from __future__ import annotations

import argparse
import sys
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from budget_adaptation.synthetic import GENERATOR_VERSION, generate, load_synthetic_config  # noqa: E402

WINDOW = 21                     # rolling window (sessions), backward-looking, as core18_v1's vol21
DPI = 300
WIDTH = 7.2                     # inches: full page width
STYLE = {
    "font.family": "DejaVu Sans",   # bundled with matplotlib: the same font on every machine
    "font.size": 9, "axes.titlesize": 9, "axes.labelsize": 9, "legend.fontsize": 8,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.titlelocation": "left", "axes.titleweight": "regular",
    "axes.spines.top": False, "axes.spines.right": False, "xtick.direction": "out", "ytick.direction": "out",
    "legend.frameon": False, "savefig.dpi": DPI, "savefig.bbox": "tight", "pdf.fonttype": 42, "ps.fonttype": 42,
    "axes.linewidth": 0.8, "lines.linewidth": 1.0,
}
INK = "#222222"
GREY = "#6B6B6B"
ROLL = "#2166AC"                # rolling estimate (blue)
TRUE = "#000000"                # ground truth (black, dashed)
B_SPAN = "#F4A261"              # regime B shading (orange)
REG_A, REG_B = "#2166AC", "#C2571A"   # scatter: regime A circles, regime B triangles

SCENARIOS = {
    "none": ("none", "none", "none"),
    "abrupt": ("volatility", "abrupt", "high"),
    "gradual": ("volatility", "gradual", "high"),
    "recurring": ("volatility", "recurring", "high"),
    "covariate": ("covariate", "abrupt", "medium"),
    "volatility": ("volatility", "abrupt", "medium"),
    "combined": ("combined", "abrupt", "medium"),
    "concept": ("concept", "abrupt", "medium"),
}


def build_streams(seed: int, config_path: Path | None = None) -> dict:
    cfg, fsha = load_synthetic_config(config_path)
    out = {}
    for key, (mech, pat, sev) in SCENARIOS.items():
        c = cfg.with_overrides(**{"seed": seed, "drift.mechanism": mech, "drift.pattern": pat,
                                  "drift.severity": sev})
        out[key] = generate(c, config_file_sha256=fsha)
    return out


def _rolling_sd(x: np.ndarray, w: int = WINDOW) -> np.ndarray:
    """Sample sd of x[n-w+1..n] (backward-looking); NaN for the first w-1 sessions."""
    out = np.full(len(x), np.nan)
    for n in range(w - 1, len(x)):
        out[n] = np.std(x[n - w + 1:n + 1], ddof=1)
    return out


def _shade_regimes(ax, gt, x0, x1) -> None:
    """Orange span where regime B holds; hatched lighter span over a gradual transition."""
    w = gt["w"].to_numpy()
    s = gt["session"].to_numpy()
    for cond, kw in ((w == 1.0, dict(color=B_SPAN, alpha=0.30, lw=0)),
                     ((w > 0) & (w < 1), dict(facecolor=B_SPAN, alpha=0.12, hatch="////", edgecolor=B_SPAN, lw=0))):
        idx = np.flatnonzero(cond & (s >= x0) & (s < x1))
        if idx.size == 0:
            continue
        breaks = np.flatnonzero(np.diff(idx) > 1)
        starts = np.r_[idx[0], idx[breaks + 1]]
        ends = np.r_[idx[breaks], idx[-1]]
        for a, b in zip(starts, ends):
            ax.axvspan(s[a] - 0.5, s[b] + 0.5, zorder=0, **kw)


def _change_lines(ax, meta) -> None:
    for p in meta["change_points"]:
        ax.axvline(p, color=INK, lw=0.7, ls=(0, (4, 2)), zorder=3)


def _footer(fig, seed: int, text: str) -> None:
    body = (f"SYNTHETIC DATA — generated by bama-synth (generator {GENERATOR_VERSION}, configs/synthetic_drift.yaml, "
            f"seed {seed}). Not NSE market data; no real market events. {text}")
    fig.text(0.0, -0.01, textwrap.fill(body, 128), ha="left", va="top", fontsize=7, color=GREY)


def _test_window(meta) -> tuple[int, int]:
    return tuple(meta["segments"]["test"])


def fig_patterns(S: dict, seed: int):
    cols = [("none", "No drift"), ("abrupt", "Abrupt"), ("gradual", "Gradual"), ("recurring", "Recurring")]
    fig, axes = plt.subplots(3, 4, figsize=(WIDTH, 5.8), sharex=True, sharey="row",
                             gridspec_kw={"hspace": 0.25, "wspace": 0.08})
    fig.subplots_adjust(top=0.79, bottom=0.10)
    for j, (key, name) in enumerate(cols):
        s = S[key]
        st, gt, meta = s.stream, s.ground_truth, s.meta
        x0, x1 = _test_window(meta)
        sl = (st["session"] >= x0) & (st["session"] < x1)
        x = st["session"][sl].to_numpy()
        r = st["return"].to_numpy()
        cps = meta["change_points"]
        title = name if not cps else f"{name}\n(at {', '.join(str(c) for c in cps)})"
        ax = axes[0, j]
        _shade_regimes(ax, gt, x0, x1)
        ax.plot(x, 100 * r[sl], color=INK, lw=0.4)
        _change_lines(ax, meta)
        ax.set_title(title)
        ax = axes[1, j]
        _shade_regimes(ax, gt, x0, x1)
        ax.plot(x, 100 * _rolling_sd(r)[sl], color=ROLL, lw=0.9)
        ax.plot(x, 100 * np.sqrt(gt["long_run_var"].to_numpy()[sl]), color=TRUE, lw=1.0, ls="--")
        _change_lines(ax, meta)
        ax = axes[2, j]
        _shade_regimes(ax, gt, x0, x1)
        ax.step(x, gt["w"].to_numpy()[sl], where="post", color=INK, lw=1.0)
        _change_lines(ax, meta)
        ax.set_xlim(x0 - 5, x1 + 5)
    fig.supxlabel("Session (test segment)", y=0.03, fontsize=9)
    axes[0, 0].set_ylabel("Daily return (%)")
    axes[1, 0].set_ylabel(f"Volatility, sd (%)")
    axes[2, 0].set_ylabel("Weight w(n)\n(0 = A, 1 = B)")
    axes[2, 0].set_ylim(-0.08, 1.08)
    axes[2, 0].set_yticks([0, 0.5, 1])
    for ax in axes.flat:
        ax.margins(x=0.01)
    handles = [Patch(color=B_SPAN, alpha=0.30, label="regime B"),
               Patch(facecolor=B_SPAN, alpha=0.12, hatch="////", edgecolor=B_SPAN, label="transition"),
               Line2D([], [], color=INK, lw=0.7, ls=(0, (4, 2)), label="recorded change point"),
               Line2D([], [], color=ROLL, lw=0.9, label=f"{WINDOW}-session rolling sd of returns"),
               Line2D([], [], color=TRUE, lw=1.0, ls="--", label="true long-run noise sd (ground truth)")]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.0, 0.86), ncol=2, handlelength=1.6,
               columnspacing=1.2)
    fig.suptitle("Drift patterns in synthetic streams: one volatility change (noise variance × 4), four ways",
                 x=0.0, y=0.995, ha="left", va="top", fontsize=9)
    _footer(fig, seed, "Panels show the test segment only (sessions 1735–2964); drift is placed there for test "
                       "seeds (A-39). Change points are drawn per seed by the generator.")
    return fig


def fig_distribution(S: dict, seed: int):
    cols = [("covariate", "Covariate drift\nmarket factor sd × 2.5"),
            ("volatility", "Volatility drift\nnoise variance × 2.5"),
            ("combined", "Combined drift\nconcept + noise var. × 2.5")]
    fig, axes = plt.subplots(3, 3, figsize=(WIDTH, 5.9), sharex=True, sharey="row",
                             gridspec_kw={"hspace": 0.25, "wspace": 0.1})
    fig.subplots_adjust(top=0.76)
    for j, (key, name) in enumerate(cols):
        s = S[key]
        st, gt, meta = s.stream, s.ground_truth, s.meta
        x0, x1 = _test_window(meta)
        sl = (st["session"] >= x0) & (st["session"] < x1)
        x = st["session"][sl].to_numpy()
        r, m = st["return"].to_numpy(), st["market_return"].to_numpy()
        ax = axes[0, j]
        _shade_regimes(ax, gt, x0, x1)
        ax.plot(x, 100 * r[sl], color=INK, lw=0.4)
        _change_lines(ax, meta)
        ax.set_title(name)
        ax = axes[1, j]
        _shade_regimes(ax, gt, x0, x1)
        ax.plot(x, 100 * _rolling_sd(m)[sl], color=ROLL, lw=0.9)
        true_sdm = np.sqrt(gt["s_m"].to_numpy() ** 2 / (1 - gt["rho_m"].to_numpy() ** 2))
        ax.plot(x, 100 * true_sdm[sl], color=TRUE, lw=1.0, ls="--")
        _change_lines(ax, meta)
        ax = axes[2, j]
        _shade_regimes(ax, gt, x0, x1)
        ax.plot(x, 100 * _rolling_sd(r)[sl], color=ROLL, lw=0.9)
        ax.plot(x, 100 * np.sqrt(gt["long_run_var"].to_numpy()[sl]), color=TRUE, lw=1.0, ls="--")
        _change_lines(ax, meta)
        ax.set_xlabel("Session")
        ax.set_xlim(x0 - 5, x1 + 5)
    axes[0, 0].set_ylabel("Daily return (%)")
    axes[1, 0].set_ylabel("Market factor\nvolatility, sd (%)")
    axes[2, 0].set_ylabel("Return\nvolatility, sd (%)")
    for ax in axes.flat:
        ax.margins(x=0.01)
    handles = [Patch(color=B_SPAN, alpha=0.30, label="regime B"),
               Line2D([], [], color=INK, lw=0.7, ls=(0, (4, 2)), label="recorded change point"),
               Line2D([], [], color=ROLL, lw=0.9, label=f"{WINDOW}-session rolling sd"),
               Line2D([], [], color=TRUE, lw=1.0, ls="--", label="true sd (ground truth)")]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.0, 0.835), ncol=2, handlelength=1.6,
               columnspacing=1.2)
    fig.suptitle("Distribution drift: covariate drift moves the market factor, volatility drift moves the noise\n"
                 f"(abrupt change at session {S['covariate'].meta['change_points'][0]})",
                 x=0.0, y=0.995, ha="left", va="top", fontsize=9)
    _footer(fig, seed, "Middle row: true sd of the market factor = s_m / sqrt(1 − rho_m²). Bottom row: true "
                       "long-run noise sd = sqrt(omega / (1 − alpha − beta)). Covariate and volatility drift leave "
                       "the true conditional-mean function unchanged; the combined stream also changes it "
                       "(see the concept-drift figure).")
    return fig


def fig_concept(S: dict, seed: int):
    s = S["concept"]
    st, gt, meta = s.stream, s.ground_truth, s.meta
    s0 = meta["config"]["signal"]["s0"]
    A = meta["regime_parameters"]["A"]
    cp = meta["change_points"][0]
    x0, x1 = _test_window(meta)
    r, m = st["return"].to_numpy(), st["market_return"].to_numpy()
    rbar5 = np.convolve(r, np.ones(5) / 5, mode="full")[:len(r)]
    rbar5[:4] = np.nan
    a, b, k = gt["a"].to_numpy(), gt["b"].to_numpy(), gt["kappa"].to_numpy()
    own = a * r + k * np.tanh(rbar5 / s0)          # own-history part of the true conditional mean
    mkt = b * m                                     # market part
    sess = st["session"].to_numpy()
    before = (sess >= x0) & (sess < cp)
    after = (sess >= cp) & (sess < x1)

    fig, axes = plt.subplots(2, 2, figsize=(WIDTH - 0.2, 5.2), gridspec_kw={"hspace": 0.6, "wspace": 0.45})
    ax = axes[0, 0]
    sl = (sess >= x0) & (sess < x1)
    _shade_regimes(ax, gt, x0, x1)
    ax.plot(sess[sl], (a / A["a"])[sl], color=REG_B, lw=2.6, label="a and κ (own history)")
    ax.plot(sess[sl], (b / A["b"])[sl], color=REG_A, lw=1.2, ls=(0, (5, 3)), label="b (market)")
    ax.axhline(0, color=GREY, lw=0.5)
    _change_lines(ax, meta)
    ax.set_ylabel("Coefficient ÷ regime-A value")
    ax.set_xlabel("Session (test segment)")
    ax.set_title(f"True coefficients: own-history loadings\nfall to near zero at {cp}; market unchanged")
    ax.legend(loc="center left", bbox_to_anchor=(0.0, 0.45), handlelength=1.2, handletextpad=0.4)
    ax.set_ylim(-0.3, 1.3)

    ax = axes[0, 1]
    ax.scatter(100 * rbar5[before], 100 * own[before], s=5, marker="o", color=REG_A, alpha=0.5, lw=0,
               label="regime A")
    ax.scatter(100 * rbar5[after], 100 * own[after], s=7, marker="^", color=REG_B, alpha=0.6, lw=0,
               label="regime B")
    ax.axhline(0, color=GREY, lw=0.5)
    ax.set_xlabel("Mean return, last 5 sessions (%)")
    ax.set_ylabel("Own-history part of\nE[next return] (%)")
    ax.set_title(f"Same inputs, different expected return:\nown-history signal gone in regime B")
    ax.legend(loc="lower right", markerscale=2.5, handletextpad=0.3)

    ax = axes[1, 0]
    ax.scatter(100 * m[before], 100 * mkt[before], s=5, marker="o", color=REG_A, alpha=0.5, lw=0, label="regime A")
    ax.scatter(100 * m[after], 100 * mkt[after], s=7, marker="^", color=REG_B, alpha=0.6, lw=0, label="regime B")
    ax.set_xlabel("Market factor return today (%)")
    ax.set_ylabel("Market part of\nE[next return] (%)")
    ax.set_title("Market part of the true mean:\nidentical in both regimes")
    ax.legend(loc="upper left", markerscale=2.5, handletextpad=0.3)

    ax = axes[1, 1]
    r_none = S["none"].stream["return"].to_numpy()          # same seed, no drift: identical noise draws
    _shade_regimes(ax, gt, x0, x1)
    ax.plot(sess[sl], 100 * _rolling_sd(r_none)[sl], color=GREY, lw=2.2, alpha=0.6,
            label="no drift, same seed")
    ax.plot(sess[sl], 100 * _rolling_sd(r)[sl], color=ROLL, lw=0.8, label="concept drift")
    ax.plot(sess[sl], 100 * np.sqrt(gt["long_run_var"].to_numpy()[sl]), color=TRUE, lw=1.0, ls="--",
            label="true noise sd")
    _change_lines(ax, meta)
    ax.set_ylabel(f"Return volatility,\n{WINDOW}-session sd (%)")
    ax.set_xlabel("Session (test segment)")
    ax.set_title("Volatility does not reveal the change:\nit matches the no-drift stream (same seed)")
    ax.legend(loc="upper left", handlelength=1.6)
    ax.set_ylim(0, None)
    for ax in axes.flat:
        ax.margins(0.03)
    for ax, letter in zip(axes.flat, "abcd"):
        ax.text(-0.16, 1.18, letter, transform=ax.transAxes, fontsize=10, fontweight="bold", va="bottom")
    fig.suptitle("Concept drift (abrupt, medium, Δ = 0.03):\nthe same inputs give a different expected next return",
                 x=0.0, y=1.06, ha="left", fontsize=9)
    _footer(fig, seed, f"True conditional mean E[r(n+1) | session n] = c + a·r(n) + b·m(n) + κ·tanh(r_mean5/s0); "
                       f"own-history part = a·r(n) + κ·tanh(r_mean5/s0), market part = b·m(n), from the ground-truth "
                       f"coefficients. Orange shading = regime B. Points: test-segment sessions before ({int(before.sum())}) "
                       f"and after ({int(after.sum())}) the change. Panel d: both streams share every random draw, so "
                       f"the volatility rise after {cp} comes from the seed's GARCH noise path, not from the drift.")
    return fig


FIGURES = {"p2_drift_patterns.png": fig_patterns, "p2_distribution_drift.png": fig_distribution,
           "p2_concept_drift.png": fig_concept}


def make_all(seed: int = 2000, config_path: Path | None = None) -> dict:
    S = build_streams(seed, config_path)
    with plt.rc_context(STYLE):
        return {name: fn(S, seed) for name, fn in FIGURES.items()}


def save_all(figs: dict, out: Path, overwrite: bool = False) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    with plt.rc_context(STYLE):
        for name, fig in figs.items():
            p = out / name
            if p.exists() and not overwrite:
                raise FileExistsError(f"{p} exists; choose another --out or pass --overwrite")
            fig.savefig(p, dpi=DPI, bbox_inches="tight", metadata={"Software": None})
            paths.append(p)
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=str(ROOT / "docs" / "phase2_figures"))
    ap.add_argument("--seed", type=int, default=2000)
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    figs = make_all(a.seed)
    for p in save_all(figs, Path(a.out), a.overwrite):
        print(p)
    for f in figs.values():
        plt.close(f)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
