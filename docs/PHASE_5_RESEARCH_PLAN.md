# Phase 5 Research Plan

> **Status, 2 January 2027:** planning document, not approved as a whole. Version 1 carries out a reduced part of it (`VERSION_1_PLAN.md`, A-119); the rest is the basis of Version 2 (`VERSION_2_ROADMAP.md`).

Budget-Aware Model Adaptation for Financial Time-Series Forecasting in the Indian Equity Market

Prepared 2 January 2027 (evidence read on 1 January, IST). Planning only: no project file, configuration, branch or commit was changed, no experiment was run, and no final-test value was analysed.

**How to read the labels**

| Label | Meaning |
|---|---|
| **[V]** | Verified for this review in code, Git or raw stored results |
| **[C]** | Calculated for this review from formulas or stored validation results; exploratory |
| **[R]** | Taken from the Phase 4 report; not repeated here |
| **[P]** | Proposal. Not approved and not implemented |

Section numbers of project documents are written as "§". MAE/RMSE "ratio" always means model error divided by the error of forecasting zero; below 1 is better than zero.

---

## A. Executive research assessment

**What Phase 4 established.** The budget machinery works: limits are enforced, no late candidate was deployed, and runs replay exactly from a timing trace. BAAP-v1 is implemented as specified.

**What is still unknown.** Whether adapting helps at all on this data, and whether BAAP adapts better than simpler rules. The stored validation data already give five strong hints:

1. **The models have no measurable skill on the real stocks.** Correlation between forecast and outcome is between −0.009 and +0.006 by family, and only 5 of 240 Set B runs beat zero. On synthetic streams with a known signal, the same random forest pipeline does beat zero (ratio 0.973). So the pipeline can find a signal when one exists. [C]
2. **Retraining has shown no average benefit on real stocks.** Later periodic models compared with the first model over the same sessions: ratio 1.000 for gradient boosting, 0.998 for random forest, 1.020 for Ridge. [C]
3. **The detectors could not have fired.** All 18 planned P3 settings are dead for errors of this size. Tuning P3 over them would compare 18 copies of P0. [C]
4. **BAAP-v1 accepts on noise.** Its 40-label acceptance test has a standard error of about 2.6% (random forest) to 7% (Ridge), against a 1% requirement. Accepted candidates looked 3.2% better on the holdout and were 0.2% better afterwards. [C]
5. **The approved synthetic drift is too weak to test a detector.** Medium concept drift raises a stale model's RMSE by about 1.6%. Detecting that reliably needs roughly 40,000 labels on each side of the change; a validation stream has 745. [C]

**Consequence.** A large grid on the current design would mostly measure noise. This plan first checks whether there is anything to detect and gain (E1–E3), then repairs BAAP's windows and P3's scale (E4), and only then tunes and compares (E6–E12).

**Likely outcome, stated in advance.** On real stocks, the most probable finding is that no policy improves accuracy and that the value of budget awareness is avoided cost. The plan is built so that this is a valid result.

---

## B. Repository and evidence audit

### B.1 Git state [V]

| Question | Finding |
|---|---|
| GitHub `main` | `f72c862d119e94a2193bc59804619a65e2b265ec`; confirmed again with `git ls-remote` while writing this plan |
| Phase 4 merged? | Yes, pull request #5, 1 January 2027 23:08 IST; parents `42c3467` and `d1a55fe` |
| Is `f32d8a7` an ancestor of `main`? | Yes; also `387d525` (final report) and `d1a55fe` (sign-off) |
| Final Phase 4 report present? | Yes, `docs/PHASE_4_IMPLEMENTATION_REPORT.md`; `main` has exactly the tree of `d1a55fe` |
| Branches on GitHub | `main`, `phase-2-simulation`, `phase-3-forecasting-baselines`, `phase-4-budget-baap` |
| Review clone | `phase-4-budget-baap` at `d1a55fe`, clean |
| Laptop: main project folder | Still on the old branch `phase-1-data-pipeline` (`08d5a3f`) |
| Laptop: worktrees | `bama-phase2`, `bama-phase3-validate`, `bama-phase4` (`d1a55fe`); no tracked changes reported |
| Laptop: synchronised? | **No.** There is no local `main`, and the local record of `github/main` is still `42c3467`. A `git fetch` is needed before Phase 5 starts |

### B.2 Documents that do not match the repository [V]

| Document | Problem |
|---|---|
| `docs/PHASE_STATUS.md`, "Next gate" | Says Phase 4 is not pushed or merged. That was true at sign-off and is now out of date |
| `docs/SOFTWARE_ARCHITECTURE.md` §3 | Does not show the Phase 4 modules; lists BAAP and compliance as not implemented |
| `docs/RESEARCH_FORMULATION.md` §3.7 | Says only stopped fits can exceed the budget; the one real overrun was a fit that finished |
| `docs/EXPERIMENTAL_PROTOCOL.md` §3 | The metric table still shows a tolerance that was later removed |

These are corrections for the first Phase 5 commit. None affects a result.

### B.3 Evidence used

