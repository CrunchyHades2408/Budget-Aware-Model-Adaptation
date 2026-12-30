# Experimental Protocol (Phase 0, Workstream J; also covers Workstream I mechanics)

**Status:** Phase 0 proposal **[PROPOSED]**, built on confirmed requirements (spec §5–§6, §9, §11). The five-strategy
core comparison is **APPROVED** (DECISION_LOG A-18). The detector instantiation is **APPROVED** (A-23). Periods follow
the approved 2015+ range (A-12) and the approved D-10 partitions (A-21). Phase 3 metrics (§3.1), the pilot run matrix (§4.1) and run storage (§8) are **APPROVED**
(A-99, A-100, A-102; 2026-12-28). Run storage is implemented (M3h, 2026-12-30); metrics and pilot are not.
**Notation:** RESEARCH_FORMULATION.md §3. Policy details: ADAPTATION_POLICY_DESIGN.md. Budgets:
BUDGET_MANAGER_DESIGN.md.

---

## 1. The five core strategies compared (approved core, A-18)

All policies share: the initial model (an identical fit), forecast origins, training-window rule (last W = 750
labelled origins in \(\mathcal{L}_s\)), feedback delay D, budget configuration, admission control, seed, and the
decision vocabulary (WAIT / RETRAIN / REJECT with reason codes). Baselines **deploy every successfully fitted
candidate** (no acceptance test). All of them need at least one newly revealed label before a fit (new data must
exist).

| ID | Policy | Request rule at origin s (model k deployed since \(s_k\)) | Parameters (tuning grid on validation only) |
|---|---|---|---|
| P0 | **No retraining** | never | none (reference) |
| P1 | **Periodic** | \(s - s_k \ge P\) | default *budget-matched* P: 126 / 63 / 21 for strict / moderate / relaxed; sensitivity grid P ∈ {21, 42, 63, 126, 252} |
| P2 | **Error threshold** | \(n^{\text{new}}\ge 2n_e\) and \(\text{MAE}(\text{last } n_e) > (1+\tau_e)\cdot \text{MAE}_{\text{ref},k}\), where \(\text{MAE}_{\text{ref},k}\) = MAE of model k's **first** \(n_e\) revealed residuals (burn-in reference) | \(\tau_e\in\{0.1,0.2,0.3,0.5,0.75,1.0\}\) × \(n_e\in\{20,40,60\}\) = 18 |
| P3 | **Drift detector** | One River detector fed the raw \(|e_t|\) of model k's revealed residuals; request on `drift_detected`; detector reset after each deployment. **Detector chosen on validation (P-31):** `river.drift.ADWIN` or `river.drift.PageHinkley(mode="up")` | combined grid = 18: ADWIN delta ∈ {0.002, 0.01, 0.05} × grace_period ∈ {10, 30, 60} (9), plus PH threshold ∈ {10, 25, 50} × delta ∈ {0.001, 0.005, 0.01} (9) |
| P4 | **BAAP-v1 (proposed)** | ADAPTATION_POLICY_DESIGN §5 | 18 configs (τ0 × κ × δ_acc) |

Notes:
* P2 and P3 use **raw** errors. That is the conventional practice and the contrast hypothesis H4 needs. P4 uses a
  volatility-normalised signal. Ablation A4 gives P4 a raw signal, isolating this one difference.
* **Resolution of the "sixth policy" discrepancy.** The Phase 0 draft listed **P3a (ADWIN)** and **P3b (Page–Hinkley)**
  as two separate baselines. That made six rows, although both are instances of strategy 4 (drift-detector
  retraining). The sixth row was therefore a *second variant of an existing baseline*: not an independent strategy,
  not a BAAP-v1 variant and not an ablation. It is removed from the core.
  **Decision (P-31, APPROVED as A-23):** strategy 4 is a single baseline whose detector and parameters are selected on
  the **validation** stream from the combined 18-configuration grid, by the same criterion as every other policy
  (§6). ADWIN wins ties, because it is the detector cited in the original proposal. This keeps five core policies
  and matches the 18-configuration tuning effort of P2 and P4. P1's parameter is fixed by the budget, by design.
