# Adaptation Policy Design (Phase 0, Workstream G: decision D-09)

**Status:** Phase 0 design, **[PROPOSED]**. This is the *first transparent, deterministic version* of the custom
policy required by spec §7.3. It is called **BAAP-v1** (Budget-Aware Adaptation Policy, version 1) in all logs.
No claim of optimality or superiority is made (spec §7.4).
**Notation:** RESEARCH_FORMULATION.md §3. All windows count *revealed* labels only.

**Update 2027-01-01:** D-09 is **APPROVED** with the starting values of §8 (A-109). **§11 is authoritative for Phase 4** where it differs from
§3–§8; their text is kept as the record.

---

## 1. Design principles

1. **Interpretable gates, not a weighted score.** The policy is an ordered sequence of gates. Each has one purpose,
   one or two parameters, and one reason code. Ablating a gate means switching it off.
2. **Volatility-robust deterioration signal.** Daily return errors move with volatility (DATASET_FEASIBILITY §5).
   A raw-error threshold confuses "the market got noisier" with "the model went stale". BAAP measures error
   **relative to a zero forecast on the same labels** (a skill ratio), which largely cancels common volatility
   changes (hypothesis H4).
3. **Cost-aware evidence requirement.** The more of the remaining budget one candidate would consume, the more
   evidence is required before spending it.
4. **Verify before deploying.** A candidate is deployed only if it beats the current model on recent,
   already-revealed data, both being out-of-sample there.
5. **Budget first-class, hard.** No fit starts without admission, and no candidate is deployed after the time budget
   is exhausted (BUDGET_MANAGER_DESIGN.md). Charged-time definition: BUDGET_MANAGER_DESIGN §2.

## 2. Inputs (state at origin s, after the forecast for s is issued)

| Symbol | Meaning | Source |
|---|---|---|
| \(k, s_k\) | deployed model version and the first origin it forecast | model registry |
| \(\mathcal{R}^k_s\) | revealed residuals of model \(k\): \(\{(t, y_t, \hat y_t, e_t)\}\) with \(t\ge s_k\), \(t+1+D\le s\) | feedback tracker |
| \(n^{\text{new}}_s = |\mathcal{R}^k_s|\) | labels revealed since model k began forecasting | feedback tracker |
| \(\hat\sigma_t\) | `r_std20` at origin t (known at t) | features |
| \(A_s\) | Page–Hinkley alarm latched since the last deployment or attempt | drift monitor |
| \(s_{\text{att}}\) | origin of the last candidate fit attempt (any outcome) | policy state |
| \(U^{\text{rem}}_s = K - N_s\) | remaining deployments | budget manager |
| \(T^{\text{rem}}_s = B - C_s\) | remaining charged seconds | budget manager |
| \(\hat c_s\) | estimated charged cost of the next candidate (BUDGET_MANAGER_DESIGN §5) | budget manager |
| \(\rho^{\text{ref}}_k\) | reference skill ratio of model \(k\) (§3) | stored at deployment |

## 3. Signals

**S1. Relative-MAE skill ratio** over the last \(n_r\) revealed residuals of model \(k\):
\[
\rho_s = \frac{\sum_{t\in W_s} |e_t|}{\sum_{t\in W_s} |y_t|},\qquad W_s = \text{last } n_r \text{ elements of } \mathcal{R}^k_s.
\]
\(\rho<1\) means the model beats a zero forecast on those labels. Absolute errors are used instead of squared errors,
because heavy tails make squared-error ratios dominated by single days.

**Reference skill** \(\rho^{\text{ref}}_k\): the same ratio for model \(k\) on its *acceptance holdout* (§5, step 6)
at deployment time. For the initial model, the initial fit uses the same holdout protocol, so it has a reference too.

**S2. Relative deterioration:** \(\Delta_s = \rho_s / \rho^{\text{ref}}_k - 1\).

