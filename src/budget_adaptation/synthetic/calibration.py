"""Regime parameters, population signal R^2 (A-36) and concept-drift severity.

Definitions (SYNTHETIC_DRIFT_DESIGN §4; A-36):

* **Population R^2** of a regime theta = Var(g_theta(x)) / Var(y) with y = r_{n+1} = g_theta(x_n) + u_{n+1}, under the
  stationary process with theta held fixed and no shocks. Because E[u_{n+1} | F_n] = 0, Var(y) = Var(g) + h_bar with
  the exact GARCH long-run variance h_bar = omega / (1 - alpha - beta). Var(g) has no closed form (the process feeds
  back through r_n and the tanh momentum term), so it is estimated on one long, fixed calibration sample
  (``calibration.seed``, ``n_steps`` after ``burn_in``). This is a property of the data-generating process, **not**
  the realised R^2 of any fitted forecasting model.
* **Signal calibration:** (a, b, kappa) = lambda * shape; lambda solves R^2(lambda) = target_r2 (Brent's method on the
  same calibration draws, so R^2(lambda) is a smooth deterministic function).
* **Concept severity** Delta = E[(g_A(x) - g_B(x))^2] / Var(y_A), expectation over regime-A inputs.
  theta_B = theta_A + delta * d, with direction d from ``severity.concept_direction``; since g is linear in
  (c, a, b, kappa), Delta(delta) = delta^2 E[(d . phi(x))^2] / Var(y_A) with phi = (1, r_n, m_n, tanh(rbar5/s0)), so
  delta has a closed form on the calibration sample.

Calibration depends only on the configuration (never on the stream seed) and is cached per configuration.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import brentq

from .config import SyntheticConfig
from .process import Draws, GarchParams, StepParams, simulate, student_t_unit

PARAM_KEYS = ("c", "a", "b", "kappa", "mu_m", "rho_m", "s_m", "omega")


@dataclass(frozen=True)
class Regimes:
    A: dict[str, float]
    B: dict[str, float]
    info: dict = field(default_factory=dict)        # calibration and severity details for the ground truth


def _garch(cfg: SyntheticConfig) -> GarchParams:
    g = GarchParams(cfg.garch.alpha, cfg.garch.beta)
    g.check()
    return g


def _calibration_draws(cfg: SyntheticConfig) -> Draws:
    T = cfg.calibration.burn_in + cfg.calibration.n_steps
    ss = np.random.SeedSequence(cfg.calibration.seed).spawn(2)
    eta = student_t_unit(np.random.Generator(np.random.PCG64(ss[0])), cfg.innovations.t_df, T)
    eps = student_t_unit(np.random.Generator(np.random.PCG64(ss[1])), cfg.innovations.t_df, T)
    return Draws(eta=eta, eps=eps, jump=np.zeros(T))


def _stationary(theta: dict[str, float], cfg: SyntheticConfig, draws: Draws) -> dict[str, np.ndarray]:
    T = len(draws.eta)
    out = simulate(StepParams.constant(T, **theta), draws, _garch(cfg), cfg.signal.s0)
    k = cfg.calibration.burn_in
    return {name: v[k:] for name, v in out.items()}


def population_r2(theta: dict[str, float], cfg: SyntheticConfig, draws: Draws | None = None) -> dict[str, float]:
    """Population R^2 of regime theta (see module docstring) and its parts."""
    draws = draws or _calibration_draws(cfg)
    sim = _stationary(theta, cfg, draws)
    g = sim["g"]
    var_g = float(np.var(g))
    h_bar = _garch(cfg).long_run_var(theta["omega"])
    # Monte Carlo uncertainty: batch means over 10 consecutive blocks (rough under heavy tails; reported only)
    blocks = np.array_split(g, 10)
    r2b = np.array([np.var(x) / (np.var(x) + h_bar) for x in blocks])
    return {"r2": var_g / (var_g + h_bar), "var_g": var_g, "h_bar": h_bar, "var_y": var_g + h_bar,
            "r2_batch_se": float(np.std(r2b, ddof=1) / np.sqrt(len(r2b)))}


def _regime_a_base(cfg: SyntheticConfig) -> dict[str, float]:
    g = _garch(cfg)
    return {"c": cfg.signal.intercept_c, "a": 0.0, "b": 0.0, "kappa": 0.0, "mu_m": cfg.market.mu,
            "rho_m": cfg.market.rho, "s_m": cfg.market.s, "omega": g.omega_for(cfg.garch.long_run_sd ** 2)}


def _with_scale(base: dict[str, float], cfg: SyntheticConfig, lam: float) -> dict[str, float]:
    sh = cfg.signal.shape
    return {**base, "a": lam * sh.a, "b": lam * sh.b, "kappa": lam * sh.kappa}


def _key(cfg: SyntheticConfig) -> str:
    """Only the parts that change calibration: not the stream seed, placement, feedback or output."""
    d = cfg.model_dump(mode="json")
    keep = {k: d[k] for k in ("innovations", "market", "garch", "signal", "severity", "calibration")}
    keep["drift"] = {"mechanism": d["drift"]["mechanism"], "severity": d["drift"]["severity"]}
    return json.dumps(keep, sort_keys=True)


def calibrate(cfg: SyntheticConfig) -> Regimes:
    """Regime A (calibrated to ``signal.target_r2``) and regime B for the configured mechanism and severity."""
    key = _key(cfg)
    if key not in _CACHE:
        _CACHE[key] = _calibrate(cfg)
    return _CACHE[key]


_CACHE: dict[str, Regimes] = {}          # per-process cache; keys are canonical JSON of the relevant config


def _calibrate(cfg: SyntheticConfig) -> Regimes:
    draws = _calibration_draws(cfg)
    base = _regime_a_base(cfg)
    target = cfg.signal.target_r2
    sh = cfg.signal.shape

    def f(lam: float) -> float:
        return population_r2(_with_scale(base, cfg, lam), cfg, draws)["r2"] - target

    # Upper bracket: grow lambda until R^2 exceeds the target, keeping |a| < 0.9 (stable AR part).
    hi = 0.5
    a_cap = 0.9 / abs(sh.a) if sh.a else math.inf
    while f(hi) < 0:
        hi *= 2.0
        if hi > a_cap or hi > 1e3:
            raise ValueError(f"target R^2 {target} is not reachable with shape {sh} (|a| would exceed 0.9)")
    lam = brentq(f, 0.0, hi, xtol=1e-12, rtol=1e-12, maxiter=200)
    A = _with_scale(base, cfg, lam)
    pa = population_r2(A, cfg, draws)
    info: dict = {
        "definition": "population R^2 = Var(g(x)) / (Var(g(x)) + h_bar), stationary regime, no shocks; "
                      "Var(g) estimated on the fixed calibration sample",
        "target_r2": target,
        "r2_level_approved": any(abs(target - x) < 1e-12 for x in cfg.signal.approved_r2_levels),
        "lambda": lam, "shape": sh.model_dump(),
        "regime_A": {**pa, "sd_y": math.sqrt(pa["var_y"])},
        "calibration_sample": {"seed": cfg.calibration.seed, "n_steps": cfg.calibration.n_steps,
                               "burn_in": cfg.calibration.burn_in},
        "garch_fourth_moment_factor": _garch(cfg).fourth_moment_factor(cfg.innovations.t_df),
    }
    mech, sev = cfg.drift.mechanism, cfg.drift.severity
    B = dict(A)
    if mech in ("concept", "combined"):
        delta_target = cfg.severity.concept_delta[sev]
        dirn = cfg.severity.concept_direction
        sd_y = math.sqrt(pa["var_y"])
        d = {"c": dirn.dc * sd_y, "a": dirn.da * A["a"], "b": dirn.db * A["b"], "kappa": dirn.dkappa * A["kappa"]}
        sim = _stationary(A, cfg, draws)
        proj = d["c"] + d["a"] * sim["r"] + d["b"] * sim["m"] + d["kappa"] * sim["tanh_term"]
        e2 = float(np.mean(proj ** 2))
        if e2 <= 0:
            raise ValueError("concept direction is zero; no concept drift possible")
        step = math.sqrt(delta_target * pa["var_y"] / e2)
        for k in d:
            B[k] = A[k] + step * d[k]
        if abs(B["a"]) >= 0.9:
            raise ValueError(f"regime B AR coefficient {B['a']:.3f} is not stable (|a| >= 0.9)")
        gA = A["c"] + A["a"] * sim["r"] + A["b"] * sim["m"] + A["kappa"] * sim["tanh_term"]
        gB = B["c"] + B["a"] * sim["r"] + B["b"] * sim["m"] + B["kappa"] * sim["tanh_term"]
        info["concept"] = {"delta_target": delta_target, "delta_achieved": float(np.mean((gA - gB) ** 2)) / pa["var_y"],
                           "step": step, "direction": d,
                           "definition": "Delta = E[(g_A - g_B)^2] / Var(y_A), regime-A inputs"}
    if mech in ("volatility", "combined"):
        ratio = cfg.severity.volatility_ratio[sev]
        B["omega"] = A["omega"] * ratio
        info["volatility"] = {"h_bar_ratio": ratio, "h_bar_A": pa["h_bar"],
                              "h_bar_B": _garch(cfg).long_run_var(B["omega"])}
    if mech == "covariate":
        cs = cfg.severity.covariate[sev]
        B["s_m"] = A["s_m"] * cs.s_multiplier
        B["mu_m"] = A["mu_m"] + cs.mu_shift_in_s * A["s_m"]
        B["rho_m"] = A["rho_m"] + cs.rho_shift
        if not -1 < B["rho_m"] < 1:
            raise ValueError("regime B market AR coefficient must lie in (-1, 1)")
        info["covariate"] = cs.model_dump()
    if mech != "none":
        pb = population_r2(B, cfg, draws)
        info["regime_B"] = {**pb, "sd_y": math.sqrt(pb["var_y"])}
    changed = sorted(k for k in PARAM_KEYS if B[k] != A[k])
    info["parameters_changed"] = changed
    return Regimes(A=A, B=B, info=info)