* Difference from BAAP-v1's internal detector: BAAP-v1 runs Page–Hinkley on **volatility-standardised** residuals
  and uses the alarm only to lower its evidence threshold. P3 runs a detector on **raw** absolute residuals and
  retrains on every alarm. The baseline is the conventional practice; BAAP-v1 is the proposed alternative.
* Optional, **not proposed for the core:** reporting the non-selected detector as a supplementary sensitivity
  result. Only if the user approves it.
* A request that the budget manager blocks is logged as REJECT (`R_BUDGET_*`) for **every** policy.

### 1.1 P1 and P2 as approved and implemented (M3e, 2026-12-27; A-89, A-90)

**P1, periodic.** Request at session s if `s − s_k ≥ P`, with P = 63.
* The unit is sessions of the stage. Sessions without a forecast count; calendar days and labelled origins do not matter.
* `s_k` is the session in which the current model was deployed. For the initial model it is the first session of the stage.
  This settles the wording "deployed since" above for P1; the definition of `s_k` for BAAP-v1 (ADAPTATION_POLICY_DESIGN §2)
  is not changed.
* Only a successful deployment restarts the clock. After a failed fit or a refused request P1 asks again at the next session.

**P2, error threshold.** Request if the current model has at least 2 n_e = 80 revealed errors and
`MAE(latest 40) > (1 + 0.3) · MAE(first 40)`, with n_e = 40 and τ_e = 0.3.
* The comparison is strict: equality does not trigger. Nothing is rounded; both averages use `math.fsum`.
* Errors are absolute errors on explicit total log returns (A-20), in release order. All feedback of a session is taken in
  before the rule is evaluated once.
* Only errors of the current model count. Late feedback of an earlier model and missing labels are ignored.
* A deployment starts an empty history, so the new model needs its own 80 errors. After a failed fit the history stays, and
  P2 asks again at the next session while the condition holds.

**Both.** Reason codes are those of A-52: `W_PERIOD_NOT_ELAPSED` and `T_PERIODIC` (P1); `W_INSUFFICIENT_FEEDBACK`,
`W_NO_EVIDENCE` and `T_ERROR_THRESHOLD` (P2); `W_NO_NEW_LABELS`, `R_FIT_FAILED`, `R_BUDGET_COUNT_EXHAUSTED` and
`R_BUDGET_TIME_INSUFFICIENT` (both). The condition "at least one newly revealed label" above is applied as A-52 states it:
the training window must contain a labelled row newer than the current model's window. The runner checks this before
admission. A candidate is fitted on the latest W = 750 released labelled origins. The steps after a request are in
SOFTWARE_ARCHITECTURE §5.

P, n_e and τ_e remain preliminary pilot settings (A-50, A-53), not selected final values. The tuning-grid runner belongs to
Phase 5 (A-44 amendment).

### 1.2 P3 as approved and implemented (M3f, 2026-12-27; A-92 amendment, A-93–A-96)

**One policy, two detector configurations.** P3 runs with either ADWIN or Page–Hinkley (`mode="up"`), using the preliminary
settings of `configs/policies.yaml` (A-50, A-53) unchanged. M3f does not choose between them; the selection stays in Phase 5
(A-23).

**Observations.** The detector receives the raw absolute error of the current model's revealed forecasts (ADR-019), in release
order, one update per error, and its answer is read after every update. Late feedback of an earlier model and missing labels
are ignored. Labels released by `finish()` are never policy observations (A-88).

**Alarm and request.** An alarm starts a pending request. `drift_detected` of River describes the latest update only, so the
policy itself keeps the request.
* While a request is pending, P3 asks for an update at every session. Only the successful deployment of a new model version
  clears it. A budget rejection, a failed fit or an outcome `W_NO_NEW_LABELS` does not.
* If the shared lifecycle returns WAIT, `W_NO_NEW_LABELS` (A-93 clarification), the pending alarm remains set, no budget
  admission and no candidate fit occurs, and the lifecycle checks again in a subsequent session.
* Further eligible errors are still processed. Another alarm during a pending request adds no second request.
* After a deployment the new model version starts with a fresh detector and no pending request.
* A fit that keeps failing is attempted and charged again at every session, as for P1 and P2 (A-90).

