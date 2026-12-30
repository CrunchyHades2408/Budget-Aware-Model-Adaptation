"""Expected matrix, cohorts, aggregation and the three tables (Phase 3 M3i; EXPERIMENTAL_PROTOCOL §3.2.6 to §3.2.8).
Invented metrics; the worked example is that of §3.2.6."""
from __future__ import annotations

import copy
import statistics
from fractions import Fraction

import pytest

from budget_adaptation.evaluation.metrics import compute_metrics
from budget_adaptation.persistence.jsonio import canonical_json_bytes
from budget_adaptation.reporting import aggregates as A
from tests.unit.test_metrics import fake_run

METRICS = compute_metrics(fake_run())
CONFIGURATIONS = [("p0_no_retraining", None), ("p1_periodic", None), ("p2_error_threshold", None),
                  ("p3_drift_detector", "adwin"), ("p3_drift_detector", "page_hinkley")]
P0, P1 = CONFIGURATIONS[:2]


def key(stream="A", configuration=P0, seed=None, **over):
    k = {"stream_id": f"real_{stream}", "data_kind": "real", "scenario": None, "generation_seed": None,
         "family": "ridge", "policy": configuration[0], "detector": configuration[1], "delay": 5,
         "profile": "permissive", "model_seed": 42}
    if seed is not None:
        k |= {"stream_id": f"syn_{stream}_{seed}", "data_kind": "synthetic", "scenario": stream,
              "generation_seed": seed}
    return {**k, **over}


def run(k, values=(), status="completed", number=[0]):
    """A run with the metrics of the fake run, except ``values`` ("block/name" -> value)."""
    number[0] += 1
    m = copy.deepcopy(METRICS)
    for path, value in dict(values).items():
        *parents, last = path.split("/")
        block = m
        for p in parents:
            block = block[p]
        block[last] = value
        if value is None:
            m["null_reasons"][path.replace("/", ".")] = "not_finite"
    failed = status == "failed"
    return A.Run(f"run{number[0]:04d}", f"{number[0]:064x}", "c" * 64, k, 750, status,
                 {"session": 7, "step": "forecast", "message": "a, b"} if failed else None, None if failed else m, {})


def policy_rows(runs):
    rows = A.build_rows(runs)["policy_comparison.csv"]
    return {(r["policy"], r["detector"], r["scenario"], r["family"]): r for r in rows}


# ------------------------------------------------------------------ worked example
def test_worked_example_real_data():
    """Two stocks with different numbers of origins count one half each."""
    runs = [run(key(s, c), {"relative/mae_vs_zero": v, "observations/n_scored": n}) for s, c, v, n in (
        ("S1", P0, 0.99, 718), ("S2", P0, 1.03, 650), ("S1", P1, 0.97, 718), ("S2", P1, 1.07, 650))]
    rows = policy_rows(runs)
    for (policy, _), mean, sd in ((P0, 1.010, 0.0283), (P1, 1.020, 0.0707)):
        r = rows[policy, None, None, "ridge"]
        assert r["mae_vs_zero_mean"] == pytest.approx(mean, rel=1e-15) and round(r["mae_vs_zero_sd"], 4) == sd
        assert r["mae_vs_zero_n"] == r["n_runs_used"] == r["n_runs_expected"] == 2


SEEDS = {P0: {1000: 0.98, 1001: 1.02, 1002: 1.00, 1003: 0.90, 1004: 1.04},
         P1: {1000: 0.96, 1001: 1.00, 1002: 1.02, 1003: None, 1004: 1.02}}


def seeds(**undefined):
    out = []
    for c, values in SEEDS.items():
        for seed, v in values.items():
            extra = {"relative/rmse_vs_zero": None} if undefined and (c, seed) == (P1, 1001) else {}
            out.append(run(key("none", c, seed), status="failed") if v is None
                       else run(key("none", c, seed), {"relative/mae_vs_zero": v, **extra}))
    return out


def test_worked_example_synthetic_data_with_a_failed_seed():
    runs = seeds()
    rows = policy_rows(runs)
    a, b = (rows[c[0], None, "none", "ridge"] for c in (P0, P1))
    assert a["mae_vs_zero_mean"] == pytest.approx(1.010, rel=1e-15) and round(a["mae_vs_zero_sd"], 4) == 0.0258
    assert b["mae_vs_zero_mean"] == pytest.approx(1.000, rel=1e-15) and round(b["mae_vs_zero_sd"], 4) == 0.0283
    counts = ("n_runs_expected", "n_runs_used", "n_runs_failed", "n_runs_excluded")
    assert [a[n] for n in counts] == [5, 4, 0, 1] and [b[n] for n in counts] == [5, 4, 1, 0]
    cohort = {(r["policy"], r["generation_seed"]): r["cohort"] for r in A.build_rows(runs)["run_metrics.csv"]}
    assert cohort[P0[0], 1003] == "excluded" and cohort[P1[0], 1003] == "failed"
    assert sum(v == "used" for v in cohort.values()) == 8