**S3. Drift alarm:** a `river.drift.PageHinkley(mode="up")` detector (River 0.27.0; API verified in
`phase0_feasibility/dependency_checks/river_api_check.md`) is updated, once per revealed label of model \(k\) and in
origin order, with the **standardised absolute residual**
\(z_t = |e_t| / \max(\hat\sigma_t, \sigma_{\min})\), with \(\sigma_{\min}=10^{-4}\). \(A_s=1\) if it has fired since the
last deployment or attempt. The detector sees **only revealed** residuals. Standardising by a volatility estimate
known at the origin makes \(z\) roughly scale-free, so the detector responds mainly to deterioration relative to
recent volatility. (PH is designed for mean shifts of a real-valued sequence, which avoids applying a
classification-error detector to regression errors; spec §5.3.)

**S4. Cost fraction** (how much of what is left one candidate would use):
\[
\varphi_s = \min\Big(1,\ \max\big(\tfrac{1}{U^{\text{rem}}_s},\ \tfrac{\hat c_s}{T^{\text{rem}}_s}\big)\Big),\qquad \varphi_s = 1 \text{ if } U^{\text{rem}}_s=0 \text{ or } T^{\text{rem}}_s\le 0.
\]

**S5. Required deterioration (cost-aware threshold):**
\[
\tau_s = \tau_0 + \kappa\,\varphi_s .
\]
With a plentiful budget \(\varphi_s\approx 0\) and \(\tau_s\approx\tau_0\). With one update or one fit's worth of time
left, \(\tau_s=\tau_0+\kappa\).

## 4. Decision vocabulary and reason codes

Exactly one record per policy evaluation (per origin, per stream), with `decision` ∈ {WAIT, RETRAIN, REJECT}:

* **WAIT**: no update was requested.
* **RETRAIN**: a candidate was fitted **and deployed**.
* **REJECT**: an update was requested by the evidence but **not deployed**, either blocked by the budget before
  fitting, or the fitted candidate failed, timed out, or failed the acceptance test.

The `outcome` and `fit_attempted` fields make the distinction explicit (spec §8.2 counts attempted vs deployed).

| Decision | Reason code | Condition | fit_attempted |
|---|---|---|---|
| WAIT | `W_INSUFFICIENT_FEEDBACK` | \(n^{\text{new}}_s < n_{\min}\) | no |
| WAIT | `W_COOLDOWN` | \(s - s_{\text{att}} < c\) | no |
| WAIT | `W_NO_EVIDENCE` | \(\Delta_s < \tau_s\) and \(A_s=0\) | no |
| WAIT | `W_ALARM_WITHOUT_DETERIORATION` | \(A_s=1\) but \(\Delta_s < \gamma\,\tau_s\) | no |
| REJECT | `R_BUDGET_COUNT_EXHAUSTED` | triggered, but \(U^{\text{rem}}_s=0\) | no (*blocked request*) |
| REJECT | `R_BUDGET_TIME_INSUFFICIENT` | triggered, but \(T^{\text{rem}}_s < \hat c_s\) | no (*blocked request*) |
| REJECT | `R_FIT_TIMEOUT` | fit stopped at the hard deadline | yes (charged \(T^{\text{rem}}_s\)) |
| REJECT | `R_FIT_FAILED` | estimator raised an error | yes (elapsed time charged) |
| REJECT | `R_CANDIDATE_NOT_BETTER` | acceptance test failed | yes |
| RETRAIN | `T_DETERIORATION` | \(\Delta_s \ge \tau_s\), accepted | yes |
| RETRAIN | `T_DETERIORATION_WITH_ALARM` | \(A_s=1\) and \(\gamma\tau_s \le \Delta_s < \tau_s\), accepted | yes |

Every record also stores the supporting values: \(\rho_s, \rho^{\text{ref}}_k, \Delta_s, \tau_s, \varphi_s, A_s,
n^{\text{new}}_s, U^{\text{rem}}_s, T^{\text{rem}}_s, \hat c_s\), and for fits: charged time, MAE of candidate and
current model on the holdout, and model versions (EXPERIMENTAL_PROTOCOL §8 schema).

## 5. Algorithm (pseudocode)