**Reason codes** (A-52, unchanged): `W_NO_ALARM` without a pending request, also while the detector is still too short of
observations to alarm; `T_DRIFT_ALARM`; `W_NO_NEW_LABELS`, `R_FIT_FAILED`, `R_BUDGET_COUNT_EXHAUSTED` and
`R_BUDGET_TIME_INSUFFICIENT` from the shared lifecycle. A correct P3 cannot reach `W_NO_NEW_LABELS`, because its alarm needs an
error newer than the current model's training window. The check stays as a guard of the shared lifecycle.

**Limitations (A-95).** ADWIN is an empirical heuristic on this signal. Its formal guarantees assume independent observations
and a known bounded input interval; neither has been established for the project's forecast errors, so no guarantee is
claimed. ADWIN may alarm when the error rises or falls, Page–Hinkley with `mode="up"` when it rises. P3 with ADWIN can
therefore ask for an update after an improvement.

**Evidence so far (M3f acceptance, TESTING).** None of the 32 real INFY runs had a successful deployment. They verified behaviour
and reproducibility; the update path was exercised with invented errors only. The detector settings remain preliminary pilot
settings, and no accuracy was evaluated.

## 2. Delayed-feedback mechanics (Workstream I) [D-08 APPROVED A-37; implemented in Phase 2: `feedback/tracker.py`]

**Prediction store** (one row per stream × origin; append-only):
`stream_id, origin_idx, origin_date, target_date, model_version, features_ref (logical reference to the feature row),
y_hat, reveal_idx = origin_idx + 1 + D, y_true (NULL until revealed), revealed_at_idx, error (NULL until revealed),
label_status ∈ {pending, revealed, unavailable}`.

*Feature reference and feature hash (corrected 2026-12-24, A-83):* `features_ref` is the logical reference
`core18_v1@<origin_idx>`; together with `stream_id` it identifies the feature row. The separate column
`features_sha256` is the SHA-256 of that row's 18 exact float64 values in `FEATURES` order. It is provenance only: a
difference is reported and never decides whether two tables are equivalent.

*Persisted table (2026-12-24, A-84):* the store of a finished run is the `predictions` table, schema version 1
(DATA_SCHEMA §9.10). Besides the fields above it holds `prediction_id`, `target_idx`, `partition`, `delay`,
`config_ref`, `unavailable_reason` and `features_sha256`. It is written after `finish()`, so no row is `pending`.

**Pending-feedback queue:** a FIFO ordered by `reveal_idx`. At each origin s, `release(s)` pops every entry with
`reveal_idx ≤ s` and attaches `y_true` from the label source. Only released entries are visible to policies, drift
monitors and the trainer. The tracker exposes **no** API that returns unreleased labels. A leakage test asserts that
every training row satisfies \(t+1+D \le s\).

**Missing or unavailable labels:** if \(r_{i,t+1}\) is undefined (missing session, DATASET_FEASIBILITY R4/R5), the
entry is released at its reveal time with `label_status = unavailable`. It counts toward neither n_new nor error
windows, and the forecast is excluded from the metric sets of **every** policy. Because the data layer decides
exclusions once per stream, all policies evaluate on the same origins.

**Effect on monitoring:** at origin s, error windows lag the present by \(1+D\) sessions. With D = 20, a drift at
\(n_0\) cannot appear in any error signal before \(n_0+21\). Periodic retraining is not delayed by D, but it trains on
labels that end \(1+D\) sessions before the decision.

**Settings (D-08, APPROVED A-37):** D ∈ {**0** (control, natural latency), **1**, **5** (one trading week), **20**
(≈ one trading month)}. Main comparisons use D = 0 and D = 5. The full sweep supports RQ2. Timing: the target of
origin t is revealed at the completion of session t+1+D; a model never sees a target before its session has
occurred. Implementation notes: forecasts are recorded only at their own origin; a forecast is made at every origin whose 18
features are available, without regard to whether its target will exist (A-51); missing labels are released as
`unavailable`; same-session releases are ordered by (reveal_idx, origin_idx, stream_id, prediction_id).

## 3. Common evaluation set and metrics

**Evaluation set** for a stream: test origins whose features are all defined and whose target is defined. It is
identical across policies, families, D and profiles for that stream.

