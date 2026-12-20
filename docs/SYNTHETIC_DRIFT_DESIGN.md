# Synthetic Financial-like Stream Design (Phase 0, Workstream E)

**Status (2026-12-19):** implemented in Phase 2 (`src/budget_adaptation/synthetic/`, `configs/synthetic_drift.yaml`;
report `docs/PHASE_2_IMPLEMENTATION_REPORT.md`). Scenario families are **[CONFIRMED]** (spec §4.8). Signal strength is
**[APPROVED A-36]**. §1–§8 below are the Phase 0 design text, kept unchanged; §9 separates approved settings from
implementation details. Where an equation or value below is still marked [PROPOSED], §9 says what was implemented.

---

## 1. Goals

1. Provide streams with **known** drift points and regimes, so detection delay and adaptation delay can be measured.
2. Resemble daily equity returns closely enough that the forecasting pipeline, features and budgets carry over
   unchanged: heavy tails, volatility clustering, volume–volatility link, a market factor.
3. Separate **three drift mechanisms**: input distribution, input–target relationship, volatility. This allows
   testing whether a policy spends budget on changes that retraining cannot fix (hypothesis H4).
4. Be deterministic given (seed, configuration, generator version).

Non-goal: reproducing every property of real markets. The generator is stylised. Its limitations are listed in §8.

## 2. Generative model

Steps \(n = 1,\dots,N\) play the role of trading sessions. Regime parameters \(\theta(n)\) are set by the drift
schedule (§3).

**Market factor (covariate source).**
\[
m_n = \mu_m(n) + \rho_m\,(m_{n-1}-\mu_m(n)) + s_m(n)\,\eta_n,\qquad \eta_n \sim t_\nu/\sqrt{\nu/(\nu-2)}.
\]

**Conditional volatility (GARCH(1,1), Bollerslev 1986).**
\[
h_{n} = \omega(n) + \alpha\,u_{n-1}^2 + \beta\,h_{n-1},\qquad u_n=\sqrt{h_n}\,\varepsilon_n,\ \varepsilon_n\sim t_\nu \text{ (unit variance)}.
\]
Long-run variance \(\bar h(n)=\omega(n)/(1-\alpha-\beta)\). A volatility drift changes \(\omega(n)\) only.

**Asset return (the concept).** The conditional mean uses the *same observable features* the forecasting pipeline
computes (FORECASTING_MODEL_DESIGN §1), so the concept is learnable from the pipeline's inputs:
\[
r_{n+1} = \underbrace{c(n) + a(n)\,r_n + b(n)\,m_n + \kappa(n)\tanh\!\big(\bar r^{(5)}_n/s_0\big)}_{g_{\theta(n)}(x_n)\ =\ \mathbb{E}[r_{n+1}\mid x_n]} + u_{n+1}.
\]
The \(\tanh\) momentum term adds a non-linearity that tree models can capture and linear models cannot fully
capture, so model-family differences have something to show.

**Volume and range (for volume and range features).**
\[
\ln V_n = \bar v + \rho_v(\ln V_{n-1}-\bar v) + \lambda_v |u_n|/\sqrt{\bar h} + \xi_n,\qquad
\ln(H_n/L_n) = |u_n| + \sqrt{h_n}\,|\zeta_n|.
\]
Prices are \(P_n = P_{n-1}e^{r_n}\) with \(P_0=100\). Synthetic data have no corporate actions.

**Optional shocks (not drift).** Jumps \(J_n \sim \text{Bernoulli}(\lambda_J)\cdot\mathcal{N}(0,\sigma_J^2)\) are added
to \(u_n\). They are labelled as *shock events* in the ground truth, not as drift, so a policy reacting to them can be
analysed separately.

## 3. Drift mechanisms and patterns

**Mechanisms (what changes between regime A and regime B):**

| Mechanism | Parameters changed | \(p(x)\) | \(\mathbb{E}[y\mid x]\) | \(\operatorname{Var}(y\mid x)\) | Retraining expected to help? |
|---|---|---|---|---|---|
| `concept` (real drift) | \(c, a, b, \kappa\) | ~unchanged | **changes** | unchanged | Yes |
| `covariate` (virtual drift) | \(\mu_m, s_m, \rho_m\) | **changes** | unchanged | unchanged | Only through model misspecification |
| `volatility` | \(\omega\) | changes (via features) | unchanged | **changes** | No (irreducible error changes) |
| `combined` | concept + volatility | changes | changes | changes | Partly |

