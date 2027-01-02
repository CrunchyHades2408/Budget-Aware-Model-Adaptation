"""The comparisons of Version 1 and their calculation (A-123). Made-up numbers."""
import itertools
import math

import numpy as np
import pytest

from budget_adaptation.version1 import plan as P
from budget_adaptation.version1 import statistics as S

ALL = [p.name for p in P.PARTS]


def test_families_of_comparisons_are_the_planned_ones():
    c = S.comparisons(ALL)
    assert len(c) == len(set(c)) == 87
    exploratory, descriptive = ([x for x in c if x.role == r] for r in (S.EXPLORATORY, S.DESCRIPTIVE))
    assert len(exploratory) == 52 and len({x.group for x in exploratory}) == 8
    assert len(descriptive) == 35 and {x.scenario for x in descriptive} == {P.REAL}
    main = [x for x in c if x.group == S.MAIN]
    assert len(main) == 8 and {(x.scenario, x.delay, x.measure) for x in main} == {(P.STRONG, 0, "after")}
    assert sum((x.a, x.b) == ("p1_periodic", "p0_no_retraining") for x in main) == 2


def test_parts_that_were_left_out_have_no_comparisons():
    c = S.comparisons([p for p in ALL if p not in P.CUT_ORDER])
    assert not {x.part_a for x in c} & set(P.CUT_ORDER) and len(c) == 87 - 9 - 6 - 8
    assert S.MAIN not in {x.group for x in S.comparisons([p.name for p in P.PARTS if not p.strong])}


def _exact_p(d):
    """By listing all signs."""
    ranks = np.abs(d).argsort().argsort() + 1
    w = ranks[np.array(d) > 0].sum()
    all_w = [sum(r for r, s in zip(ranks, signs) if s) for signs in itertools.product((0, 1), repeat=len(d))]
    low, high = np.mean([x <= w for x in all_w]), np.mean([x >= w for x in all_w])
    return min(1.0, 2 * min(low, high))


@pytest.mark.parametrize("seed", range(4))
def test_signed_rank_test_against_listing_all_signs(seed):
    d = np.random.default_rng(seed).normal(0.4, 1, 9).tolist()
    p, effect, zeros = S.signed_rank(d)
    assert p == pytest.approx(_exact_p(d)) and zeros == 0 and -1 <= effect <= 1


def test_ten_pairs_can_reach_five_percent_in_a_group_of_25_and_five_pairs_never():
    p10 = S.signed_rank([0.01 * k for k in range(1, 11)])[0]
    assert p10 == pytest.approx(2 / 2 ** 10) and 25 * p10 < 0.05 < 26 * p10
    assert 52 * p10 > 0.05                                  # no single result can pass the check over all exploratory tests
    assert S.signed_rank([0.01 * k for k in range(1, 6)])[0] is None


def test_pairs_without_a_difference_are_counted_and_left_out():
    p, _, zeros = S.signed_rank([0.0, 0.0, 0.0, *(0.01 * k for k in range(1, 8))])
    assert zeros == 3 and p == pytest.approx(2 / 2 ** 7)
    assert S.signed_rank([0.0] * 10) == (None, None, 10)


def test_holm():
    assert S.holm([0.01, 0.04, None, 0.03]) == [pytest.approx(0.03), pytest.approx(0.06), None, pytest.approx(0.06)]
    assert S.holm([0.9, 0.8]) == [1.0, 1.0] and S.holm([None]) == [None]


def _errors(n_stocks=4, t=120, factor=1.0, seed=0, hole=7):
    rng = np.random.default_rng(seed)
    return {f"s{j}": {i: float(factor * e) for i, e in enumerate(rng.chisquare(1, t)) if (i + j) % hole} for j in range(n_stocks)}


def test_date_interval_of_a_constant_ratio_is_that_ratio():
    lo, hi = S.date_interval(_errors(factor=1.21), _errors(), n=200)
    assert lo == pytest.approx(math.log(1.1)) == hi