*Validation stage (2026-12-24, A-80):* the last validation origin is forecast, but its target belongs to the final-test
period. Its label is withheld (`unavailable`, reason `WITHHELD_FINAL_TEST`), so the origin is not in the validation
evaluation set. This holds for every policy, family, D and profile.

**Primary metrics** (spec §9.1–9.2, and Phase 0 instruction):

| Metric | Definition |
|---|---|
| MAE | \(\frac1n\sum|y_t-\hat y_t|\) over the evaluation set |
| RMSE | \(\sqrt{\frac1n\sum(y_t-\hat y_t)^2}\) |
| Deployed updates | number of RETRAIN decisions (N) |
| Retraining operations attempted | number of candidate fits started (all outcomes) |
| Cumulative charged retraining time | C (seconds), definition in BUDGET_MANAGER_DESIGN §2 |
| Budget compliance | two booleans: N ≤ K; C ≤ B + ε_kill; plus overshoot in seconds |

**Secondary metrics:**

| Metric | Definition | Data |
|---|---|---|
| Relative skill | MAE / MAE(zero forecast); RMSE / RMSE(zero forecast) on the same origins | all |
| Detection delay | first *request* origin at or after change point \(n_0\), minus \(n_0\) (censored at the next change point) | synthetic |
| Adaptation delay | first *deployment* at or after \(n_0\), minus \(n_0\) | synthetic |
| Post-drift excess error | \(\sum_{t=n_0}^{n_0+L_e}\big[(y_t-\hat y_t)^2-(y_t-g_{\theta(t)}(x_t))^2\big]\) with \(L_e=250\) (excess over the oracle conditional mean) | synthetic |
| False requests | requests per 1,000 origins on `none` and `volatility` scenarios | synthetic |
| Blocked / rejected | counts by reason code | all |
| Monitoring overhead | median and p99 µs per origin for policy + detector updates | all |
| End-to-end update overhead | parent wall − charged, per attempt | all |
| Directional accuracy | share of origins with \(\operatorname{sign}(\hat y)=\operatorname{sign}(y)\), excluding \(y=0\). **Reported separately, never used for ranking, never interpreted as profitability** | all |

### 3.1 Metrics in Phase 3 [APPROVED A-100, 2026-12-28; not implemented (M3i)]

Metrics are calculated from the stored files of a finished run, never from memory. Only the metrics listed here are calculated.

**Scored origins.** All rows of `predictions` with `label_status = revealed`. The set is the same for every policy, family and
delay of a stream. A fit, a deployment or a reference forecast never changes it.

**Per run.** With \(e_t = y_t - \hat y_t\) over the n scored origins, and sums by `math.fsum`:

| Name | Definition |
|---|---|
| `mae`, `rmse` | \(\frac1n\sum\lvert e_t\rvert\); \(\sqrt{\frac1n\sum e_t^2}\). Calculated in the same way for the model, the zero forecast and the training-window-mean forecast |
| `mae_vs_zero`, `rmse_vs_zero` | value of the model divided by the value of the zero forecast |
| `mae_vs_train_mean`, `rmse_vs_train_mean` | value of the model divided by the value of the training-window-mean forecast |
| Update counts | requests, attempts, completed fits, failed fits, deployments, and blocked requests by reason code. The initial fit is in none of them |
| Compute measurements | charged time in total; `pipeline_fit` and wall time of the initial fit and of all candidates; wall time of the run; median and 99th percentile of the policy time per session |
| Observation counts | sessions, forecasts, sessions without a forecast, scored origins, `MISSING_LABEL`, `WITHHELD_FINAL_TEST` |

**Relative skill** keeps the ratio of §3: below 1 the model has the smaller error, 1 is equal, above 1 it is worse. The
training-window mean belongs to the **deployed** model and therefore depends on the policy. The ratio against it is read within one
run; policies are compared through MAE, RMSE and the ratio against the zero forecast, whose reference is the same for all of them.

**Missing observations.** A forecast with an unavailable label is not scored and is counted under its reason. A session without
complete features has no forecast and is counted. Nothing is filled in, estimated or replaced by zero.

**Zero denominators and empty sets.** A ratio whose reference value is exactly 0 is `null` with the reason `zero_denominator`, also
if the model's value is 0. No small constant is added and no threshold for "nearly zero" is applied. Without a scored origin all error
metrics are `null` with the reason `no_scored_origins`. A result that is not finite is `null` with the reason `not_finite`.

