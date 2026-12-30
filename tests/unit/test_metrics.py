"""Metrics of one run (Phase 3 M3i; EXPERIMENTAL_PROTOCOL §3.2.1 to §3.2.3). Invented tables.

``oracle`` calculates the same metrics independently: exact fractions, square roots with 60 digits, and no use of the
production formulas.
"""
from __future__ import annotations

import ast
import copy
import math
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from budget_adaptation.evaluation import metrics as M
from budget_adaptation.experiments.storage import _columns, rows_of
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.jsonio import canonical_json_bytes
from budget_adaptation.persistence.schemas import (BUDGET_EVENTS, DECISIONS, DECISIONS_V2, EVENTS, MODELS,
                                                   PREDICTIONS_V2, TIMINGS)
from budget_adaptation.policies.base import REASON_CODES

SCHEMAS = {"predictions": PREDICTIONS_V2, "decisions": DECISIONS, "models": MODELS, "budget_events": BUDGET_EVENTS,
           "timings": TIMINGS, "events": EVENTS}
DEFAULT = ["W_NO_ALARM", "W_NO_NEW_LABELS", "R_FIT_FAILED", "T_DRIFT_ALARM", "R_BUDGET_COUNT_EXHAUSTED",
           "R_BUDGET_TIME_INSUFFICIENT", "W_NO_EVIDENCE"]
VALUES = [(0.02, 0.01, 0.001), (-0.01, 0.005, 0.001), (0.0, -0.02, 0.001), (0.03, 0.03, 0.002)]


class FakeRun:
    """Six tables as rows, given out as stored columns."""

    def __init__(self, tables: dict[str, list[dict]]):
        self.tables = tables

    def table(self, name):
        return _columns(SCHEMAS[name], self.tables[name])


def fake_run(codes=DEFAULT, values=VALUES, unavailable=("MISSING_LABEL", "WITHHELD_FINAL_TEST")) -> FakeRun:
    """A run whose tables agree with each other. ``codes``: one per session. ``values``: (y_true, y_hat, train mean)."""
    predictions, decisions, budget, timings, events, models = [], [], [], [], [], []
    labels = [*values, *unavailable]
    base = {"stream_id": "syn", "delay": 0, "config_ref": "c"}
    charged, deployed, version = 0.0, 0, 1

    def log(s, event, **over):
        budget.append({"event_idx": len(budget), "stream_id": "syn", "origin_idx": s, "event": event,
                       "n_deployed_after": deployed, "charged_after_s": charged, "since_first_event_s": 0.0, **over})

    def timing(item, s, status, times):
        timings.append({"timing_idx": len(timings), "stream_id": "syn", "item": item, "origin_idx": s,
                        "status": status, **times})

    first = {"pipeline_fit_s": 0.25, "wall_s": 0.5, "charged_s": 0.0}
    log(10, "FIT_STARTED", fit_kind="initial", version=1)
    log(10, "FIT_COMPLETED", fit_kind="initial", version=1, **first)
    timing("initial_fit", 10, "completed", first)
    model = {"stream_id": "syn", "family": "ridge", "seed": 42, "n_rows": 5, "first_origin_idx": 1,
             "last_origin_idx": 5, "y_train_mean": 0.001, "training_sha256": "x"}
    models.append({**model, "model_version": "ridge-v1", "version": 1, "fit_kind": "initial", "deployed_at_idx": 10})
    for k, code in enumerate(codes):
        s = 10 + k
        if k < len(labels):
            label = labels[k]
            known = type(label) is tuple
            y, y_hat, mean = label if known else (None, 0.01, 0.001)
            predictions.append({
                **base, "prediction_id": f"syn:{s}", "origin_idx": s, "target_idx": s + 1, "partition": "validation",
                "reveal_idx": s + 1, "model_version": "ridge-v1", "features_ref": "f", "y_hat": y_hat,
                "label_status": "revealed" if known else "unavailable", "unavailable_reason": None if known else label,
                "y_true": y, "error": y - y_hat if known else None, "revealed_at_idx": s + 1, "features_sha256": "x",
                "y_hat_zero": 0.0, "y_hat_train_mean": mean})
        decision, attempted, outcome = M.CODES[code]
        decisions.append({
            **base, "origin_idx": s, "policy": "p", "forecast_made": k < len(labels), "model_version_before": "m",
            "n_revealed": 0, "n_unavailable": 0, "decision": decision, "reason_code": code, "fit_attempted": attempted,
            "model_version_after": "m", "policy_us": float((k * 7) % 5 + 1)})
        if outcome != M.NO_REQUEST:
            events.append({"event_idx": len(events), "stream_id": "syn", "origin_idx": s, "kind": "request",
                           "event": "UPDATE_REQUEST", "reason_code": code, "source": "decisions"})
        if attempted:
            log(s, "ADMISSION_GRANTED")
            log(s, "FIT_STARTED", fit_kind="candidate", version=version + 1)
            t = 0.1 * (k + 1)
            charged += t
            times = {"pipeline_fit_s": t, "wall_s": 2 * t, "charged_s": t}
            log(s, outcome, fit_kind="candidate", version=version + 1, **times)
            timing("candidate_fit", s, "completed" if outcome == M.DEPLOYED else "failed", times)
        if outcome == M.DEPLOYED:
            version, deployed = version + 1, deployed + 1
            log(s, "DEPLOYMENT_REGISTERED", version=version)
            models.append({**model, "model_version": f"ridge-v{version}", "version": version, "fit_kind": "candidate",
                           "deployed_at_idx": s})
    timing("run_stream", None, "completed", {"wall_s": 9.0})
    return FakeRun({"predictions": predictions, "decisions": decisions, "models": models, "budget_events": budget,
                    "timings": timings, "events": events})


