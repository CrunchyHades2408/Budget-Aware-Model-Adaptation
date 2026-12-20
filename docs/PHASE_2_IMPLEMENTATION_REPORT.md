# Phase 2 Implementation Report — Synthetic Drift Simulation and Delayed Feedback

**Status (2026-12-20 20:50 IST): COMPLETED — signed off by the user on 2026-12-20 (A-41).** Merged into `main` by
PR #1 (merge `b59dedd18c4d59baf4e69b242e9ec5ed39675831`; tree identical to the branch tip `40751c9`). Windows and
Linux: 236 passed, 2 skipped (live network), 0 failed. Completion record: §17. Phase 3 was authorized the same day
(A-42).

*Earlier status line (2026-12-20 19:38 IST, kept): implementation complete and reviewed (A-39); Linux and Windows
tests pass; generation is byte-reproducible on each platform; across Windows and Linux all random draws, regimes,
parameters and change points are identical and derived floating-point values differ only in the last bits (§14).
Reproducibility policy approved as A-40 (§16). Open at that time: Windows test run of the final commit, GitHub
publication and its verification, final approval.*

| Item | Value |
|---|---|
| Branch | `phase-2-simulation`, created from published `main` `5db419d0fed637c6bae4ba570149c9aa5ba830ae` (clean clone; the private development history was not merged) |
| Decisions applied | A-36 (P-26 signal strength), A-37 (D-08 feedback delays), A-38 (P-40 cross-platform hashing), A-39 (drift placement by seed role), A-40 (cross-platform reproducibility policy; P-41 option a), both 2026-12-20 |
| New modules | `synthetic/` (config, process, calibration, schedule, generator, features, io, cli), `feedback/tracker.py`, `utils/serialize.py` |
| New configuration | `configs/synthetic_drift.yaml` |
| Changed Phase 1 code | `utils/hashing.py`, `data/pipeline.py` (P-40 only; pipeline 1.1.2 → 1.2.0); `pyproject.toml` (CLI `bama-synth`, package 0.2.0) |
| Unchanged | `core18_v1` features, the stock universe, the real-data methodology, the Phase 1 build of record `build-20261219T135331Z-b39f2445`, its manifest, reports and the Phase 1 completion report |
| Tests (Linux) | Final commit `40751c9`: 238 collected, 236 passed, 2 skipped (live network), 0 failed. Before A-40 (§8, §14): 227 collected, 225 passed, 2 skipped; Phase 1 tests alone 139 passed, 2 skipped |
| Figures | `docs/phase2_figures/` (3 PNGs, synthetic data only) from `scripts/phase2_figures.py` (§13) |
| Windows | Final (user, 2026-12-20, merged Phase 2 code, clean working tree): 236 passed, 2 skipped, 0 failed. Earlier at `ff9ad3b`: 225 passed, 2 skipped, 0 failed; samples byte-identical across two runs; cross-platform comparison in §14 |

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
for seed 2000 the abrupt point is 2578 in every mechanism (paired design). A-39: test seeds (2000–2029) place their
single drift episode in the test segment, validation seeds (1000–1019) in the validation segment; never both.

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

**Reproducibility verified (Linux):** `bama-synth samples --seed 1000` (2026-12-19) and `bama-synth samples --seed
2000` (2026-12-20) were each run twice in separate processes; all 21 deterministic files (7 scenarios × 3) were
byte-identical each time. The seed-2000 SHA-256 values (a test seed, conforming to A-39) are in
`docs/PHASE_2_REFERENCE_HASHES_LINUX.txt` for a cross-platform comparison; `ground_truth.json` records the
normalised hash of `configs/synthetic_drift.yaml`, so it matches only with that file unchanged.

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

## 9. Windows verification (run by the user, 2026-12-20; results in §14)

Only Linux was available to Claude. Run on Windows in a **separate worktree**, so the Phase 1 working tree (branch
`phase-1-data-pipeline`, with its local-only records, `artifacts/` and `data/`) is not touched. The full handover
procedure (import, worktree, tests, reproducibility, push) is in §15. Expected results:

* `pytest -q`: 225 passed, 2 skipped (network), 0 failed.
* Two `bama-synth samples --seed 2000` runs: byte-identical to each other.
* Against `docs/PHASE_2_REFERENCE_HASHES_LINUX.txt`: identity is likely but not guaranteed. NumPy's Student-t sampler
  and `exp`/`tanh` rely on the platform's math library, which can differ in the last bit. Any difference is a
  platform effect to report, not a seed or configuration change.