**Aggregation.** First per run, then over runs. Errors of different streams are never pooled.

| Over | Rule |
|---|---|
| Stocks | unweighted mean and sample standard deviation (n − 1) of the per-stock values, for one family, policy configuration and delay; every per-stock value is reported too |
| Synthetic seeds | the same over seeds, within one scenario, family, policy configuration and delay |
| Relative skill | mean of the per-run ratios, not the ratio of means |
| Counts and times | sum and mean over the runs |
| Model families, policies, detector configurations, delays, scenarios | **never averaged**; one row each |
| Real and synthetic data | never combined |

Every aggregate states the number of runs expected and used. A `null` value is left out and counted; the standard deviation of a
single value is `null`. Runs that failed are listed. Policies are compared only on streams for which all of them finished.

**Not in Phase 3:** directional accuracy, detection and adaptation delay, post-drift excess error, false requests, confidence
intervals and tests. Budget compliance needs limits and starts in Phase 4.

## 4. Experimental design [PROPOSED; to be re-sized after Phase 3]

Factors: stream (10 stocks; NIFTY 50 is not a target in Phase 3, A-46; see §9), model family (4), policy (5: the core
P0–P4, A-18), D (4),
budget profile (3), synthetic scenario (11 core), seed (30 test seeds).

| Tier | Purpose | Factors | Runs (approx.) |
|---|---|---|---|
| T1 real main | RQ1, RQ4 | 10 stocks × 4 families × 5 policies × D{0,5} × 3 profiles | 1,200 |
| T1 synthetic main | RQ1, H1, H2, H4 | 11 scenarios × 30 seeds × 4 families × 5 policies × D{0,5} × moderate | 13,200 |
| T2 delay sweep | RQ2, H3 | {none, concept-abrupt, concept-gradual} × 30 seeds × {Ridge, RF} × 5 policies × D{0,1,5,20} × moderate; real: 10 × {Ridge, RF} × 5 × D{1,20} × moderate | 3,600 + 200 |
| T3 budget sweep | RQ3 | concept-abrupt & recurring × 30 seeds × {Ridge, RF} × 5 × D0 × {strict, relaxed} (moderate in T1) | 1,200 |
| T4 ablations | RQ5, H5 | BAAP A1–A7 × {concept-abrupt, volatility-abrupt, recurring} × 30 seeds × RF × D{0,5} × moderate; real: 10 × RF × A1–A7 × D0 × moderate | 1,260 + 70 |
| T5 sensitivity | robustness | W ∈ {500, expanding} (W = 1,000 infeasible with the 2015 start); signal R² ∈ {0.02, 0.10}; λ (cost-safety factor) ∈ {1.0, 1.5} on a reduced grid | to be sized |

**Compute estimate (rough, from the pilot):** a tree-model run on the ≈ 1,230-origin test stream does at most about
60 attempts (relaxed budget) of ≈ 0.7 s (laptop VM, RF, W = 750), so ≤ 45 s of fitting plus per-origin overhead.
Linear runs are dominated by per-origin overhead. T1 synthetic tree runs (6,600) at an assumed 10–25 s average make
roughly 18–46 single-core hours, which is still **too large** to run casually. Options, to decide after Phase 3 measures real per-run
cost: run tree families on 20 seeds, use fewer synthetic scenarios for GB, or use dedicated hardware.
**Concurrency rule:** to keep wall-clock timings valid, run at most ⌊physical cores / 2⌋ experiment processes at
once, each pinned to one thread, and record machine load at run start and end. Timing-sensitive runs (budget
sweeps) run alone.

### 4.1 Run matrix of the Phase 3 pilot [APPROVED A-50, A-53, A-101, A-102; not executed (M3j)]

Source: `configs/experiments/phase3_pilot.yaml`, unchanged. One run is one stream, one model family, one policy configuration, one delay
and one model seed.

**Policy configurations: 5.** There are four policies; P3 runs with each of its two detector configurations.