# ------------------------------------------------------------------ independent calculation
def _root(x: Fraction) -> Fraction:
    with localcontext() as c:
        c.prec = 60
        return Fraction((Decimal(x.numerator) / Decimal(x.denominator)).sqrt())


def oracle(tables: dict[str, list[dict]]) -> dict:
    """Errors, ratios, counts and times from the rows, with exact arithmetic. Only for finite, non-empty cases."""
    scored = [p for p in tables["predictions"] if p["label_status"] == "revealed"]
    exact = {}
    for f, column in (("model", "y_hat"), ("zero", "y_hat_zero"), ("train_mean", "y_hat_train_mean")):
        e = [Fraction(p["y_true"] - p[column]) for p in scored]
        exact["mae", f] = sum(map(abs, e)) / len(e)
        exact["rmse", f] = _root(sum(x * x for x in e) / len(e))
    out = {f"errors.{m}.{f}": v for (m, f), v in exact.items()}
    for m in ("mae", "rmse"):
        for f in ("zero", "train_mean"):
            out[f"relative.{m}_vs_{f}"] = exact[m, "model"] / exact[m, f] if exact[m, f] else None
    codes = [d["reason_code"] for d in tables["decisions"]]
    candidates = [t for t in tables["timings"] if t["item"] == "candidate_fit"]
    initial = next(t for t in tables["timings"] if t["item"] == "initial_fit")
    out |= {
        "observations.n_sessions": len(codes), "observations.n_forecasts": len(tables["predictions"]),
        "observations.n_sessions_without_forecast": len(codes) - len(tables["predictions"]),
        "observations.n_scored": len(scored),
        "observations.n_missing_label": sum(p["unavailable_reason"] == "MISSING_LABEL" for p in tables["predictions"]),
        "observations.n_withheld": sum(p["unavailable_reason"] == "WITHHELD_FINAL_TEST"
                                       for p in tables["predictions"]),
        "updates.n_requests": sum(c == "W_NO_NEW_LABELS" or c[0] in "RT" for c in codes),
        "updates.n_attempts": len(candidates),
        "updates.n_completed": sum(t["status"] == "completed" for t in candidates),
        "updates.n_failed": codes.count("R_FIT_FAILED"), "updates.n_deployed": len(tables["models"]) - 1,
        **{f"updates.n_blocked.{c}": codes.count(c) for c in (
            "W_NO_NEW_LABELS", "R_BUDGET_COUNT_EXHAUSTED", "R_BUDGET_TIME_INSUFFICIENT")},
        "compute.charged_s": sum(Fraction(t["charged_s"]) for t in candidates),
        "compute.initial_pipeline_fit_s": Fraction(initial["pipeline_fit_s"]),
        "compute.initial_wall_s": Fraction(initial["wall_s"]),
        "compute.candidate_pipeline_fit_s": sum(Fraction(t["pipeline_fit_s"]) for t in candidates),
        "compute.candidate_wall_s": sum(Fraction(t["wall_s"]) for t in candidates),
        "compute.run_wall_s": Fraction(tables["timings"][-1]["wall_s"])}
    policy_us = np.array([d["policy_us"] for d in tables["decisions"]])
    return {**out, "compute.policy_us_median": float(np.percentile(policy_us, 50)),
            "compute.policy_us_p99": float(np.percentile(policy_us, 99))}


