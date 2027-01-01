# Experimental Protocol (Phase 0, Workstream J; also covers Workstream I mechanics)

**Status:** Phase 0 proposal **[PROPOSED]**, built on confirmed requirements (spec §5–§6, §9, §11). The five-strategy
core comparison is **APPROVED** (DECISION_LOG A-18). The detector instantiation is **APPROVED** (A-23). Periods follow
the approved 2015+ range (A-12) and the approved D-10 partitions (A-21). Phase 3 metrics (§3.1), the pilot run matrix (§4.1) and run storage (§8) are **APPROVED**
(A-99, A-100, A-102; 2026-12-28). Run storage (M3h), metrics (M3i) and the pilot (M3j) are implemented; the pilot was carried out on 2026-12-31.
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
| Budget compliance | two booleans: N ≤ K; C ≤ B + ε_kill; plus overshoot in seconds. *2027-01-01 (A-108): the second one is C ≤ B, without an allowance; the overrun is reported next to it* |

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

### 3.1 Metrics in Phase 3 [APPROVED A-100, 2026-12-28; implemented (M3i, `05bfcd8`)]

*Clarified 2026-12-30: exact rules, and the points in which they go further than this section, are in §3.2. The text below is unchanged.*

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

### 3.2 Clarification of §3.1 [APPROVED, A-100 clarification, 2026-12-30; implemented (M3i, `05bfcd8`)]

§3.1 stays as it was approved. This section makes it exact. Where both speak about the same point, this section applies. The points in
which it goes further than §3.1 or changes it are:

| §3.1 | Now |
|---|---|
| "stored files of a finished run" | the stored tables of the run while its folder is still temporary, through the extension point (A-99 clarification of 2026-12-30). Comparison tables use finished runs only |
| "blocked requests by reason code" | exactly the three codes of §3.2.1; a failed fit is not a blocked request |
| "median and 99th percentile" | exact formula in §3.2.3 |
| "every per-stock value is reported too"; "runs that failed are listed" | in `run_metrics.csv` (DATA_SCHEMA §9.13.13) |
| "a `null` value is left out and counted" | left out for **all** policies of the comparison (§3.2.7) |
| "policies are compared only on streams for which all of them finished" | cohort with counts of used, failed and excluded runs (§3.2.7) |
| counts and times: "sum and mean over the runs" | the two policy times have a mean only, and its name says that it is a mean of per-run values |

#### 3.2.1 Sessions, requests and attempts

**There is no `request_id` or `session_id` in the stored tables, and M3i adds none.**

| Term | Identity | Meaning |
|---|---|---|
| Session | `origin_idx` within a run | one row of `decisions` |
| Request | (run, `origin_idx`) | the policy asked for an update **at that session** |
| Attempt | (run, `origin_idx`) | a candidate fit was started at that session |

**Can a request stay open across sessions?** The policy's wish can; the counted unit cannot. Each session is asked and counted anew.

| Policy | After a session without a deployment |
|---|---|
| P1 | asks again at every session, because the period stays elapsed |
| P2 | asks again only if its error rule still holds at the next session |
| P3 | asks again at every session until a new model is deployed (A-93) |

So `n_requests` counts **sessions with a request**, not separate alarms or episodes. Example, P3: alarm at session 10 without new
labels; failed fit at 11; deployment at 12. That gives 3 requests, 1 blocked, 2 attempts, 1 failed, 1 completed and 1 deployment.

**Multiple attempts.** At most one attempt per session, because the runner calls `decide` once and `update_model` at most once per
session, and neither has a retry loop. Further attempts happen at later sessions, each with its own request.

**Why requests = attempts + blocked always holds.**

A request ends in exactly one of these ways (`updates.py`, `update_model`):

| Outcome | `decision` | `reason_code` | `fit_attempted` | Counted as |
|---|---|---|---|---|
| No label newer than the model's window | WAIT | `W_NO_NEW_LABELS` | false | blocked |
| Count budget refuses | REJECT | `R_BUDGET_COUNT_EXHAUSTED` | false | blocked |
| Time budget refuses | REJECT | `R_BUDGET_TIME_INSUFFICIENT` | false | blocked |
| Candidate fit fails | REJECT | `R_FIT_FAILED` | true | attempt, failed |
| Fit succeeds and is deployed | RETRAIN | `T_PERIODIC`, `T_ERROR_THRESHOLD`, `T_DRIFT_ALARM` | true | attempt, completed, deployed |
| Anything else | | | | the run stops with an error and has no metrics |