| # | Policy | Setting (preliminary, not selected) |
|---|---|---|
| 1 | P0 no retraining | none |
| 2 | P1 periodic | 63 sessions |
| 3 | P2 error threshold | τ_e = 0.3, n_e = 40 |
| 4 | P3 with ADWIN | delta = 0.002, grace_period = 30, clock = 32, max_buckets = 5, min_window_length = 5 |
| 5 | P3 with Page–Hinkley | threshold = 50, delta = 0.005, mode = "up", min_instances = 30, alpha = 0.9999 |

**Calculation**

| Part | Streams | Families | Policy configurations | Delays | Model seeds | Runs |
|---|---|---|---|---|---|---|
| Real | 10 stocks | 4 (linear, Ridge, random forest, gradient boosting) | 5 | 2 (D = 0, 5) | 1 | 10 × 4 × 5 × 2 = **400** |
| Synthetic | 3 scenarios × 5 generation seeds = 15 | 2 (Ridge, random forest) | 5 | 2 | 1 | 15 × 2 × 5 × 2 = **300** |
| Synthetic smoke check | scenario `none`, generation seed 1000 = 1 | 2 (linear, gradient boosting) | 5 | 2 | 1 | 1 × 2 × 5 × 2 = **20** |
| **Total** | | | | | | **720** |

The parts do not overlap: the smoke check uses the two families that the synthetic part leaves out. Cross-check: 144 runs per policy
configuration and 360 per delay.

* **Stocks:** ICICIBANK, INFY, RELIANCE, MARUTI, SUNPHARMA, HINDUNILVR, BHARTIARTL, TATASTEEL, LT, TITAN (A-10).
* **Scenarios:** `none`; `concept_abrupt_medium`; `volatility_abrupt_medium` (A-50).
* **Data:** validation stage only. Real 2019-01-01 to 2021-12-31; synthetic validation seeds. The final test period and the test seeds
  2000–2029 are refused.
* **Seeds:** generation seeds 1000–1004 define the synthetic streams. The model seed is 42 in every run and is reused for every fit
  of a run (A-44, A-53). The two kinds are independent. Linear and Ridge do not use the model seed.
* **Common to all runs:** W = 750, `core18_v1`, fixed hyperparameters (A-44), permissive budget. The five policy configurations of one
  stream, family and delay start from the same initial model, which is checked by its training fingerprint.
* **Reproducibility (A-49):** repeating a run in an equivalent environment gives byte-identical deterministic content; measured times
  differ. Repeats serve verification only, are stored as runs of their own and are **not** part of the 720. Which runs are
  repeated is fixed in the authorization of M3j, before any result is seen.
* **Completeness:** before execution the generated run list must have exactly 720 different entries with the partial sums above. After it, every
  entry is accounted for as completed or failed.
* **Duration:** about 1.5 to 2 hours for one pass in one process. This is an **estimate** extrapolated from the INFY runs of the M3f
  acceptance log, without storage time. The pilot measures the real cost per run, which P-24 needs.
* **Interpretation (A-101):** no setting is changed or selected because of pilot results. A P3 configuration without a deployment is
  reported as such. It then gives the forecasts of P0 in that run; that is no general equivalence and no statement about a
  detector.

## 5. Fairness controls (checked by tests and by the run manifest)

1. Same stream and evaluation set; same initial model, verified by an identical model hash across policies for a
   stream.
2. Same features, W rule, hyperparameters (frozen after validation), D, seed and budget (K, B, τ_ref shared per
   stream × family).
3. Same admission control and charged-time definition for every policy.
4. Same tuning effort: 18 configurations per adaptive policy family (P1 is budget-matched), chosen only on
   validation streams.
5. Policy comparisons are always **within** a model family. Family comparisons are reported separately.
6. Known asymmetry, documented: BAAP deploys candidates trained without the last h labels (ADAPTATION_POLICY_DESIGN
   §5). This disadvantages BAAP.

## 6. Tuning and selection protocol (pre-registered)

*Phase (2026-12-28, A-44 amendment):* the grid runner, its execution and the selection belong to Phase 5. The protocol below is
unchanged.

* Validation data: real validation stream 2019-01-01 → 2021-12-31 (all 10 stocks; D-10 approved, A-21), and synthetic
  validation seeds 1000–1019 (all core scenarios). The test period and test seeds are never touched during tuning.