## 10. Known limitations

1. The concept (linear + tanh) and the single-asset process are stylised; results show policy mechanics, not market
   behaviour. Signal strength is deliberately higher than in real daily returns (A-36).
2. Population R² is a Monte Carlo quantity (≈ 1 % relative error, §4).
3. Infinite fourth moment of u under the design defaults (§2): kurtosis estimates vary widely between seeds.
4. Covariate drift raises the signal share (b·m gets wider); the high level's μ_m shift (+0.5 s_m = 0.00645 per session)
   is large in market terms.
5. No overnight gaps, no corporate actions, no missing sessions, no cross-sectional dependence between streams.
6. The figures (§13) are illustrations of single seeds; they are not evidence about forecasting performance.
7. Cross-platform byte identity and the Windows test run are unverified (§9).

## 11. Deviations from the approved design and implementation choices (for review)

| # | Topic | Design / instruction | Implementation | Why |
|---|---|---|---|---|
| 1 | Regime-A sd | h̄_A = 0.0195² (design §4); "≈ 0.0195" (instructions) | noise variance h̄_A = 0.0195²; total sd of y = 0.0200 at R² = 0.05 | literal design table |
| 2 | Range | ln(H/L) = |u_n| + √h_n|ζ_n| | |r_n| instead of |u_n|; ζ ~ N(0,1); uniform wick split | guarantees open and close inside [low, high] |
| 3 | Open | not specified | open = previous close | simplest consistent choice |
| 4 | Volume parameters, c, μ_m, s0, shape, shock settings | not specified | values in the YAML, tagged [IMPL] | needed to run |
| 5 | Concept direction | not specified | towards reversing a and κ; step solved for Δ | keeps b; Δ exact |
| 6 | Covariate severity levels | s_m ×{1.5, 2.5}; μ_m + 0.5 s_m | low ×1.5, medium ×2.5, high ×2.5 plus the μ shift | design gives levels, not the mapping |
| 7 | Drift placement | "middle 60 % of each segment" | **approved as A-39 (2026-12-20):** one drift episode per stream, in its evaluation segment (validation seeds 1000–1019 → validation; test seeds 2000–2029 → test); middle 60 % of that segment. The default example seed in the YAML is now 2000 (a test seed) so the defaults conform | an A → B schedule has one drift episode; see open question below |
| 8 | Gradual labels | regime label A/B | A, B, and `transition` for 0 < w < 1 | w alone already records it; the label makes transitions explicit |
| 9 | Shocks | added to u_n | added to u_n (so GARCH reacts); off by default | literal design |
| 10 | Calibration | "coefficients scaled so population R² = 0.05" | fixed 500k-step Monte Carlo sample, Brent's method | Var(g) has no closed form |
| 11 | Output format | design: Parquet or CSV | CSV + JSON | instructions §11 |
| 12 | Pipeline version | — | 1.1.2 → 1.2.0 (P-40) | new builds get normalised IDs; a 1.2.0 rebuild of the same data gets a different ID than the 1.1.2 build of record by design |

**Resolved (A-39, 2026-12-20):** the user approved the interpretation above. Each stream has exactly one drift
episode, in its designated evaluation segment; episodes are not added to both segments. The setting
`drift.placement.segment` already implements this; the Phase 5 runner sets it from the seed role. No generator change.

## 12. Documentation updated

PROJECT_SPECIFICATION v1.12 (A-36–A-38, Phase 2 status), DECISION_LOG, PHASE_STATUS, CHANGELOG, TESTING,
SYNTHETIC_DRIFT_DESIGN (§9 approved vs implementation), DATA_SCHEMA (§6 synthetic outputs, §7 feedback table),
EXPERIMENTAL_PROTOCOL §2 (D-08 approved), README (status and Phase 2 usage), data/README. The Phase 1 completion report
and all Phase 1 results are unchanged.

## 13. Figures (added 2026-12-20; synthetic data only)

`scripts/phase2_figures.py` (plain matplotlib, DejaVu Sans) regenerates `docs/phase2_figures/*.png` from seed 2000.
Every figure is titled and footnoted as **SYNTHETIC DATA**, names the generator version, configuration and seed, and
states that it is not NSE data and shows no real market events. Values below are from the generated ground truth.

