"""Seeded synthetic financial-like stream generator (Phase 2; SYNTHETIC_DRIFT_DESIGN §2-§6).

``generate(cfg)`` returns a :class:`SyntheticStream` with

* ``stream``        observable per-session values: session, segment, open, high, low, close, volume, return,
                    market_close, market_return. This is all a forecasting pipeline may read.
* ``ground_truth``  per-session truth: regime label, w(n), theta(n), conditional variance, innovation, shock flag
                    and the **oracle conditional mean** E[r_{n+1} | F_n]. Ground truth only; never a model input.
* ``meta``          seed, generator version, full configuration and its SHA-256, mechanism / pattern / severity,
                    change points, transition boundaries, segment boundaries, regime parameters and calibration.

Same (configuration, seed, generator version) -> identical arrays and identical serialised bytes. All randomness
comes from ``numpy.random.Generator(PCG64)`` child streams of ``SeedSequence(seed).spawn``; there is no global state.

Assumptions (documented in PHASE_2_IMPLEMENTATION_REPORT §2): no corporate actions or dividends (close-to-close
log returns are total returns); the open equals the previous close (no overnight gap); no calendar dates.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .calibration import PARAM_KEYS, Regimes, calibrate
from .config import SEGMENT_ORDER, SyntheticConfig
from .process import Draws, GarchParams, StepParams, simulate, student_t_unit
from .schedule import build_schedule

GENERATOR_VERSION = "1.0.0"

# Child streams of SeedSequence(seed).spawn(N_STREAMS). Each component has its own stream, so enabling or adding one
# component never shifts the draws of another (design §5).
RNG_STREAMS = ("market_eta", "garch_eps", "volume_xi", "range_zeta", "range_split", "shock_occurrence",
               "shock_size", "placement")
N_STREAMS = len(RNG_STREAMS)

STREAM_COLUMNS = ["session", "segment", "open", "high", "low", "close", "volume", "return", "market_close",
                  "market_return"]
TRUTH_COLUMNS = ["session", "segment", "regime", "w", "c", "a", "b", "kappa", "mu_m", "rho_m", "s_m", "omega",
                 "long_run_var", "cond_var", "cond_var_next", "innovation", "shock_flag", "shock_size",
                 "oracle_mean"]


@dataclass
class SyntheticStream:
    stream_id: str
    stream: pd.DataFrame
    ground_truth: pd.DataFrame
    meta: dict


def _rngs(seed: int) -> dict[str, np.random.Generator]:
    children = np.random.SeedSequence(seed).spawn(N_STREAMS)
    return {name: np.random.Generator(np.random.PCG64(ss)) for name, ss in zip(RNG_STREAMS, children)}


def make_stream_id(cfg: SyntheticConfig) -> str:
    d = cfg.drift
    r2 = f"{cfg.signal.target_r2:g}".replace(".", "p")
    return f"syn_{d.mechanism}_{d.pattern}_{d.severity}_r2-{r2}_seed{cfg.seed}_{cfg.sha256()[:8]}"


def _segment_labels(cfg: SyntheticConfig) -> list[str]:
    lab: list[str] = []
    for name in SEGMENT_ORDER:
        lab += [name] * getattr(cfg.segments, name)
    return lab


def generate(cfg: SyntheticConfig, *, config_file_sha256: str | None = None) -> SyntheticStream:
    """Generate one stream for ``cfg`` (scenario and seed included in ``cfg``; use ``cfg.with_overrides``)."""
    garch = GarchParams(cfg.garch.alpha, cfg.garch.beta)
    garch.check()
    regimes: Regimes = calibrate(cfg)
    N, B = cfg.segments.total, cfg.burn_in
    T = B + N
    rng = _rngs(cfg.seed)

    sched = build_schedule(cfg.segments, cfg.drift, rng["placement"])
    w_full = np.concatenate([np.zeros(B), sched.w])            # burn-in is regime A
    theta = StepParams(**{k: (1.0 - w_full) * regimes.A[k] + w_full * regimes.B[k] for k in PARAM_KEYS})

    eta = student_t_unit(rng["market_eta"], cfg.innovations.t_df, T)
    eps = student_t_unit(rng["garch_eps"], cfg.innovations.t_df, T)
    if cfg.shocks.enabled:
        occ = rng["shock_occurrence"].random(T) < cfg.shocks.probability
        size = rng["shock_size"].normal(0.0, cfg.shocks.sd, T)
        jump = np.where(occ, size, 0.0)
        jump[:B] = 0.0                                         # no shocks in the discarded burn-in
    else:
        occ, jump = np.zeros(T, dtype=bool), np.zeros(T)
    sim = simulate(theta, Draws(eta=eta, eps=eps, jump=jump), garch, cfg.signal.s0)

    # volume: ln V_n = log_mean + rho (ln V_{n-1} - log_mean) + loading |u_n| / sqrt(h_bar_A) + xi_n
    v = cfg.volume
    xi = rng["volume_xi"].normal(0.0, 1.0, T) * v.noise_sd
    sd_a = math.sqrt(garch.long_run_var(regimes.A["omega"]))
    lnv = np.empty(T)
    prev = v.log_mean
    absu = np.abs(sim["u"]).tolist()
    xil = xi.tolist()
    for n in range(T):
        prev = v.log_mean + v.rho * (prev - v.log_mean) + v.loading * absu[n] / sd_a + xil[n]
        lnv[n] = prev
    zeta = np.abs(rng["range_zeta"].normal(0.0, 1.0, T))
    split = rng["range_split"].random(T)

    s = slice(B, T)                                            # drop the burn-in
    r, m, h, u, g = sim["r"][s], sim["m"][s], sim["h"][s], sim["u"][s], sim["g"][s]
    P0 = cfg.initial_price
    close = P0 * np.exp(np.cumsum(r))
    open_ = np.concatenate([[P0], close[:-1]])                  # open = previous close (no overnight gap)
    excess = np.sqrt(h) * zeta[s]                               # ln(H/L) = |r_n| + sqrt(h_n) |zeta_n|
    high = np.maximum(open_, close) * np.exp(split[s] * excess)
    low = np.minimum(open_, close) * np.exp(-(1.0 - split[s]) * excess)
    volume = np.maximum(1, np.rint(np.exp(lnv[s]))).astype(np.int64)
    market_close = P0 * np.exp(np.cumsum(m))
    seg = _segment_labels(cfg)
    sessions = np.arange(N, dtype=np.int64)

    stream = pd.DataFrame({"session": sessions, "segment": seg, "open": open_, "high": high, "low": low,
                           "close": close, "volume": volume, "return": r, "market_close": market_close,
                           "market_return": m})[STREAM_COLUMNS]
    th = {k: getattr(theta, k)[s] for k in PARAM_KEYS}
    lrv = th["omega"] / (1.0 - garch.alpha - garch.beta)
    h_next = np.concatenate([h[1:], [np.nan]])
    truth = pd.DataFrame({"session": sessions, "segment": seg, "regime": sched.regime_labels(), "w": sched.w,
                          **th, "long_run_var": lrv, "cond_var": h, "cond_var_next": h_next, "innovation": u,
                          "shock_flag": occ[s].astype(np.int8), "shock_size": jump[s], "oracle_mean": g})[TRUTH_COLUMNS]

    stream_id = make_stream_id(cfg)
    meta = {
        "stream_id": stream_id,
        "data_kind": "synthetic",
        "generator_version": GENERATOR_VERSION,
        "seed": cfg.seed,
        "config": cfg.model_dump(mode="json"),
        "config_sha256": cfg.sha256(),
        "config_file_sha256_normalized": config_file_sha256,
        "mechanism": cfg.drift.mechanism,
        "pattern": cfg.drift.pattern,
        "severity": cfg.drift.severity,
        "severity_values": {k: regimes.info[k] for k in ("concept", "volatility", "covariate") if k in regimes.info},
        "change_points": sched.change_points,
        "events": sched.events,
        "transitions": [list(t) for t in sched.transitions],
        "placement_window": list(sched.window) if sched.window else None,
        "segments": {k: list(v) for k, v in cfg.segments.bounds().items()},
        "n_sessions": N,
        "regime_parameters": {"A": regimes.A, "B": regimes.B, "changed": regimes.info["parameters_changed"]},
        "calibration": {k: v for k, v in regimes.info.items()
                        if k not in ("concept", "volatility", "covariate", "parameters_changed")},
        "shocks": {"enabled": cfg.shocks.enabled, "n_shocks": int(occ[s].sum()),
                   "note": "shock events are labelled separately and are never drift"},
        "rng": {"bit_generator": "PCG64", "seed_sequence": "SeedSequence(seed).spawn(%d)" % N_STREAMS,
                "streams": list(RNG_STREAMS)},
        "timing": {
            "return": "r_n = ln(close_n / close_{n-1}) = oracle_mean_{n-1} + innovation_n",
            "oracle_mean": "row n: E[r_{n+1} | information at the end of session n] under theta(n); "
                           "ground truth only, never a model input",
            "cond_var": "row n: h_n = Var(innovation_n | end of session n-1); cond_var_next = h_{n+1}",
            "theta": "row n: parameters in force at origin n; a change at n0 first affects target n0 + 1",
            "features": "core18_v1 at origin n uses sessions <= n only (synthetic.features)",
        },
        "assumptions": ["synthetic streams have no corporate actions or dividends; returns are close-to-close log "
                        "returns", "open = previous close (no overnight gap)",
                        "session index only; no calendar dates and no NSE identifiers",
                        "stylised process; not a model of NSE return predictability (A-36)"],
        "stream_columns": STREAM_COLUMNS,
        "ground_truth_columns": TRUTH_COLUMNS,
    }
    return SyntheticStream(stream_id=stream_id, stream=stream, ground_truth=truth, meta=meta)
