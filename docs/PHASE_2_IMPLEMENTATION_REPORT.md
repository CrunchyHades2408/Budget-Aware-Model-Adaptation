# Phase 2 Implementation Report — Synthetic Drift Simulation and Delayed Feedback

**Status: implementation complete and tested on Linux; awaiting the user's review and approval.** Phase 2 is not
marked COMPLETE: the definition of completion (instructions §18) includes "branch pushed and verified", which is
still open (§11), and Phase 3 does not start without the user's approval.

| Item | Value |
|---|---|
| Branch | `phase-2-simulation`, created from published `main` `5db419d0fed637c6bae4ba570149c9aa5ba830ae` (clean clone; the private development history was not merged) |
| Decisions applied | A-36 (P-26 signal strength), A-37 (D-08 feedback delays), A-38 (P-40 cross-platform hashing) |
| New modules | `synthetic/` (config, process, calibration, schedule, generator, features, io, cli), `feedback/tracker.py`, `utils/serialize.py` |
| New configuration | `configs/synthetic_drift.yaml` |
| Changed Phase 1 code | `utils/hashing.py`, `data/pipeline.py` (P-40 only; pipeline 1.1.2 → 1.2.0); `pyproject.toml` (CLI `bama-synth`, package 0.2.0) |
| Unchanged | `core18_v1` features, the stock universe, the real-data methodology, the Phase 1 build of record `build-20261219T135331Z-b39f2445`, its manifest, reports and the Phase 1 completion report |
| Tests (Linux) | 227 collected: 225 passed, 2 skipped (live network), 0 failed (§8) |
| Windows | not run in this phase; commands in §9 |

## 1. What was built

1. **Synthetic financial-like generator** (`synthetic/`): seeded, configurable, following SYNTHETIC_DRIFT_DESIGN §2–§6:
   an AR(1) Student-t market factor, GARCH(1,1) conditional volatility with unit-variance Student-t innovations, the
   design's conditional return equation, volume, OHLC prices and complete ground truth.
2. **Controlled drift**: four mechanisms (concept, covariate, volatility, combined) × four patterns (none, abrupt,
   gradual, recurring) at low / medium / high severity, with exact change points and transition boundaries.
3. **Delayed-feedback tracker** (`feedback/tracker.py`): prediction store and pending-label queue for D ∈ {0, 1, 5, 20}
   trading sessions.
4. **Tests, configuration and documentation** (§8, §5, §12).

Not built (out of scope, Phases 3–7): forecasting models, adaptation baselines, ADWIN / Page-Hinkley, BAAP-v1,
retraining, budget enforcement, experiment orchestration, dashboard. No experiment grid was run.

## 2. Generator equations and assumptions

Step n = one trading session; θ(n) = (1 − w(n)) θ_A + w(n) θ_B (§3).

| Quantity | Equation |
|---|---|
| Market factor (observable, plays NIFTY) | m_n = μ_m(n) + ρ_m(n)(m_{n−1} − μ_m(n)) + s_m(n) η_n |
| Conditional variance | h_n = ω(n) + α u²_{n−1} + β h_{n−1}; long-run h̄ = ω / (1 − α − β) |
| Innovation | u_n = √h_n ε_n + J_n (J_n = optional shock, 0 by default) |
| Return (log, close to close) | r_n = g_{n−1} + u_n |
| Oracle conditional mean | g_n = c(n) + a(n) r_n + b(n) m_n + κ(n) tanh(r̄5_n / s0) = E[r_{n+1} | F_n] |
| Volume | ln V_n = v̄ + ρ_v (ln V_{n−1} − v̄) + λ_v |u_n| / √h̄_A + ξ_n, ξ ~ N(0, σ_ξ²); V rounded, ≥ 1 |
| Range | ln(H_n / L_n) = |r_n| + √h_n |ζ_n|, ζ ~ N(0, 1); the excess is split between the wicks by U(0, 1) |
| Prices | close_n = 100 · exp(Σ r); open_n = close_{n−1}; market close = 100 · exp(Σ m) |

η, ε are Student-t(ν = 5) draws divided by √(ν/(ν − 2)) (unit variance). r̄5_n is the mean of r_{n−4..n}. All three
inputs of g (r_n, m_n, r̄5_n) are the `core18_v1` features `r_lag1`, `mkt_r_lag1`, `r_mean5` at origin n, so the
concept is a function of the pipeline's own backward-looking inputs (verified exactly by
`test_oracle_is_a_function_of_core18_features`).