* Order: (1) model hyperparameters per family on real validation under P0 (no retraining), by mean RMSE across
  stocks; (2) policy parameters per family, including P3's detector choice (P-31), under the **moderate** profile and D = 0, by mean validation RMSE across
  streams; tie-break within 0.5% by lower mean charged time. Synthetic-tuned settings are used for synthetic test
  runs, and real-tuned settings for real test runs.
* Frozen settings are written to `configs/frozen/<date>_<hash>.yaml`, and the hash is recorded in every test run.
* Any later change → a new frozen config. Earlier test runs are kept and the deviation is logged (spec §11).

## 7. Statistical analysis

* **Unit of replication:** synthetic: seed (n = 30 per cell). Real: stock (n = 10), plus within-stock time-series
  tests.
* **Descriptive:** mean ± sd and 95% percentile-bootstrap CIs (10,000 resamples over seeds or stocks) of RMSE, MAE,
  charged time and updates. Paired differences versus each baseline.
* **Paired tests (pre-registered family):** for each (family, scenario or real, D, profile) cell, compare P4 with
  each baseline using the **Wilcoxon signed-rank test** on per-seed (or per-stock) RMSE differences. Control the
  family-wise error with **Holm** correction across the comparisons in a table. Report effect sizes (median paired
  difference and matched-pairs rank-biserial).
* **H2 non-inferiority:** one-sided 95% bootstrap CI of (RMSE_P4 − RMSE_best baseline)/RMSE_best baseline, compared
  against the 1% margin. "Best baseline" is chosen on **validation**, not test.
* **Per-stock forecast comparisons (real data):** Diebold–Mariano tests on loss differentials (squared and absolute
  error), h = 1, HAC variance, Holm-corrected across stocks. This is reported as *forecast* comparison, following
  Diebold's own caveat that the DM test compares forecasts rather than models.
* With n = 10 stocks, real-data tests have low power. Non-significant results are reported as inconclusive, not as
  "no difference".

## 8. Result logging and experiment schema [formats APPROVED A-47, reproducibility A-49, run storage A-99]

**Formats (A-47):** Parquet for structured run tables, JSON for manifests, configurations and metrics, CSV for
`results/index.csv` and aggregate exports. The Parquet writer passed the byte-determinism test, so run tables use Parquet with
Zstandard level 3 (`zstd3`, A-98) and there is no CSV fallback. **Reproducibility (A-49):** deterministic run
outputs are byte-identical on one platform for equivalent inputs and environment; across platforms discrete outcomes
match exactly and numbers agree within the A-40 tolerances; timestamps, run IDs, environment provenance and measured
timings are recorded but excluded from byte-identity checks; differences are reported, never tuned away. Phase 3
metadata also records scikit-learn, River, pyarrow, joblib and threadpoolctl versions and the thread settings.

**CPU hardware (2026-12-24, clarification of A-49):** the same CPU hardware and an equivalent computational environment
require byte-identical deterministic output. Different CPU hardware counts as a different computational environment.
Across different computational environments, discrete outcomes are compared exactly (A-49) and numerical results with the
unchanged A-40 rule, `|x−y| ≤ max(1e-15, 1e-12·max(|x|,|y|))`. A CPU model label alone does not establish that two
environments are equivalent, so CPU identity, operating system, NumPy and SciPy versions, BLAS implementation and thread
configuration are recorded as environment evidence. Agreement under this rule is numerical reproducibility only; it is
not evidence of forecast accuracy or of one model being better than another.