**Patterns (how the change unfolds), with schedule weight \(w(n)\in[0,1]\) and
\(\theta(n) = (1-w(n))\,\theta_A + w(n)\,\theta_B\):**

| Pattern | \(w(n)\) | Ground-truth points recorded |
|---|---|---|
| `none` | 0 for all n | none |
| `abrupt` | 0 for \(n<n_0\), 1 for \(n\ge n_0\) | \(n_0\) |
| `gradual` | linear ramp 0→1 over \([n_0, n_0+L)\) | \(n_0\) (start), \(n_0+L\) (end) |
| `recurring` | A on \([0,n_1)\), B on \([n_1,n_2)\), A on \([n_2, N)\), optionally repeated | \(n_1, n_2, \dots\) |

Gradual drift uses **parameter interpolation** (an incremental change) as the default. A probabilistic-mixture
variant (sample regime A or B with probability \(w(n)\)) is a documented alternative (Webb et al. 2016 distinguish
these). It is not proposed as a default, to keep the scenario count manageable.

## 4. Default parameters and calibration [PROPOSED]

Calibrated to the Phase 0 descriptive statistics (DATASET_FEASIBILITY §5): median daily sd ≈ 0.0195, excess
kurtosis 4–15, ACF(1) of |r| ≈ 0.2.

| Parameter | Default | Basis |
|---|---|---|
| \(\nu\) (t degrees of freedom) | 5 | heavy tails |
| \(\alpha, \beta\) | 0.08, 0.90 | typical daily GARCH persistence; gives \(\bar h\) volatility clustering |
| \(\bar h\) (regime A) | \(0.0195^2\) | median stock sd |
| \(\rho_m, s_m\) | 0.05, 0.0129 | NIFTY sd |
| Signal strength | coefficients scaled so the population \(R^2\) of \(g_{\theta_A}\) is **0.05** | Real daily returns have \(R^2\approx 0\); a small but learnable signal is needed for drift to matter. This is **explicitly stylised**. |
| Concept-drift severity \(\Delta=\mathbb{E}[(g_A-g_B)^2]/\operatorname{Var}(y)\) | low 0.01, medium 0.03, high 0.06 | relative to the signal \(R^2\) |
| Volatility-drift severity | \(\bar h_B/\bar h_A\) ∈ {1.5, 2.5, 4} | covers calm → crisis-like ratios |
| Covariate-drift severity | \(s_m\) ×{1.5, 2.5}; \(\mu_m\) shift of +0.5 \(s_m\) | |
| Gradual width \(L\) | 120 steps (≈ half a trading year) | |
| Stream length and segments | warm-up 30, initial-train 960, validation 745, test 1,230 (mirrors the approved D-10 partitions, A-21) | mirrors the real partitions, so budgets transfer unchanged |
| Drift-point placement | drawn per seed, uniformly inside the middle 60% of each segment, at least 250 steps apart | prevents tuning to a fixed position |

The signal-strength choice materially affects every conclusion, so it gets a sensitivity check (R² ∈ {0.02, 0.10}).

## 5. Scenario grid and seeds [PROPOSED]

* Core scenarios (11): `none`; {`concept`, `volatility`, `covariate`} × {`abrupt`, `gradual`, `recurring`} at medium
  severity; `combined`-`abrupt`.
* Severity sweep (Phase 5): `concept`-`abrupt` and `volatility`-`abrupt` at low, medium and high.
* Seeds: **validation seeds 1000–1019** and **test seeds 2000–2029** (disjoint). Each seed fixes the noise *and* the
  drift positions. All policies share the seed (paired design).
* RNG: `numpy.random.Generator(PCG64(seed))`, with independent child streams via `SeedSequence.spawn` for
  shocks/volume/market, so adding a component does not shift the other random streams.

## 6. Ground truth stored per stream

