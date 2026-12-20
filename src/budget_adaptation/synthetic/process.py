"""Core recursions of the synthetic financial-like process (SYNTHETIC_DRIFT_DESIGN §2).

One function, :func:`simulate`, implements the equations. The stream generator and the signal-strength calibration
both call it, so the calibrated coefficients describe exactly the process that is generated.

Time convention (step n = one trading session):

    m_n  = mu(n) + rho(n) (m_{n-1} - mu(n)) + s(n) eta_n                  market factor (observable, like NIFTY)
    h_n  = omega(n) + alpha u_{n-1}^2 + beta h_{n-1}                      GARCH(1,1) conditional variance of u_n
    u_n  = sqrt(h_n) eps_n + J_n                                          innovation (+ optional shock J_n)
    r_n  = g_{n-1} + u_n                                                  log return of session n
    g_n  = c(n) + a(n) r_n + b(n) m_n + kappa(n) tanh(rbar5_n / s0)       oracle mean E[r_{n+1} | F_n]

where rbar5_n is the mean of r_{n-4..n}. eta and eps are Student-t draws scaled to unit variance. g_n uses only
values known at the end of session n (r_n, m_n, rbar5_n: the core18_v1 features r_lag1, mkt_r_lag1, r_mean5), so
the concept is a function of backward-looking, observable inputs. The parameter vector theta(n) used for g_n is the
one in force at origin n, so a change at session n0 first affects the target r_{n0+1}.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

MOMENTUM_WINDOW = 5          # rbar5 = r_mean5 of core18_v1 (features/core.py); fixed by the feature definition


@dataclass(frozen=True)
class GarchParams:
    alpha: float
    beta: float

    def check(self) -> None:
        if not (self.alpha >= 0 and self.beta >= 0 and self.alpha + self.beta < 1):
            raise ValueError(f"GARCH(1,1) needs alpha >= 0, beta >= 0 and alpha + beta < 1 "
                             f"(covariance stationarity); got alpha={self.alpha}, beta={self.beta}")

    def omega_for(self, long_run_var: float) -> float:
        """omega = h_bar (1 - alpha - beta), the inverse of the long-run variance h_bar = omega / (1 - alpha - beta)."""
        self.check()
        if long_run_var <= 0:
            raise ValueError("long-run variance must be positive")
        return long_run_var * (1.0 - self.alpha - self.beta)

    def long_run_var(self, omega: float) -> float:
        """Unconditional variance of u: E[h] = omega / (1 - alpha - beta) (Bollerslev 1986), valid for unit-variance
        innovations when alpha + beta < 1."""
        self.check()
        return omega / (1.0 - self.alpha - self.beta)

    def fourth_moment_factor(self, t_df: float) -> float:
        """beta^2 + 2 alpha beta + alpha^2 E[eps^4]; the fourth moment of u is finite only if this is < 1.
        For unit-variance Student-t, E[eps^4] = 3 (nu - 2) / (nu - 4) (nu > 4); infinite otherwise."""
        if t_df <= 4:
            return math.inf
        k = 3.0 * (t_df - 2.0) / (t_df - 4.0)
        return self.beta ** 2 + 2 * self.alpha * self.beta + self.alpha ** 2 * k


@dataclass
class StepParams:
    """Per-step parameters theta(n), arrays of equal length T (burn-in included)."""
    c: np.ndarray
    a: np.ndarray
    b: np.ndarray
    kappa: np.ndarray
    mu_m: np.ndarray
    rho_m: np.ndarray
    s_m: np.ndarray
    omega: np.ndarray

    @classmethod
    def constant(cls, T: int, **values: float) -> "StepParams":
        return cls(**{k: np.full(T, float(v)) for k, v in values.items()})

    def __len__(self) -> int:
        return len(self.c)


@dataclass
class Draws:
    """Standardised random inputs (unit variance), one per step. ``jump`` is the shock J_n (0 if no shock)."""
    eta: np.ndarray
    eps: np.ndarray
    jump: np.ndarray


def student_t_unit(rng: np.random.Generator, df: float, size: int) -> np.ndarray:
    """Student-t draws scaled to unit variance: t_nu / sqrt(nu / (nu - 2)), nu > 2."""
    if df <= 2:
        raise ValueError("Student-t degrees of freedom must exceed 2 for a finite variance")
    return rng.standard_t(df, size=size) / math.sqrt(df / (df - 2.0))


def simulate(theta: StepParams, draws: Draws, garch: GarchParams, s0: float) -> dict[str, np.ndarray]:
    """Run the recursions over all T steps. Returns arrays m, h, u, r, rbar5, tanh_term and g (oracle mean).

    Initial state (before step 0): m = mu(0), h = omega(0) / (1 - alpha - beta), u = 0, r history = 0, g = c(0).
    Callers discard a burn-in so that results do not depend on this state.
    """
    garch.check()
    T = len(theta)
    if not (len(draws.eta) == len(draws.eps) == len(draws.jump) == T):
        raise ValueError("draws and parameters must have the same length")
    if s0 <= 0:
        raise ValueError("s0 must be positive")
    alpha, beta = garch.alpha, garch.beta
    c, a, b, kap = theta.c.tolist(), theta.a.tolist(), theta.b.tolist(), theta.kappa.tolist()
    mu, rho, sm, om = theta.mu_m.tolist(), theta.rho_m.tolist(), theta.s_m.tolist(), theta.omega.tolist()
    eta, eps, jump = draws.eta.tolist(), draws.eps.tolist(), draws.jump.tolist()
    m_out, h_out, u_out, r_out = [0.0] * T, [0.0] * T, [0.0] * T, [0.0] * T
    if MOMENTUM_WINDOW != 5:
        raise AssertionError("rbar5 is written out for a 5-session window")
    rb_out, th_out, g_out = [0.0] * T, [0.0] * T, [0.0] * T
    m_prev = mu[0]
    h_prev = om[0] / (1.0 - alpha - beta)
    u_prev = 0.0
    g_prev = c[0]
    hist = [0.0] * (MOMENTUM_WINDOW - 1) + r_out      # zeros before step 0; r_out filled as we go
    W = MOMENTUM_WINDOW
    sqrt, tanh = math.sqrt, math.tanh
    for n in range(T):
        m = mu[n] + rho[n] * (m_prev - mu[n]) + sm[n] * eta[n]
        h = om[n] + alpha * u_prev * u_prev + beta * h_prev
        u = sqrt(h) * eps[n] + jump[n]
        r = g_prev + u
        hist[n + W - 1] = r
        rbar = (hist[n] + hist[n + 1] + hist[n + 2] + hist[n + 3] + hist[n + 4]) / W   # r_{n-4..n}, in order
        th = tanh(rbar / s0)
        g = c[n] + a[n] * r + b[n] * m + kap[n] * th
        m_out[n], h_out[n], u_out[n], r_out[n] = m, h, u, r       # hist keeps its own copy of r
        rb_out[n], th_out[n], g_out[n] = rbar, th, g
        m_prev, h_prev, u_prev, g_prev = m, h, u, g
    out = {"m": m_out, "h": h_out, "u": u_out, "r": r_out, "rbar5": rb_out, "tanh_term": th_out, "g": g_out}
    return {k: np.asarray(v, dtype=float) for k, v in out.items()}