**GARCH constraints and long-run variance.** α ≥ 0, β ≥ 0, α + β < 1 (covariance stationarity) are enforced; ω is
derived as h̄_A(1 − α − β) = 0.0195² × 0.02 = 7.605 × 10⁻⁶. The long-run formula is tested analytically and by
simulation (mean h within 5 % of h̄ over 300,000 steps). With the design defaults (α = 0.08, β = 0.90, ν = 5) the
fourth-moment factor β² + 2αβ + α²E[ε⁴] = 1.0116 > 1, so the fourth moment of u is infinite: sample kurtosis is large
and unstable (7–18 observed, §6). This follows from the approved design defaults and is reported, not changed.

**Assumptions.** Synthetic streams have no corporate actions and no dividends (the log return is the total return);
the open equals the previous close (no overnight gap); sessions are indexed 0 … N − 1 with no calendar dates; the
stream symbol is `SYN` (validation rejects names not starting with `SYN`), so no NSE identifier or real date is
fabricated. A burn-in of 500 regime-A steps is simulated and discarded before session 0.

**Layout.** warm-up 30, initial pool 960, validation 745, test 1,230 sessions (N = 2,965; D-10 / A-21 mirrored):
sessions [0, 30), [30, 990), [990, 1735), [1735, 2965).

**Random numbers.** `SeedSequence(seed).spawn(8)` gives independent `Generator(PCG64)` streams for market η, GARCH ε,
volume ξ, range ζ, wick split, shock occurrence, shock size and change-point placement. No global random state is
used. Enabling a component (e.g. shocks) leaves the other streams' draws unchanged (tested: the market factor is
identical with and without shocks).

## 3. Drift mechanisms and patterns

| Mechanism | Parameters changed (verified per stream) | E[y | x] | Severity (low / medium / high) |
|---|---|---|---|
| `concept` | a, κ with the default direction (c, b configurable) | changes | Δ = E[(g_A − g_B)²]/Var(y_A) = 0.01 / 0.03 / 0.06 |
| `covariate` | s_m (and μ_m at high) | unchanged | s_m × 1.5 / × 2.5 / × 2.5 and μ_m + 0.5 s_m |
| `volatility` | ω only | unchanged | h̄_B / h̄_A = 1.5 / 2.5 / 4 |
| `combined` | concept and ω at the same level | changes | both |

Tests confirm: concept drift changes the oracle function on the same inputs (identical to regime A before the
change to 10⁻¹²); covariate and volatility drift leave c, a, b, κ — the function E[y | x] — unchanged at every
session; volatility drift changes the long-run variance by exactly the configured ratio; a shock alone is never
labelled as drift.

**Concept-drift construction.** θ_B = θ_A + δ d, with direction d relative to regime A (default: da = −2, dkappa = −2,
i.e. towards reversing the AR and momentum loadings; dc = db = 0). Because g is linear in (c, a, b, κ),
Δ(δ) = δ² E[(d·φ)²] / Var(y_A) with φ = (1, r_n, m_n, tanh(r̄5/s0)) on regime-A inputs, so δ has a closed form on the
calibration sample. Achieved Δ equals the target to 10⁻¹⁵.

| Pattern | w(n) | Ground truth recorded |
|---|---|---|
| `none` | 0 everywhere | no change points |
| `abrupt` | 0 for n < n0, 1 for n ≥ n0 | `[n0]`, event A → B |
| `gradual` | 0 for n ≤ n0, (n − n0)/L on [n0, n0 + L), 1 for n ≥ n0 + L (L = 120) | `[n0, n0 + L]`, transition `[n0, n0 + L)`; label `transition` where 0 < w < 1 |
| `recurring` | A, B, A, … switching at n1 < n2 < … | all switch points, events A → B, B → A |

θ(n) governs origin n, so a change at n0 first affects the forecast made at n0 (target n0 + 1). Change points are
either explicit (`placement.mode: explicit`) or drawn per seed (default): uniformly inside the middle 60 % of the
configured segment, recurring switches at least 250 sessions apart. Each seed fixes the noise and the positions;
for seed 1000 the abrupt point is 2480 in every mechanism (paired design).

## 4. Signal strength (A-36) and calibration

