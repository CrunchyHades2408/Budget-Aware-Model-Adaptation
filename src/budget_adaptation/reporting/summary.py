"""Tables of the Phase 3 report, as Markdown, from one generation of comparison tables (Phase 3 M3k).

The form was fixed before the pilot was carried out. Everything is copied or added up from the generation; nothing is
ranked, marked as best, tested or selected (A-100, A-101; EXPERIMENTAL_PROTOCOL §3.2.8). Policy-dependent diagnostics
are not shown; they stay in ``policy_comparison.csv``. No mean is taken over families, delays, scenarios or policy
configurations.
"""
from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

from ..persistence.runs import ResultsFolder
from .generations import Generation, read_aggregates

FAMILIES = {"linear": "linear", "ridge": "Ridge", "random_forest": "random forest",
            "gradient_boosting": "gradient boosting"}
CONFIGURATIONS = {("p0_no_retraining", None): "P0", ("p1_periodic", None): "P1", ("p2_error_threshold", None): "P2",
                  ("p3_drift_detector", "adwin"): "P3 with ADWIN",
                  ("p3_drift_detector", "page_hinkley"): "P3 with Page–Hinkley"}


def _table(head: Sequence[str], rows: Iterable[Sequence]) -> str:
    lines = [head, ["---"] * len(head), *rows]
    return "\n".join("| " + " | ".join(str(c) for c in line) + " |" for line in lines) + "\n"


def _number(x: float | None, digits: int) -> str:
    return "–" if x is None else f"{x:.{digits}f}"


def _mean(row: dict, name: str, digits: int) -> str:
    """mean (sd); a dash if there is no value."""
    return f"{_number(row[f'{name}_mean'], digits)} ({_number(row[f'{name}_sd'], digits)})"


def _name(row: dict) -> str:
    return CONFIGURATIONS[row["policy"], row["detector"]]


def _data(row: dict) -> str:
    return "real" if row["data_kind"] == "real" else f"synthetic, {row['scenario']}"


def _order(row: dict) -> tuple:
    return (row["data_kind"] != "real", row["scenario"] or "", list(FAMILIES).index(row["family"]), row["delay"],
            list(CONFIGURATIONS).index((row["policy"], row["detector"])))


def _runs(rows: list[dict]) -> str:
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((_data(r), FAMILIES[r["family"]]), []).append(r)
    out = [[*k, len(g), *(sum(r["status"] == s for r in g) for s in ("completed", "failed"))]
           for k, g in groups.items()]
    out.append(["**all**", "", *(sum(r[k] for r in out) for k in (2, 3, 4))])
    return _table(["Data", "Family", "Runs", "Completed", "Failed"], out)


def _errors(rows: list[dict]) -> str:
    return _table(["Data", "Family", "D", "Configuration", "Streams", "MAE", "RMSE", "MAE / zero forecast",
                   "RMSE / zero forecast"],
                  [[_data(r), FAMILIES[r["family"]], r["delay"], _name(r), r["mae_vs_zero_n"], _mean(r, "mae_model", 6),
                    _mean(r, "rmse_model", 6), _mean(r, "mae_vs_zero", 4), _mean(r, "rmse_vs_zero", 4)] for r in rows])


def _updates(rows: list[dict]) -> str:
    return _table(["Data", "Family", "D", "Configuration", "Runs used / expected", "Requests", "No new labels",
                   "Attempted fits", "Failed fits", "Deployed", "Charged s per run"],
                  [[_data(r), FAMILIES[r["family"]], r["delay"], _name(r),
                    f"{r['n_runs_used']} / {r['n_runs_expected']}",
                    *("–" if r[f"{n}_sum"] is None else r[f"{n}_sum"] for n in (
                        "n_requests", "n_blocked_W_NO_NEW_LABELS", "n_attempts", "n_failed", "n_deployed")),
                    _number(r["charged_s_mean_per_run"], 3)] for r in rows])


def _without_deployment(rows: list[dict]) -> str:
    """A-101: a configuration without a deployment is reported as such."""
    out = []
    for c, name in CONFIGURATIONS.items():
        mine = [r for r in rows if (r["policy"], r["detector"]) == c and r["status"] == "completed"]
        out.append([name, len(mine), sum(r["n_deployed"] == 0 for r in mine), sum(r["n_requests"] == 0 for r in mine)])
    return _table(["Configuration", "Completed runs", "Runs without a deployment", "Runs without a request"], out)


def _costs(rows: list[dict]) -> str:
    """Measured cost per run (needed for P-24)."""
    groups: dict[tuple, list[float]] = {}
    for r in rows:
        if r["status"] == "completed":
            groups.setdefault((r["data_kind"], FAMILIES[r["family"]]), []).append(r["run_wall_s"])
    out = [[*k, len(v), _number(min(v), 2), _number(math.fsum(v) / len(v), 2), _number(max(v), 2),
            _number(math.fsum(v) / 60, 1)] for k, v in groups.items()]
    return _table(["Data", "Family", "Completed runs", "Shortest s", "Mean s", "Longest s", "Sum min"], out)


def pilot_tables(g: Generation) -> str:
    """The five tables of the report."""
    c = g.manifest["content"]
    run_rows, policy = sorted(g.rows("run_metrics"), key=_order), sorted(g.rows("policy_comparison"), key=_order)
    changed = "changed" if c["timing_conditions_changed"] else "did not change"
    return "\n".join([
        f"Generation `{g.id}` of `{c['identity']['experiment_id']}`, tables built by commit "
        f"`{g.manifest['provenance']['code']['commit']}`. The recorded power state {changed} between the experiment "
        f"records.\n",
        "### Table 1. Runs\n", _runs(run_rows),
        "### Table 2. Errors per policy configuration\n",
        "Mean (standard deviation) over streams: stocks for real data, generation seeds for synthetic data.\n",
        _errors(policy),
        "### Table 3. Requests, fits and deployments, summed over the runs used\n", _updates(policy),
        "### Table 4. Completed runs without a deployment\n", _without_deployment(run_rows),
        "### Table 5. Measured wall time per run\n", _costs(run_rows)])


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m budget_adaptation.reporting.summary", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", type=Path)
    parser.add_argument("experiment_id")
    parser.add_argument("--generation", help="complete generation ID; default: the active one")
    parser.add_argument("--output", type=Path, required=True, help="new Markdown file")
    a = parser.parse_args(argv)
    text = pilot_tables(read_aggregates(ResultsFolder(a.results), a.experiment_id, a.generation))
    with a.output.open("xb") as f:
        f.write(text.encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