def test_date_interval_draws_the_same_dates_for_all_stocks():
    """Errors that are large on common days: drawing dates jointly must give a wider interval than treating stocks as independent."""
    rng = np.random.default_rng(1)
    day = np.exp(rng.normal(0, 1, 400))
    a = {f"s{j}": {i: float(d) for i, d in enumerate(day)} for j in range(8)}
    b = {f"s{j}": {i: 1.0 for i in range(400)} for j in range(8)}
    lo, hi = S.date_interval(a, b, n=800)
    one = S.date_interval({"s0": a["s0"]}, {"s0": b["s0"]}, n=800)
    assert (lo, hi) == pytest.approx(one)                   # eight identical stocks carry no more information than one


def test_date_interval_refuses_different_sessions():
    a, b = _errors(), _errors()
    b["s1"].pop(next(iter(b["s1"])))
    with pytest.raises(ValueError):
        S.date_interval(a, b, n=10)


@pytest.mark.parametrize("values,expected", [
    ((-0.03, -0.04, -0.02, 0.01, S.EXPLORATORY, False), "exploratory indication: error of A lower"),
    ((0.03, 0.02, 0.04, 0.01, S.EXPLORATORY, False), "exploratory indication: error of A higher"),
    ((-0.003, -0.004, -0.002, 0.01, S.EXPLORATORY, False), "not relevant (below 0.5 %)"),
    ((-0.03, -0.04, -0.02, 0.06, S.EXPLORATORY, False), "inconclusive"), ((-0.03, -0.04, -0.02, None, S.EXPLORATORY, False), "inconclusive"),
    ((-0.03, -0.07, 0.01, 0.01, S.EXPLORATORY, False), "inconclusive"), ((0.001, -0.002, 0.004, 0.9, S.EXPLORATORY, False), "practically equal"),
    ((-0.03, -0.04, -0.02, 0.001, S.DESCRIPTIVE, False), "descriptive: error of A lower in the whole interval"),
    ((0.01, -0.04, 0.02, 0.001, S.DESCRIPTIVE, False), "descriptive: inconclusive"), ((0.0, 0.0, 0.0, None, S.DESCRIPTIVE, True), "identical in every pair")])
def test_words_of_the_reading(values, expected):
    text = S.reading(*values)
    assert text == expected
    assert not any(w in text for w in ("significant", "proven", "confirmed", "superior"))


def _rows(effect, scenario=P.STRONG, experiment="v1_x2_strong"):
    out = []
    for f in P.LINEAR_AND_FOREST:
        for s in range(1000, 1010):
            for p in ("p0_no_retraining", "p1_periodic", "p2_error_threshold", "p4_baap_v1"):
                out.append({"run_id": f"{f}{s}{p}", "experiment_id": experiment, "scenario": scenario, "unit": f"seed {s}", "family": f, "delay": 0,
                            "budget": "moderate", "policy": p, "rmse_model": 1.0, "rmse_after": 1.0 * math.exp(effect.get(p, 0) * (1 + (s - 1000) / 50))})
    return out


def test_table_over_seeds():
    t = S.table(["x2_strong"], _rows({"p1_periodic": -0.05, "p4_baap_v1": -0.02}), None)
    assert len(t) == 8 and {r["n_tests_in_group"] for r in t} == {8}
    first = next(r for r in t if r["policy_a"] == "p1_periodic")
    assert first["n_pairs"] == 10 and first["n_a_better"] == 10 and first["p_holm_group"] == pytest.approx(8 * 2 / 2 ** 10)
    assert first["mean_change"] == pytest.approx(math.expm1(-0.05 * 1.09)) and first["reading"].startswith("exploratory indication")
    assert first["ci_low"] < first["mean_change"] < first["ci_high"] < 0


def test_families_on_the_same_seed_are_never_pooled():
    assert all(r["n_pairs"] == 10 for r in S.table(["x2_strong"], _rows({"p4_baap_v1": -0.02}), None))