The outcomes exclude each other and cover every case, so the identity holds **row by row**, not only in total. The other five approved
codes (`W_NO_RETRAINING_POLICY`, `W_PERIOD_NOT_ELAPSED`, `W_INSUFFICIENT_FEEDBACK`, `W_NO_EVIDENCE`, `W_NO_ALARM`) are no request.

**How it is checked on stored data**
1. Every row of `decisions` is looked up in a complete table of the 12 approved codes. An unknown code, a wrong decision for a code, or
   a wrong `fit_attempted` raises `MetricsError`.
2. The result is compared with **independent** records, session by session: the `UPDATE_REQUEST` rows of `events`, and the candidate
   `ADMISSION_GRANTED`, `FIT_STARTED` and `FIT_COMPLETED` or `FIT_FAILED` rows of `budget_events`.

#### 3.2.2 Source of every value

**`budget_events`: these five types are all that exist**

| Event | `fit_kind` | Result |
|---|---|---|
| `FIT_STARTED` | initial | none; must exist once and be first |
| | candidate | `n_attempts` |
| `FIT_COMPLETED` | initial | none; must exist once and be second |
| | candidate | `n_completed` |
| `FIT_FAILED` | initial | not possible in a completed run: error |
| | candidate | `n_failed` |
| `ADMISSION_GRANTED` | null | no metric; must match the attempts |
| `DEPLOYMENT_REGISTERED` | null | `n_deployed` |
| any other name | | `MetricsError` |

There is no event for a refused admission. Refusals are therefore counted from `decisions`.

**All other sources**

| Source | Result |
|---|---|
| `decisions`, number of rows | `n_sessions` |
| `decisions.forecast_made` = false | `n_sessions_without_forecast` |
| `decisions.decision`, `reason_code`, `fit_attempted` | `n_requests`, `n_blocked` (§3.2.1) |
| `decisions.policy_us` | `policy_us_median`, `policy_us_p99` |
| `predictions`, number of rows | `n_forecasts` |
| `predictions.label_status` = `revealed` | `n_scored` |
| `predictions.unavailable_reason` = `MISSING_LABEL`; `WITHHELD_FINAL_TEST` | `n_missing_label`; `n_withheld` |
| `predictions.y_true`, `y_hat`, `y_hat_zero`, `y_hat_train_mean` | all of `errors` and `relative` |
| `predictions.error` | check only: must equal `y_true - y_hat` exactly |
| `budget_events.charged_after_s` of the last event | `charged_s` |
| `timings` `initial_fit`: `pipeline_fit_s`; `wall_s` | `initial_pipeline_fit_s`; `initial_wall_s` |
| `timings` `candidate_fit`: `pipeline_fit_s`; `wall_s`, completed and failed | `candidate_pipeline_fit_s`; `candidate_wall_s` |
| `timings` `run_stream`: `wall_s` | `run_wall_s` |
| `events` `UPDATE_REQUEST` | check of `n_requests` |
| `events` `DRIFT_ALARM` | **no metric**: §3.1 has none, so alarms are not counted |
| `models` | no metric; used for matching (§3.2.4) |
| `est_cost_s`, `deadline_s`, `deadline_unlimited`, `since_first_event_s` | not used |

Further checks: `n_sessions = n_forecasts + n_sessions_without_forecast`; `n_forecasts = n_scored + n_missing_label + n_withheld`;
`n_attempts = n_completed + n_failed`; `n_completed = n_deployed` = number of rows of `models` minus 1.

#### 3.2.3 Formulas

**Errors.** Scored origins are the rows with `label_status = revealed`; n is their number. For each forecast f (`model`: `y_hat`;
`zero`: `y_hat_zero`; `train_mean`: `y_hat_train_mean`), e = y_true - f as a 64-bit float:

* `mae[f]` = fsum(|e|) / n
* `rmse[f]` = sqrt(fsum(e * e) / n)

**The four relative metrics.**

| Metric | Numerator | Denominator |
|---|---|---|
| `mae_vs_zero` | `errors.mae.model` | `errors.mae.zero` |
| `rmse_vs_zero` | `errors.rmse.model` | `errors.rmse.zero` |
| `mae_vs_train_mean` | `errors.mae.model` | `errors.mae.train_mean` |
| `rmse_vs_train_mean` | `errors.rmse.model` | `errors.rmse.train_mean` |

Numerator and denominator use the same scored origins of the same run, unrounded. Below 1: the model has the smaller error. The
training mean belongs to the deployed model and so depends on the policy; what follows from this is in §3.2.8.

**Null rules, first match counts**

| Reason | When |
|---|---|
| `no_scored_origins` | n = 0: all `errors` and `relative` |
| `not_finite` | the result is not finite, or a value it needs is `null` for this reason |
| `zero_denominator` | the denominator is exactly 0, also if the numerator is 0 |

**Median and 99th percentile.** Sort the n values: x[0] <= ... <= x[n-1]. For q = 50 or 99, in whole numbers:

    a = q * (n - 1);  k = a // 100;  r = a % 100
    result = x[k]                                   if r = 0
    result = x[k] + (r / 100) * (x[k+1] - x[k])     otherwise

* n = 1: the only value, for both. n = 2: the median is the midpoint; p99 is x[0] + 0.99 * (x[1] - x[0]).
* Empty input: `MetricsError`. It cannot occur in a valid run, which has at least one session; it is never turned into 0 or `null`.
* This is NumPy's default method (`linear`). The tests compare with NumPy to 1e-12 relative, because NumPy may round the last bit
  differently.
* The calculation uses only the standard library. NumPy is already a dependency of the project, and the reader of stored runs returns
  NumPy arrays, which are converted to plain lists first. No dependency is added.

**Times and the charged total.** *Order:* `event_idx` must be 0, 1, 2, ... in file order. This is the order in which the budget manager
logged the events; clock readings are not used for ordering.

*Reconciliation:* Start with c = 0.0 and d = 0. For each event in order: if it is a finished or failed candidate fit, c = c +
`charged_s`; if it is `DEPLOYMENT_REGISTERED`, d = d + 1. After **every** event, `charged_after_s == c` and `n_deployed_after == d`
must hold.

The comparison is exact, with no tolerance. The budget manager makes the same additions in the same order on 64-bit floats, and Parquet
stores them without loss. `charged_s` of each fit must also equal its row in `timings`, and must be 0.0 for the initial fit.

| Case | Result |
|---|---|
| Candidate fits exist | `charged_s` = `charged_after_s` of the last event |
| No candidate fit | `charged_s`, `candidate_pipeline_fit_s` and `candidate_wall_s` are exactly 0.0, not `null` |
| No event at all, or no completed initial fit | `MetricsError`: a completed run always has at least the two initial events |

`candidate_pipeline_fit_s` and `candidate_wall_s` are added in the same event order. In Phase 3 the first therefore equals `charged_s`
exactly, which is one more check.

#### 3.2.4 Which runs may stand together in a table

**Expected matrix.** The code that builds the tables receives an `ExpectedMatrix`, made **before** the runs from the approved
configuration. For the pilot it belongs to M3j.

| Level | Fields |
|---|---|
| Matrix | `schema_version`, `experiment_id`, `commit`, `package_version` |
| Per run | the 10 key fields of the run manifest; `config_sha256`; `config_ref`; the complete expected `data` block |

`config_sha256` covers the whole `config.json`: stage, stream, feature set, family, all model parameters, seed, window, delay, all
policy and detector parameters, budget profile and limits. One changed parameter therefore makes a run unexpected.

**Refused, naming the run:** an expected run is missing; a run of this `experiment_id` is not in the matrix; two runs have the same
key; hash, reference, data block or commit differ from the matrix; the working tree was changed (`dirty`); a completed run has no
`metrics.json` or it fails `verify_metrics`. A run repeated for verification uses its own `experiment_id`.

**Matching levels**