| Figure | Content |
|---|---|
| `p2_drift_patterns.png` | The four patterns with one high-severity volatility change (true noise sd 1.95 % → 3.90 %): no drift; abrupt at 2578; gradual 2578–2698; recurring 2040 and 2626. Returns, 21-session rolling sd against the true long-run sd, and w(n). |
| `p2_distribution_drift.png` | Covariate (true market-factor sd 1.29 % → 3.23 %), volatility and combined drift (true noise sd 1.95 % → 3.08 %), abrupt at 2578, medium. The market factor moves only under covariate drift; the noise moves only under volatility and combined drift. |
| `p2_concept_drift.png` | Concept drift at 2578, medium (Δ = 0.03): a and κ fall to −0.0776 × their regime-A values, b unchanged; the own-history part of the true conditional mean is flat in regime B while the market part is identical; the rolling volatility follows the no-drift stream with the same seed. |

The concept stream's sample volatility rises after 2578 (1.41 % → 2.30 % over the test segment) although its noise
variance is unchanged: the no-drift stream with the same seed rises the same way (1.41 % → 2.32 %), because both
share every random draw. Panel d shows this so that the rise is not mistaken for an effect of concept drift.

Checks: the layout was checked by bounding box and by eye; two standalone runs are byte-identical; the committed PNGs
are byte-identical to the script's output in the recorded run.

## 14. Re-verification (2026-12-20, Linux)

| Check | Result |
|---|---|
| Code under `src/` and `tests/` since the reviewed commit `61ce03c` | unchanged (no diff) |
| Full test suite | 227 collected: **225 passed, 2 skipped** (live network), **0 failed** |
| Phase 1 tests alone (Phase 2 files excluded) | **139 passed, 2 skipped** — same as the Phase 1 sign-off; no Phase 1 test file changed since `5db419d` |
| Approved semantics: the reviewed seed-1000 samples regenerated and compared with the 2026-12-19 reference | all 14 `stream.csv` / `ground_truth.csv` files byte-identical; the 7 `ground_truth.json` files differ only in `config_file_sha256_normalized`, because the YAML's comments and default seed were edited for A-39 |
| Seed-2000 samples, two separate runs | 21 / 21 files byte-identical; every change point inside the test segment (1735–2964) |
| Feedback tracker | unchanged code; its 20 unit tests and the 3 end-to-end tests (D = 0, 5, 20) pass |
| Windows, run 1 (user, 2026-12-20 19:12 IST, worktree at `81e77e1`) | 227 collected: 224 passed, 2 skipped, **1 failed**: `test_p40_build_hash.py::test_crlf_checkout_gives_same_build_suffix` at `assert b"\r\n" not in data` |
| Diagnosis | **Test-setup defect, not a production or checkout defect.** The `cfg` fixture writes its temporary config files (`cal/special.csv`, `cal/holidays.csv`, `ca.csv`) with `Path.write_text`, i.e. text mode; on Windows `\n` becomes `\r\n`, so the test's assumed LF starting state was already CRLF. Evidence: (1) the tracked configs in the Windows worktree have 0 CRLF and are byte-identical to the committed blobs (SHA-256 checked for all five config files and `.gitattributes`); `git check-attr` gives `text: set`, `eol: lf` and `git ls-files --eol configs/` gives `i/lf w/lf attr/text eol=lf` for every config file; (2) the failure reproduces on Linux when `write_text` is made to behave like Windows text mode, and the failing bytes are the fixture's `special.csv` (`…test_special,yes,synthetic fixture…`), not `configs/calendar/nse_special_sessions.csv`; (3) the production code reads bytes (`read_bytes`) and normalises CRLF → LF before hashing, so it has no text-mode dependence |
| Fix (`b7ba283`) | the two P-40 build tests write an explicit LF and an explicit CRLF variant with `write_bytes`; checks: equal normalised hashes, equal build-ID suffix, different exact-byte hashes, a content change alters hash and suffix (LF and CRLF alike), files unmodified by the build. Fixture, source modules and Phase 1 files unchanged |
| Fix verified (Linux) | full suite 225 passed, 2 skipped, 0 failed; the same with Windows text mode simulated; P-40 tests 12/12 pass in both modes; with the pre-P-40 hashing reintroduced (scratch plugin) both build tests fail, so they still guard the behaviour |
| Windows, run 2 (user, 2026-12-20 19:32 IST, worktree at `ff9ad3b`, clean) | `git check-attr`: `text: set`, `eol: lf`; `git ls-files --eol configs/`: `i/lf w/lf attr/text eol=lf` for all six files; `pytest -q`: **225 passed, 2 skipped, 0 failed** (445.73 s); P-40 tests alone: **12 passed** |
| Windows reproducibility | `bama-synth samples --seed 2000` twice (`p2run1`, `p2run2`): **21 / 21 files byte-identical** (`run1=run2: True` on every line) |
| Windows vs Linux reference | **0 / 21 files byte-identical**. Column-by-column comparison of the Windows `p2run1` files with a fresh Linux run that matches the committed reference 21/21 (table: `docs/PHASE_2_CROSS_PLATFORM_DIFFS.csv`): |
| — identical across platforms | every random draw and everything discrete: `market_return`, `volume`, `segment`, `innovation`, `cond_var`, `shock_size`, `w`, `regime`, θ(n) columns, change points, events, transitions, regime parameters, segments, config hashes, calibration λ and population R² (7 / 7 streams) |
| — differing (last bits only) | returns: up to 402 of 2,965 sessions per stream, max absolute difference 6.9 × 10⁻¹⁸; `oracle_mean`: up to 821 sessions, max abs 3.5 × 10⁻¹⁸; `open`/`high`/`low`/`close`/`market_close`: up to 272 sessions, max relative 5.35 × 10⁻¹⁶ (≤ 3 units in the last place); JSON `r2_batch_se`: relative ≤ 3.7 × 10⁻¹⁶ (≤ 3 ULP). No line-ending, column or text differences. *Corrected 2026-12-20 19:46 IST:* the figures first recorded in `242ed02` ("≤ 13 sessions, max 1.0 × 10⁻¹⁶") came from a comparison run with pandas 3.0.5, whose CSV float parser is not exact; the figures here use Python's exact `float()` and agree with `bama-synth compare` under the pinned pandas 3.1.2. The conclusion is unchanged |
| Interpretation | the platforms' `exp` / `tanh` implementations and vectorised summation differ in the last bit; differences stay at that level along the stream (no divergence). The generator's semantics are identical on both platforms. Under the approved policy A-40 (§16) the Windows and Linux outputs are **equivalent**: `bama-synth compare` on the Windows `p2run1` folder and the Linux reference: 7 streams, 0 / 21 files byte-identical, all equivalent, exit code 0 |