```text
BAAP-v1  — evaluated once per origin s, after the forecast for s is logged
params: n_min, n_r, h, c, tau0, kappa, gamma, delta_acc, PH(params), W

 1  R ← revealed residuals of deployed model k            # t >= s_k and t+1+D <= s
 2  feed new elements of R (in origin order) to PH; if PH fires: A ← 1
 3  if |R| < n_min:                       return WAIT(W_INSUFFICIENT_FEEDBACK)
 4  if s − s_att < c:                     return WAIT(W_COOLDOWN)
 5  ρ ← relMAE(last n_r of R);  Δ ← ρ/ρ_ref[k] − 1
    φ ← cost_fraction(U_rem, T_rem, ĉ);   τ ← tau0 + kappa·φ
 6  trigger ← (Δ ≥ τ) or (A = 1 and Δ ≥ gamma·τ)
 7  if not trigger:
        return WAIT(W_ALARM_WITHOUT_DETERIORATION if A else W_NO_EVIDENCE)
 8  if U_rem = 0:                         return REJECT(R_BUDGET_COUNT_EXHAUSTED)   # logged as blocked
 9  if T_rem < ĉ:                         return REJECT(R_BUDGET_TIME_INSUFFICIENT) # logged as blocked
10  H ← last h labelled origins in L_s (holdout);  Tr ← last W labelled origins in L_s before H
11  s_att ← s;  A ← 0;  reset PH
12  result ← BudgetManager.run_candidate_fit(Tr, H, deadline = T_rem)   # charged time recorded
13  if result.timeout:                    return REJECT(R_FIT_TIMEOUT)
14  if result.failed:                     return REJECT(R_FIT_FAILED)
15  m_cand ← MAE(candidate on H);  m_cur ← MAE(model k on H)          # both out-of-sample on H
16  if m_cand > (1 − delta_acc)·m_cur:    return REJECT(R_CANDIDATE_NOT_BETTER)
17  BudgetManager.register_deployment()   # increments N; refuses if C > B or N = K (defensive check)
18  deploy candidate as version k+1, effective from origin s+1
    ρ_ref[k+1] ← relMAE(candidate on H)
19  return RETRAIN(T_DETERIORATION_WITH_ALARM if Δ < τ else T_DETERIORATION)
```

Why the holdout is out-of-sample for **both** models: \(n_{\min}\ge h\) (step 3) means the last \(h\) revealed labels
were all generated after model \(k\) started forecasting, so they lie after \(k\)'s training data. The candidate is
trained on data *before* the holdout (step 10).

Known bias, and how it is handled. The trigger (step 6) and the acceptance test (step 16) use overlapping recent
labels. When \(n_r\) and \(h\) overlap, triggering on a bad recent window and then testing on the same window
inflates the current model's error relative to the candidate (a regression-to-the-mean effect). This bias
**favours acceptance**. Mitigations: (a) the margin \(\delta_{\text{acc}}\); (b) a sensitivity variant with disjoint
windows (trigger on labels \([-n_r-h, -h)\), accept on the last \(h\)); (c) reporting the
post-deployment error trajectory, which shows whether accepted candidates actually helped.

Trade-off made deliberately. The deployed candidate is trained **without** the most recent \(h\) labels (single fit,
lower cost). Baselines train on the latest \(W\) labels, including those \(h\). This *disadvantages* BAAP slightly,
which is the conservative direction. Variant `refit_after_accept=True` refits on the full window after acceptance;
it charges a second fit and counts as one deployment. It is evaluated in sensitivity analysis.

## 6. Decision flowchart