| Level | Must be equal | Fields |
|---|---|---|
| **1. All runs** | everywhere | `experiment_id`; stage `validation`; feature set; window; budget profile and limits; commit, clean tree, package version; manifest and table schema versions; load 1/1 with `exclusive_lock`; environment (§3.2.5). Real data also: build ID and SHA-256 of `features.csv` and `partitions.json` |
| **2. One stream** | over all its families, policies and delays | `source_sha256`; first and last session and date (the split); the scored set: origins, label states and `y_true`; MAE and RMSE of the zero forecast |
| **3. One model setting** | all runs of a family; all runs of a policy and detector | family: all parameters and the model seed. Policy: all parameters and `config_ref` |
| **4. One start** | stream and delay, over all families and policies | initial training window: first and last origin, number of rows, training mean. Within one family also the training fingerprint |

The initial window depends on the delay, because labels arrive later. The fingerprint contains the family, so it can only be compared
within one.

**What may vary**

| Table | Free dimension | Controlled in each comparison |
|---|---|---|
| `model_comparison.csv` | **family** with its approved parameters | stream (with scenario and generation seed), delay, policy P0, profile, model seed, window; levels 1, 2 and 4 |
| `policy_comparison.csv` | **policy-detector configuration:** policy, detector and all their approved parameters together | data kind, scenario, family with parameters, delay, profile, model seed, window, the same set of streams; levels 1 to 4 |

#### 3.2.5 Environment of the experiment

**Two sources, because the accepted run manifest does not change**
* **Per run,** already in every run manifest (`environment`, DATA_SCHEMA §9.13.8).
* **Experiment records (new).** The script that carries out the experiment writes one at the **beginning and end of every session**,
  that is, of every process that carries out runs. They hold what the run manifest does not record.

The items of a record are in DATA_SCHEMA §9.13.15.

Each record is a write-once file, `aggregates/<experiment_id>/records/<number>_<start or end>.json`. Only the standard library is used
to read the Windows items. Off Windows they are recorded as `not_applicable`.

**Every run is covered without relying on clocks.** A run belongs to the interval between the last record that does not list it and the
first one that does. The first record must list none of the runs, and one record must list all of them. If a session is interrupted and
has no `end` record, the next `start` record closes the gap. Records written after all runs exist are ignored.

| Item | A difference is |
|---|---|
| Operating system, release, version with build | **material** |
| **Revision (UBR): any change, during a session or between sessions, also if `ucrtbase.dll` is identical** | **material** |
| `ucrtbase.dll` | **material** |
| Python version, implementation, compiler; machine type; byte order | **material** |
| All ten recorded packages, among them NumPy, SciPy, scikit-learn, River, pandas, PyArrow | **material** |
| NumPy's BLAS library: name and version | **material** |
| Loaded thread pools: version and thread count of a library present in both runs. This is the state outside fitting; every fit is limited to one thread by the accepted model code | **material** |
| Thread environment variables | **material** |
| CPU model; number of logical cores | **material** (A-49 clarification) |
| **Power plan, power mode, AC or battery, battery saver** | recorded; a change does not refuse the tables but sets `timing_conditions_changed` in the table manifest and lists the records concerned |
| Charge in percent | recorded only |
| Windows edition and display version, if version and revision are equal | not material |
| PyArrow's own thread counts; a thread pool that only one run lists | not material |
| `platform` text, `model_source` | not compared: derived from other items |
| Time, run ID, folder path | irrelevant |

**Rules**
1. A material difference between any two runs or records refuses the **whole** table set, because `policy_comparison.csv` contains
   times. The message names the runs or records and the item. For a changed revision the reason is stated as "timing and runtime not
   comparable"; it does not claim that forecasts differ.
2. A material item that cannot be read counts as a difference, never as equal.
3. Finished runs are not affected and stay valid as single runs. Only the comparison is refused.

**Limitation: background load is not controlled.** Other programs, virus scans, indexing, updates in the background, temperature and
processor frequency can change fit times, wall times and policy times. The lock excludes only a second experiment process in the same
results folder. Power is recorded only at the beginning and end of a session, so a change in between that is reversed is not seen.
Times are therefore descriptive measurements under recorded, not controlled, conditions; small differences between policies must not be
interpreted. MAE, RMSE, ratios and counts do not depend on load, because the budget of Phase 3 is unlimited. The Phase 3 report repeats
this limitation.

