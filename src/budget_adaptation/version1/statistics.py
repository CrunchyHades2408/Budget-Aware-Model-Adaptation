"""The comparisons of Version 1, fixed before the runs (A-123; docs/VERSION_1_PLAN.md, section 5). Exploratory or descriptive, never more.

**Pair.** Two policies on the same stream, family, delay and budget, scored on the same sessions. The value of a pair is
ln(RMSE of A) - ln(RMSE of B). Synthetic: one pair per seed, and seeds are independent. Real: one pair per stock, and stocks are NOT
independent, because they share market days. Families and scenarios on the same seed are separate groups and are never pooled.

**Intervals.** Seeds: percentile bootstrap over seeds. Stocks: moving blocks of dates, drawn jointly for all stocks (circular), so
that common market days stay together. **Test.** Exact two-sided Wilcoxon signed-rank test; pairs without any difference are counted and
left out; fewer than six remaining pairs give no test. For stocks the p-value is descriptive only.

**Several tests.** Holm within the groups below, and, as a check, over all exploratory tests together. Small groups do not make the
evidence stronger: with ten seeds no single result can pass the check over all tests.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from scipy.stats import wilcoxon

from . import plan as P

N_BOOTSTRAP, SEED = 10_000, 20270102
BLOCK, OTHER_BLOCKS = 20, (10, 40)
MIN_PAIRS = 6
MEANINGFUL = 0.005                                          # 0.5 % RMSE
ALPHA = 0.05
EXPLORATORY, DESCRIPTIVE = "exploratory", "descriptive"
MAIN = "main family"
BAAP, BASELINES = "p4_baap_v1", ("p0_no_retraining", "p1_periodic", "p2_error_threshold")


@dataclass(frozen=True)
class Comparison:
    group: str                                              # tests that are corrected together
    role: str                                               # EXPLORATORY or DESCRIPTIVE
    part_a: str
    part_b: str
    scenario: str                                           # or "real"
    family: str
    delay: int
    budget: str
    a: str
    b: str
    measure: str                                            # "after the change" or "all sessions"


def comparisons(parts: Sequence[str]) -> list[Comparison]:
    """Every comparison of the plan whose runs belong to the final execution set."""
    out, parts = [], set(parts)
    if "x2_strong" in parts:
        for f in P.LINEAR_AND_FOREST:
            out.append(Comparison(MAIN, EXPLORATORY, "x2_strong", "x2_strong", P.STRONG, f, 0, "moderate", "p1_periodic", BASELINES[0], "after"))
            out += [Comparison(MAIN, EXPLORATORY, "x2_strong", "x2_strong", P.STRONG, f, 0, "moderate", BAAP, b, "after") for b in BASELINES]
    for scenario in P.CORE_SCENARIOS if "x2_core" in parts else ():
        measure = "all" if scenario == "none" else "after"
        out += [Comparison(f"X2 {scenario}", EXPLORATORY, "x2_core", "x2_core", scenario, f, 0, "moderate", BAAP, b, measure)
                for f in P.LINEAR_AND_FOREST for b in BASELINES]
    if "x2_strong_delay" in parts:
        out += [Comparison("X2 strong D=5", EXPLORATORY, "x2_strong_delay", "x2_strong_delay", P.STRONG, f, 5, "moderate", BAAP, b, "after")
                for f in P.LINEAR_AND_FOREST for b in BASELINES]
    variants = [P.VARIANT_PREFIX + v for v in P.VARIANTS]
    if {"x4_strong", "x2_strong"} <= parts:
        out += [Comparison("X4 strong", EXPLORATORY, "x4_strong", "x2_strong", P.STRONG, "random_forest", 0, "moderate", v, BAAP, "after") for v in variants]
    for part, budget, d in (("x1_moderate", "moderate", 0), ("x1_moderate", "moderate", 5), ("x1_strict", "strict", 0)):
        if part in parts:
            out += [Comparison(f"X1 {budget} D={d}", DESCRIPTIVE, part, part, P.REAL, f, d, budget, BAAP, b, "all") for f in P.THREE for b in BASELINES]
    if {"x4_real", "x1_moderate"} <= parts:
        out += [Comparison("X4 real", DESCRIPTIVE, "x4_real", "x1_moderate", P.REAL, "gradient_boosting", 0, "moderate", v, BAAP, "all") for v in variants]
    return out


# ------------------------------------------------------------------ calculations
def signed_rank(d: Sequence[float]) -> tuple[float | None, float | None, int]:
    """(exact two-sided p, matched-pairs rank-biserial correlation, pairs without a difference)."""
    x = np.array([v for v in d if v != 0.0])
    zeros = len(d) - len(x)
    if len(x) < MIN_PAIRS:
        return None, None, zeros
    order = np.abs(x).argsort().argsort() + 1.0
    for v in np.unique(np.abs(x)):                          # average ranks of equal sizes
        same = np.abs(x) == v
        order[same] = order[same].mean()
    effect = float((order[x > 0].sum() - order[x < 0].sum()) / order.sum())
    return float(wilcoxon(x, alternative="two-sided", method="exact").pvalue), effect, zeros


def holm(p: Sequence[float | None]) -> list[float | None]:
    """Holm's corrected p-values. The size of the group is the number of tests that were made."""
    known = sorted((v, i) for i, v in enumerate(p) if v is not None)
    out: list[float | None] = [None] * len(p)
    largest = 0.0
    for k, (v, i) in enumerate(known):
        largest = max(largest, min(1.0, (len(known) - k) * v))
        out[i] = largest
    return out


