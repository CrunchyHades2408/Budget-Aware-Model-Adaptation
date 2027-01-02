"""Static figures of Version 1, drawn from the stored tables and runs through ``RunReader`` (specification section 10.4).

They show stored values; nothing is calculated here except percentages and the position of points. Every title or axis says what is
artificial, and real streams never show a true change.
"""
from __future__ import annotations

import os
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ..persistence.reader import RunReader, RunView
from . import plan as P

matplotlib.use("Agg")
WIDTH = 7.2
FAMILY = {"linear": "Linear", "ridge": "Ridge", "random_forest": "Random forest", "gradient_boosting": "Gradient boosting"}
POLICY = {"p0_no_retraining": "P0 never", "p1_periodic": "P1 periodic", "p2_error_threshold": "P2 error threshold", "p3_adwin": "P3 ADWIN",
          "p3_page_hinkley": "P3 Page-Hinkley", "p4_baap_v1": "BAAP-v1"}
COLOUR = {"p0_no_retraining": "#6B6B6B", "p1_periodic": "#0072B2", "p2_error_threshold": "#B35900", "p3_adwin": "#8C6BB1", "p3_page_hinkley": "#8C6BB1",
          "p4_baap_v1": "#00735C"}
SCENARIO = {"real": "Ten real stocks", "none": "No change", "volatility_abrupt_medium": "Volatility change", "concept_abrupt_medium": "Concept, abrupt",
            "concept_gradual_medium": "Concept, gradual", "concept_recurring_medium": "Concept, recurring",
            P.STRONG: "Concept, abrupt, STRONG (artificial)", P.STRONG_NONE: "Strong signal, no change (artificial)"}
STYLE = {"font.size": 8, "axes.titlesize": 9, "axes.labelsize": 8, "xtick.labelsize": 7.5, "ytick.labelsize": 7.5, "legend.fontsize": 7.5,
         "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False, "axes.titlelocation": "left", "savefig.dpi": 200,
         "figure.constrained_layout.use": True}


def _jitter(n: int) -> np.ndarray:
    return np.linspace(-0.16, 0.16, n) if n > 1 else np.zeros(n)


def _points(ax, y: float, values, colour: str) -> None:
    """Every stock or seed as a point, the mean as a bar."""
    v = np.asarray(values, float)
    ax.scatter(v, y + _jitter(len(v)), s=9, color=colour, alpha=0.45, linewidths=0)
    ax.plot([v.mean()] * 2, [y - 0.3, y + 0.3], color=colour, lw=2.2)


def model_comparison(reader: RunReader) -> plt.Figure:
    runs = reader.runs()
    d = runs[(runs.policy == "p0_no_retraining") & (runs.delay == 0) & (runs.status == "completed") & runs.part.isin(["x1_moderate", "x2_core", "x2_strong"])]
    keys = [(s, f) for s in ("real", "none", P.STRONG) for f in P.THREE if len(d[(d.scenario == s) & (d.family == f)])]
    fig, ax = plt.subplots(figsize=(WIDTH, 0.42 * len(keys) + 1.1))
    for i, (s, f) in enumerate(keys):
        _points(ax, -i, d[(d.scenario == s) & (d.family == f)].rmse_vs_zero, "#0072B2" if s == "real" else "#B35900")
    ax.axvline(1, color="black", lw=0.8, ls="--")
    ax.set_yticks([-i for i in range(len(keys))], [f"{FAMILY[f]} | {SCENARIO[s]}" for s, f in keys])
    fig.supxlabel("RMSE divided by RMSE of forecasting zero (below 1: better than zero)", fontsize=8)
    fig.suptitle("Models that are never updated, against the zero forecast; one point per stock or seed", fontsize=9, x=0.01, ha="left")
    return fig


