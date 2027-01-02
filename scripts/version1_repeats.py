"""The 24 independent repeats of Version 1, with the check that fits a sample of runs (A-124).

    python scripts/version1_repeats.py --results FOLDER --build BUILD

Use this in place of ``bama-v1 repeats``, which stops with "not every stream has every policy configuration". The 24 repeats are single
runs, drawn before the first experiment. That rule is right for a complete experiment and cannot hold for a draw of single runs.
Here it is checked where it belongs: every experiment that a repeat comes from must be complete, in its plan and in what is stored.

Why a script and not a change of the package: a calibration is only valid for the exact source of the package. With any changed file below
``src`` the stored calibrations would be refused, and repeats with new ones would not have the budgets of the first runs. So the package
stays as it was when the 1,660 runs were made, and this script only calls it. Nothing is written before all sources are checked.
"""
import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

from budget_adaptation.budget.calibration import CalibrationError
from budget_adaptation.experiments.timing_trace import compare_repeats
from budget_adaptation.persistence.jsonio import canonical_json_bytes
from budget_adaptation.persistence.runs import COMPLETED, KEY_FIELDS, ResultsFolder, StorageError
from budget_adaptation.reporting.aggregates import AggregateError, ExpectedMatrix
from budget_adaptation.reporting.budget_tables import match_runs
from budget_adaptation.reporting.environment import experiment_folder
from budget_adaptation.utils.env import git_state
from budget_adaptation.utils.io import write_once_bytes
from budget_adaptation.utils.paths import repo_root
from budget_adaptation.version1 import driver as D
from budget_adaptation.version1 import plan as P
from budget_adaptation.version1.cli import _calibrations, _say


class RepeatSample(ExpectedMatrix):
    """The plan of the repeats. All rules for single runs hold; only the rule for complete experiments is left to ``sources``."""

    def __post_init__(self) -> None:
        if not self.runs:
            raise AggregateError("the expected matrix is empty")
        for r in self.runs:                                 # every rule for a single run, by the accepted class itself
            ExpectedMatrix(self.experiment_id, self.commit, self.package_version, (r,))
        object.__setattr__(self, "runs", tuple(sorted(self.runs, key=lambda r: tuple(map(str, r.id)))))
        if len({r.id for r in self.runs}) != len(self.runs):
            raise AggregateError("the expected matrix names a run twice")


@contextmanager
def sample_plan():
    """``driver.carry_out`` makes its plan with ``RepeatSample``, for the repeats only. Reading the plans of the experiments is not affected."""
    D.ExpectedMatrix = RepeatSample
    try:
        yield
    finally:
        D.ExpectedMatrix = ExpectedMatrix


def sources(results: ResultsFolder, config, streams: Mapping, calibrations: Mapping, runs: Sequence[P.V1Run]) -> dict:
    """First runs of the repeats, by key. Writes nothing."""
    final, first = D.execution_set(results), {}
    for part in dict.fromkeys(r.part for r in runs):
        plan = D.read_plan(results, D.experiment_of(part))  # refuses a plan in which a stream lacks a policy configuration
        size = final["parts"].get(part, {}).get("runs")
        D._need(len(plan.runs) == size, f"{part}: the plan holds {len(plan.runs)} runs, the execution set {size} runs")
        D._need(plan.commit == final["commit"], f"{part}: planned with another commit than the execution set")
        pairs = match_runs(plan, D.runs_of(results.root, D.experiment_of(part)))
        missing = [e.id for e, run in pairs if run is None]
        D._need(not missing, f"{part}: {len(missing)} of {len(pairs)} planned runs not stored: {missing[:5]}")
        by_id = {e.id: (e, run) for e, run in pairs}
        for r in (r for r in runs if r.part == part):
            e = D.expected(D.experiment_of(part), D.settings(config, streams, calibrations, r))
            planned, run = by_id.get(e.id, (None, None))
            D._need(planned == e, f"{r.name}: not the planned first run (key, configuration, budget or data)")
            D._need(run.status == COMPLETED, f"{r.name}: the first run failed; there is nothing to repeat")
            D._need(e.id not in first, f"{r.name}: drawn twice")
            first[e.id] = run
    return first


def repeats(results: ResultsFolder, config, streams: Mapping, calibrations: Mapping, *, say=_say) -> dict:
    """The drawn runs, carried out a second time with the same budgets, and compared. Differences are reported, not judged."""
    runs = D.by_name(config, D.execution_set(results)["repeats"])
    first = sources(results, config, streams, calibrations, runs)
    say(f"V1-REPEAT-SOURCES {len(first)} of {len(runs)} first runs found, all in complete experiments: {list(dict.fromkeys(r.part for r in runs))}")
    with sample_plan():
        counted = D.carry_out(results, config, streams, calibrations, runs, experiment=D.REPEATS, say=say)
    again = {tuple(r.manifest["key"][k] for k in KEY_FIELDS): r for r in D.runs_of(results.root, D.REPEATS)}
    pairs = [compare_repeats(first[k], r) for k, r in again.items() if r.status == COMPLETED]
    out = {"schema_version": 1, "commit_first_runs": D.execution_set(results)["commit"], "commit_repeats": git_state(repo_root())["commit"],
           **counted, "n_compared": len(pairs), "n_same_decisions": sum(p["same_decisions"] for p in pairs),
           "n_same_forecasts": sum(p["same_forecasts"] for p in pairs), "pairs": pairs}
    path = experiment_folder(results, D.REPEATS) / "comparison.json"
    if not path.exists():
        write_once_bytes(path, canonical_json_bytes(out))
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--build", type=Path, required=True)
    a = parser.parse_args(argv)
    config = P.load_v1_config()
    with ResultsFolder(a.results) as results:
        final = D.execution_set(results)
        D._need(final is not None, "the execution set is not frozen")
        runs = D.by_name(config, final["repeats"])
        streams = P.load_v1_streams(config, a.build, runs)
        out = repeats(results, config, streams, _calibrations(results, config, streams, runs))
    _say(f"V1-REPEATS {json.dumps({k: v for k, v in out.items() if k != 'pairs'})}")
    return 0 if out["n_compared"] == out["planned"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (D.DriverError, AggregateError, StorageError, CalibrationError, ValueError) as error:
        sys.exit(f"stopped: {error}")