**Practical consequence:** pause Windows updates before the pilot, and run it on AC power with a fixed power plan.

#### 3.2.6 Aggregation

**Grouping keys**

| Table | One row per | Real | Synthetic |
|---|---|---|---|
| `run_metrics.csv` | expected run | stream = stock; scenario and generation seed empty | stream, scenario and generation seed filled |
| `model_comparison.csv` | data kind, stream, scenario, generation seed, family, delay, profile, model seed, window; P0 only | one row per stock | one row per scenario **and** seed |
| `policy_comparison.csv` | data kind, scenario, family, policy, detector, delay, profile, model seed, window | averaged over **stocks** | averaged over **generation seeds** within one scenario |

Only one dimension is ever averaged: the stream. Everything else is a key, so a mean over data kinds, scenarios, families, policies,
detectors, delays, windows or model seeds cannot arise. No row has the value "all".

**Structure of the approved data**

| | Real data | Synthetic data |
|---|---|---|
| Stream | one per stock, for example `real_INFY` | one per scenario **and** generation seed |
| Streams per stock | exactly 1 | there are no stocks |
| Generation seeds per stream | none | exactly 1; five seeds are five streams |
| `model_seed` | one fixed value, 42 | one fixed value, 42 |
| Runs per stream and policy configuration | exactly 1 | exactly 1 |

Aggregation therefore has **two levels**:

1. **Run:** every scored origin has the same weight. Result: one value x per metric.
2. **Streams,** within one row of `policy_comparison.csv`: with the m streams of the cohort,
   mean = fsum(x) / m and sd = sqrt(fsum((x - mean)^2) / (m - 1)).
   For real data the streams are the stocks; for synthetic data they are the seeds of **one** scenario.

| Question | Answer |
|---|---|
| Are seeds averaged within streams? | No. A synthetic stream has one generation seed. Seeds are averaged **over** streams, within one scenario. |
| Are streams averaged within stocks? | There is nothing to average: a stock has one stream. |
| How do stocks get equal weight? | Each stock gives exactly one value to the mean, whatever its number of origins, updates or fit seconds. |
| How is `model_seed` handled? | It is a key column of every table, never an average. Phase 3 has the single value 42 (A-53); a second value in one matrix is refused. If a later approved protocol uses several, they would give **separate rows**. An average over them would need its own decision. |

For m = 1 the sd is empty; for m = 0 mean and sd are empty. Relative metrics are means of the per-run ratios. There is no further
level: no mean over scenarios, families, policies, delays or data kinds.

**Worked example.** All numbers are invented; they are not results.

**Real, two stocks,** one family, one delay, `mae_vs_zero`:

| | Stock 1 (718 origins) | Stock 2 (650 origins) | mean | sd | n |
|---|---|---|---|---|---|
| P0 | 0.99 | 1.03 | (0.99 + 1.03) / 2 = **1.010** | 0.0283 | 2 |
| P1 | 0.97 | 1.07 | (0.97 + 1.07) / 2 = **1.020** | 0.0707 | 2 |

The different numbers of origins have no influence: each stock counts one half.

**Synthetic, one scenario, five intended seeds.** The P1 run of seed 1003 failed. `mae_vs_zero`:

| | 1000 | 1001 | 1002 | 1003 | 1004 | mean | sd | n |
|---|---|---|---|---|---|---|---|---|
| P0 | 0.98 | 1.02 | 1.00 | *(0.90)* | 1.04 | **1.010** | 0.0258 | 4 |
| P1 | 0.96 | 1.00 | 1.02 | failed | 1.02 | **1.000** | 0.0283 | 4 |

* P0: expected 5, used 4, failed 0, excluded 1. P1: expected 5, used 4, failed 1, excluded 0.
* Why this matters: with all five of its seeds P0 would show 0.988 and look better than P1. On the seeds both completed, the order is
  reversed.
* If the run of seed 1003 were **absent** instead of stored as failed, no table would be built.