def leaves(obj, path="") -> dict:
    if type(obj) is not dict:
        return {path: obj}
    return {k: v for name, value in obj.items() for k, v in leaves(value, f"{path}.{name}" if path else name).items()}


def assert_equals_oracle(metrics: dict, tables: dict[str, list[dict]]) -> None:
    got = {k: v for k, v in leaves({k: v for k, v in metrics.items() if k != "null_reasons"}).items()
           if k != "schema_version"}
    expected = oracle(tables)
    assert set(got) == set(expected)
    for name, value in got.items():
        e = expected[name]
        if e is None or type(value) is int:
            assert value == e and type(value) is type(e), name
        else:
            tolerance = Fraction(1, 10 ** (12 if name.startswith("compute") else 15))
            assert type(value) is float and abs(Fraction(value) - Fraction(e)) <= tolerance * abs(Fraction(e)), name


# ------------------------------------------------------------------ the whole object
def test_metrics_of_a_run_by_hand():
    m = M.compute_metrics(fake_run())
    assert m["schema_version"] == 1 and m["null_reasons"] == {}
    assert m["observations"] == {"n_sessions": 7, "n_forecasts": 6, "n_sessions_without_forecast": 1, "n_scored": 4,
                                 "n_missing_label": 1, "n_withheld": 1}
    assert m["updates"] == {"n_requests": 5, "n_attempts": 2, "n_completed": 1, "n_failed": 1, "n_deployed": 1,
                            "n_blocked": {"W_NO_NEW_LABELS": 1, "R_BUDGET_COUNT_EXHAUSTED": 1,
                                          "R_BUDGET_TIME_INSUFFICIENT": 1}}
    assert m["errors"]["mae"]["model"] == pytest.approx((0.01 + 0.015 + 0.02 + 0) / 4, rel=1e-15)
    assert m["errors"]["mae"]["zero"] == pytest.approx(0.06 / 4, rel=1e-15)
    assert m["errors"]["rmse"]["zero"] == pytest.approx(math.sqrt((4e-4 + 1e-4 + 9e-4) / 4), rel=1e-15)
    assert m["relative"]["mae_vs_zero"] == pytest.approx(0.75, rel=1e-15)
    c = m["compute"]
    assert (c["initial_pipeline_fit_s"], c["initial_wall_s"], c["run_wall_s"]) == (0.25, 0.5, 9.0)
    assert c["charged_s"] == c["candidate_pipeline_fit_s"] == 0.1 * 3 + 0.1 * 4
    assert c["candidate_wall_s"] == 0.2 * 3 + 0.2 * 4
    assert c["policy_us_median"] == 3.0
    assert_equals_oracle(m, fake_run().tables)