Population R² = Var(g(x)) / (Var(g(x)) + h̄) for the stationary regime-A process without shocks. h̄ is exact; Var(g)
is estimated on one fixed calibration sample (seed 20261219, 500,000 steps after 1,000 burn-in). (a, b, κ) =
λ · shape with shape (−0.08, 0.25, 0.006); λ is solved by Brent's method. This is a property of the data-generating
process, not the realised R² of a fitted model. The levels are stylised, learnable signals and say nothing about the
predictability of NSE returns.

| Target R² | λ | a | b | κ | Calibrated R² | Batch SE | Independent check (5 × 200k steps) |
|---|---|---|---|---|---|---|---|
| 0.02 | 0.6132 | −0.0491 | 0.1533 | 0.00368 | 0.020000 | 0.00012 | 0.0200–0.0203 |
| 0.05 (default) | 0.9703 | −0.0776 | 0.2426 | 0.00582 | 0.050000 | 0.00027 | 0.0501–0.0507 |
| 0.10 | 1.3804 | −0.1104 | 0.3451 | 0.00828 | 0.100000 | 0.00048 | 0.1000–0.1012 |

c = 0.0003, μ_m = 0.0004 in all cases. Monte Carlo error is about 1 % relative (heavy tails make Var(g) converge
slowly; with 100,000 calibration steps the error was 2–3 %, which is why 500,000 is the default). Calibration depends
only on the configuration, takes about 6–9 s, and is cached within a process.

Regime-B population R² at R² = 0.05: concept 0.028 / 0.025 / 0.031 (low / medium / high); volatility 0.037 / 0.025
/ 0.018; covariate 0.079 / 0.159 / 0.158 (a wider market factor raises Var(b·m)); combined 0.020 / 0.010 / 0.010.

## 5. Delayed-feedback semantics (A-37)

* Clock: `current_session = s` means session s has completed. A forecast is recorded at its own origin only
  (`origin_idx == current_session`); back-dated or future-dated records are rejected.
* Target `target_idx` (default t + 1). Reveal at the completion of session `reveal_idx = target_idx + D`:
  D = 0 → t + 1, D = 1 → t + 2, D = 5 → t + 6, D = 20 → t + 21. Trading-session indices only.
* `advance_to(s)` completes sessions one at a time; at each session every forecast with reveal_idx ≤ s is released in
  the order (reveal_idx, origin_idx, stream_id, prediction_id). Each label is released exactly once.
* The tracker asks the label source for a target only at release time and never for a session after the current
  one; it holds no actual value before release. Missing labels are released as `unavailable` (no error).
* Error = y_true − y_hat. API: `record`, `advance_to`, `release`, `take_new`, `pending`, `revealed`, `status`,
  `rows` / `to_csv_bytes` / `write_csv`. `from_config` restricts delays to the configured set {0, 1, 5, 20}.
* The tracker makes no model updates or adaptation decisions.

## 6. Configuration reference (`configs/synthetic_drift.yaml`)

Research parameters have no Python defaults; the YAML is their single source; unknown keys are rejected. Each value is
tagged `[APPROVED A-xx]`, `[DESIGN]` or `[IMPL]` in the file.

| Section | Content |
|---|---|
| `seed`, `burn_in`, `initial_price` | stream seed (1000), discarded warm-up (500), P0 = 100 |
| `segments` | 30 / 960 / 745 / 1,230 |
| `innovations`, `market`, `garch` | ν = 5; μ_m = 0.0004, ρ_m = 0.05, s_m = 0.0129; α = 0.08, β = 0.90, √h̄_A = 0.0195 |
| `signal` | target R² 0.05, approved levels [0.02, 0.05, 0.10], c, shape, s0 = 0.00872 |
| `volume`, `shocks` | volume process; shocks disabled (p = 0.005, sd = 0.06 when enabled) |
| `drift` | mechanism, pattern, severity, gradual width 120, recurring switches 2, placement |
| `severity` | concept Δ, concept direction, volatility ratios, covariate settings |
| `calibration` | seed 20261219, 500,000 steps, burn-in 1,000 |
| `feedback` | delays [0, 1, 5, 20], primary [0, 5] |
| `output` | `data/synthetic` (git-ignored), stream symbol `SYN` |

Stylised facts on no-drift streams (20,000 test sessions, production calibration):