def _against_p0(reader: RunReader, scenario: str, parts: list[str], families, column: str, title: str) -> plt.Figure:
    runs = reader.runs()
    d = runs[(runs.scenario == scenario) & runs.part.isin(parts) & (runs.status == "completed") & (runs.delay == 0)]
    shown = ["p1_periodic", "p2_error_threshold", "p3_adwin", "p3_page_hinkley", "p4_baap_v1"]
    fig, axes = plt.subplots(1, len(families), figsize=(WIDTH, 2.5), sharey=True, squeeze=False)
    for ax, f in zip(axes[0], families):
        for i, p in enumerate(shown):
            v = 100 * d[(d.family == f) & (d.policy == p)][column].dropna()
            if len(v):
                _points(ax, -i, v, COLOUR[p])
        ax.axvline(0, color="black", lw=0.8, ls="--")
        ax.set_title(FAMILY[f])
        ax.margins(x=0.06)
    axes[0][0].set_yticks([-i for i in range(len(shown))], [POLICY[p] for p in shown])
    fig.supxlabel("RMSE change against never retraining (P0), % (negative: better)", fontsize=8)
    fig.suptitle(title, fontsize=9, x=0.01, ha="left")
    return fig


def policy_comparison_real(reader: RunReader) -> plt.Figure:
    return _against_p0(reader, "real", ["x1_moderate"], P.THREE, "change_vs_p0", "Ten real stocks, validation 2019-2021, moderate budget, no delay; one point per stock")


def policy_comparison_strong(reader: RunReader) -> plt.Figure:
    return _against_p0(reader, P.STRONG, ["x2_strong"], P.LINEAR_AND_FOREST, "change_vs_p0_after",
                       "ARTIFICIAL strong change, sessions after the change; one point per seed")


def synthetic_vs_real(reader: RunReader) -> plt.Figure:
    """Mean change against P0 by scenario for the random forest, the family that has both kinds of data."""
    t = reader.table("policy_comparison.csv")
    t = t[(t.family == "random_forest") & (t.delay == 0) & (t.budget == "moderate") & t.part.isin(["x1_moderate", "x2_core", "x2_strong"])]
    order = [s for s in ("real", *P.CORE_SCENARIOS, P.STRONG) if s in set(t.scenario)]
    fig, ax = plt.subplots(figsize=(WIDTH, 0.42 * len(order) + 1.3))
    for p, marker, shift in (("p1_periodic", "s", 0.2), ("p2_error_threshold", "^", 0.0), ("p4_baap_v1", "o", -0.2)):
        x = []
        for s in order:
            v = t[(t.scenario == s) & (t.policy == p)]["change_vs_p0_mean" if s in ("real", "none") else "change_vs_p0_after_mean"]
            x.append(100 * float(v.iloc[0]) if len(v) else np.nan)                  # a part that was left out stays empty
        ax.scatter(x, [shift - i for i in range(len(order))], marker=marker, s=28, color=COLOUR[p], label=POLICY[p])
    ax.axvline(0, color="black", lw=0.8, ls="--")
    ax.set_yticks([-i for i in range(len(order))], [SCENARIO[s] for s in order])
    ax.set_xlabel("Mean RMSE change against P0, % (negative: better)")
    fig.suptitle("Random forest, moderate budget; with a known change only the sessions after it", fontsize=9, x=0.01, ha="left")
    fig.legend(loc="outside lower center", ncols=3)
    return fig