def test_fields_are_exactly_those_of_the_schema():
    m = M.compute_metrics(fake_run())
    assert list(leaves({k: v for k, v in m.items() if k != "null_reasons"})) == [
        "schema_version", *(f"observations.{n}" for n in (
            "n_sessions", "n_forecasts", "n_sessions_without_forecast", "n_scored", "n_missing_label", "n_withheld")),
        *(f"errors.{e}.{f}" for e in ("mae", "rmse") for f in ("model", "zero", "train_mean")),
        "relative.mae_vs_zero", "relative.rmse_vs_zero", "relative.mae_vs_train_mean", "relative.rmse_vs_train_mean",
        *(f"updates.{n}" for n in ("n_requests", "n_attempts", "n_completed", "n_failed", "n_deployed")),
        *(f"updates.n_blocked.{c}" for c in M.BLOCKED_CODES),
        *(f"compute.{n}" for n in ("charged_s", "initial_pipeline_fit_s", "initial_wall_s", "candidate_pipeline_fit_s",
                                   "candidate_wall_s", "run_wall_s", "policy_us_median", "policy_us_p99"))]
    assert M.BLOCKED_CODES == ("W_NO_NEW_LABELS", "R_BUDGET_COUNT_EXHAUSTED", "R_BUDGET_TIME_INSUFFICIENT")
    canonical_json_bytes(m)                                                             # JSON types only


@pytest.mark.parametrize("seed", range(20))
def test_random_runs_equal_the_independent_calculation(seed):
    rng = np.random.default_rng(seed)
    n = int(rng.integers(3, 60))
    values = [tuple(float(x) for x in rng.normal(0, 0.02, 3)) for _ in range(n)]
    codes = [str(c) for c in rng.choice(list(M.CODES), n + 2 + int(rng.integers(0, 4)))]
    run = fake_run(codes, values)
    assert_equals_oracle(M.compute_metrics(run), run.tables)


def test_codes_are_the_approved_ones():
    """The table of outcomes covers the vocabulary of A-52 completely, so every session belongs to exactly one case."""
    assert {code: decision for code, (decision, _, _) in M.CODES.items()} == dict(REASON_CODES)
    for code, (decision, attempted, outcome) in M.CODES.items():
        assert attempted == (decision == "RETRAIN" or code == "R_FIT_FAILED") == (outcome in (M.DEPLOYED, M.FIT_FAILED))


@pytest.mark.parametrize("code", M.CODES)
def test_every_outcome_alone(code):
    u = M.compute_metrics(fake_run([code] * 6))["updates"]
    _, attempted, outcome = M.CODES[code]
    requests = 0 if outcome == M.NO_REQUEST else 6
    assert u["n_requests"] == requests == u["n_attempts"] + sum(u["n_blocked"].values())
    assert u["n_attempts"] == 6 * attempted == u["n_completed"] + u["n_failed"]
    assert u["n_deployed"] == u["n_completed"] == 6 * (outcome == M.DEPLOYED)
    assert u["n_blocked"] == {c: 6 * (c == code) for c in M.BLOCKED_CODES}


def test_sums_are_exact_before_the_division():
    """Added one by one, the small errors would be lost."""
    values = [(1.0, 0.0, 0.0), *[(1e-16, 0.0, 0.0)] * 40]
    exact = sum(Fraction(y) for y, _, _ in values)
    m = M.compute_metrics(fake_run(["W_NO_ALARM"] * 43, values))
    assert m["errors"]["mae"]["model"] == float(exact) / 41 > 1.0 / 41


def test_no_candidate_gives_zero_times():
    run = fake_run(["W_NO_RETRAINING_POLICY"] * 6)
    c = M.compute_metrics(run)["compute"]
    assert [c[n] for n in ("charged_s", "candidate_pipeline_fit_s", "candidate_wall_s")] == [0.0] * 3


def test_both_versions_of_the_decision_table_and_unchanged_input(monkeypatch):
    run = fake_run()
    before = copy.deepcopy(run.tables)
    a = M.compute_metrics(run)
    monkeypatch.setitem(SCHEMAS, "decisions", DECISIONS_V2)
    assert M.compute_metrics(run) == a and run.tables == before
    for name, schema in SCHEMAS.items():
        T.validate_columns(schema, run.table(name))
        assert [{k: v for k, v in r.items() if v is not None} for r in rows_of(run.table(name))] == [
            {k: v for k, v in r.items() if v is not None} for r in before[name]]