## 15. Handover: import, worktree, Windows tests, push (PowerShell)

Run in PowerShell on the laptop. Bundle: the newest `budget-aware-model-adaptation_phase2-simulation_*.bundle` in
the OneDrive backups folder (older bundles are kept); its branch head is given in the handover message. If the
worktree `..\bama-phase2` already exists (it does after run 1), skip steps 1–2 and update it instead:

```powershell
cd "$env:USERPROFILE\projects\bama-phase2"
git status --short                                   # expect only untracked .venv-p2/ (ignored from b7ba283 on)
git fetch "<path to the newest bundle>" phase-2-simulation
git merge --ff-only FETCH_HEAD
git log --oneline -3
```

```powershell
# 1. Import the branch into the Phase 1 repository (nothing in its working tree changes)
cd "$env:USERPROFILE\projects\budget-aware-model-adaptation"
$bundle = "$env:USERPROFILE\OneDrive\Desktop\Major\backups\budget-aware-model-adaptation_phase2-simulation_2026-12-20.bundle"
git bundle verify $bundle
git fetch github
git rev-parse github/main                      # must print 5db419d0fed637c6bae4ba570149c9aa5ba830ae
git fetch $bundle phase-2-simulation:phase-2-simulation
git log --oneline github/main..phase-2-simulation

# 2. Separate worktree for Phase 2
git worktree add ..\bama-phase2 phase-2-simulation
cd ..\bama-phase2

# 3. Windows environment and tests (expect 225 passed, 2 skipped)
py -3.12 -m venv .venv-p2
.venv-p2\Scripts\python -m pip install --require-hashes -r requirements\lock-py312-win_amd64.txt
.venv-p2\Scripts\python -m pip install --no-deps -e .
.venv-p2\Scripts\python -m pytest -q

# 4. Reproducibility: two runs, compared with each other and with the Linux reference
$a = Join-Path $env:TEMP "p2run1"; $b = Join-Path $env:TEMP "p2run2"
.venv-p2\Scripts\bama-synth samples --seed 2000 --out $a
.venv-p2\Scripts\bama-synth samples --seed 2000 --out $b
Get-Content docs\PHASE_2_REFERENCE_HASHES_LINUX.txt | Where-Object { $_ -notmatch '^#' -and $_.Trim() } | ForEach-Object {
  $h, $p = $_ -split '\s+', 2
  $ha = (Get-FileHash (Join-Path $a $p) -Algorithm SHA256).Hash.ToLower()
  $hb = (Get-FileHash (Join-Path $b $p) -Algorithm SHA256).Hash.ToLower()
  "{0}  run1=run2:{1}  same-as-Linux:{2}" -f $p, ($ha -eq $hb), ($ha -eq $h)
}

# 5. Push the branch (new branch on GitHub; never --force; never push phase-1-data-pipeline)
git ls-remote github phase-2-simulation        # must print nothing
git push github phase-2-simulation
git ls-remote github phase-2-simulation        # must show the bundle's branch head
```