| R² | Excess kurtosis (seeds 1000/1001/1002) | ACF1(|r|) | ACF1(r) |
|---|---|---|---|
| 0.02 | 8.4 / 9.9 / 18.3 | 0.176 / 0.179 / 0.194 | −0.025 / 0.005 / 0.006 |
| 0.05 | 7.9 / 9.2 / 17.2 | 0.169 / 0.173 / 0.187 | −0.017 / 0.013 / 0.013 |
| 0.10 | 7.2 / 8.2 / 15.4 | 0.157 / 0.160 / 0.177 | −0.001 / 0.027 / 0.026 |

All meet the design targets (kurtosis > 1, ACF1(|r|) > 0.1, |ACF1(r)| < 0.1) with wide margins.

## 7. Output schema and reproducibility

Per stream, in `<output dir>/<stream_id>/` (write-once; stream_id =
`syn_<mechanism>_<pattern>_<severity>_r2-<level>_seed<seed>_<config sha256[:8]>`):

* `stream.csv` — observable: `session, segment, open, high, low, close, volume, return, market_close, market_return`.
* `ground_truth.csv` — `session, segment, regime, w, c, a, b, kappa, mu_m, rho_m, s_m, omega, long_run_var,
  cond_var, cond_var_next, innovation, shock_flag, shock_size, oracle_mean`. Ground truth only; the feature adapter
  and the label source never read it.
* `ground_truth.json` — seed, generator version 1.0.0, full configuration and its SHA-256 (canonical JSON),
  normalised file hash of the YAML (A-38), mechanism, pattern, severity values, change points, events, transitions,
  placement window, segments, regime-A/B parameters, calibration, shock count, RNG layout, timing conventions.
* `provenance.json` — creation time, environment, git state and the SHA-256 of the three files above (the only
  non-deterministic file).

Deterministic files use a fixed column order, Python's shortest round-trip float format (reading back gives the
identical float64 values, tested), sorted JSON keys, UTF-8 and LF line endings, and contain no timestamps. The
feedback table has its own schema (`FEEDBACK_COLUMNS`, DATA_SCHEMA §7).

**Reproducibility verified (Linux):** `bama-synth samples --seed 1000` was run twice in separate processes; all 21
deterministic files (7 scenarios × 3) were byte-identical. Their SHA-256 values are in
`docs/PHASE_2_REFERENCE_HASHES_LINUX.txt` for a cross-platform comparison.

## 8. Tests and actual results

Command: `python -m pytest -q` (Linux x86-64, Python 3.12.3, numpy 2.5.5, pandas 3.1.2, scipy 1.18.1,
pydantic 2.14.4).

| Suite | Tests | Result |
|---|---|---|
| Phase 1 (unchanged tests) | 141 | 139 passed, 2 skipped (network) |
| P-40 hashing (`test_p40_hashing.py`, `test_p40_build_hash.py`) | 12 | passed |
| Generator (`test_synthetic_generator.py`) | 25 | passed |
| Stylised facts (`test_synthetic_stylised.py`) | 3 | passed |
| Config (`test_synthetic_config.py`) | 13 | passed |
| Features / no future data (`tests/leakage/test_synthetic_features_no_future.py`) | 7 | passed |
| Output files and CLI (`test_synthetic_io_cli.py`) | 3 | passed |
| Feedback tracker (`test_feedback_tracker.py`) | 20 | passed |
| End-to-end (`test_phase2_end_to_end.py`, D = 0, 5, 20) | 3 | passed |
| **Total** | **227** | **225 passed, 2 skipped, 0 failed** (≈ 100 s) |

Coverage of the required tests (instructions §13): generator 1–14, stylised facts, feedback 1–12, hashing 1–5 and the
integration test are each implemented; the mapping is in TESTING.md §6.

## 9. Windows verification (not run in this phase)

Only Linux was available to Claude. On Windows, use a **separate worktree** so the Phase 1 working tree (branch
`phase-1-data-pipeline`, with its local-only records, `artifacts/` and `data/`) is not touched. From the Phase 1
repository root, after the branch has been fetched:

```powershell
git worktree add ..\bama-phase2 phase-2-simulation
cd ..\bama-phase2
py -3.12 -m venv .venv-p2
.venv-p2\Scripts\python -m pip install --require-hashes -r requirements\lock-py312-win_amd64.txt
.venv-p2\Scripts\python -m pip install --no-deps -e .
.venv-p2\Scripts\python -m pytest -q
.venv-p2\Scripts\bama-synth samples --seed 1000 --out %TEMP%\p2run1
.venv-p2\Scripts\bama-synth samples --seed 1000 --out %TEMP%\p2run2
Get-ChildItem %TEMP%\p2run1 -Recurse -Include stream.csv,ground_truth.csv,ground_truth.json | Get-FileHash -Algorithm SHA256
```