def test_worked_example_undefined_metric():
    """The seed leaves this metric for both policies, no other metric and no run count."""
    rows = policy_rows(seeds(undefined=True))
    for c in (P0, P1):
        r = rows[c[0], None, "none", "ridge"]
        assert (r["rmse_vs_zero_n"], r["mae_vs_zero_n"], r["n_runs_used"]) == (3, 4, 4)


def test_example_with_ten_stocks():
    runs = [run(key(f"S{k}", c), status="failed" if (k, c[0]) == (9, "p2_error_threshold") else "completed")
            for k in range(10) for c in CONFIGURATIONS]
    for (policy, *_), r in policy_rows(runs).items():
        counts = [r[n] for n in ("n_runs_expected", "n_runs_used", "n_runs_failed", "n_runs_excluded")]
        assert counts == ([10, 9, 1, 0] if policy == "p2_error_threshold" else [10, 9, 0, 1])


def test_a_stock_without_a_common_value_leaves_the_metric_for_all():
    def rows(*missing):
        return policy_rows([run(key(s, c), {"errors/mae/model": None if (s, c) in missing else v})
                            for s, v in (("S1", 1.0), ("S2", 3.0)) for c in (P0, P1)])
    one = rows(("S2", P1))
    none = rows(("S1", P0), ("S2", P1))
    for c in (P0, P1):
        r = one[c[0], None, None, "ridge"]
        assert (r["mae_model_mean"], r["mae_model_sd"], r["mae_model_n"], r["n_runs_used"]) == (1.0, None, 1, 2)
        r = none[c[0], None, None, "ridge"]
        assert (r["mae_model_mean"], r["mae_model_sd"], r["mae_model_n"], r["n_runs_used"]) == (None, None, 0, 2)


def test_empty_cohort_gives_empty_values_not_zeros():
    runs = [run(key("S1", P0), status="failed"), run(key("S1", P1))]
    for r in policy_rows(runs).values():
        assert r["n_runs_used"] == r["mae_model_n"] == 0
        assert {n for n, v in r.items() if v is None} >= {"mae_model_mean", "mae_model_sd"}
        assert not any(n.endswith(("_sum", "_mean_per_run")) or n.startswith("mean_of_run") for n in r)


# ------------------------------------------------------------------ aggregation rules
def test_statistics_are_exact():
    values = [0.1, 0.2, 0.4, 0.9]
    mean, sd = A.mean_and_sd(values)
    exact = [Fraction(v) for v in values]
    assert mean == pytest.approx(float(sum(exact) / 4), rel=1e-15)
    assert sd == pytest.approx(statistics.stdev(exact), rel=1e-12)
    assert A.mean_and_sd([2.0]) == (2.0, None) and A.mean_and_sd([]) == (None, None)


def test_only_streams_are_averaged():
    """One row for every combination of the keys, never a mean over data kinds, scenarios, families, delays or P3
    configurations."""
    runs = [run(key(s, c, family=f, delay=d), {"errors/mae/model": v}) for v, (s, f, d) in enumerate(
        [(s, f, d) for s in ("S1", "S2") for f in ("ridge", "linear") for d in (0, 5)], 1) for c in CONFIGURATIONS]
    runs += [run(key(name, c, seed)) for name in ("none", "concept") for seed in (1, 2) for c in CONFIGURATIONS]
    rows = A.build_rows(runs)
    policy = rows["policy_comparison.csv"]
    keys = [n for n, _, role in A.POLICY_COLUMNS if role == "key"]
    assert len(policy) == len({tuple(r[k] for k in keys) for r in policy}) == (4 + 2) * 5
    assert all(r["n_runs_used"] == 2 for r in policy)
    r = next(r for r in policy if (r["family"], r["delay"], r["data_kind"], r["policy"]) == ("ridge", 0, "real", P0[0]))
    assert r["mae_model_mean"] == (1 + 5) / 2
    assert sum(r["policy"] == "p3_drift_detector" for r in policy) == 2 * 6
    model = rows["model_comparison.csv"]
    assert len(model) == 8 + 4 and {r["status"] for r in model} == {"completed"}         # one row per stream, P0 only
    assert len(rows["run_metrics.csv"]) == len(runs)