If a local `phase-2-simulation` branch already exists from the earlier bundle and is checked out in a worktree,
update it inside that worktree instead of step 1's last fetch: `git fetch $bundle phase-2-simulation` then
`git merge --ff-only FETCH_HEAD`. Send the outputs of steps 3–5 for the record; Phase 2 is marked complete only
after they are reviewed and approved.

## 16. Reproducibility policy (A-40, approved 2026-12-20 19:46 IST; P-41 option a)

1. **Same platform:** the same configuration, seed and generator version must give byte-identical deterministic files
   (`stream.csv`, `ground_truth.csv`, `ground_truth.json`). Verified on Linux and on Windows.
2. **Across platforms:** every discrete element must be identical (session, segment, regime, volume, shock flag,
   change points, events, transitions, configuration and its hashes, JSON structure), and every float must agree
   within 1e-12 relative or 1e-15 absolute: `|x − y| ≤ max(1e-15, 1e-12 · max(|x|, |y|))`; missing values must be
   missing in both. Checked by `bama-synth compare DIR_A DIR_B` (`synthetic/reproducibility.py`; exit code 0 =
   equivalent). The tool parses floats with Python's exact `float()`, so its verdict does not depend on the pandas
   version.
3. **Full precision:** values are written with the shortest round-trip representation; nothing is rounded to force
   byte identity across platforms.
4. **Environment metadata:** every stream's `provenance.json` records `numerical_environment` (OS, OS release and
   version, platform string, machine, byte order, Python version, implementation and compiler, NumPy, SciPy, pandas,
   pydantic and PyYAML versions, NumPy's BLAS). Phase 5 experiment runs must record the same block
   (EXPERIMENTAL_PROTOCOL §8).

Tests: `tests/unit/test_synthetic_reproducibility.py` (11): same-platform byte identity; last-bit differences
equivalent but not identical; a 1e-10 change detected; discrete changes (regime, volume, segment) and JSON change
points detected; missing files and streams detected; CLI exit codes; the tolerance rule; the environment block in
`provenance.json`; full-precision output.

## 17. Publication and completion record (2026-12-20; A-41)

| Item | Value |
|---|---|
| Branch published | `phase-2-simulation` at `40751c916b6fa597e4716eb3f5581257e253dc50`, pushed by the user from Windows |
| Pull request | PR #1 "Merge pull request #1 from CrunchyHades2408/phase-2-simulation" ("Phase 2 simulation") |
| Merge commit on `main` | `b59dedd18c4d59baf4e69b242e9ec5ed39675831`, 2026-12-20 20:09 IST; parents `5db419d0fed637c6bae4ba570149c9aa5ba830ae` (previous `main`) and `40751c916b6fa597e4716eb3f5581257e253dc50` |
| Content check | merge tree `7d53456df1450816e3581e07186c912ca164f638` = tree of `40751c9`; `git diff --stat 40751c9 github/main` empty (user, 20:11 IST) |
| Tests, Windows | 236 passed, 2 skipped, 0 failed; working tree clean (user report, 2026-12-20) |
| Tests, Linux | 236 passed, 2 skipped, 0 failed at `40751c9` (238 collected) |
| Skipped tests | the two live-network tests (`BAMA_NETWORK_TESTS` unset), disabled by design |
| Reproducibility | A-40 (§16): byte-identical per platform; Windows and Linux equivalent within 1e-12 relative / 1e-15 absolute |
| Sign-off | user, 2026-12-20 (A-41); Phase 3 authorized the same day (A-42) |
| Repository visibility | private on GitHub at sign-off (A-35 correction) |

Nothing in §1–§16 was changed by this record except the status line and the two test rows of the header table, whose
earlier values are kept above.