**Numerical environment (A-40, 2026-12-20):** every experiment run records `numerical_environment()` from
`budget_adaptation.synthetic.reproducibility` (OS, OS release and version, platform, machine, byte order, Python
version, implementation and compiler, NumPy, SciPy, pandas, pydantic, PyYAML versions, NumPy's BLAS) in its run
metadata, next to the stream ids and their `config_sha256`. Results from different platforms are compared under the
A-40 tolerances, not by bytes.

**Run ID:** `YYYYMMDDTHHMMSSZ_<stream>_<family>_<policy>_D<d>_<profile>_s<seed>_<8-char config hash>`. Results go to
`results/<run_id>/`, which is write-once: the run aborts if the directory exists. Purpose and exact schema of every file:
**DATA_SCHEMA §9.13** (A-99). The table below is the overview.

| File | Content |
|---|---|
| `manifest.json` | run_id, timestamps, git commit and dirty flag, frozen-config hash and full config snapshot, data manifest hash (source, retrieval timestamp, coverage), stream_id, seed, family + hyperparameters, policy + parameters, D, profile, K, B, m, τ_ref, environment (OS, CPU, cores, Python, package versions, thread env), concurrency at start and end |
| `config.json` | the resolved configuration of this run, including the P3 descriptor |
| `predictions.parquet` | the prediction store (§2) plus reference forecasts (zero, train-mean) |
| `decisions.parquet` | one row per origin: decision, reason code, supporting values (ADAPTATION_POLICY_DESIGN §4), monitoring overhead in µs |
| `budget_events.parquet` | audit log (BUDGET_MANAGER_DESIGN §8) |
| `models.parquet` | version, deployed_at, training-window start/end, hash; the fit time is in `timings.parquet` (A-99) |
| `timings.parquet` | measured times of every fit and of the run |
| `metrics.json` | the metrics of §3.1; a compliance block from Phase 4 on |
| `ground_truth_ref.json` | synthetic only: generator config hash and change points |
| `events.parquet` | derived by the engine from decisions and budget events: drift alarms (`kind = detected`), triggers, fit attempts, deployments, rejections, blocks. One row per event, for timelines |

*Reference forecasts (2026-12-24, A-85):* `predictions` schema version 1 does not contain them. They stay required
(A-45) and are added with schema version 2 in M3g (formerly "M4", A-97). *Implemented 2026-12-29 (`e52a206`):* a run returns
version 2 in memory; the file is written since M3h.

*Decision log (2026-12-25, A-88):* `decisions` schema version 1 (DATA_SCHEMA §9.11) has one row per session of the stage,
also for sessions without a forecast. It holds the decision, the reason code, the model version before and after, the
number of labels released at that session and the measured policy time. It does not hold supporting values yet; P0 has
none.

*Decision log, version 2 (2026-12-27, A-92):* P1 and P2 use schema version 2 (DATA_SCHEMA §9.12): version 1 plus the
supporting values of the decision. P0 keeps version 1. P3 uses version 2 with `n_errors` (A-92 amendment, M3f).

*Implementation status (2026-12-27, after M3f):* the runner returns both tables, the deployed models, the budget state and
the budget events in memory. No run ID, run directory or file of the table above is produced yet.

*Implementation status (2026-12-30, after M3h, `31f1177`):* `run_and_store` (`experiments/storage.py`) writes every file of the table above
except `metrics.json` (M3i). `results/index.csv` is rebuilt from the manifests. Aggregates and figures do not exist yet.

Experiment-level outputs, all written by the engine (`reporting` module; spec §10.4):

| Path | Content |
|---|---|
| `results/index.csv` | file-based run registry; columns in DATA_SCHEMA §9.13.12 |
| `results/aggregates/<experiment_id>/model_comparison.csv` | metrics by model family × stream (× data_kind) |
| `results/aggregates/<experiment_id>/policy_comparison.csv` | metrics and costs by policy × family × D × profile × data_kind (means, sd, bootstrap CIs) |
| `results/aggregates/<experiment_id>/statistical_tests.csv` | paired tests, effect sizes, Holm-adjusted p-values |
| `artifacts/figures/<experiment_id>/` | static figures for every dashboard view and for the report |

Aggregated tables and figures are regenerated **only** from these files by scripts in `scripts/` (spec §9.4, §11).
A schema version field and a regression test protect this structure (spec §12.1). The Phase 7 dashboard reads
these files and nothing else.

## 9. Open protocol decisions (also in DECISION_LOG)

* (Decided for Phase 3, A-46: NIFTY 50 is **not** a target in Phase 3 and stays a market-context feature; the
  proposal below is kept for a possible later decision.) NIFTY 50 as an 11th forecast target: the spec's Phase 5 mentions evaluating "the NIFTY benchmark where
  available". Proposed: yes, as a separately reported stream with a reduced feature set (no volume features, market
  features dropped because they would duplicate the target's own lags). It stays a market-context feature for the
  10 stocks either way.
* Sizing of T1 synthetic (seeds × families) after Phase 3 per-run cost measurement (P-24).
* ~~Detector instantiation of strategy 4 (P-31)~~: approved (A-23).