| Evidence | Location |
|---|---|
| 444 Phase 4 runs (forecasts, decisions, attempts, budget events, timings, traces) | `bama-phase4\results\phase4_f32d8a7` |
| Calibrations, replays, comparison tables, Windows log | `Major\phase4_validation\` |
| 800 Phase 3 runs (720 pilot + 80 repeats) | `bama-phase3-validate\results` |
| Policy and detector code | `policies/baap.py`, `policies/drift_detector.py`, `drift/detector.py` |
| Budget code | `budget/profiles.py`, `budget/enforcing.py`, `budget/calibration.py` |
| Data path | `streams/data.py`, `streams/gate.py`, `models/holdout.py`, `features/core.py` |
| Synthetic generator | `synthetic/calibration.py`, `configs/synthetic_drift.yaml` |
| Approved designs | `ADAPTATION_POLICY_DESIGN.md` §8, §9, §11; `EXPERIMENTAL_PROTOCOL.md` §4, §6, §7; `BUDGET_MANAGER_DESIGN.md` §4; `RESEARCH_FORMULATION.md` §2; `DECISION_LOG.md` |

**Gaps in the code for Phase 5 [V].** Only the validation stage exists (`experiments/storage.py`, `STAGE = "validation"`). There is no grid runner, no frozen configuration, no ablation switch, no detection-delay metric, no statistical test and no figure. `configs/baap_v1.yaml` is accepted only with its approved values.

---

## C. Phase 4 findings, reconstructed

### C.1 Engineering

| Claim | Check |
|---|---|
| 2,993 passed, 3 skipped; 21 of 21 deliberate breaks | [V] Windows log for `f32d8a7` |
| 444 runs; 420 of 420 replays identical; 23 of 24 repeats same decisions | [V] The one difference: random forest, P1, ICICIBANK, session 1614 |
| 419 of 420 runs compliant | [V] Ridge, P1, synthetic seed 1002, D=5, tenth attempt; 0.043 ms over, rejected and charged |
| No inadmissible fit, no late deployment | [V] |
| 800 Phase 3 runs verified; table check of 4,416 values | [R] |

### C.2 Forecast quality

Set B mean MAE ratios lie between 1.010 and 1.079 in all 24 groups. [V]

Diagnosis of the P0 model on real stocks, D=0, mean of ten stocks [C]:

| Family | MAE ratio | RMSE ratio | Correlation with outcome | Forecast variance ÷ outcome variance |
|---|---:|---:|---:|---:|
| Linear | 1.038 | 1.048 | 0.006 | 0.099 |
| Ridge | 1.037 | 1.048 | 0.006 | 0.097 |
| Random forest | 1.012 | 1.008 | −0.009 | 0.012 |
| Gradient boosting | 1.061 | 1.044 | −0.008 | 0.080 |

Reading: the forecasts vary but do not track the outcome, so their variance is added error. The random forest looks best because it forecasts almost a constant.

### C.3 Detectors

No alarm in any run [V]; P3 forecasts equal P0 in all 70 comparisons [V]. Section F gives the cause.

### C.4 Budgets

All 3,090 blocked requests were blocked by time, none by count [V]. Section I shows that the profile formulas make this almost unavoidable.

### C.5 BAAP-v1

| Finding | Value |
|---|---|
| Attempts in Sets A and B | 243: 136 rejected, 107 accepted [V] |
| Of the rejected, candidate no better than current | 114; the other 22 were better by less than 1% [V] |
| Acceptance rule followed | 243 of 243 [V] |
| Trigger window identical to acceptance window | 243 of 243 [V] |
| Accepted share by family | Gradient boosting 74 of 151, random forest 21 of 48, Ridge 12 of 44 [V] |

The 243 attempts are not independent: the same stream appears under several profiles, which leaves 208 distinct attempts (stream, family, delay, session).

**The accepted advantage does not last [C].** For the first accepted candidate of 33 distinct stream–family–delay cases (moderate profile), compared with the unchanged P0 model on the same later sessions:

| Measure | Holdout (used to accept) | Afterwards |
|---|---:|---:|
| Mean error ratio, candidate ÷ old model | 0.968 | 0.998 (95% bootstrap interval 0.990 to 1.006) |

The rank correlation between holdout advantage and later advantage is 0.12. This is a comparison on identical sessions, not before against after, but it is a small post-hoc sample and serves only as a reason to test the question properly.

**Triggers do not follow the known change [C].** In the synthetic concept-drift runs, 34 attempts came before the true change and 27 after it.

### C.6 Frozen reference benchmarks

The 720 Phase 3 pilot runs and the 420 Phase 4 Set A and B runs stay unchanged as the reference. Any Phase 5 code must still reproduce them.

---

## D. Research questions and hypotheses

The numbering of your brief is used here. `RESEARCH_FORMULATION.md` already has its own RQ1–RQ5 and H1–H6, which remain; the last column maps them. H1–H6 are still pending as decision P-13.

| ID | Hypothesis | Null hypothesis | Refuted or unsupported when | Existing |
|---|---|---|---|---|
| **RQ1 / H-F1** | At least one family beats the zero forecast on real stocks | Mean RMSE ratio ≥ 1 | Upper 95% limit of the ratio is not below 1 | H6 |
| **RQ1 / H-F2** | The pipeline beats zero when a signal exists (synthetic, known R²) | Ratio ≥ 1 | As above. Failure would mean a pipeline fault | – |
| **RQ2 / H-D1** | The silence of P3 is caused by the scale of its input | Rescaled detectors also never fire on strong, known changes | Detection rate stays ≤ false-alarm rate on the strong scenario | – |
| **RQ2 / H-D2** | More delay means later detection | Detection delay does not grow with D | Interval of the slope includes 0 | H3 |
| **RQ3 / H-W1** | Shared windows make BAAP-v1's acceptance optimistic | Holdout and later advantage are equal | Interval of (later − holdout ratio) includes 0 | – |
| **RQ3 / H-W2** | Disjoint windows remove most of that optimism | The gap is the same as in v1 | Interval of the difference in gaps includes 0 | – |
| **RQ4 / H-P1** | Adaptive policies reduce RMSE after a strong, known concept change | No reduction compared with P0 | Interval includes 0 | H1 |
| **RQ4 / H-P2** | Under the strict profile, BAAP is at most 1% worse than the best baseline and uses no more deployments | It is worse by 1% or more, or uses more | Upper one-sided 95% limit ≥ 1%, or more deployments | H2 |
| **RQ4 / H-P3** | Under pure volatility drift, P2 retrains more than BAAP without gaining accuracy | No difference in retraining | Interval includes 0 | H4 |
| **RQ5 / H-B1** | The count limit changes results when time is ample | Same accuracy and deployments with and without it | No blocked request, or interval includes 0 | – |
| **RQ5 / H-B2** | Count and time limits interact | Effects add up | Interval of the interaction includes 0 | – |
| **RQ6 / H-A1** | Rejected candidates are on average no better than the model they would have replaced | They are better by ≥ 1% | Lower limit of their mean later advantage is > 1% | H5 |
| **RQ7 / H-T1** | Timing noise does not change the conclusions | Policy ranking or decision on a hypothesis changes | Any confirmatory conclusion differs between measured and nominal time | – |

"Not supported" will be reported as inconclusive unless the interval lies fully inside ±0.5%; only then is it reported as practically equal.

---

## E. Forecasting baseline investigation

### E.1 Possible causes, weighed against the evidence

| Possible cause | Evidence so far | Status |
|---|---|---|
| Little signal in the features for next-day returns | Correlation near 0 in all four families; random forest MAE ratios per stock run from 0.9999 to 1.0345 | **Most likely** |
| Estimation noise | With 18 features and 750 rows, a linear model is expected to have RMSE ratio ≈ 1.012 even if nothing is predictable. Observed 1.048 | Explains part; outliers and the 2020 shock probably add to it (linear MAE ratio 1.057 in 2020, 1.021 in 2019) |
| Pipeline fault or leakage | Same pipeline beats zero on synthetic data; Ridge gives 0.991 there, against an expected 0.986 | Unlikely |
| Market regime | Ratios above 1 in each of 2019, 2020 and 2021 | Not the main cause |
| Adaptation triggers | P0 itself, without any adaptation, is already above 1 | Not the cause |
| Model over-fitting | Gradient boosting has 8% of the outcome's variance with no correlation | Likely for gradient boosting; tested in E1 |
| Candidate-selection bias | Cannot affect P0 | Not the cause of this finding |
| Horizon | Only one day was studied | Open, outside the approved question |

### E.2 Investigation [P]

1. **Reproduce** the stored P0 ratios from forecasts (M5a).
2. **Feature diagnostics** on the initial pool and validation years only: rank correlation of each feature with the target per stock and year, with a block-permutation reference distribution and correction over 18 features.
3. **Model specification:** the approved grids (Ridge 4, random forest 3, gradient boosting 4 settings) under P0.
4. **Chronological origins:** start the evaluation in 2019, 2020 and 2021, each with a model trained only on earlier rows.
5. **Positive control:** synthetic streams without drift at R² = 0.05 and 0.20.

### E.3 Reference forecasts

- **Zero** remains the formal reference.
- **Training mean** is already stored with every run (A-45). On this data it is the same thing: gradient boosting 1.0613 against zero and 1.0612 against the mean. It stays as a reported column and does not become a policy.
- P0 is a policy, not a reference forecast, and is not replaced.

### E.4 Recommendation on target and features

Keep the next-day total return and the 18 features. Changing them until something beats zero would use up the validation data and change the approved research question. A longer horizon is listed as future work.

---

## F. Drift detector investigation

### F.1 Why there was no alarm

**P3 with Page–Hinkley: the settings are on the wrong scale.** `drift/detector.py` passes the raw absolute error to River. Daily errors are about 0.01 to 0.02. The statistic accumulates *error − mean − δ*.

| δ | Largest statistic reached in stored streams | Lowest planned threshold |
|---:|---:|---:|
| 0.001 | 1.78 | 10 |
| 0.005 | 1.49 | 10 |
| 0.010 | 1.24 | 10 |

The concern in your brief is therefore confirmed: 1.78 is the maximum found across the three planned δ values, and all nine planned settings are out of reach. [C]

**P3 with ADWIN: the bound assumes inputs on a 0–1 scale.** Part of ADWIN's bound is a fixed amount that does not shrink with the size of the errors. With errors near 0.015 that part dominates. The largest difference seen reached 25% of the required value at δ=0.002 and 38% at δ=0.05. All nine planned settings are also silent. [C]

**BAAP's detector is on a better scale but still strict.** Its input is the error divided by volatility. The statistic reached 33.3 (median 20.8) against a threshold of 50. `ADAPTATION_POLICY_DESIGN.md` §8 requires a false-alarm check of this threshold on synthetic data; I found no record that it was done. [C]

**Not the cause:** the implementation (constructed tests fire; an independent Page–Hinkley version matched River on 300 of 300 series), warm-up (30 labels), or feedback delay (D=0 was silent too).

**Method limits.** These checks used ten stocks, three synthetic seeds, and Ridge, random forest and gradient boosting. ADWIN was evaluated through an upper limit over all possible splits, and BAAP's volatility was rebuilt from returns.

### F.2 Lower thresholds alone are not the answer

The change itself is small. Approximate labels needed on each side of a change to detect it (one-sided 5%, 80% power) [C]:

| Situation | Rise in error | Labels per side |
|---|---:|---:|
| Concept change, low | 0.5% | 400,000 |
| Concept change, medium (main scenario today) | 1.6% | 41,000 |
| Concept change, high | 3.1% | 10,000 |
| Full reversal at R² = 0.10 | 11% | 785 |
| Full reversal at R² = 0.20 | 25% | 160 |
| Volatility × 2.5 | 58% | 30 |

Two consequences:

- At the approved concept severities, no detector can work on 745 sessions. Lower thresholds would only add false alarms.
- Volatility changes are easy to detect, but retraining does not reduce that error. A detector on raw errors will mainly react to volatility.

### F.3 Proposal [P]

1. **Keep P3 exactly as approved** as a reference, shown as "P3 as published".
2. **Add "P3 scaled":** the same raw absolute error, divided by one fixed constant per stream (the mean absolute target of the last 250 training rows before the stream starts). This changes the unit, not the meaning, and uses no future data. For ADWIN the result is also divided by 5 and capped at 1.
3. **Choose thresholds by false-alarm rate, not by forecast error:** on no-drift synthetic streams, at most one alarm per 500 sessions, the target already in the design. Nine settings per detector, so the tuning budget of 18 stays.
4. **Expect limits:** by a hand calculation, even scaled ADWIN needs about a one-third rise in error with 350 labels on each side. It will mostly detect volatility.
5. **Same check for BAAP's threshold of 50.** Its input stays unchanged.

### F.4 Measurements

For each detector setting and scenario: detection rate within 60, 120 and 250 sessions; false alarms per 500 sessions before the change and on no-drift streams; median delay with missed cases counted as censored; missed share; results by size, and by abrupt, gradual and recurring pattern. Each detection rate is shown next to the alarm rate in the same window on no-drift streams. Without that, a detector that fires at random looks good.

Detectors are run on stored error series, so hundreds of settings cost seconds. Delay D moves each error D sessions later and needs no new run.

---

## G. BAAP redesign

### G.1 What is wrong with the v1 windows

| Issue | Evidence |
|---|---|
| Trigger and acceptance use the same 40 labels | `BaapPolicy._recent` and `split_holdout`, both the latest 40; 243 of 243 attempts [V] |
| Effect: retraining starts when the current model had a bad spell, and the same spell is then used to judge it | Holdout ratio 0.968, later 0.998 [C] |
| An accepted model's reference is its winning holdout | `BaapPolicy.accept` stores `skill_candidate` as the next reference [V]. The reference is too good, which makes the next trigger more likely |
| A retry after 20 sessions reuses half of the previous holdout | Cooldown 20 is shorter than the holdout of 40. Example: synthetic seed 1002, attempts at −68, −48 and −28 sessions before the change [V] |
| The reference from 40 labels is noisy | With no real change, 40-label deterioration passes a trigger level of 5.5% in 17–21% of sessions on no-drift streams [C] |

### G.2 Noise of the acceptance test [C]

Standard error of the error ratio between two models, and how often a later periodic model with no real advantage passes the 1% rule:

| Family (real stocks) | 40 labels | 80 labels | 120 labels | Passes "1% better" on 40 labels |
|---|---:|---:|---:|---:|
| Random forest | 2.6% | 1.8% | 1.5% | 36% |
| Gradient boosting | 6.4% | 4.5% | 3.7% | 42% |
| Ridge | 7.0% | 4.9% | 4.0% | 29% |

BAAP-v1 accepted 44% of its attempts. That is close to what noise alone would give. Separate windows remove the bias, but **not** the noise.

### G.3 Window designs

Labels are numbered backwards from the decision; n is the number of revealed labels of the current model.

| Design | Reference | Trigger | Acceptance holdout | First decision, first model | Later models |
|---|---|---|---|---:|---:|
| **W0** (v1) | First model: labels 1–40. Later: its acceptance holdout | Latest 40 | **Same** latest 40 | 80 | 40 |
| **W1 (preferred)** | The model's own first 40 labels, always | Labels 41–80 back | Latest 40 | 120 | 120 |
| **W2** (longer holdout) | Own first 40 | Labels 81–120 back | Latest 80 | 160 | 160 |
| **W3** (faster) | As in v1 | Labels 41–80 back | Latest 40 | 120 | 80 |

**Cost in usable stream [C].** All numbers shift by D sessions; missing labels add to them.

| Design | First eligible session, D=0 / 5 / 20 | Share of 739 validation sessions lost at D=0 | Most deployments in 739 sessions | In 1,221 sessions |
|---|---|---:|---:|---:|
| W0 | 80 / 85 / 100 | 11% | 17 | 29 |
| **W1** | 120 / 125 / 140 | 16% | 6 | 10 |
| W2 | 160 / 165 / 180 | 22% | 4 | 7 |
| W3 | 120 / 125 / 140 | 16% | 8 | 14 |

**Why W1 is preferred**

- The holdout plays no part in the trigger, so the current model is judged on fresh labels.
- Both models are judged on identical sessions, and neither was trained on them. `split_holdout` already guarantees this.
- **It gives the same answer as a forward "shadow" test without the extra machinery.** Fitting at session s−40 and watching both models for 40 labels uses the same trigger, training and comparison labels as W1 at session s. W1 fits and decides in one session, so the budget and worker life cycle stay unchanged. The remaining difference is that budget level and cooldown are read 40 sessions later.

**Trade-offs.** W1 reacts 40 labels later than v1 and permits about one third as many deployments. W2 is more reliable per decision but slower still. W3 reacts faster but keeps the optimistic reference.

### G.4 Proposed rules for "BAAP-v2" [P]

| Rule | Value | Reason |
|---|---|---|
| Version | New policy `p4_baap_v2`; v1 stays untouched as a comparison | Phase 4 compatibility |
| Windows | W1 | G.3 |
| Detector feed | Each error reaches the detector only after it has left the holdout (40 labels later) | Otherwise the alarm brings the holdout back into the trigger |
| Cooldown | 40 sessions | Consecutive holdouts no longer overlap when all labels are revealed |
| Reference | Fixed, own first 40 labels | A rolling reference absorbs a slow decline. An expanding reference is checked from stored errors in E4 |
| Budget term, skill ratio, admission, charging | Unchanged | Not shown to be faulty |
| Training rows | Up to the start of the holdout; no refit afterwards | As v1; refit is ablation A7 |

**Remaining bias.** After a rejection, the next trigger window can overlap the previous holdout. Results are therefore also shown for first attempts alone.

### G.5 Were the rejections right? (RQ6)

1. **Audit of the 243 stored attempts (E5).** Candidates were not stored, but fits are deterministic: refit each from its recorded training window, check it against the recorded holdout error, then forecast the next 63 sessions with both models. Repeated candidates are counted once.
2. **Shadow evaluation in new runs.** A rejected candidate keeps forecasting the next 63 labels in a separate log. It never affects the run, and its time is reported as uncharged.
3. **Measures.** *False rejection:* later advantage ≥ 1%. *False acceptance:* later error not better than the old model. Accepted and rejected candidates get the same 63-label window directly after the decision.
4. **Single decisions cannot be judged.** On 63 labels the standard error is still about 2% for random forest and 5% for gradient boosting. Shares are estimated with a model that separates noise from true differences, and averages are the main result.
5. **δ_acc** ∈ {0, 0.01, 0.02} is re-applied to the stored pairs at no cost. This gives the first decision effect only; later effects need E6.

---

## H. Tuning and ablation plan

### H.1 Is the 18-configuration rule confirmed?

Yes: `ADAPTATION_POLICY_DESIGN.md` §8 and `EXPERIMENTAL_PROTOCOL.md` §6. It is equal in number, but not equal in substance:

| Policy | Approved grid | Assessment |
|---|---|---|
| P0 | none | Nothing to tune |
| P1 | none; matched to the profile | Periods {21, 42, 63, 126, 252} as sensitivity |
| P2 | 6 × 3 = 18 | Usable |
| P3 | 9 ADWIN + 9 Page–Hinkley = 18 | **All dead**: no tuning at all. Replaced by the scaled grid (F.3) |
| BAAP | τ₀ {0.02, 0.05, 0.10} × κ {0, 0.10, 0.25} × δ_acc {0, 0.02} = 18 | Usable; starting value δ_acc = 0.01 is not in it |

**Treatment of δ_acc = 0.01.** The grid stays at 18. The starting configuration runs as a 19th, labelled reference that **cannot be selected**. BAAP so gets no extra chance, and the value of tuning is visible.

**Fairness rule.** At most 18 selectable settings per policy, the same streams, and the same budget. Total tuning compute per policy is reported, not equalised: equal compute would punish policies that retrain more, which is what is being studied. P1 is shown both matched and with its best period. If a simple rule wins with fewer settings, that counts for the simple rule.

### H.2 Values and reasons

| Parameter | Values | Reason |
|---|---|---|
| τ₀ | 0.02, 0.05, 0.10 | Approved. The noise of the deterioration measure is 2.9% (random forest) to 7.4% (gradient boosting), so these span "mostly noise" to "rare" |
| κ | 0, 0.10, 0.25 | Approved; 0 is also ablation A1 |
| δ_acc | 0, 0.02 (and 0.01 as reference) | Approved |
| γ | 0.5 | Fixed; A2 tests it |
| h, n_r, n_min | Set by the window design | Chosen once in E4 from bias and noise, not from RMSE |
| c | 40; sensitivity 20 | G.4 |

### H.3 Selection procedure, fixed before the first tuning run

1. Model settings per family under P0, by mean RMSE over the ten stocks (approved order).
2. Detector thresholds by false-alarm rate on synthetic seeds 1000–1009.
3. Window design by E4.
4. Policy settings per family, moderate profile, D=0, lowest mean validation RMSE; ties within 0.5% go to the lower charged time (approved rule). Synthetic and real settings are chosen separately.
5. Write the result to `configs/frozen/` with a hash, and name the best baseline for H-P2 at the same time.

**Expected effect.** With differences this small, the 0.5% tie rule will often decide, and therefore the cheapest setting will. That is intended and will be stated.

### H.4 Protection against over-fitting

- **Seeds are split:** 1000–1009 for every choice, 1010–1019 only for checking (E10).
- **Stability check:** repeat the selection ten times leaving out one stock, and three times leaving out one year. If the chosen setting changes in more than half of the cases, the report says that the choice is not stable, and the starting value is shown beside it.
- **Real validation results after tuning are labelled "used for selection".** With three years of data, a separate real hold-out inside validation would leave too few sessions. The locked test period is the real check.
- Nested validation was considered and rejected: inner streams of one year would allow at most two W1 decisions.

### H.5 Ablations

The base is BAAP-v2 with tuned settings; one thing changes at a time. Budget enforcement, deadlines and charging stay on in every variant.

| ID | Changed | How | Output that isolates it | Supports the component if |
|---|---|---|---|---|
| A1 | Budget-aware threshold | κ = 0 | Session of budget exhaustion, blocked requests, RMSE | Budget runs out earlier without it (H5) |
| A2 | Drift alarm | γ = 1, which makes the alarm irrelevant | Attempts, RMSE | Fewer useful attempts without it |
| A3 | Acceptance test | Deploy every completed candidate; **new switch** | Deployments, false acceptances, RMSE | More deployments and higher RMSE without it (H5) |
| A4 | Skill ratio | Raw MAE ratio against the reference | Attempts under volatility drift | More attempts without gain (H4) |
| A5 | Cooldown | c = 1, which blocks nothing (the code requires c ≥ 1) | Attempts, overlap of holdouts | More attempts without gain |
| A6 | Disjoint windows | W0 instead of W1 | Gap between holdout and later advantage | Larger gap with W0 |
| A7 | No refit | Second fit on all rows after acceptance; charged and admitted as its own fit | RMSE, charged time | Refit adds cost without gain |
| A8 | Own reference | Trigger on skill ratio > 1 + τ, no reference | Attempts, detection | Worse timing without the reference |
| A9 | Admission margin | Factor 1.0 instead of 1.25; **deadline still enforced** | Overruns, stopped fits, unused budget | More overruns without the margin |

A6 was planned as a change to v1; it is now reversed because disjoint windows become the base. A8 and A9 are new, to cover "reference comparison" and "admission logic" from your brief.

---

## I. Budget experiments

### I.1 Why the count limit never acted

`EnforcingBudgetManager.admit` needs a free deployment **and** remaining time ≥ 1.25 × the cost estimate. If every fit costs exactly τ_ref [C]:

| Profile, 739 sessions | K | Time budget in fits | Fits that time admits | Requests of the matched P1 |
|---|---:|---:|---:|---:|
| Strict | 6 | 4.8 | 4 | 5 |
| Moderate | 12 | 12.0 | 11 | 11 |
| Relaxed | 35 | 43.75 | 43 | 35 |

- Strict and moderate: time runs out before the count, by construction.
- Relaxed: the count could act first, but P1 never asks a 36th time.
- BAAP with W1 can deploy at most 6 times in validation, so K = 6, 12 or 35 cannot bind for it.

(In Phase 4, strict P1 reached 5 deployments, because real fits were often a little cheaper than τ_ref.)

**Conclusion.** In the approved profiles, the count limit has no independent effect on the validation streams. The formulas stay unchanged; custom budgets answer the question.

### I.2 Factorial with custom budgets (E8) [P]

| | B = 3.5 τ_ref (admits 3) | B = 6.5 τ_ref (admits 6) | B = 60 τ_ref (never binds) |
|---|---|---|---|
| **K = 3** | both tight | count first | **count only** |
| **K = 6** | time first | both | **count only** |
| **K = stream length** | **time only** | **time only** | **relaxed reference** |

- **Policies:** P1 with period 21 (35 requests, certain to hit the limits), P2, and BAAP-v2.
- **Manipulation check first:** count-only cells must contain count blocks and no time blocks, and the reverse for time-only cells. A cell that fails is reported as not informative.
- **A logging detail [V]:** if both limits are used up, `admit` records only the count as the reason. The analysis derives both reasons from the stored remaining values, without changing the code.
- K and B are passed through the existing custom-budget input (`budget/profiles.py`); B is converted to seconds per stream from its calibration.

**Interpretation.** The count limit has independent value if, with time ample, lowering K changes deployments and RMSE. If only deployments change, the finding is: it controls the number of model changes (an operational benefit), not accuracy.

### I.3 Compute efficiency

Charged and uncharged time are always separate columns. Phase 4, Sets A and B together [V]:

| Family | Charged candidate fits | Uncharged | Charged share |
|---|---:|---:|---:|
| Ridge | 0.45 s | 312.9 s | 0.1% |
| Random forest | 181.0 s | 750.0 s | 19% |
| Gradient boosting | 452.2 s | 1,199.9 s | 27% |

For Ridge and Linear the time budget is not a meaningful saving: fits take about 2 ms while starting a worker takes seconds. Efficiency claims will be made only for random forest and gradient boosting, and always together with total time.

### I.4 Runtime variability (RQ7)

| Quantity | Phase 4 value [C] |
|---|---|
| Variation of fit time (coefficient of variation) | Gradient boosting 8%, random forest 12%, Ridge 17% |
| Fits above their own 1.25 × estimate | 0 of 851, 4 of 324, 9 of 189 |
| Charged time in repeats ÷ original | 0.95 to 1.22 |
| Repeats with a changed decision | 1 of 24 |

Three separate results will be reported: **replay** (must be identical), **physical repeats** (share with changed decisions), and **nominal against measured time** (share of decisions and conclusions that change).

---

## J. Experiment matrix

Common to all: ten approved stocks; training window 750 unless varied; validation 2019–2021 (739 sessions) or synthetic validation (745); one fixed model seed per run; no final-test data before E12.

**Time mode.** *Measured* = worker process and real fit times, as in Phase 4. *Nominal* = each fit is charged exactly τ_ref, in one process without a worker. Nominal runs are deterministic and about 4.3 s shorter each. The enforcement rules are the same.

**Synthetic scenarios.** none; concept abrupt, gradual and recurring (medium); volatility abrupt (medium); and new **strong** versions: R² = 0.20 with full reversal of the momentum terms (stale model 25% worse).

### J.1 Design

| ID and type | Question, hypothesis | Varied | Held constant / control | Streams and seeds | Families | Policies | Budget, D, time | Runs |
|---|---|---|---|---|---|---|---|---:|
| **E1** diagnostic | RQ1; H-F1, H-F2 | 11 model settings; 3 start years; signal R² | Zero and training mean | 10 stocks; synthetic none at R² 0.05 and 0.20, seeds 1000–1009 | Ridge, RF, GB (synthetic: Ridge, RF) | P0 | none; 0 | 370 |
| **E2** synthetic | RQ2; H-D1, H-D2 | Detector, threshold, scenario, D {0,1,5,20} | No-drift streams | 8 scenarios × seeds 1000–1019 (thresholds from 1000–1009 only) | Ridge, RF | P0 error series; detectors offline | none | 320 |
| **E3** diagnostic | RQ4; H-P1 | Window W {250, 500, 750}; no refit / refit every 21 sessions / refits starting at the true change | P0 at same W | Medium and strong abrupt, seeds 1000–1009; 10 stocks (two schedules: none, every 21) | Ridge, RF | Oracle schedules | none; 0 | 480 |
| **E4** diagnostic | RQ3, RQ6; H-W1, H-W2 | Windows W0–W3 | Starting values, same streams | 10 stocks; none, medium, strong abrupt, seeds 1000–1009 | Ridge, RF | BAAP | moderate; 0; nominal | 320 |
| **E5** audit | RQ6; H-A1 | Accepted or rejected; δ_acc | Model in use at the time | The 243 stored attempts (208 distinct) | Ridge, RF, GB | BAAP-v1 | stored | 0 (208 refits) |
| **E6** selection | RQ4 | 61 settings: P2 18, P3 18, BAAP 18 + 1, P1 5, P0 1 | Same streams and budget | 10 stocks; none, medium abrupt, medium recurring, volatility: 5 seeds each from 1000–1009 | Ridge, RF; GB on stocks only | All | moderate; 0; nominal | 4,270 |
| **E7** ablation | RQ4, RQ6; H5 | A1–A9 + base | Tuned BAAP-v2 | 10 stocks; none, strong abrupt, volatility, seeds 1000–1009 | Ridge, RF | BAAP-v2 | moderate; 0; nominal | 800 |
| **E8** budget | RQ5; H-B1, H-B2 | K × B, 3 × 3 | Relaxed reference cell | GB: 10 stocks; RF: strong abrupt, seeds 1000–1009 | GB, RF | P1 (21), P2, BAAP-v2 | custom; 0; **measured** | 540 |
| **E9** full ten-stock validation | RQ4, RQ7; H-P2 | Policy, profile, D, family | P0, zero | 10 stocks | Ridge, RF, GB | P0, P1, P2, P3-ADWIN, P3-PH, BAAP-v1, BAAP-v2 | strict, moderate; 0, 5; **measured** | 780 |
| **E10** synthetic check | RQ2, RQ4; H-P1, H-P3, H-D2 | Policy, scenario, D | Streams not used for any choice | 6 scenarios, seeds **1010–1019**; D {1, 20} on strong abrupt | Ridge, RF | The same seven | moderate; 0, 5 (+1, 20); nominal | 1,960 |
| **E11** repeatability | RQ7; H-T1 | Repeat | Original run | 30 runs of E9 drawn by a fixed rule before E9 starts; plus replay of all measured runs | Ridge, RF, GB | as drawn | **measured** | 30 |
| | | | | | | | **Validation total** | **9,870** |
| **E12a** final, synthetic | H-P1, H-P3 | Policy, scenario | Frozen settings | 6 scenarios, test seeds 2000–2029; D=5 for two abrupt scenarios | Ridge, RF | P0, P1, P2, selected P3, BAAP-v2 | moderate; 0, (5); nominal | 2,400 |
| **E12b** final, real | H-F1, H-P2 | Policy, profile, D | Frozen settings | 10 stocks, 2022 onwards, **once** | Ridge, RF, GB | The same five | strict, moderate; 0, 5; **measured** | 540 |
| | | | | | | | **Final total** | **2,940** |

Notes:

- The eight E2 scenarios are none; medium and strong concept in three patterns; and volatility abrupt. E10 and E12a use none, medium abrupt, medium gradual, medium recurring, strong abrupt and volatility abrupt.
- "P0, P1, P2 …" in E9: P0 does not depend on the profile and runs once per D.

### J.2 Analysis

| ID | Main measures | Statistics | Main leakage risk and protection | Result is accepted or read as | Output | Hours |
|---|---|---|---|---|---|---:|
| E1 | RMSE and MAE ratio, correlation, variance ratio | Date-block bootstrap; correction over features | Choosing features by results → no feature or target changes | Upper limit < 1: skill. Otherwise "no evidence of skill" | `forecast_diagnostics.csv` | 0.7 |
| E2 | Detection rate, false alarms, delay, missed | Seed bootstrap; censored delay curves | Thresholds tuned on check seeds → split | Detector usable if false alarms ≤ 1 per 500 **and** detection on strong drift clearly exceeds the no-drift rate | `detector_operating_points.csv` | 0.8 |
| E3 | RMSE after the change | Paired by seed and stock | Oracle uses the true change → never compared as a policy | Largest gain that any policy could reach | `benefit_ceiling.csv` | 2.1 |
| E4 | Holdout against later advantage, attempts, first decision | Paired; bootstrap by stream | Choosing by RMSE → choice by bias and noise only | W1 confirmed if the gap includes 0 and is smaller than W0's | `window_comparison.csv` | 1.0 |
| E5 | Later advantage by decision | Noise-separating model; bootstrap by stream | Judging on selection data → later labels only | See H-A1 | `rejection_audit.csv` | < 0.2 |
| E6 | Mean RMSE, charged time | Selection rule; leave-one-out stability | Repeated use of validation → fixed grid, labelled | One frozen setting per policy and family | `tuning.csv`, `configs/frozen/` | 11.7 |
| E7 | As listed in H.5 | Paired; Holm over the nine ablations | None beyond E6 | H.5 last column | `ablations.csv` | 2.4 |
| E8 | Blocks by cause, deployments, RMSE | Two-way comparison with interaction | None | Manipulation check first, then I.2 | `budget_factorial.csv` | 2.8 |
| E9 | RMSE, MAE, budget and compute measures | As K, exploratory | Same data as E6 → labelled | Consistency across stocks and families | `validation_policy_comparison.csv` | 3.0 |
| E10 | RMSE after change, attempts, delay | Paired by seed | Seeds kept apart | Confirms or corrects E6 before the freeze report | `synthetic_check.csv` | 5.9 |
| E11 | Changed decisions, charged-time ratio | Proportion with exact interval | None | Replay 100% identical; repeats reported | `repeatability.csv` | 0.1 + 4.2 replay |
| E12 | As K | Confirmatory tests | **Lock, section L** | As pre-registered | `final_results.csv`, tests, figures | 14.3 |

### J.3 Why this is smaller than 20,730 runs

**The old number left out tuning.** The approved selection protocol (all 11 scenarios, 20 seeds, 54 settings, 4 families) adds 2,160 real and 47,520 synthetic runs. The like-for-like total is about **70,400** runs, against **12,810** here. [C]

| Reduction | Why it is safe |
|---|---|
| Linear regression only as a stored reference | Practically identical to Ridge in the pilot (1.0375 and 1.0369) |
| Gradient boosting only on real stocks | It had the weakest synthetic result; random forest already represents trees there |
| 6 instead of 11 scenarios in the main comparison | Covariate drift leaves the concept unchanged; gradual and recurring volatility add no new question |
| Delay sweep on one scenario | H3 concerns detection, which needs detectable drift |
| Relaxed profile dropped from E9 and E12 | The custom budgets of E8 answer the question better |
| Detector settings evaluated offline | Same result, no run needed |

**Not reduced:** ten stocks, 30 final seeds, both delays, all policies, and the ablations.

**What is given up:** conclusions about covariate drift, and about gradient boosting on synthetic streams.

---

## K. Statistical methodology

### K.1 Outcomes

**Primary outcome.** Mean over stocks, and then over the three families with equal weight, of the relative RMSE difference between BAAP-v2 and the named baseline; real test period, strict profile, D=0. RMSE is kept because the approved protocol selects and tests on it; MAE is always shown beside it.

**Meaningful improvement.**

| Claim | Threshold | Reason |
|---|---|---|
| "More accurate" | ≥ 0.5% lower RMSE, interval excluding 0 | At R² = 0.05 even a perfect model gains only 2.5% over zero; 0.5% is a fifth of that |
| "Not worse" | Less than 1% higher RMSE | Approved margin of H2 |
| "Has forecasting skill" | RMSE ratio to zero < 1, interval excluding 1 | Formal reference |

### K.2 What ten stocks can show [C]

Smallest true difference detectable with 80% power, from the spread in Phase 3 and 4 (independent stocks assumed, so this is optimistic):

| Comparison with P0 | Spread over stocks | Detectable with 10 stocks |
|---|---:|---:|
| BAAP, random forest | 0.21% | 0.2% |
| P1, random forest | 0.68% | 0.7% |
| BAAP, gradient boosting | 1.04% | 1.0% |
| P1, gradient boosting | 1.57% | 1.6% |
| P1, Ridge | 8.0% | not informative |

The 1% margin is workable for random forest and borderline for gradient boosting. Ridge results are dominated by a few stocks.

### K.3 Methods

- **Pairing:** the same stock or seed, the same sessions, the same delay and budget.
- **Real stocks are not independent,** because they share market days. Main intervals therefore resample blocks of dates jointly for all ten stocks (block length 20; 10 and 40 as sensitivity; 10,000 samples). The approved resampling over stocks is reported as well.
- **Synthetic:** resampling over seeds, plus the approved Wilcoxon signed-rank test.
- **Per stock:** Diebold–Mariano test on the forecasts, as approved.
- **Effect sizes:** relative difference, median paired difference, rank-biserial correlation, and number of stocks improved.
- **Always shown:** each stock, each year, each family; never a pooled mean alone.

### K.4 Multiple testing

**Three confirmatory tests, corrected with Holm:**

1. H-P2: accuracy not worse by 1% **and** no more deployments (both must hold).
2. H-P1: BAAP-v2 against P0 after a strong abrupt change, synthetic test seeds.
3. H-F1: best family, named on validation, against zero on real stocks.

Everything else is secondary or exploratory, labelled so, and corrected within its table.

**If P0 is the best baseline,** BAAP cannot use fewer updates than zero. H-P2 would then fail on real data, and the finding would be that not retraining is the better choice. This is accepted in advance.

---

## L. Data and leakage safeguards

### L.1 Verification of the data path

| Item | State | Source |
|---|---|---|
| Chronological split | Warm-up 2015; initial pool to 2018; validation 2019–2021; test from 2022 [V] | `data/partitions.py`, A-21 |
| Test rows | Not decoded by the stream loader; a label that falls into the test period is withheld [V] | `streams/data.py` |
| Synthetic test seeds | 2000–2029 refused by the loader [V] | `streams/data.py` |
| Label delay | Training rows come only from released labels [V] | `LabelGate.training_rows`, `.take_feedback` |
| Feature timing | Every window ends at session t; the target is t+1 [V] | `features/core.py` |
| Missing observations | No filling; affected sessions are left out for every policy alike [V] | `features/core.py` |
| Coverage | 675 to 717 scored sessions per stock in validation, of 739 [V] | stored forecasts |
| Corporate actions | 12 share-basis days excluded; adjustment rules fixed in A-20, A-24, A-25 [V] | `docs/DATA_CARD.md` |
| Provenance | One build of record with hashes, `build-20261219T135331Z-b39f2445`. 29,126 of 29,440 returns are labelled unverified, an accepted limitation [V] | `docs/DATA_CARD.md` |
| Duplicates | Checked by the Phase 1 build; not repeated here [R] | `data/checks.py` |
| Training and holdout | Holdout is the latest 40 labelled rows, never in the candidate's training rows [V] | `split_holdout` |

**New leakage risks in Phase 5:** true change points must reach only the oracle of E3; shadow forecasts must never reach a policy; the scaling constant of P3 must use only rows before the stream starts. Each gets its own test and its own deliberate break.

### L.2 Is the stream long enough?

With W1, 120 of 739 sessions pass before the first decision, and the last 63 cannot be fully evaluated. About 556 sessions remain: enough for four to five decisions per stream, not for conclusions about a single stock. The test period (about 1,221 sessions) allows up to ten. Alternatives if E4 shows too few decisions: W3, or pooling results over stocks only. Shorter windows are not recommended because the noise would rise further.

There is also a limit that no policy can remove: with a 750-session window, a refit needs about **220 new sessions** before half of the harm of an abrupt change is gone (74 with a 250-session window, at the price of more estimation noise) [C]. E3 measures this.

### L.3 Final-test lock

1. The final stage is added as separate code that refuses to run without a freeze file.
2. The freeze file holds the hashes of the code commit, frozen settings, data manifest, analysis script and this protocol with its named baseline.
3. The analysis script is first run completely on validation results.
4. **You give one explicit go-ahead.** E12 is the one step that is not started automatically.
5. Each planned final run is carried out once. A run that fails technically may be resumed with the same freeze file; the reason is logged. Results are opened only when all runs are complete.
6. After that, nothing is tuned. Any later change is reported as exploratory and cannot claim this test as confirmation.

---

## M. Runtime and schedule

### M.1 Compute budget [C]

| Block | Runs | Candidate fits (approx.) | Hours |
|---|---:|---:|---:|
| Diagnostics E1–E4 | 1,490 | 14,100 | 4.6 |
| Tuning E6 | 4,270 | 22,000 | 11.7 |
| Ablations and budgets E7–E8 | 1,340 | 9,100 | 5.2 |
| Full validation, check, repeats E9–E11 | 2,770 | 16,900 | 9.0 |
| **Validation** | **9,870** | **62,100** | **30.5** |
| Final E12 | 2,940 | 26,800 | 14.3 |
| Replay of 1,890 measured runs | – | – | 4.2 |
| Calibrations (about 80) | – | 560 | 0.8 |
| **Total** | **12,810** | **≈ 89,500** | **≈ 50** |

**Assumptions.** Per run: random forest 16.5 s, gradient boosting 2.2 s, Ridge 0.3 s before refits; 0.57 s per tree fit; 0.65 s storage; 4.3 s more for a worker. Test streams are 1.65 times as long. The source is the same laptop in Phases 3 and 4. Real time could differ by about a third either way, more if the laptop sleeps or throttles.

**Charged against uncharged.** Under 30% of run time will be charged fitting; for the random forest most time is forecasting.

**If nominal time is not approved,** the workers add about 13 hours.

**Possible saving, not counted:** forecasting all sessions of one model version in one call would cut the random forest's time sharply. It would be used only if the forecasts are byte-identical to the stored Phase 3 runs.

### M.2 Running it on Windows

- **No long blind runs.** Batches of at most about 2–3 hours, each after a smoke test of a few minutes that uses every family and policy of the batch.
- **Resumable:** completed runs are kept and skipped; an interrupted run is repeated from its start. This already works for Phase 4 runs.
- **Progress** is printed with the measured pace and remaining time after the first runs.
- Measured-time batches (E8, E9, E11, E12b) run alone on mains power; nominal batches may share the machine.

| Step | Content | Machine time |
|---|---|---:|
| 1 | Implementation acceptance, smoke tests, compatibility with Phases 3 and 4 | about one evening |
| 2 | E1–E5 | 5 h in 2–3 batches |
| 3 | E6 | 12 h in 5 batches |
| 4 | E7, E8 | 5 h in 2 batches |
| 5 | E9–E11 and replay of E8 and E9 | 12 h in 5 batches |
| 6 | Freeze, your go-ahead, E12 and replay | 16 h in 6–7 batches |

These are machine hours, not a promised completion date.

### M.3 Reproducibility

| Requirement | How |
|---|---|
| Immutable configuration | Strict loader and hash, as in Phase 4; frozen files for E9 onwards |
| Data | Build manifest hash and generator configuration hash in each run |
| Models | Parameter and training-window hash per version |
| Seeds | Stream seed and model seed stored separately; one model seed per run |
| Time | Calibration record and timing trace; nominal runs state the nominal cost |
| Replay | All measured runs; must be identical |
| Repeats | 30 chosen by rule before the first run |
| Environment | Existing fingerprint (A-40, A-49) |
| Run identity | Existing write-once run folders and index; outputs with digests |
| Failures | Every failed or missing run is listed in the report |

---

## N. Risks and contingencies

| # | Risk | Severity | Likelihood | How it is noticed | Mitigation | If it happens | Owner input |
|---|---|---|---|---|---|---|---|
| 1 | No model beats zero | High | **Very high** | E1 | Zero stays the reference; positive control | Report it. Policies are still compared for cost and stability; mechanism evidence comes from synthetic data | No |
| 2 | Detectors never fire | Medium | High as configured, low once scaled | E2 | Scaling, false-alarm target | Report the detector as unsuitable | Yes, decision 3 |
| 3 | BAAP rarely adapts | Medium | High with W1 | Attempts per run in E4 | Strong scenarios, W3 as alternative | Report as behaviour; compare with P0 | No |
| 4 | Biased acceptance | High | **Certain in v1** | E4, E5 | W1, own reference, cooldown 40 | If a gap remains, use W2 | Yes, decision 2 |
| 5 | Separate windows leave too few observations | Medium | Medium | Decisions per stream | Pooling over stocks | W3, with the limitation stated | No |
| 6 | Tuning fits the validation data | High | High | Leave-one-out stability, E10 | 18 settings, seed split | Show the starting value beside it | No |
| 7 | Stocks respond differently | Medium | High | Per-stock tables | No pooled claim alone | Report spread; no explanation after the fact | No |
| 8 | Timing changes decisions | Medium | Medium near the limits | E11, nominal against measured | Replay; repeats | Report the share; drop claims that depend on it | No |
| 9 | Count limit stays inactive | Medium | Certain in the profiles | Manipulation check | Custom budgets | Report "not independent in the profiles" | No |
| 10 | Overhead exceeds fitting cost | Medium | Certain for Ridge | Separate columns | Claims only for tree models | State that the budget covers a small share of compute | No |
| 11 | Too many comparisons | High | High | Count of tests | Three confirmatory tests | Everything else exploratory | Yes, decision 1 |
| 12 | Final-test leakage | **Critical** | Low | Loader refusal, freeze file, tests | Section L.3 | Stop; the test loses its confirmatory status and this is reported | Yes, go-ahead before E12 |
| 13 | Phase 3 or 4 compatibility breaks | High | Low | 800 and 444 stored runs compared | New modules; no changed defaults | Stop and repair before any experiment | No |

**Valid conclusions include:** simpler policies are better; no adaptation helps; the data has too little signal; budgeting saves compute without improving accuracy; some detectors are unsuitable.

---

## O. Milestone plan

Your M5a–M5f structure holds, with four changes:

1. Diagnostics can change what is worth building, so the **benefit ceiling (E3) comes before tuning**.
2. Detector thresholds move ahead of the redesign, because BAAP needs them.
3. Validation and final test are separated, because only the final test needs your go-ahead.
4. All code is accepted on Windows **once** before the long batches, so no batch waits on untested code.

| Milestone | Content | Depends on | Gate to continue |
|---|---|---|---|
| **M5a** Audit and tools | Corrected documents; frozen benchmarks; statistics, drift metrics, strong scenarios, nominal time, grid runner; E5 | Decisions 1–5 | Stored Phase 3 and 4 runs reproduced; E5 refits match the recorded holdout errors |
| **M5b** Diagnostics | E1, E2, E3 | M5a | Positive control beats zero. **If not: stop, the pipeline is at fault.** Thresholds fixed |
| **M5c** Redesign | BAAP-v2, shadow log, E4 | M5b | All leakage breaks caught; window design fixed by its rule |
| **M5d** Tuning and ablation | E6, selection, freeze of settings, E7 | M5c | Selection reproduced from stored results; no dead grid |
| **M5e** Budgets | E8 | M5d | Manipulation check reported |
| **M5f** Validation | E9, E10, E11, analysis script, freeze file | M5d, M5e | Replay 100%; complete tables; your go-ahead for E12 |
| **M5g** Final test and report | E12, report, status update | M5f and go-ahead | Report regenerated from stored results |

Negative research results never stop the work. Only failed correctness gates do.

---

## P. Acceptance matrix

### P.1 By research question

| Question | Experiment | New code or configuration | Required test | Result file | Statistics | Read as | Reproducibility | Final test? |
|---|---|---|---|---|---|---|---|---|
| RQ1 | E1, E12b | Start-year option, model grid | No row after the start year in training | `forecast_diagnostics.csv` | Date blocks | H-F1, H-F2 | Deterministic | Yes |
| RQ2 | E2, E10 | Scaled P3, drift metrics, strong scenarios | Scale uses past rows only; offline and live detector agree | `detector_operating_points.csv` | Seeds, censored delay | H-D1, H-D2 | Deterministic | Synthetic only |
| RQ3 | E4 | BAAP-v2 | Trigger, detector and holdout share no label | `window_comparison.csv` | Paired | H-W1, H-W2 | Nominal, deterministic | No |
| RQ4 | E3, E6, E7, E9, E10, E12 | Grid runner, ablation switches, freeze | Each ablation changes only its part; enforcement stays on | `policy_comparison.csv` | K | H-P1–H-P3 | Trace and replay | Yes |
| RQ5 | E8 | Custom-budget plan | Blocks by cause from stored values | `budget_factorial.csv` | Interaction | H-B1, H-B2 | Trace and replay | No |
| RQ6 | E4, E5, E7 | Shadow log, refit check | Shadow never changes a run | `rejection_audit.csv` | Noise-separating model | H-A1 | Refit equals record | No |
| RQ7 | E9, E11 | Nominal time | Nominal and measured agree when the trace equals τ_ref | `repeatability.csv` | Proportions | H-T1 | Replay and repeats apart | Yes, compliance only |

### P.2 By kind of acceptance

| Kind | Accepted when | Does **not** depend on |
|---|---|---|
| **1. Engineering correctness** | Windows suite passes; all new deliberate breaks caught; stored Phase 3 and 4 runs reproduced; replay identical; no inadmissible fit | Any forecast result |
| **2. Experimental validity** | All planned runs present or listed as missing; seed split and freeze respected; no dead grid; manipulation checks reported; selection regenerated from files | Whether BAAP wins |
| **3. Forecasting effectiveness** | A clear answer to H-F1: skill, no evidence, or practically equal to zero | – |
| **4. Research contribution** | Each of RQ1–RQ7 has an answer with interval and limits, negative answers included | The direction of the answers |

A passing test suite satisfies only the first row. Validation results alone support no claim of general superiority.

---

## Q. Final verdict

### 1. Approved baseline (no further approval needed)

- Phase 4 as signed off at `f32d8a7`, `387d525` and `d1a55fe`, merged as `f72c862`.
- BAAP-v1, its starting values and the three budget profiles, unchanged.
- Ten stocks, next-day total return, 18 features, training window 750.
- Chronological partitions; test period and seeds 2000–2029 locked.
- Zero forecast as the formal reference; P0 as the no-retraining policy.
- One budget per run; only fitting is charged; uncharged time is reported separately.
- 18 selectable settings per policy; selection by mean validation RMSE, moderate profile, D=0.
- Measured-time runs replay from their trace; Windows is the acceptance environment.
- One implementation run, one phase-end review, and a stop only for blockers, failed critical gates or unapproved material decisions.

### 2. Decisions requiring owner review

| # | Decision | Alternatives | Recommendation |
|---|---|---|---|
| **1** | **Hypotheses and primary outcome** (closes P-13) | (a) D and K as written: three confirmatory tests, 0.5% for improvement, 1% for "not worse", intervals by date blocks. (b) H1–H6 alone with resampling over stocks | **(a).** Ten stocks share market days; resampling stocks alone ignores that |
| **2** | **BAAP-v2 windows** | (a) W1: separate windows, own reference, cooldown 40, as a new policy beside v1. (b) W2, longer holdout. (c) Tune v1 as it is | **(a).** Removes the bias without changing the budget machinery. (c) would tune a rule already known to be biased |
| **3** | **P3 settings** | (a) Keep the approved P3 as reference and add the scaled P3, with thresholds set by false-alarm rate. (b) Only lower the thresholds. (c) Keep the dead grid | **(a).** (b) can repair Page–Hinkley but not ADWIN. (c) would be an unfair comparison in BAAP's favour |
| **4** | **Strong synthetic scenario** | (a) Add R² = 0.20 with full reversal, and W {250, 500} in E3. (b) Stay with the approved levels (R² up to 0.10, medium change) | **(a),** always labelled as a positive control and not as realistic. With (b), a null result could not be told apart from an undetectable change |
| **5** | **Experiment size and nominal time** (closes P-24) | (a) 12,810 runs, about 50 h, nominal time where time is not the question. (b) The same with measured time everywhere, about 63 h. (c) The original design, about 70,400 runs including tuning | **(a)** |

The final test needs **one later go-ahead** after the freeze (L.3). It is not requested now.

### 3. Implementation readiness

**Yes, conditionally.** One continuous Phase 5 implementation can be prepared safely once decisions 1–5 are settled. The engine, stored evidence, leakage protection and replay are in place. What is missing is additive: a new policy version, a scaled detector input, scenarios, a grid runner, statistics and the locked final stage. No Phase 4 default has to change.

Conditions:

1. The laptop fetches `f72c862`, and a new worktree is made from it when you authorise the start.
2. The run pauses by itself only if the positive control fails, compatibility breaks, or the lock is touched.
3. The one planned stop is before the final test.

**The plan ends here. Nothing has been implemented.**