Saved next to the stream (Parquet or CSV plus JSON):
* `seed`, `generator_version`, `config` (full parameter dict) and `config_sha256`;
* `mechanism`, `pattern`, `severity`, list of `change_points` (start/end), segment boundaries;
* per step: `regime_label` (A/B), `w(n)`, `h_n`, `shock_flag`, and the **oracle conditional mean**
  \(g_{\theta(n)}(x_n)\).

The oracle mean gives an **irreducible-error reference**: excess MSE = MSE(policy) − MSE(oracle) separates estimation
error from noise. This allows "adaptation regret" to be reported on synthetic data.

## 7. Phase 2 acceptance checks (to be implemented then)

* Same seed and config produce byte-identical output. A different seed produces different output.
* Change points in the ground truth equal the configured ones. \(w(n)\) is exactly 0/1 outside transitions.
* `none` streams pass a no-change sanity check, e.g. a CUSUM on the true \(g\) shows no shift.
* Stylised facts on `none` streams: excess kurtosis > 1, ACF(1) of |r| > 0.1, |ACF(1) of r| < 0.1.
* Under `volatility` drift, \(g\) is identical across regimes. Under `concept` drift, \(\bar h\) is identical.

## 8. Limitations

* A linear-plus-tanh concept is far simpler than real return dynamics. Results show *policy mechanics*, not market
  behaviour.
* Signal strength is higher than in real markets on purpose.
* The single-asset generator ignores the cross-sectional dependence among the 10 stocks (except through the shared
  form of the market factor). Multi-asset synthetic panels are an optional extension.

## 9. Approved settings versus implementation details (Phase 2, 2026-12-19)

**Approved by the user:**

| Setting | Value | Decision |
|---|---|---|
| Population R² of g_θA | 0.05 default; sensitivity 0.02 and 0.10; stylised, not a claim about NSE predictability | A-36 (P-26) |
| Feedback delays (used with these streams) | D ∈ {0, 1, 5, 20} trading sessions; primary {0, 5}; reveal at the completion of t+1+D | A-37 (D-08) |
| Scenario families | none / abrupt / gradual / recurring | spec §4.8 |
| Segment lengths | 30 / 960 / 745 / 1,230 (mirrors D-10) | A-21 |
| Reproducibility | byte-identical files within a platform; across platforms identical discrete content and floats within 1e-12 relative / 1e-15 absolute (`bama-synth compare`); full-precision values; environment recorded | A-40 (2026-12-20) |
| Drift placement | one drift episode per stream, in its evaluation segment: validation seeds 1000–1019 → validation segment, test seeds 2000–2029 → test segment; never both. Within the segment: middle 60 %, recurring switches ≥ 250 apart | A-39 (2026-12-20) |

**Design defaults implemented as written (§2–§4):** the equations of §2; ν = 5; α = 0.08, β = 0.90; h̄_A = 0.0195²;
ρ_m = 0.05, s_m = 0.0129; gradual width 120; drift points in the middle 60 % with 250-session spacing; concept Δ
0.01 / 0.03 / 0.06; volatility ratios 1.5 / 2.5 / 4; shocks labelled separately; seeds via `SeedSequence.spawn`;
ground truth of §6 (CSV + JSON).

**Implementation choices (not design decisions; open to review; tagged `[IMPL]` in the YAML; the default example seed is 2000, a test seed, A-39):** calibration on a
fixed 500,000-step sample with shape (a, b, κ) = (−0.08, 0.25, 0.006) × λ; c = 0.0003; μ_m = 0.0004; s0 = 0.00872;
volume parameters; burn-in 500; concept direction (towards reversing a and κ); covariate level mapping
(low ×1.5, medium ×2.5, high ×2.5 + μ shift); `transition` label; range uses |r_n| (so open and close lie inside
[low, high]); open = previous close. Placement in one segment is now approved (A-39). Details and reasons:
PHASE_2_IMPLEMENTATION_REPORT §11.

**Consequence of the defaults, reported:** with α = 0.08, β = 0.90 and ν = 5 the fourth moment of u is infinite
(β² + 2αβ + 9α² = 1.0116 > 1), so sample kurtosis varies widely between seeds (7–18 on 20,000 sessions).