def test_sums_and_means_cover_the_used_runs_only():
    runs = [run(key(s, c), {"updates/n_attempts": n, "compute/charged_s": t, "compute/policy_us_p99": t})
            for s, n, t in (("S1", 2, 0.1), ("S2", 5, 0.2)) for c in (P0, P1)]
    runs += [run(key("S3", P0), {"updates/n_attempts": 100}), run(key("S3", P1), status="failed")]
    r = policy_rows(runs)[P0[0], None, None, "ridge"]
    assert (r["n_attempts_sum"], r["n_attempts_mean_per_run"]) == (7, 3.5) and r["n_runs_excluded"] == 1
    assert r["charged_s_sum"] == pytest.approx(0.3) and r["charged_s_mean_per_run"] == pytest.approx(0.15)
    assert r["mean_of_run_policy_us_p99"] == pytest.approx(0.15)


def test_model_table_shows_the_matching_and_excludes_nothing():
    runs = [run(key("S1", family="ridge")), run(key("S1", family="linear"), status="failed"),
            run(key("S2", family="ridge")), run(key("S2", family="linear")), run(key("none", seed=1, family="ridge"))]
    rows = {(r["stream_id"], r["family"]): r for r in A.build_rows(runs)["model_comparison.csv"]}
    names = ("n_families_expected", "n_families_completed", "families_matched")
    assert {k: tuple(r[n] for n in names) for k, r in rows.items()} == {
        ("real_S1", "ridge"): (2, 1, 0), ("real_S1", "linear"): (2, 1, 0), ("real_S2", "ridge"): (2, 2, 1),
        ("real_S2", "linear"): (2, 2, 1), ("syn_none_1", "ridge"): (1, 1, 1)}
    assert "mae_model" in rows["real_S1", "ridge"] and "mae_model" not in rows["real_S1", "linear"]


# ------------------------------------------------------------------ columns and files
def test_columns():
    assert {n: len(c) for n, c in A.TABLES.items()} == {
        "run_metrics.csv": 52, "model_comparison.csv": 32, "policy_comparison.csv": 74}
    for columns in A.TABLES.values():
        names = [n for n, _, _ in columns]
        assert names[0] == "generation_id" and len(set(names)) == len(names)
    names = [n for n, _, _ in A.POLICY_COLUMNS]
    assert names[:14] == ["generation_id", "data_kind", "scenario", "family", "policy", "detector", "delay", "profile",
                          "model_seed", "window", "n_runs_expected", "n_runs_used", "n_runs_failed", "n_runs_excluded"]
    assert names[-2:] == ["mean_of_run_policy_us_median", "mean_of_run_policy_us_p99"]
    assert "n_failed" not in names and "n_failed_sum" in names
    assert [n for n, _, _ in A.RUN_COLUMNS][:20] == [
        "generation_id", "run_id", "manifest_sha256", "config_sha256", "data_kind", "stream_id", "scenario",
        "generation_seed", "family", "policy", "detector", "delay", "profile", "model_seed", "window", "status",
        "cohort", "error_session", "error_step", "n_sessions"]


def test_training_mean_metrics_are_marked_as_policy_dependent():
    for n, _, role in A.POLICY_COLUMNS:
        assert ("train_mean" in n) == n.startswith("policy_dependent_") == (role == "policy_dependent_diagnostic"), n
    roles = [role for _, _, role in A.POLICY_COLUMNS]
    assert roles.index("policy_dependent_diagnostic") > max(i for i, r in enumerate(roles) if r == "common_reference")
    assert roles.count("common_reference") == 18 and roles.count("policy_dependent_diagnostic") == 12
    assert {n for n, _, _ in A.RUN_COLUMNS} >= {"mae_train_mean", "mae_vs_train_mean"}
    assert A.COMPARISON_UNIT == "policy_detector_configuration"