def seed_interval(d: Sequence[float], n: int = N_BOOTSTRAP, seed: int = SEED) -> tuple[float, float]:
    x = np.asarray(d, dtype=float)
    means = x[np.random.default_rng(seed).integers(0, len(x), (n, len(x)))].mean(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(lo), float(hi)


def date_interval(a: Mapping[str, Mapping[int, float]], b: Mapping[str, Mapping[int, float]], block: int = BLOCK, n: int = N_BOOTSTRAP,
                  seed: int = SEED) -> tuple[float, float]:
    """95 % interval of the mean over stocks of ln(RMSE_A / RMSE_B). ``a``, ``b``: stock -> session -> squared error.

    Each sample draws blocks of consecutive sessions, the same ones for all stocks. Sessions that a stock does not have add nothing to it."""
    stocks = sorted(a)
    if stocks != sorted(b) or any(set(a[s]) != set(b[s]) for s in stocks):
        raise ValueError("the pairs are not scored on the same stocks and sessions")
    lo, hi = min(min(v) for v in a.values()), max(max(v) for v in a.values())
    t = hi - lo + 1
    ea, eb = np.zeros((t, len(stocks))), np.zeros((t, len(stocks)))
    for j, s in enumerate(stocks):
        for session, e in a[s].items():
            ea[session - lo, j], eb[session - lo, j] = e, b[s][session]
    rng, k = np.random.default_rng(seed), math.ceil(t / block)
    starts = rng.integers(0, t, (n, k))
    sessions = ((starts[:, :, None] + np.arange(block)) % t).reshape(n, -1)[:, :t]
    out = np.empty(n)
    for i in range(n):
        times = np.bincount(sessions[i], minlength=t)
        out[i] = 0.5 * np.mean(np.log((times @ ea) / (times @ eb)))
    return tuple(float(v) for v in np.percentile(out, [2.5, 97.5]))


def reading(change: float, low: float, high: float, corrected: float | None, role: str, identical: bool) -> str:
    """The words that the plan allows. ``change`` and the limits are relative differences; negative is better for A."""
    if identical:
        return "identical in every pair"
    inside = -MEANINGFUL < low and high < MEANINGFUL
    if role == DESCRIPTIVE:
        side = "lower" if high < 0 else "higher" if low > 0 else None
        return (f"descriptive: error of A {side} in the whole interval" + (" (below the relevant size)" if abs(change) < MEANINGFUL else "") if side
                else "descriptive: practically equal" if inside else "descriptive: inconclusive")
    if corrected is not None and corrected < ALPHA and (high < 0 or low > 0):
        return ("exploratory indication: error of A " + ("lower" if change < 0 else "higher")) if abs(change) >= MEANINGFUL else "not relevant (below 0.5 %)"
    return "practically equal" if inside else "inconclusive"


# ------------------------------------------------------------------ all comparisons
COLUMNS = ("group", "role", "n_tests_in_group", "scenario", "family", "delay", "budget", "policy_a", "policy_b", "measure", "unit", "n_pairs",
           "n_without_difference", "n_a_better", "mean_change", "median_change", "ci_low", "ci_high", "ci_method", "ci_low_block10", "ci_high_block10",
           "ci_low_block40", "ci_high_block40", "p_wilcoxon", "p_holm_group", "p_holm_all_exploratory", "rank_biserial", "changes_by_unit", "reading")


def _relative(x: float) -> float:
    return math.expm1(x)


def table(parts: Sequence[str], rows: Sequence[Mapping], errors) -> list[dict]:
    """One row per comparison. ``rows``: ``run_measures`` of the completed runs; ``errors(run_id)``: session -> squared error."""
    index = {(r["experiment_id"].removeprefix("v1_"), r["scenario"], r["unit"], r["family"], r["delay"], r["budget"], r["policy"]): r for r in rows}
    out = []
    for c in comparisons(parts):
        def side(part: str, policy: str) -> dict[str, Mapping]:
            return {k[2]: r for k, r in index.items() if (k[0], k[1], *k[3:]) == (part, c.scenario, c.family, c.delay, c.budget, policy)}
        a, b = side(c.part_a, c.a), side(c.part_b, c.b)
        units = sorted(set(a) & set(b))
        name = "rmse_model" if c.measure == "all" else "rmse_after"
        d = [math.log(a[u][name] / b[u][name]) for u in units]
        row = {"group": c.group, "role": c.role, "scenario": c.scenario, "family": c.family, "delay": c.delay, "budget": c.budget, "policy_a": c.a,
               "policy_b": c.b, "measure": "RMSE of all scored sessions" if c.measure == "all" else "RMSE from the first change to the end",
               "unit": "stock" if c.scenario == P.REAL else "seed", "n_pairs": len(d)}
        if d:
            p, effect, zeros = signed_rank(d)
            row |= {"n_without_difference": zeros, "n_a_better": sum(v < 0 for v in d), "mean_change": _relative(float(np.mean(d))),
                    "median_change": _relative(float(np.median(d))), "p_wilcoxon": p, "rank_biserial": effect,
                    "changes_by_unit": ";".join(f"{u}={_relative(v):.6f}" for u, v in zip(units, d))}
            if c.scenario == P.REAL:
                ea, eb = ({u: errors(s[u]["run_id"]) for u in units} for s in (a, b))
                row["ci_method"] = f"blocks of {BLOCK} dates jointly for all stocks"
                row["ci_low"], row["ci_high"] = map(_relative, date_interval(ea, eb))
                for block in OTHER_BLOCKS:
                    row[f"ci_low_block{block}"], row[f"ci_high_block{block}"] = map(_relative, date_interval(ea, eb, block))
            else:
                row["ci_method"] = "bootstrap over seeds"
                row["ci_low"], row["ci_high"] = map(_relative, seed_interval(d))
        out.append(row)
    for group in dict.fromkeys(r["group"] for r in out):
        members = [r for r in out if r["group"] == group]
        for r, p in zip(members, holm([r.get("p_wilcoxon") for r in members])):
            r["p_holm_group"], r["n_tests_in_group"] = p, sum(x.get("p_wilcoxon") is not None for x in members)
    exploratory = [r for r in out if r["role"] == EXPLORATORY]
    for r, p in zip(exploratory, holm([r.get("p_wilcoxon") for r in exploratory])):
        r["p_holm_all_exploratory"] = p
    for r in out:
        r["reading"] = ("no pairs" if not r["n_pairs"] else reading(
            r["mean_change"], r["ci_low"], r["ci_high"], r["p_holm_group"], r["role"], r["n_without_difference"] == r["n_pairs"]))
    return [dict.fromkeys(COLUMNS) | r for r in out]