**One undefined metric.** For P1 and seed 1001, `rmse_vs_zero` is `null`, for example with the reason `not_finite`. Seed 1001 is then
left out of **this metric** for both policies: `rmse_vs_zero_n` = 3 (seeds 1000, 1002, 1004) in both rows. `mae_vs_zero_n` stays 4, and
the `n_runs_...` columns do not change.

**A stock without a valid value.** A stock has one stream. If its value is undefined for one configuration, the stock leaves that metric
for all configurations; it is not replaced by 0. The common number is reported in `<metric>_n`, next to `n_runs_expected`. If no stream
remains, mean and sd are empty and `<metric>_n` is 0. Metrics with different `<metric>_n` must not be set against each other without
saying so.

**Not part of the protocol:** several streams per stock, several generation seeds per stream, or several model seeds. Such data are
refused.

#### 3.2.7 Cohorts

A **comparison block** is one data kind, scenario, family, delay, profile, model seed and window. Its cohort is the set of streams for
which **every** expected policy configuration completed. Only these enter means, standard deviations, counts and times.

| Column | Meaning, per policy configuration |
|---|---|
| `n_runs_expected` | runs in the matrix |
| `n_runs_used` | completed and stream in the cohort |
| `n_runs_failed` | stored as failed |
| `n_runs_excluded` | **completed**, but left out because another policy failed on that stream |

Always: expected = used + failed + excluded. Example with 10 stocks, where only P2 fails, and only on TITAN:

| Policy | expected | used | failed | excluded |
|---|---|---|---|---|
| P2 | 10 | 9 | 1 | 0 |
| each other configuration | 10 | 9 | 0 | 1 |

Nothing disappears: `run_metrics.csv` keeps the values of excluded runs and marks them.

**Per metric:** if a metric is `null` for one policy on one stream, that stream is left out of **this metric for all policies** of the
block. `_n` shows the number used, and it is equal in all rows of a block. The `n_runs_...` columns describe runs and do not change.

**The model table is matched, but excludes nothing.** It does not need the same treatment, because it contains **no averages**. Each
row is one run, and families are compared on the same stream row by row, so a failure elsewhere cannot distort a value. Leaving
completed rows out would also break the rule that every per-stock value is reported.

The matching state is shown instead: `n_families_expected`, `n_families_completed` and `families_matched`. Anyone who averages this
table later must use only rows with `families_matched = 1`. A failed run keeps its row, with empty metrics.

In the pilot, linear and gradient boosting have one synthetic stream and the other two families have more. The expected number is
therefore counted per stream and delay.

#### 3.2.8 What a policy comparison means

**Configurations, not isolated policies.** A row stands for one complete configuration. Phase 3 has five: P0; P1 with 63 sessions; P2
with its threshold and window; P3 with ADWIN; P3 with Page–Hinkley.

| Comparison | What changes | What may be said |
|---|---|---|
| P0, P1 or P2 against P3 with one detector | policy **and** detector | "configuration A had a smaller or larger value than configuration B on these streams". **No** effect of the policy alone, and **no** superiority of a policy |
| P3 with ADWIN against P3 with Page–Hinkley | detector type and its parameters | a difference between two detector configurations within P3; not which detector is better in general |
| P0, P1 and P2 with each other | the rule and its parameters | a difference between these settings; other settings could change it |

* Tables and texts always name the full configuration, for example "P3 with ADWIN", never only "P3". The two P3 configurations are
  never averaged or merged, and the better one never stands for P3.
* Phase 3 makes no superiority claim at all: the settings are preliminary, the data are validation data, and nothing is selected (A-101).
* The file keeps its approved name `policy_comparison.csv`. The table manifest states: `comparison_unit = policy_detector_configuration`.

**Which metrics have a common reference**

| Metric | Reference | Between policies of one block |
|---|---|---|
| `mae_model`, `rmse_model` | none; same scored origins for all | **valid** |
| `mae_vs_zero`, `rmse_vs_zero` | zero forecast: identical for all policies, families and delays of a stream | **valid** |
| `mae_zero`, `rmse_zero` | is the reference itself | identical by construction; a check, not a comparison |
| `mae_train_mean`, `rmse_train_mean` | mean of the training window of the model **in use** | **policy-dependent diagnostic** |
| `mae_vs_train_mean`, `rmse_vs_train_mean` | the same | **policy-dependent diagnostic** |

