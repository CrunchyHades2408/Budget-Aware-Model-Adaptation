"""Phase 2 generator tests (instructions §13, generator tests 1-14; SYNTHETIC_DRIFT_DESIGN §7).

Mechanics tests use the production YAML with a smaller calibration sample (``FAST``) to keep the suite quick;
the calibration-accuracy test uses the production setting unchanged.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from budget_adaptation.synthetic import generate, load_synthetic_config
from budget_adaptation.synthetic.calibration import PARAM_KEYS, calibrate, population_r2
from budget_adaptation.synthetic.io import serialise
from budget_adaptation.synthetic.process import Draws, GarchParams, StepParams, simulate, student_t_unit

FAST = {"calibration.n_steps": 100_000}
CONCEPT = ("c", "a", "b", "kappa")
COVARIATE = ("mu_m", "rho_m", "s_m")


@pytest.fixture(scope="module")
def base():
    cfg, _ = load_synthetic_config()
    return cfg.with_overrides(**FAST)


def scen(base, mech, pat, sev, seed=1000, cps=None, **extra):
    o = {"drift.mechanism": mech, "drift.pattern": pat, "drift.severity": sev, "seed": seed, **extra}
    if cps is not None:
        o["drift.placement.mode"] = "explicit"
        o["drift.placement.change_points"] = cps
    return base.with_overrides(**o)


def gen(base, *a, **k):
    return generate(scen(base, *a, **k))


# 1-2 ---------------------------------------------------------------- determinism
def test_same_seed_same_config_identical_bytes(base):
    c = scen(base, "concept", "gradual", "medium", seed=1234)
    a, b = serialise(generate(c)), serialise(generate(c))
    assert set(a) == {"stream.csv", "ground_truth.csv", "ground_truth.json"}
    for name in a:
        assert a[name] == b[name], name
        assert b"\r\n" not in a[name]                           # LF only


def test_different_seeds_differ(base):
    s1, s2 = gen(base, "none", "none", "none", seed=1000), gen(base, "none", "none", "none", seed=1001)
    assert not np.array_equal(s1.stream["return"], s2.stream["return"])
    assert not np.array_equal(s1.stream["market_return"], s2.stream["market_return"])
    assert serialise(s1)["stream.csv"] != serialise(s2)["stream.csv"]


# 3-6 ---------------------------------------------------------------- patterns and schedules
def test_no_drift_has_no_change_points(base):
    s = gen(base, "none", "none", "none")
    gt = s.ground_truth
    assert s.meta["change_points"] == [] and s.meta["events"] == [] and s.meta["transitions"] == []
    assert (gt["w"] == 0).all() and (gt["regime"] == "A").all()
    for k in PARAM_KEYS:
        assert gt[k].nunique() == 1, k
    assert s.meta["regime_parameters"]["changed"] == []


def test_abrupt_exact_change_point(base):
    s = gen(base, "concept", "abrupt", "medium", cps=[2000])
    gt, A, B = s.ground_truth, s.meta["regime_parameters"]["A"], s.meta["regime_parameters"]["B"]
    assert s.meta["change_points"] == [2000]
    assert s.meta["events"] == [{"kind": "abrupt", "session": 2000, "from": "A", "to": "B"}]
    assert (gt["w"][:2000] == 0).all() and (gt["w"][2000:] == 1).all()
    assert (gt["regime"][:2000] == "A").all() and (gt["regime"][2000:] == "B").all()
    for k in CONCEPT:
        assert (gt[k][:2000] == A[k]).all() and (gt[k][2000:] == B[k]).all()


def test_abrupt_random_placement_inside_middle_of_segment(base):
    lo_hi, pts = None, []
    for seed in range(1000, 1012):
        s = gen(base, "concept", "abrupt", "medium", seed=seed)
        lo, hi = s.meta["placement_window"]
        start, end = s.meta["segments"]["test"]
        assert (lo, hi) == (start + round(0.2 * (end - start)), end - round(0.2 * (end - start)))
        assert lo <= s.meta["change_points"][0] < hi
        pts.append(s.meta["change_points"][0])
        lo_hi = (lo, hi)
    assert len(set(pts)) > 6, pts                               # drawn per seed, not fixed
    again = gen(base, "concept", "abrupt", "medium", seed=1003)
    assert again.meta["change_points"][0] == pts[3]             # same seed -> same position
    v = gen(base, "concept", "abrupt", "medium", seed=1000, **{"drift.placement.segment": "validation"})
    vs, ve = v.meta["segments"]["validation"]
    assert vs <= v.meta["change_points"][0] < ve and lo_hi is not None


def test_gradual_boundaries_and_weights(base):
    L = 120
    s = gen(base, "volatility", "gradual", "medium", cps=[2000])
    gt = s.ground_truth
    w = gt["w"].to_numpy()
    assert s.meta["change_points"] == [2000, 2000 + L] and s.meta["transitions"] == [[2000, 2000 + L]]
    assert [e["kind"] for e in s.meta["events"]] == ["gradual_start", "gradual_end"]
    assert (w[:2001] == 0).all() and (w[2000 + L:] == 1).all()
    np.testing.assert_array_equal(w[2000:2000 + L], np.arange(L) / L)
    assert ((w > 0) & (w < 1)).sum() == L - 1
    assert (gt["regime"][2001:2000 + L] == "transition").all()
    A, B = s.meta["regime_parameters"]["A"], s.meta["regime_parameters"]["B"]
    np.testing.assert_allclose(gt["omega"], (1 - w) * A["omega"] + w * B["omega"], rtol=0, atol=0)
    r = gen(base, "concept", "gradual", "medium", seed=1005)
    n0, n1 = r.meta["change_points"]
    assert n1 - n0 == L and n1 <= r.meta["segments"]["test"][1]


def test_recurring_returns_to_regime_a(base):
    s = gen(base, "concept", "recurring", "medium", cps=[1500, 2100])
    gt, A = s.ground_truth, s.meta["regime_parameters"]["A"]
    assert (gt["regime"][:1500] == "A").all() and (gt["regime"][1500:2100] == "B").all()
    assert (gt["regime"][2100:] == "A").all()
    for k in CONCEPT:
        assert (gt[k][2100:] == A[k]).all()                     # exactly the original regime
    assert [(e["from"], e["to"]) for e in s.meta["events"]] == [("A", "B"), ("B", "A")]
    rep = gen(base, "concept", "recurring", "medium", **{"drift.recurring_switches": 3,
                                                          "drift.placement.min_spacing": 200})
    p = rep.meta["change_points"]
    assert len(p) == 3 and all(y - x >= 200 for x, y in zip(p, p[1:]))
    lab = rep.ground_truth["regime"]
    assert lab[p[0] - 1] == "A" and lab[p[0]] == "B" and lab[p[1]] == "A" and lab[p[2]] == "B"
    rnd = gen(base, "covariate", "recurring", "medium", seed=1007)
    q = rnd.meta["change_points"]
    assert len(q) == 2 and q[1] - q[0] >= 250


# 7-10 --------------------------------------------------------------- mechanisms
def _oracle(gt, stream, k_params, s0):
    """g_theta(n)(x_n) from observable values and the per-session parameters in k_params (dict of arrays)."""
    r = stream["return"].to_numpy()
    rbar = np.convolve(r, np.ones(5) / 5, mode="full")[:len(r)]
    rbar[:4] = np.nan
    return (k_params["c"] + k_params["a"] * r + k_params["b"] * stream["market_return"].to_numpy()
            + k_params["kappa"] * np.tanh(rbar / s0))


def test_concept_drift_changes_conditional_mean(base):
    s = gen(base, "concept", "abrupt", "medium", cps=[2000])
    ch = s.meta["regime_parameters"]["changed"]
    assert ch and set(ch) <= set(CONCEPT)
    gt, A = s.ground_truth, s.meta["regime_parameters"]["A"]
    for k in COVARIATE + ("omega",):
        assert gt[k].nunique() == 1
    gA = _oracle(gt, s.stream, {k: np.full(len(gt), A[k]) for k in CONCEPT}, base.signal.s0)
    diff = (gt["oracle_mean"].to_numpy() - gA)
    assert np.nanmax(np.abs(diff[5:2000])) < 1e-12               # before the change: regime-A function
    assert np.mean(np.abs(diff[2000:])) > 1e-4                   # after: a different function of the same x
    c = s.meta["severity_values"]["concept"]
    assert c["delta_achieved"] == pytest.approx(base.severity.concept_delta["medium"], rel=1e-9)


def test_covariate_drift_changes_input_distribution_only(base):
    s = gen(base, "covariate", "abrupt", "medium", cps=[1500])
    ch = s.meta["regime_parameters"]["changed"]
    assert ch and set(ch) <= set(COVARIATE)
    gt, st = s.ground_truth, s.stream
    for k in CONCEPT + ("omega",):
        assert gt[k].nunique() == 1, k                           # E[y | x] and noise unchanged
    m = st["market_return"].to_numpy()
    ratio = np.std(m[1500:]) / np.std(m[:1500])
    assert ratio > 1.8                                           # s_m x 2.5 in the medium setting
    A = s.meta["regime_parameters"]["A"]
    gA = _oracle(gt, st, {k: np.full(len(gt), A[k]) for k in CONCEPT}, base.signal.s0)
    assert np.nanmax(np.abs(gt["oracle_mean"].to_numpy() - gA)[5:]) < 1e-12


def test_volatility_drift_changes_variance_not_mean_function(base):
    s = gen(base, "volatility", "abrupt", "medium", cps=[1500])
    assert s.meta["regime_parameters"]["changed"] == ["omega"]
    gt, st = s.ground_truth, s.stream
    for k in CONCEPT + COVARIATE:
        assert gt[k].nunique() == 1, k
    lrv = gt["long_run_var"].to_numpy()
    assert lrv[1500] / lrv[0] == pytest.approx(base.severity.volatility_ratio["medium"], rel=1e-12)
    h = gt["cond_var"].to_numpy()
    assert h[1600:].mean() > 1.8 * h[100:1500].mean()
    A = s.meta["regime_parameters"]["A"]
    gA = _oracle(gt, st, {k: np.full(len(gt), A[k]) for k in CONCEPT}, base.signal.s0)
    assert np.nanmax(np.abs(gt["oracle_mean"].to_numpy() - gA)[5:]) < 1e-12   # same function of x


def test_combined_drift_changes_both(base):
    s = gen(base, "combined", "abrupt", "medium", cps=[2000])
    ch = set(s.meta["regime_parameters"]["changed"])
    assert "omega" in ch and ch - {"omega"} and (ch - {"omega"}) <= set(CONCEPT)
    v = s.meta["severity_values"]
    assert v["volatility"]["h_bar_ratio"] == base.severity.volatility_ratio["medium"]
    assert v["concept"]["delta_achieved"] == pytest.approx(base.severity.concept_delta["medium"], rel=1e-9)


# 11 ------------------------------------------------------------------ ground truth matches the schedule
@pytest.mark.parametrize("mech,pat", [("concept", "abrupt"), ("volatility", "gradual"), ("covariate", "recurring"),
                                      ("combined", "abrupt"), ("none", "none")])
def test_ground_truth_consistent_with_generator(base, mech, pat):
    s = gen(base, mech, pat, "none" if mech == "none" else "medium", seed=1009)
    gt, st, meta = s.ground_truth, s.stream, s.meta
    A, B = meta["regime_parameters"]["A"], meta["regime_parameters"]["B"]
    w = gt["w"].to_numpy()
    for k in PARAM_KEYS:
        np.testing.assert_array_equal(gt[k].to_numpy(), (1 - w) * A[k] + w * B[k])
    lab = np.where(w == 0, "A", np.where(w == 1, "B", "transition"))
    assert (gt["regime"].to_numpy() == lab).all()
    seg = meta["segments"]
    for name, (a, b) in seg.items():
        assert (st["segment"][a:b] == name).all() and (gt["segment"][a:b] == name).all()
    assert meta["n_sessions"] == len(st) == len(gt) == base.segments.total
    # oracle_mean is g_theta(n)(x_n) from backward-looking observables (n >= 4)
    oracle = _oracle(gt, st, {k: gt[k].to_numpy() for k in CONCEPT}, base.signal.s0)
    np.testing.assert_allclose(gt["oracle_mean"][4:], oracle[4:], rtol=0, atol=1e-15)
    # r_{n+1} = oracle_mean_n + innovation_{n+1}
    np.testing.assert_allclose(st["return"][1:].to_numpy(), gt["oracle_mean"][:-1].to_numpy()
                               + gt["innovation"][1:].to_numpy(), rtol=0, atol=1e-15)
    assert meta["config_sha256"] == scen(base, mech, pat, "none" if mech == "none" else "medium",
                                         seed=1009).sha256()
    assert meta["seed"] == 1009 and meta["generator_version"] and meta["mechanism"] == mech
    for c in st.columns:                                         # the observable stream carries no truth
        assert c not in ("oracle_mean", "regime", "w", "cond_var", "innovation")


# 12 ------------------------------------------------------------------ prices and volumes
@pytest.mark.parametrize("extra", [{}, {"shocks.enabled": True}])
def test_prices_and_volumes_valid(base, extra):
    s = gen(base, "combined", "abrupt", "high", seed=1011, **extra)
    st = s.stream
    for c in ("open", "high", "low", "close", "market_close"):
        assert (st[c] > 0).all() and np.isfinite(st[c]).all(), c
    assert (st["low"] <= np.minimum(st["open"], st["close"])).all()
    assert (st["high"] >= np.maximum(st["open"], st["close"])).all()
    assert st["volume"].dtype.kind == "i" and (st["volume"] >= 1).all()
    lr = np.log(st["close"] / st["close"].shift(1))[1:]
    np.testing.assert_allclose(lr, st["return"][1:], rtol=0, atol=1e-12)
    np.testing.assert_allclose(st["open"][1:].to_numpy(), st["close"][:-1].to_numpy(), rtol=0, atol=0)
    assert st["close"].iloc[0] == pytest.approx(base.initial_price * math.exp(st["return"].iloc[0]))


def test_shocks_are_labelled_and_not_drift(base):
    off = gen(base, "none", "none", "none", seed=1013)
    on = gen(base, "none", "none", "none", seed=1013, **{"shocks.enabled": True})
    gt = on.ground_truth
    assert on.meta["shocks"]["n_shocks"] == int(gt["shock_flag"].sum()) > 0
    assert (gt.loc[gt["shock_flag"] == 1, "shock_size"] != 0).all()
    assert (gt.loc[gt["shock_flag"] == 0, "shock_size"] == 0).all()
    assert on.meta["change_points"] == [] and (gt["regime"] == "A").all()   # a shock is not a drift event
    np.testing.assert_array_equal(on.stream["market_return"], off.stream["market_return"])  # independent streams
    assert off.ground_truth["shock_flag"].sum() == 0


# 14 ------------------------------------------------------------------ signal calibration (A-36)
@pytest.mark.parametrize("r2", [0.02, 0.05, 0.10])
def test_population_r2_calibration(r2):
    cfg, _ = load_synthetic_config()                             # production calibration sample (500k)
    c = cfg.with_overrides(**{"signal.target_r2": r2})
    R = calibrate(c)
    assert R.info["r2_level_approved"] is True
    assert R.info["regime_A"]["r2"] == pytest.approx(r2, abs=1e-9)          # solved on the calibration sample
    # independent check on a different 200k-step sample: within 10 % of the target (Monte Carlo, heavy tails)
    T = 201_000
    ss = np.random.SeedSequence(777).spawn(2)
    d = Draws(student_t_unit(np.random.Generator(np.random.PCG64(ss[0])), 5, T),
              student_t_unit(np.random.Generator(np.random.PCG64(ss[1])), 5, T), np.zeros(T))
    indep = population_r2(R.A, c.with_overrides(**{"calibration.n_steps": 200_000}), d)
    assert indep["r2"] == pytest.approx(r2, rel=0.10)
    # population R^2 is a property of the process, not of a fitted model: realised Var(g)/Var(y) agrees roughly
    sim = simulate(StepParams.constant(T, **R.A), d, GarchParams(c.garch.alpha, c.garch.beta), c.signal.s0)
    g, y = sim["g"][1000:-1], sim["r"][1001:]
    assert np.var(g) / np.var(y) == pytest.approx(r2, rel=0.25)


def test_sensitivity_levels_are_ordered(base):
    lam = [calibrate(base.with_overrides(**{"signal.target_r2": r})).info["lambda"] for r in (0.02, 0.05, 0.10)]
    assert lam[0] < lam[1] < lam[2]


# GARCH ---------------------------------------------------------------- long-run variance and stationarity
def test_garch_long_run_variance_and_constraints():
    g = GarchParams(0.08, 0.90)
    hbar = 0.0195 ** 2
    om = g.omega_for(hbar)
    assert om == pytest.approx(hbar * 0.02, rel=1e-12) and g.long_run_var(om) == pytest.approx(hbar, rel=1e-12)
    T = 300_000
    rng = np.random.Generator(np.random.PCG64(5))
    d = Draws(np.zeros(T), student_t_unit(rng, 5, T), np.zeros(T))
    th = StepParams.constant(T, c=0, a=0, b=0, kappa=0, mu_m=0, rho_m=0, s_m=0.01, omega=om)
    sim = simulate(th, d, g, 0.01)
    assert sim["h"][1000:].mean() == pytest.approx(hbar, rel=0.05)
    assert np.var(sim["u"][1000:]) == pytest.approx(hbar, rel=0.10)
    assert g.fourth_moment_factor(5) == pytest.approx(0.90 ** 2 + 2 * 0.08 * 0.90 + 0.08 ** 2 * 9.0)
    for bad in [(0.1, 0.9), (0.5, 0.6), (-0.1, 0.5)]:
        with pytest.raises(ValueError):
            GarchParams(*bad).check()


def test_unit_variance_student_t():
    x = student_t_unit(np.random.Generator(np.random.PCG64(1)), 5, 400_000)
    assert np.var(x) == pytest.approx(1.0, rel=0.05)
    with pytest.raises(ValueError):
        student_t_unit(np.random.Generator(np.random.PCG64(1)), 2, 10)