def test_files_are_exact_sorted_and_typed():
    runs = [run(key(s, c, delay=d), {"relative/mae_vs_zero": None}) for s in ("B", "A") for d in (20, 5)
            for c in reversed(CONFIGURATIONS)] + [run(key("C", c), status="failed") for c in CONFIGURATIONS]
    rows = A.build_rows(runs)
    for name, columns in A.TABLES.items():
        data = A.table_bytes(name, rows[name], "f" * 64)
        assert data == A.table_bytes(name, rows[name][::-1], "f" * 64)             # any order of the input
        text = data.decode()
        assert text.endswith("\n") and "\r" not in text and '"' not in text
        assert text.split("\n")[0] == ",".join(n for n, _, _ in columns)
        parsed = A.parse_table(name, data)
        assert len(parsed) == len(rows[name]) and {r["generation_id"] for r in parsed} == {"f" * 64}
        for r in parsed:
            assert all(v is None or type(v) is kind for v, (_, kind, _) in zip(r.values(), columns))
        keys = [n for n in ("stream_id", "family", "policy", "detector", "delay") if n in [c[0] for c in columns]]
        original = {tuple(r[k] for k in keys): r for r in rows[name]}
        for r in parsed:
            o = original[tuple(r[k] for k in keys)]
            assert all(r[n] == o.get(n) for n in list(r)[1:])
    parsed = A.parse_table("run_metrics.csv", A.table_bytes("run_metrics.csv", rows["run_metrics.csv"], "f" * 64))
    assert [r["delay"] for r in parsed if r["stream_id"] == "real_A"] == [5, 20] * 5
    assert parsed[0]["null_reasons"] == "relative.mae_vs_zero=not_finite"
    failed = [r for r in parsed if r["status"] == "failed"]
    assert len(failed) == 5
    for r in failed:
        assert (r["error_session"], r["error_step"], r["cohort"]) == (7, "forecast", "failed")
        assert all(r[n] is None for n in [n for n, _, _ in A.RUN_COLUMNS][19:])


@pytest.mark.parametrize("change", [
    lambda b: b.replace(b"generation_id", b"generation", 1), lambda b: b[:-1], lambda b: b.replace(b"\n", b"\r\n"),
    lambda b: b.replace(b",750,", b",750.0,", 1), lambda b: b.replace(b",750,", b",0750,", 1),
    lambda b: b + b"a,b\n",
    lambda b: b.replace(b",completed,", b",completed,,", 1), lambda b: b"\xff" + b])
def test_other_bytes_are_not_a_table(change):
    data = A.table_bytes("run_metrics.csv", A.build_rows([run(key())])["run_metrics.csv"], "f" * 64)
    A.parse_table("run_metrics.csv", data)
    with pytest.raises(A.AggregateError):
        A.parse_table("run_metrics.csv", change(data))


# ------------------------------------------------------------------ expected matrix
def matrix(keys, **over):
    return A.ExpectedMatrix(**{"experiment_id": "e", "commit": "a" * 40, "package_version": "1", "runs": tuple(
        A.ExpectedRun(k, "c" * 64, "r", {"x": 1}) for k in keys), **over})


def test_matrix_has_one_canonical_form():
    keys = [key(s, c, family=f) for s in "AB" for c in CONFIGURATIONS for f in ("ridge", "linear")]
    m = matrix(keys)
    data = canonical_json_bytes(m.to_json())
    assert canonical_json_bytes(matrix(keys[::-1]).to_json()) == data and A.ExpectedMatrix.from_bytes(data) == m
    for bad in (b"{}\n", b"[]\n", data[:-1], b"\xff", data.replace(b'"schema_version": 1', b'"schema_version": 2')):
        with pytest.raises(ValueError):
            A.ExpectedMatrix.from_bytes(bad)


@pytest.mark.parametrize("keys, message", [
    ([], "empty"), ([key(), key()], "twice"),
    ([key("A", P0), key("A", P1), key("B", P0)], "every policy configuration"),
    ([key(), key("B", model_seed=7)], "more than one model seed"),
    ([key("A", ("p3_drift_detector", None))], "exactly P3"), ([key("A", ("p1_periodic", "adwin"))], "exactly P3"),
    ([key(scenario="none")], "exactly synthetic"), ([key("none", seed=1, generation_seed=None)], "exactly synthetic"),
    ([key("none", seed=1), key("none", seed=1, stream_id="syn_other")], "several streams"),
    ([{**key(), "extra": 1}], "key fields")])
def test_a_matrix_outside_the_protocol_is_refused(keys, message):
    with pytest.raises(A.AggregateError, match=message):
        matrix(keys)


def test_nested_seeds_and_several_streams_per_stock_are_refused():
    """The nested design does not exist in the protocol: two runs would share stream and configuration."""
    with pytest.raises(A.AggregateError):
        matrix([key("S1", c, model_seed=s) for c in (P0, P1) for s in range(1, 6)])
    with pytest.raises(A.AggregateError):
        matrix([key("S1", c, generation_seed=s) for c in (P0, P1) for s in range(1, 6)])


@pytest.mark.parametrize("over", [{"experiment_id": "A b"}, {"commit": "abc"}])
def test_matrix_needs_a_valid_name_and_commit(over):
    with pytest.raises(A.AggregateError):
        matrix([key()], **over)