**Why the last four are different.** A policy that updates its model also changes the training window, and with it the reference. The
ratio can fall because the model got better or because the reference got worse. Two policies with the same model error can have
different ratios.

**Rules**
* The per-run values stay in `metrics.json` and `run_metrics.csv`. There they answer: did this run's model do better than the mean of
  its own training data?
* In `policy_comparison.csv` they stay as diagnostics. Their names begin with `policy_dependent_`, they stand after the
  common-reference columns, and the table manifest gives every column its role.
* They are never used to rank policies or to claim that one is better, in tables, reports or text.
* In `model_comparison.csv` they keep their normal names. There P0 never updates, so all families of one stream and delay share the
  same training mean (checked at level 4 of §3.2.4).

**Common-reference metrics are not a verdict either.** They are descriptive, for validation data and preliminary settings, within one
family, delay and scenario. Phase 3 selects nothing (A-101); tests and confidence intervals belong to Phase 5. The mean of the ratios
is not the ratio of the means, so both `mae_model` and `mae_vs_zero` are given.


### 3.3 Phase 4 validation design (approved 2027-01-01, A-113; carried out 2027-01-01, A-117)

Validation data only. "Six configurations" means P0, P1 with the period of the profile, P2, P3 with ADWIN, P3 with Page–Hinkley, and BAAP-v1.

| Set | Purpose | Content | Runs |
|---|---|---|---:|
| A | Representative pilot | 3 stocks × Ridge, random forest, gradient boosting, and `concept_abrupt_medium` × 3 seeds × Ridge, random forest; six configurations; moderate; D = 0 and 5 | 180 |
| B | Ten-stock verification | 10 stocks, six configurations, D = 0: gradient boosting with all three profiles, random forest with moderate | 240 |
| C | Repeatability | replay of all 420 runs; 24 independent repeats, chosen before the first run | – |
| D | Constructed stress tests | exhaustion by count and by time, timeout, crash, rejection, custom and unequal budgets, a failed stream | – |

Set A is no evidence for ten stocks; Set B is. These sets check that the implementation is correct. They support no statement on effectiveness,
no ranking and no choice of parameters.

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

### 4.1 Run matrix of the Phase 3 pilot [APPROVED A-50, A-53, A-101, A-102; carried out 2026-12-31 (M3j)]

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
  *(2026-12-31, before the first run; execution note to A-49 and A-102:)* 80 runs, `phase3_pilot_repeat`: every family, policy
  configuration and delay once per data kind, on ICICIBANK (40), on `concept_abrupt_medium` with seed 1000 (20) and on the smoke-check
  stream (20). Compared are status, all deterministic table contents and all metrics except times. A difference is reported, not hidden.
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

*Implementation status (2027-01-01, after M3j):* `metrics.json` and the aggregates exist (M3i). Statistical tests and figures belong to Phase 5.

Experiment-level outputs, all written by the engine (`reporting` module; spec §10.4):

| Path | Content |
|---|---|
| `results/index.csv` | file-based run registry; columns in DATA_SCHEMA §9.13.12 |
| `results/aggregates/<experiment_id>/model_comparison.csv` | metrics by model family × stream (× data_kind) |
| `results/aggregates/<experiment_id>/policy_comparison.csv` | metrics and costs by policy × family × D × profile × data_kind (means, sd, bootstrap CIs) |
| `results/aggregates/<experiment_id>/statistical_tests.csv` | paired tests, effect sizes, Holm-adjusted p-values |
| `artifacts/figures/<experiment_id>/` | static figures for every dashboard view and for the report |

*Clarified 2026-12-30 (A-99 clarification on comparison tables):* the tables of one build stand in an immutable folder of their own,
`results/aggregates/<experiment_id>/<generation ID>/`, with `run_metrics.csv` as a third table and a manifest (DATA_SCHEMA §9.13.13 and
§9.13.14). Bootstrap confidence intervals and tests stay in Phase 5.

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
