"""What each view of the dashboard shows: frames taken from ``RunReader``. Selecting, filtering, sorting and choosing columns only (A-15).

No value is calculated here. This module does not import Streamlit, so the engine's own tests check it too.
"""
from __future__ import annotations

from collections.abc import Mapping

import pandas as pd

from budget_adaptation.persistence.reader import RunReader, RunView

VIEWS = ("Actual and predicted returns", "MAE and RMSE", "Drift events", "Decisions and reasons", "Update-count budget", "Fitting-time budget",
         "Comparison of strategies", "Comparison of forecasting models", "Retraining history", "Synthetic and real results")
MANDATORY = VIEWS[:7]
DEFERRED: tuple[str, ...] = ()                              # a view that is not delivered is named here and shown in the overview
OF_ONE_RUN = (*VIEWS[:6], VIEWS[8])
FILTERS = ("part", "scenario", "family", "policy", "delay", "budget", "unit")
KNOWN, DETECTED = "known change of the synthetic stream", "detected alarm"


def select(runs: pd.DataFrame, chosen: Mapping[str, object]) -> pd.DataFrame:
    """Completed runs with these values; an empty choice does not filter."""
    d = runs[runs.status == "completed"]
    for column, value in chosen.items():
        if value is not None:
            d = d[d[column] == value]
    return d


def options(runs: pd.DataFrame, chosen: Mapping[str, object], column: str) -> list:
    """Values of ``column`` that still exist under the choices before it, in the order of the table."""
    return list(dict.fromkeys(select(runs, chosen)[column].tolist()))


def returns(run: RunView) -> pd.DataFrame:
    return run.frame("predictions")[["origin_idx", "origin_date", "target_idx", "y_true", "y_hat", "y_hat_zero", "y_hat_train_mean", "error", "model_version",
                                     "label_status", "revealed_at_idx"]]


def errors(run: RunView) -> pd.DataFrame:
    """MAE and RMSE of the run as stored in ``metrics.json``."""
    m = run.metrics()
    return pd.DataFrame([{"metric": n.upper(), "model": m["errors"][n]["model"], "zero forecast": m["errors"][n]["zero"],
                          "training mean": m["errors"][n]["train_mean"], "model / zero": m["relative"][f"{n}_vs_zero"]} for n in ("mae", "rmse")])


def drift_events(run: RunView) -> pd.DataFrame:
    """Known changes (synthetic only) and alarms, in one list and never under the same name."""
    e = run.frame("events")
    alarms = e[e.event == "DRIFT_ALARM"]
    rows = [{"origin_idx": c, "origin_date": None, "kind": KNOWN} for c in run.change_points()]
    rows += [{"origin_idx": s, "origin_date": d, "kind": DETECTED} for s, d in zip(alarms.origin_idx, alarms.origin_date)]
    return pd.DataFrame(sorted(rows, key=lambda r: r["origin_idx"]), columns=["origin_idx", "origin_date", "kind"])


def decisions(run: RunView, *, only_requests: bool = False) -> pd.DataFrame:
    d = run.frame("decisions")
    if only_requests:
        d = d[d.trigger.notna()]
    return d[["origin_idx", "origin_date", "decision", "reason_code", "trigger", "model_version_before", "model_version_after", "skill_recent", "skill_reference",
              "deterioration", "threshold", "cost_fraction", "alarm", "remaining_deployments", "remaining_s", "next_cost_s"]]


def history(run: RunView) -> pd.DataFrame:
    """Every candidate fit and what became of it."""
    return run.frame("attempts")[["attempt_idx", "origin_idx", "origin_date", "trigger", "result", "deployed", "current_version", "candidate_version",
                                  "holdout_mae_candidate", "holdout_mae_current", "charged_s", "overrun_s"]]


def count_budget(run: RunView) -> dict:
    c = run.compliance()
    return {"limit": c["allocated"]["deployments"], "used": c["used"]["deployments"], "left": c["remaining"]["deployments"],
            "requests blocked by this limit": c["counts"]["blocked_by_deployments"], "respected": c["within"]["deployments"]}


def time_budget(run: RunView) -> dict:
    c = run.compliance()
    return {"limit, s": c["allocated"]["charged_s"], "charged, s": c["used"]["charged_s"], "left, s": c["remaining"]["charged_s"],
            "requests blocked by this limit": c["counts"]["blocked_by_time"], "overrun, s": c["overrun_s"], "respected": c["within"]["time"]}


STRATEGY = ["part", "scenario", "family", "delay", "budget", "policy", "n_completed", "rmse_vs_zero_mean", "mae_vs_zero_mean", "change_vs_p0_mean",
            "change_vs_p0_after_mean", "n_better_than_p0", "n_identical_to_p0", "deployments_mean", "rejected_mean", "blocked_by_deployments_sum",
            "blocked_by_time_sum", "charged_s_sum", "uncharged_s_sum", "n_compliant"]
TESTS = ["group", "role", "scenario", "family", "delay", "budget", "policy_a", "policy_b", "n_pairs", "n_without_difference", "n_a_better", "mean_change",
         "ci_low", "ci_high", "p_wilcoxon", "p_holm_group", "p_holm_all_exploratory", "n_tests_in_group", "reading"]


def strategies(reader: RunReader) -> pd.DataFrame:
    return reader.table("policy_comparison.csv")[STRATEGY]


def tests(reader: RunReader) -> pd.DataFrame:
    return reader.table("statistical_tests.csv")[TESTS]


def models(reader: RunReader) -> pd.DataFrame:
    return reader.table("model_comparison.csv")


def synthetic_and_real(reader: RunReader) -> pd.DataFrame:
    """The groups that exist for both kinds of data: no delay, moderate budget."""
    t = reader.table("policy_comparison.csv")
    t = t[(t.delay == 0) & (t.budget == "moderate") & t.part.isin(["x1_moderate", "x2_core", "x2_strong"]) & (t.family != "gradient_boosting")]
    return t[["data_kind", "scenario", "family", "policy", "n_completed", "rmse_vs_zero_mean", "change_vs_p0_mean", "change_vs_p0_after_mean", "deployments_mean"]]