Expected: the test suite passes; the two Windows runs are byte-identical to each other. Identity with the Linux
hashes is likely but not guaranteed: NumPy's Student-t sampler and `exp`/`tanh` rely on the platform's math library,
which can differ in the last bit. Any difference is a platform effect to report, not a seed or configuration change.

## 10. Known limitations

1. The concept (linear + tanh) and the single-asset process are stylised; results show policy mechanics, not market
   behaviour. Signal strength is deliberately higher than in real daily returns (A-36).
2. Population R² is a Monte Carlo quantity (≈ 1 % relative error, §4).
3. Infinite fourth moment of u under the design defaults (§2): kurtosis estimates vary widely between seeds.
4. Covariate drift raises the signal share (b·m gets wider); the high level's μ_m shift (+0.5 s_m = 0.00645 per session)
   is large in market terms.
5. No overnight gaps, no corporate actions, no missing sessions, no cross-sectional dependence between streams.
6. Example plots (a spec §13 Phase 2 deliverable) were not produced; ground truth was inspected numerically (§11).
7. Cross-platform byte identity is unverified (§9).

## 11. Deviations from the approved design and implementation choices (for review)

| # | Topic | Design / instruction | Implementation | Why |
|---|---|---|---|---|
| 1 | Regime-A sd | h̄_A = 0.0195² (design §4); "≈ 0.0195" (instructions) | noise variance h̄_A = 0.0195²; total sd of y = 0.0200 at R² = 0.05 | literal design table |
| 2 | Range | ln(H/L) = |u_n| + √h_n|ζ_n| | |r_n| instead of |u_n|; ζ ~ N(0,1); uniform wick split | guarantees open and close inside [low, high] |
| 3 | Open | not specified | open = previous close | simplest consistent choice |
| 4 | Volume parameters, c, μ_m, s0, shape, shock settings | not specified | values in the YAML, tagged [IMPL] | needed to run |
| 5 | Concept direction | not specified | towards reversing a and κ; step solved for Δ | keeps b; Δ exact |
| 6 | Covariate severity levels | s_m ×{1.5, 2.5}; μ_m + 0.5 s_m | low ×1.5, medium ×2.5, high ×2.5 plus the μ shift | design gives levels, not the mapping |
| 7 | Drift placement | "middle 60 % of each segment" | middle 60 % of one configured segment (default `test`; validation-seed runs use `validation`) | an A → B schedule has one drift episode; see open question below |
| 8 | Gradual labels | regime label A/B | A, B, and `transition` for 0 < w < 1 | w alone already records it; the label makes transitions explicit |
| 9 | Shocks | added to u_n | added to u_n (so GARCH reacts); off by default | literal design |
| 10 | Calibration | "coefficients scaled so population R² = 0.05" | fixed 500k-step Monte Carlo sample, Brent's method | Var(g) has no closed form |
| 11 | Output format | design: Parquet or CSV | CSV + JSON | instructions §11 |
| 12 | Pipeline version | — | 1.1.2 → 1.2.0 (P-40) | new builds get normalised IDs; a 1.2.0 rebuild of the same data gets a different ID than the 1.1.2 build of record by design |

**Open question for the user (no default changed until answered):** design §4 places drift points "inside the middle
60 % of each segment". This implementation reads it as "the segment in which the run is evaluated" (test for test
seeds, validation for validation seeds), so each stream has one drift episode. If the intended meaning is a drift
episode in both the validation and the test segment of every stream, the schedule needs an extension.

## 12. Documentation updated

PROJECT_SPECIFICATION v1.12 (A-36–A-38, Phase 2 status), DECISION_LOG, PHASE_STATUS, CHANGELOG, TESTING,
SYNTHETIC_DRIFT_DESIGN (§9 approved vs implementation), DATA_SCHEMA (§6 synthetic outputs, §7 feedback table),
EXPERIMENTAL_PROTOCOL §2 (D-08 approved), README (status and Phase 2 usage), data/README. The Phase 1 completion report
and all Phase 1 results are unchanged.