# ------------------------------------------------------------------ values that do not exist
def null_paths(m):
    return {p for p, v in leaves({k: m[k] for k in ("errors", "relative")}).items() if v is None}


def test_without_a_scored_origin():
    m = M.compute_metrics(fake_run(values=[]))
    assert m["observations"]["n_scored"] == 0 and len(m["null_reasons"]) == 10
    assert set(m["null_reasons"].values()) == {"no_scored_origins"} and set(m["null_reasons"]) == null_paths(m)


def test_zero_denominator_also_with_a_zero_numerator():
    m = M.compute_metrics(fake_run(values=[(0.0, 0.0, 0.5), (0.0, 0.0, 0.5)]))
    assert m["null_reasons"] == dict.fromkeys(("relative.mae_vs_zero", "relative.rmse_vs_zero"), "zero_denominator")
    assert m["errors"]["mae"] == {"model": 0.0, "zero": 0.0, "train_mean": 0.5}
    assert null_paths(m) == set(m["null_reasons"])
    assert m["relative"]["mae_vs_train_mean"] == 0.0
    m = M.compute_metrics(fake_run(values=[(0.0, 0.1, 0.5)]))
    assert m["null_reasons"]["relative.mae_vs_zero"] == "zero_denominator" and m["relative"]["mae_vs_zero"] is None


def test_results_that_are_not_finite():
    m = M.compute_metrics(fake_run(values=[(1e200, 0.0, 1e200), (1e200, 0.0, 1e200)]))   # the square overflows
    assert m["errors"]["mae"]["model"] == 1e200 and m["errors"]["rmse"]["model"] is None
    assert m["null_reasons"] == {
        "errors.rmse.model": "not_finite", "errors.rmse.zero": "not_finite", "relative.rmse_vs_zero": "not_finite",
        "relative.mae_vs_train_mean": "zero_denominator", "relative.rmse_vs_train_mean": "not_finite"}
    m = M.compute_metrics(fake_run(values=[(1.7e308, 0.0, 0.0), (1.7e308, 0.0, 0.0)]))   # the exact sum overflows
    assert m["null_reasons"]["errors.mae.model"] == "not_finite" and null_paths(m) == set(m["null_reasons"])
    m = M.compute_metrics(fake_run(values=[(5e-324, 1e10, 0.0)]))                         # the ratio overflows
    assert m["null_reasons"]["relative.mae_vs_zero"] == "not_finite"


def test_one_scored_origin_and_no_small_constant():
    m = M.compute_metrics(fake_run(values=[(1e-300, 3e-300, 2e-300)]))
    assert m["errors"]["mae"]["zero"] == 1e-300 and m["relative"]["mae_vs_zero"] == pytest.approx(2.0, rel=1e-15)
    assert m["null_reasons"]["relative.rmse_vs_zero"] == "zero_denominator"                # the square underflows to 0


# ------------------------------------------------------------------ percentiles
def test_percentiles_by_hand():
    assert [M.percentile([4.0], q) for q in (50, 99)] == [4.0, 4.0]
    assert M.percentile([3.0, 1.0], 50) == 2.0 and M.percentile([1.0, 3.0], 99) == 1.0 + 0.99 * 2.0
    assert M.percentile([5.0, 1.0, 2.0], 50) == 2.0
    assert [M.percentile([float(k) for k in range(101)], q) for q in (50, 99)] == [50.0, 99.0]
    with pytest.raises(M.MetricsError, match="at least one value"):
        M.percentile([], 50)


@pytest.mark.parametrize("n", [1, 2, 3, 4, 99, 100, 101, 739])
def test_percentiles_equal_numpy(n):
    x = np.random.default_rng(n).lognormal(3, 2, n)
    for q in (50, 99):
        assert M.percentile(x.tolist(), q) == pytest.approx(float(np.percentile(x, q)), rel=1e-12)


# ------------------------------------------------------------------ contradictions
def change(table, row, **values):
    def apply(t):
        t[table][row].update(values)
    return apply


def drop(table, row):
    return lambda t: t[table].pop(row)