```mermaid
flowchart TD
    A[Origin s: forecast issued and logged] --> B[Ingest newly revealed labels; update PH on z_t]
    B --> C{n_new >= n_min?}
    C -- no --> W1[WAIT W_INSUFFICIENT_FEEDBACK]
    C -- yes --> D{s - s_att >= c?}
    D -- no --> W2[WAIT W_COOLDOWN]
    D -- yes --> E["Compute rho, Delta, phi, tau = tau0 + kappa*phi"]
    E --> F{"Delta >= tau  OR  (alarm AND Delta >= gamma*tau)?"}
    F -- no --> W3[WAIT W_NO_EVIDENCE / W_ALARM_WITHOUT_DETERIORATION]
    F -- yes --> G{U_rem > 0?}
    G -- no --> R1[REJECT R_BUDGET_COUNT_EXHAUSTED - blocked]
    G -- yes --> H{T_rem >= c_hat?}
    H -- no --> R2[REJECT R_BUDGET_TIME_INSUFFICIENT - blocked]
    H -- yes --> I[Fit candidate in worker on last W labels before holdout; deadline = T_rem]
    I --> J{Finished in time without error?}
    J -- timeout --> R3[REJECT R_FIT_TIMEOUT - charge T_rem]
    J -- error --> R4[REJECT R_FIT_FAILED - charge elapsed]
    J -- yes --> K{"MAE_cand <= (1 - delta_acc) * MAE_cur on holdout?"}
    K -- no --> R5[REJECT R_CANDIDATE_NOT_BETTER - fit time charged]
    K -- yes --> L[Register deployment; deploy from s+1; set rho_ref]
    L --> T[RETRAIN T_DETERIORATION / _WITH_ALARM]
```

## 7. Expected behaviour, budget implications and failure cases

| Decision | Expected behaviour | Budget implication | Failure cases and safeguards |
|---|---|---|---|
| WAIT | Dominant outcome. After any change of model or attempt, at least \(\max(n_{\min}, c)\) origins of waiting | None. Monitoring overhead is recorded separately | Under large D, waiting is long, so adaptation is slow (by design; measured for RQ2). Persistent small deterioration below \(\tau\) is never acted on. Sensitivity on \(\tau_0\) covers this. |
| RETRAIN | Fires after sustained deterioration, faster when PH agrees | +1 deployment; charged fit time (+ holdout prediction time) | A lucky candidate can be accepted on a noisy 40-label holdout. Mitigated by \(\delta_{\text{acc}}\) and post-hoc trajectory analysis. |
| REJECT (blocked) | Evidence wanted an update the budget cannot fund | None charged. Counted as a blocked request | Late in a tight budget the policy may repeatedly hit blocks. Cooldown \(c\) bounds how often a block is logged. |
| REJECT (candidate) | Fit spent but not deployed | Charged time, no deployment | Repeated rejections waste time. Cooldown plus the cost-aware \(\tau\) reduce repeats as \(T^{\text{rem}}\) shrinks. |
| REJECT (timeout/failed) | Rare. Fit exceeded remaining time, or estimator error | Timeout: the time budget is exhausted. Failure: elapsed time is charged | Admission control with a safety factor makes timeouts rare. Their count is reported. |

## 8. Configurable parameters and initial selection strategy [PROPOSED]

| Parameter | Default | Role | How chosen |
|---|---|---|---|
| \(n_{\min}\) | 40 | minimum revealed labels from the current model | structural: \(\ge h\) (out-of-sample holdout) and ≈ 2 trading months |
| \(n_r\) | 40 | evidence window | structural: equal to \(h\) by default; sensitivity {20, 60} |
| \(h\) | 40 | acceptance holdout | structural; sensitivity {20, 60} |
| \(c\) | 20 | cooldown after any attempt (sessions) | ≈ 1 trading month; sensitivity {10, 40} |
| \(\tau_0\) | 0.05 | base relative deterioration | **tuned on validation**: {0.02, 0.05, 0.10} |
| \(\kappa\) | 0.10 | cost-awareness strength | **tuned**: {0, 0.10, 0.25} (0 = ablation) |
| \(\gamma\) | 0.5 | fraction of \(\tau\) needed when PH alarms | fixed; ablation: alarm ignored |
| \(\delta_{\text{acc}}\) | 0.01 | candidate must beat current MAE by 1% | **tuned**: {0, 0.02}; ablation: no acceptance test |
| PH | `min_instances=30, delta=0.005, threshold=50, alpha=0.9999, mode="up"` | drift alarm on \(z_t\) | River defaults except `mode`. Threshold checked on synthetic validation seeds against a no-drift false-alarm target (≤ 1 alarm per 500 steps) |
| \(W\) | 750 | training window | shared with all policies (FORECASTING_MODEL_DESIGN §6) |
| safety factor for \(\hat c\) | 1.25 | admission margin | BUDGET_MANAGER_DESIGN §5 |