def budget_experiment(reader: RunReader) -> plt.Figure:
    t = reader.table("budget_experiment.csv")
    names = {"ktightbtight": "K = 3, B = 3.5 fits", "ktightbfree": "K = 3, B free", "kfreebtight": "K free, B = 3.5 fits", "kfreebfree": "both free"}
    fig, axes = plt.subplots(1, 3, figsize=(WIDTH, 2.5), sharey=True)
    for ax, (column, title) in zip(axes, (("deployments_mean", "Deployments\nper run"), ("blocked_count_used_up_sum", "Requests with no\ndeployment left"),
                                          ("blocked_time_used_up_sum", "Requests with too\nlittle time left"))):
        for j, p in enumerate(("p1_periodic", "p2_error_threshold", "p4_baap_v1")):
            v = [float(t[(t.budget == b) & (t.policy == p)][column].iloc[0]) for b in names]
            ax.barh([-i - 0.25 * (j - 1) for i in range(4)], v, height=0.23, color=COLOUR[p], hatch=("", "//", "..")[j], edgecolor="white", label=POLICY[p])
        ax.set_title(title)
    axes[0].set_yticks([-i for i in range(4)], list(names.values()))
    fig.legend(*axes[0].get_legend_handles_labels(), loc="outside lower center", ncols=3)
    return fig


def overhead(reader: RunReader) -> plt.Figure:
    t = reader.table("overhead_summary.csv")
    parts = (("charged_s", "Charged: candidate fits", "#0072B2"), ("worker_start_s", "Worker start", "#B35900"), ("warm_up_s", "Warm-up fit", "#D9A066"),
             ("initial_fit_s", "Initial fit", "#00735C"), ("before_and_after_candidate_fits_s", "Transfer of data and models", "#8C6BB1"),
             ("holdout_evaluation_s", "Acceptance test", "#C44E52"), ("policy_s", "Policy", "#333333"))
    fig, ax = plt.subplots(figsize=(WIDTH, 2.6))
    left = np.zeros(len(t))
    for column, label, colour in parts:
        v = 100 * t[column] / t.measured_total_s
        ax.barh(range(len(t)), v, left=left, color=colour, label=label, edgecolor="white", lw=0.4)
        left += v.to_numpy()
    ax.set_yticks(range(len(t)), [FAMILY[f] for f in t.family])
    ax.set_xlabel("Share of the measured adaptation time of all experiment runs, %")
    ax.set_title("The budget covers only the candidate fits; everything else is measured and not charged")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.22), ncols=4)
    return fig


# ------------------------------------------------------------------ one run
def _x(run: RunView, d: pd.DataFrame):
    return (pd.to_datetime(d.origin_date), "Date") if run.key["data_kind"] == "real" else (d.origin_idx, "Session of the synthetic stream")


def _changes(ax, run: RunView) -> None:
    for c in run.change_points():
        ax.axvline(c, color="#C44E52", lw=1.2, ls="--")
        ax.annotate("known change", (c, 1), xycoords=("data", "axes fraction"), xytext=(3, -8), textcoords="offset points", fontsize=7, color="#A03030")


def forecast_vs_actual(run: RunView) -> plt.Figure:
    d = run.frame("predictions")
    x, label = _x(run, d)
    fig, ax = plt.subplots(figsize=(WIDTH, 2.4))
    ax.plot(x, 100 * d.y_true.astype(float), color="#B0B0B0", lw=0.6, label="Actual return")
    ax.plot(x, 100 * d.y_hat, color="#0072B2", lw=0.9, label="Forecast")
    _changes(ax, run)
    ax.set_xlabel(label)
    ax.set_ylabel("Next-day return, %")
    ax.legend(loc="upper left", ncols=2)
    return fig


def decision_timeline(run: RunView) -> plt.Figure:
    """Requests, deployments, rejections, blocks and alarms. Alarms are detections, never known changes."""
    d, e = run.frame("decisions"), run.frame("events")
    code = d.reason_code
    rows = (("Deployed", d[d.decision == "RETRAIN"], "#00735C", "o"), ("Candidate rejected", d[code == "R_CANDIDATE_NOT_BETTER"], "#B35900", "x"),
            ("Blocked by a budget", d[code.str.startswith("R_BUDGET")], "#C44E52", "|"), ("Detected alarm", e[e.event == "DRIFT_ALARM"], "#8C6BB1", "^"))
    fig, ax = plt.subplots(figsize=(WIDTH, 1.9))
    for i, (name, part, colour, marker) in enumerate(rows):
        if len(part):
            ax.scatter(_x(run, part)[0], [-i] * len(part), color=colour, marker=marker, s=26)
    ax.set_yticks([-i for i in range(len(rows))], [f"{name} ({len(part)})" for name, part, _, _ in rows])
    ax.set_ylim(-len(rows) + 0.4, 0.8)
    x = _x(run, d)[0]
    ax.set_xlim(x.iloc[0], x.iloc[-1])
    _changes(ax, run)
    ax.set_xlabel(_x(run, d)[1])
    return fig