UP = math.nextafter
CONTRADICTIONS = {
    "unknown code": change("decisions", 0, reason_code="W_OTHER"),
    "wrong decision for a code": change("decisions", 1, decision="REJECT"),
    "attempt without a fit": change("decisions", 1, fit_attempted=True),
    "fit without an attempt": change("decisions", 2, fit_attempted=False),
    "another blocked code": change("decisions", 4, reason_code="R_BUDGET_TIME_INSUFFICIENT"),
    "request missing in the timeline": drop("events", 0),
    "request at another session": change("events", 0, origin_idx=10),
    "unknown budget event": change("budget_events", 2, event="ADMISSION_REFUSED"),
    "additional unknown budget event": lambda t: t["budget_events"].append(
        {**t["budget_events"][-1], "event": "OTHER", "event_idx": len(t["budget_events"])}),
    "admission at another session": change("budget_events", 2, origin_idx=11),
    "failed initial fit": change("budget_events", 1, event="FIT_FAILED"),
    "second initial fit": change("budget_events", 3, fit_kind="initial"),
    "admission of a kind": change("budget_events", 2, fit_kind="candidate"),
    "fit at another session": change("budget_events", 3, origin_idx=11),
    "completed instead of failed": change("budget_events", 4, event="FIT_COMPLETED"),
    "deployment missing": drop("budget_events", -1),
    "deployment at another session": change("budget_events", -1, origin_idx=12),
    "order of the events": change("budget_events", 3, event_idx=9),
    "running charge, one bit": change("budget_events", -1, charged_after_s=UP(0.1 * 3 + 0.1 * 4, 1)),
    "running charge in the middle": change("budget_events", 5, charged_after_s=0.0),
    "running deployments": change("budget_events", -1, n_deployed_after=0),
    "charge of a fit, one bit": change("budget_events", 4, charged_s=UP(0.1 * 3, 1)),
    "charged initial fit": lambda t: [t[n][k].update(charged_s=0.1) for n, k in (("budget_events", 1), ("timings", 0))],
    "fit without a time": change("budget_events", 4, wall_s=None),
    "no event": lambda t: t["budget_events"].clear(),
    "no timing": lambda t: t["timings"].clear(),
    "timing differs, one bit": change("timings", 1, wall_s=UP(0.6000000000000001, 1)),
    "timing status": change("timings", 1, status="completed"),
    "row of the run missing": drop("timings", -1),
    "model missing": drop("models", -1),
    "error, one bit": change("predictions", 0, error=UP(0.02 - 0.01, 1)),
    "label status": change("predictions", 0, label_status="pending"),
    "revealed with a reason": change("predictions", 0, unavailable_reason="MISSING_LABEL"),
    "revealed without a value": change("predictions", 0, y_true=None),
    "unavailable with a value": change("predictions", 4, y_true=0.1),
    "unknown reason": change("predictions", 4, unavailable_reason="OTHER"),
    "forecast without a decision": change("decisions", 0, forecast_made=False),
    "forecast missing": drop("predictions", 2),
    "session twice": change("decisions", 6, origin_idx=15),
    "no session": lambda t: t["decisions"].clear(),
}


@pytest.mark.parametrize("kind", CONTRADICTIONS)
def test_tables_that_contradict_each_other_give_no_metrics(kind):
    run = fake_run()
    CONTRADICTIONS[kind](run.tables)
    with pytest.raises(M.MetricsError):
        M.compute_metrics(run)


# ------------------------------------------------------------------ contract
def test_extension_returns_only_the_metrics_file():
    run = fake_run()
    assert M.metrics_extension(run) == {"metrics.json": M.compute_metrics(run)}


def test_the_module_reads_no_file_and_knows_only_persistence():
    """Syntax tree: no file access, no NumPy, no model, policy, stream, budget or runner."""
    tree = ast.parse(Path(M.__file__).read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {"." * n.level + (n.module or "") for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert imported == {"__future__", "math", "collections.abc", "..persistence.jsonio"}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not names & {"open", "exec", "eval", "__import__", "read_bytes", "write_bytes", "write_text",
                        "_tables"}