Selection rule (pre-registered): grid of 3 × 3 × 2 = 18 configurations of (\(\tau_0, \kappa, \delta_{\text{acc}}\)),
evaluated **only** on validation streams (real 2019–2021 under the approved D-10 partitions, and synthetic validation seeds 1000–1019) under the
**moderate** budget, per model family. Choose the configuration with the lowest mean validation RMSE. If several
are within 0.5% of the best RMSE, choose the one with the lowest mean charged time. Baselines receive a tuning grid
of the same size (EXPERIMENTAL_PROTOCOL §6), so tuning effort is matched.

## 9. Ablations planned (RQ5, H5)

| Ablation | Change |
|---|---|
| A1 no-cost-awareness | \(\kappa = 0\) |
| A2 no-drift-detector | ignore \(A_s\) (γ irrelevant) |
| A3 no-acceptance-test | deploy every successful candidate (\(\delta_{\text{acc}}=-\infty\)) |
| A4 raw-error signal | replace \(\rho_s\) (relative MAE) with raw MAE ratio vs reference (no zero-forecast normalisation) |
| A5 no-cooldown | \(c=0\) |
| A6 disjoint-windows | trigger and acceptance on disjoint label windows |
| A7 refit-after-accept | second fit on the full window after acceptance |

## 10. What BAAP-v1 deliberately does not do

* It does not use the horizon length (it is horizon-free), forecast future drift, or learn its own thresholds
  online.
* It does not choose among model families or re-tune hyperparameters at retrain time.
* It does not reuse old models for recurring concepts. Recurring-context reuse is listed as future work in the
  zeroth-review proposal.

## 11. Phase 4 rules (authoritative; approved 2027-01-01, A-109)

**Implementation status:** see PHASE_STATUS.

| Topic | Rule | Replaces |
|---|---|---|
| Reference of the first model | skill ratio of its first 40 revealed observations; fixed afterwards. Its recent window is 41–80 at the first possible decision, at 80 revealed observations, and then always the latest 40 | §3 ("the initial fit uses the same holdout protocol") |
| Reference of a later model | skill ratio on its acceptance holdout; first decision after 40 newly revealed observations | unchanged |
| \(\delta_{\text{acc}}\) | exactly 0.01 in Phase 4. {0, 0.02} and other values are Phase 5 validation experiments | §8 grid |
| Charged time | the fit only; holdout evaluation is measured, not charged | §7 |
| Timeout | charged its observed time, not \(T^{\text{rem}}\) | §4, §6 |
| Cooldown | an attempt at s blocks s+1 … s+19; s+20 is eligible. Deployment, rejection, failed fit and timeout are attempts | §5 line 4, made explicit |
| Blocked request | no attempt: no cooldown starts, and every such session is logged | §7 ("cooldown bounds how often a block is logged") |
| No newer training label than those of the deployed model | WAIT `W_NO_NEW_LABELS` | not in §4 |
| Zero denominator | WAIT `W_NO_EVIDENCE` with the cause recorded | not in §3 |

* Missing labels are not revealed observations.
* Every session has exactly one decision record, also in the cooldown and without a forecast.
* The detector input stays the standardised error of §3 (S3). P3 keeps raw absolute errors (A-95). The Page–Hinkley settings are unchanged.
* A reference with a skill ratio of 0 (a perfect reference window) also gives `W_NO_EVIDENCE`, because no relative change exists.
* Further outcomes of a fit: `R_WORKER_CRASH` and `R_INVALID_ANSWER` (A-115). Both start the cooldown.
* **Code (M4d):** `policies/baap.py`; `models/holdout.py` (both models in one batch each); the acceptance step in `experiments/updates.py`;
  the context in `experiments/runner.py`. `configs/baap_v1.yaml` is accepted only with the approved values.
* **Limitation:** with \(n_r=h=40\) the recent window and the holdout are the same 40 labels, not only overlapping ones. This favours
  acceptance, and the reference of an accepted model is optimistic. Separate windows are a Phase 5 experiment.