def _budget(run: RunView, column: str, limit: str, ylabel: str) -> plt.Figure:
    d = run.frame("decisions")
    x, label = _x(run, d)
    total = run.budget[limit]
    fig, ax = plt.subplots(figsize=(WIDTH, 2.0))
    ax.step(x, total - d[column], where="post", color="#0072B2", lw=1.4)
    ax.axhline(total, color="black", lw=0.8, ls="--")
    ax.annotate("limit", (0.995, total), xycoords=("axes fraction", "data"), ha="right", va="bottom", fontsize=7.5)
    ax.set_ylim(0, total * 1.15)
    ax.set_xlabel(label)
    ax.set_ylabel(ylabel)
    return fig


def budget_count(run: RunView) -> plt.Figure:
    return _budget(run, "remaining_deployments", "max_deployments", "Deployments used")


def budget_time(run: RunView) -> plt.Figure:
    return _budget(run, "remaining_s", "max_charged_seconds", "Charged fit time used, s")


OVER_RUNS = {"model_comparison": model_comparison, "policy_comparison_real": policy_comparison_real, "policy_comparison_strong": policy_comparison_strong,
             "synthetic_vs_real": synthetic_vs_real, "budget_experiment": budget_experiment, "overhead": overhead}
OF_ONE_RUN = {"forecast_vs_actual": forecast_vs_actual, "decision_timeline": decision_timeline, "budget_count": budget_count, "budget_time": budget_time}


def showcase(runs: pd.DataFrame) -> dict[str, str]:
    """Two fixed examples, chosen by name and not by result: BAAP-v1 on the first artificial seed and on the first stock."""
    d = runs[(runs.policy == "p4_baap_v1") & (runs.delay == 0) & (runs.budget == "moderate") & (runs.status == "completed")]
    out = {}
    for name, part in (("synthetic", d[(d.scenario == P.STRONG) & (d.generation_seed == 1000) & (d.family == "random_forest") & (d.part == "x2_strong")]),
                       ("real", d[(d.unit == "ICICIBANK") & (d.family == "gradient_boosting") & (d.part == "x1_moderate")])):
        if len(part):
            out[name] = part.run_id.iloc[0]
    return out


def draw_all(reader: RunReader) -> list[Path]:
    """All figures for the current tables. A figure whose runs were left out is not drawn and is named in the answer of the caller."""
    folder = reader.root / "aggregates" / "version1" / "figures" / reader._tables().name
    folder.mkdir(parents=True, exist_ok=True)
    runs, out = reader.runs(), []
    have = set(runs.part)
    need = {"policy_comparison_strong": "x2_strong", "budget_experiment": "x3_budgets", "policy_comparison_real": "x1_moderate"}

    def save(fig: plt.Figure, name: str) -> None:
        temporary = folder / f".{name}.new.png"
        fig.savefig(temporary)
        plt.close(fig)
        os.replace(temporary, folder / f"{name}.png")
        out.append(folder / f"{name}.png")
    with plt.rc_context(STYLE):
        for name, make in OVER_RUNS.items():
            if need.get(name) in (None, *have):
                save(make(reader), name)
        for kind, run_id in showcase(runs).items():
            view = reader.run(run_id)
            for name, make in OF_ONE_RUN.items():
                save(make(view), f"{name}_{kind}")
    return out
