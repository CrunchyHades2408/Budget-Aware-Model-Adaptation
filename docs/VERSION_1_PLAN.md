# Version 1: Final Implementation Plan and Acceptance Criteria

Budget-Aware Model Adaptation for Financial Time-Series Forecasting in the Indian Equity Market

Prepared 2 January 2027 for the first review on 9 January 2027.

**Status:** scope approved by the owner on 2 January 2027. **This is the implementation reference. Implementation authorised by the owner on 2 January 2027, 01:19 IST (A-119).** This plan replaces sections 4, 6, 7 and 8 of the earlier roadmap. Version 2: `VERSION_2_ROADMAP.md`.

---

## 1. Final amendments included in this version

| # | Amendment | Where |
|---|---|---|
| 1 | Overhead summary and reproducibility checklist are essential again; mandatory dashboard views are named | 7.3, 7.4, 7.5 |
| 2 | "All runs stored" now refers to a frozen final execution set; essential and optional runs are separated | 4.3, P5-2, 8.3 |
| 3 | Main comparison family defined; all Version 1 results are exploratory | 5.3, 5.4 |
| 4 | Clear pass and fail paths for Gate S | 3.4 |
| 5 | Register of all seeds; 900–909 are consumed | 3.5 |

Everything else is unchanged from the previous version.

---

## 2. Scope and phase status

### 2.1 Status wording to be used everywhere

| Phase | Status today | Wording after Version 1 is accepted |
|---|---|---|
| 1 to 4 | Signed off and merged into `main` (`f72c862`) | Unchanged |
| 5 | Not started | "**Version 1 delivered under documented reduced scope.** Open: tuning and frozen settings, reserved final test, full ablations and sensitivity" |
| 6 | Not started | "**Version 1 delivered.** The audit covers the Version 1 state and must be repeated for Version 2" |
| 7 | Not started | "**Version 1 delivered under documented reduced scope.** Open: complete research paper" |

The words "completed" and "signed off" are not used for Phases 5 to 7 in Version 1. `PROJECT_SPECIFICATION.md` keeps its original text and gets a dated note beside it.

### 2.2 Original requirements that stay open

| Requirement | Source | Status in Version 1 |
|---|---|---|
| Validation tuning grids and frozen settings | Specification §13, Phase 5 | **Not done.** All policies use approved starting settings |
| Evaluation on the reserved test period | Specification §6.2 | **Not done. Locked** |
| Complete research paper draft | Specification §13, Phase 7 | **Not done.** A technical report is delivered |
| All planned ablations | Policy design §9 | **Partly:** 4 of the 7 originally planned |
| Four feedback delays | A-37 | **Partly:** 0 and 5 sessions |
| All 11 core drift scenarios | Synthetic design §5 | **Partly:** 5, plus the strong artificial one |

This table will appear in the decision log, the phase status, the report and one slide.

### 2.3 Unchanged

P0, P1, P2, P3 and BAAP-v1 with their approved settings; the three budget profiles; ten stocks; the forecast target; the 18 features; the data partitions; the test lock.

---

## 3. Strong synthetic positive control

### 3.1 Definition

| Item | Value |
|---|---|
| Change | Abrupt; momentum terms of the signal are reversed |
| Signal strength | R² = 0.20 (approved levels are 0.02, 0.05 and 0.10) |
| Size of the change | 0.4596 of the outcome variance; a stale model is in theory about 25% worse than the best model |
| Position | One change in the middle 60% of the validation segment, as approved |
| Label | "**Artificial positive control**" in every table, figure and slide |
| Configuration | A separate file. `synthetic_drift.yaml` and its approved levels are not changed |

### 3.2 Feasibility check, already done

**What I did.** I ran the existing engine, unchanged, in my own workspace with ten **development seeds (900–909)** that belong to neither the validation nor the test seeds. Every fit was given the same artificial cost. Settings: moderate profile, D=0. These numbers are for design only and will not appear as results.

RMSE after the change, compared with P0 (negative is better):

| Policy | Ridge | Seeds better | Random forest | Seeds better |
|---|---:|---:|---:|---:|
| P1 periodic | **−5.5%** | 10 of 10 | **−4.4%** | 10 of 10 |
| P2 error threshold | −3.8% | 8 of 10 | −2.6% | 10 of 10 |
| BAAP-v1 | −2.4% | 7 of 10 | −1.4% | 7 of 10 |
| P3, both detectors | 0.0% | no update | not run | – |

Comparison scenarios, mean difference to P0:

| Scenario | P1 | P2 | BAAP-v1 |
|---|---:|---:|---:|
| Same signal, **no** change, Ridge | −0.1% | −0.3% | +0.1% |
| Same signal, **no** change, random forest | +0.2% | −0.1% | +0.1% |
| Approved medium change, Ridge | 0.0% | −0.4% | +0.1% |

**What this tells us**

- The control works: P0 is better than zero before the change (RMSE ratio 0.88) and worse after it (1.08 Ridge, 1.05 random forest). Retraining repairs part of the harm.
- It is specific: without a change, nothing comparable appears.
- **The approved medium change shows no clear benefit for any policy.** Without the strong scenario, Version 1 could not show adaptation at all.
- BAAP-v1 adapts, but here it gains **less** than P1, with far fewer deployments (about 2 against 11). This is an early indication, and the review must not promise more.
- P3 stays silent even here, as expected.

### 3.3 Gate S: criterion before the full batch

Gate S runs on Windows with measured fit times and **fresh seeds 910–919**, so that it does not repeat the seeds used to choose the limits. Seeds 1000–1009 stay untouched for the experiment.

**Runs:** strong scenario × 10 seeds × Ridge and random forest × P0, P1, P2, BAAP-v1 (80 runs); same signal without a change × P0, P1 (40 runs).

| ID | Must hold, for Ridge and for random forest | Development value | If it fails |
|---|---|---|---|
| **S1** The scenario works | P0's mean RMSE ratio to zero is below 1 before the change and above 1 after it | 0.88 → 1.05 to 1.08 | **Stop** |
| **S2** Adaptation can help | P1 beats P0 after the change in at least 8 of 10 seeds **and** by at least 2% on average | 10 of 10; 4.4% and 5.5% | **Stop** |
| **S3** The effect is specific | Without a change, P1 differs from P0 by less than 1% on average | −0.1% and +0.2% | **Stop** |
| **S4** BAAP-v1 can complete its cycle | Trigger, fit, acceptance and deployment after the change in at least 5 of 10 seeds | 7 and 10 of 10 | **Stop and examine the function** |
| **S5** Rules hold | No inadmissible fit; replays identical | – | **Stop** |

**BAAP-v1's accuracy is deliberately not a criterion.** Otherwise the experiment would start only if BAAP-v1 looks good.

### 3.4 What happens after Gate S

| Outcome | Action |
|---|---|
| **S1 to S5 pass** | Continue with the strong-drift runs of X2 and X4 as planned |
| **S5 fails** | This is a correctness failure. **No experiment starts** until it is corrected |
| **S1, S2, S3 or S4 fails** | The strong-drift runs wait. I look for an implementation defect. X1, X3 and the other X2 scenarios may go on, unless the defect could affect them too |
| → a defect is found | It is documented with evidence and a test, then corrected. Gate S is repeated in full with the **same** seeds, limits and settings. Both results are kept |
| → no defect is found | **The negative result is kept and reported.** The strong-drift runs (240 in X2, 80 in X4) are not started and are listed as omitted because of Gate S. Version 1 then states that its positive control for adaptation was not confirmed |

**Never allowed:** changing seeds, limits, scenario strength, policy settings or model settings to obtain a pass; repeating the gate without a documented defect; leaving out single seeds.

### 3.5 Seed register

| Seeds | Role | Status | May be used for |
|---|---|---|---|
| **900–909** | Exploratory, design only | **Consumed** on 2 January 2027 for section 3.2, before implementation | Nothing further. Never a result |
| **910–919** | Gate S | Unused. Use begins only with your authorisation | The pass or fail decision of Gate S only |
| 1000–1009 | Approved validation seeds | 1000–1004 partly used in Phases 3 and 4 | X2 and X4 |
| 1010–1019 | Approved validation seeds | No experiment so far (a few appear in unit tests of the generator); kept for Version 2 | No experiment in Version 1 |
| 2000–2029 | **Reserved test seeds** | **Locked** | Not used in Version 1 |

- Results from different roles are never pooled, averaged or shown in one comparison.
- Gate S runs are stored under their own experiment name, apart from X1 to X4.
- The Version 1 loader accepts 910–919 only for Gate S and 1000–1009 only for X2 and X4. It refuses all others, including 900–909.
- The decision log will record 900–909 as consumed, with date, purpose and the numbers of section 3.2.

---

## 4. Experiment programme and exact counts

### 4.1 Unique experiment runs

Validation data only. Measured fit times. Six configurations: P0, P1, P2, P3-ADWIN, P3-Page–Hinkley, BAAP-v1.

| ID | Design | Unique runs | Hours |
|---|---|---:|---:|
| **X1** Real stocks | 10 stocks × 3 families × 6 configurations × {moderate D=0, moderate D=5, strict D=0} | 540 | 1.9 |
| **X2** Drift types and controls | 6 scenarios × seeds 1000–1009 × Ridge, random forest × 6 configurations, D=0 (720); strong scenario also D=5 (120) | 840 | 3.4 |
| **X3** Separate budget limits | 10 stocks, gradient boosting × P1 (every 21 sessions), P2, BAAP-v1 × K {3, unlimited} × B {3.5 fits, unlimited} | 120 | 0.3 |
| **X4** Sensitivity and ablation | 8 changes to BAAP-v1 × (10 stocks, gradient boosting + 10 strong-drift seeds, random forest) | 160 | 0.7 |
| | **Total unique** | **1,660** | **6.3** |

- **X2 scenarios:** no drift; volatility abrupt; concept abrupt, gradual and recurring (medium); concept abrupt strong.
- **X4 changes:** κ = 0 (A1); alarm ignored (A2); every completed candidate deployed (A3); no cooldown (A5); δ_acc 0; δ_acc 0.02; τ₀ 0.02; τ₀ 0.10. The unchanged BAAP-v1 comes from X1 and X2 and is **not run again**. These are the 20 runs removed.
- The unlimited values are finite numbers that cannot be reached, because the budget code accepts only finite limits.
- In X1, the 30 strict P0 runs give the same forecasts as the moderate ones, because P0 never updates. They are stored for complete tables and never counted as additional evidence.

### 4.2 All executions

| Kind | Number | What it is | Counts as evidence? | Hours |
|---|---:|---|---|---:|
| Unique experiment runs | **1,660** | X1 to X4 | Yes, exploratory | 6.3 |
| Independent repeats | **24** | The same runs executed again with new timings | For repeatability only | 0.1 |
| **Experiment executions** | **1,684** | | | **6.4** |
| Calibrations | **150** | 30 real and 120 synthetic stream–family pairs, each with 7 fits (1,050 fits) | No | 1.5 |
| Replays | **170** | Recalculation of stored runs from their timing trace | For reproducibility only | 0.4 |
| **X programme, total** | | | | **8.2** |
| Gate S | **120** runs and 40 calibrations | Section 3.3 | No | 0.9 |
| **Everything** | | | | **≈ 9.1** |

**Runtime estimate: about 9 hours; plan for 12.** The basis is the Phase 4 run times on your laptop (Ridge 4.7 s, gradient boosting 8.2 s, random forest 22.9 s per run, plus 0.7 s; 35 s per calibration; 7.9 s per replay). The higher figure adds one third for uncertainty. Test suites and acceptance are not included; they are in section 8.

### 4.3 Final execution set

| Part | Runs | Status |
|---|---:|---|
| X1 moderate, D=0 and D=5 | 360 | **Essential** |
| X2, all six scenarios, D=0 | 720 | **Essential** |
| X3 | 120 | **Essential** |
| X4 on real stocks | 80 | **Essential** |
| **Essential unique runs** | **1,280** | Never cut for time |
| X4 on strong-drift seeds | 80 | Optional |
| X2 strong scenario, D=5 | 120 | Optional |
| X1 strict, D=0 | 180 | Optional |
| **All unique runs** | **1,660** | |

**Rules**

1. The execution set is written down and frozen **after Gate S and before the first X run**. It starts with all 1,660 unique runs, less any runs omitted under section 3.4. Strong-drift runs that still wait for a decision are listed as waiting and are added or omitted once, when Gate S is decided.
2. An optional part can be removed only as a whole, under section 8.3, and **before its first run has started**. Results seen so far are never a reason. Each removal is a dated entry with the reason.
3. What remains is the **final approved execution set**. Every run in it must be stored.
4. A run that fails is stored as failed and reported. It is repeated only after a documented technical cause has been removed, and both records are kept.
5. The 24 repeats and 170 replays are drawn by a fixed rule from the **essential** runs when the set is frozen: 8 repeats per family, replays from all four experiments. Time cuts therefore never reduce them.

---

## 5. Statistical method

### 5.1 What a pair is

A **pair** is two policies on the same stream with the same model family, delay and budget, scored on the same sessions. The quantity is the difference of the logarithms of RMSE, in effect the relative difference in percent.

| Experiment | Unit | Number of pairs | Are the units independent? |
|---|---|---:|---|
| X2, X4 synthetic | One **seed** = one generated stream | 10 | **Yes.** Each seed has its own noise and change position |
| X1, X3, X4 real | One **stock** | 10 | **No.** Stocks share market days |

- Ridge and random forest on the same seed are **not** two independent units. Families are tested separately and never pooled to 20.
- Sessions within a stream are not units.
- The same applies to scenarios: they share seeds and are evaluated separately.

### 5.2 Why ten seeds

The smallest possible p-value matters here. The test is the exact two-sided Wilcoxon signed-rank test, and its limit depends on the number of pairs:

| Pairs (seeds) | Smallest possible p | Largest group of tests that can still reach 5% after Holm correction |
|---:|---:|---:|
| 5 | 0.0625 | none |
| 7 | 0.0156 | 3 |
| **10** | **0.0020** | **25** |

With five seeds, no test could ever pass at 5%. With ten, a test can pass if its group stays small.

**Correction to the earlier plan.** One group for the whole X1 table would have contained 27 tests, and for X2 at D=0 even 36. Both are above 25, so no test could have passed. The groups are now fixed in section 5.3. **Smaller groups do not make the evidence stronger.** They only keep each table readable; section 5.4 says what that means for the conclusions.

### 5.3 Comparison families, fixed in advance

**Main family (exploratory).** Eight tests, corrected **together** with Holm. All use RMSE after the change, strong scenario, D=0, seeds 1000–1009:

- P1 against P0, for Ridge and random forest (2): can adaptation help at all?
- BAAP-v1 against P0, P1 and P2, for Ridge and random forest (6): what does BAAP-v1 add?

**Main real-data comparison (descriptive).** X1, moderate, D=0: BAAP-v1 against P0, P1 and P2 in three families. Nine date-block intervals, without a claim of significance.

**Secondary comparisons (exploratory).**

| Experiment | Main quantity | Holm group | Tests | Role of the p-value |
|---|---|---|---:|---|
| X2, five other scenarios at D=0, and strong at D=5 | RMSE from the first change to the end; without drift, the whole stream | 6 per scenario | 36 | Screening only |
| X4, strong-drift seeds | RMSE after the change | 8 changes against the base | 8 | Screening only |
| X1, all three settings | RMSE over all scored sessions | 9 per setting | 27 | Descriptive only; intervals over dates are the evidence |
| X4, real stocks | RMSE over all scored sessions | 8 changes against the base | 8 | Descriptive only |
| X3 | Deployments, blocks by cause, RMSE | – | none | Ten values per cell and the interaction per stock |

### 5.4 How results may be interpreted

**No Version 1 result is confirmatory.** This holds for the main family too. The data are validation data, and the design was made after earlier validation results were known.

- **Holm in separate groups does not control errors across Version 1.** With the main family there are 52 tests on synthetic streams in 8 groups. Even if no policy differed from another, there would be up to a 40% chance that at least one group shows a false finding. The report states this beside the tables.
- **As a check, Holm is also applied to all 52 tests together.** With ten seeds, the smallest possible corrected value is then 0.10, so no single result can pass. Version 1 therefore cannot prove any single difference across the whole programme. This is a limit of the design and will be said openly.
- **The number of tests made is always reported,** not only those that passed.
- **Wording:** a result that passes its group is called "an exploratory indication". The words "significant", "proven", "confirmed" and "superior" are not used for policy comparisons.
- **Consistency counts more than one p-value:** size, interval, number of seeds or stocks with the same sign, and agreement between families.
- **Confirmation** needs Version 2: frozen settings, a small family fixed beforehand, and the reserved test.

### 5.5 Rules for calculation

- **Intervals:** 95%, 10,000 samples. For stocks: blocks of 20 dates, drawn jointly for all stocks; 10 and 40 as a check. This moves from Version 2 into Version 1, because resampling stocks as if they were independent would give intervals that are too narrow.
- **For stocks, the Wilcoxon p-value is descriptive only** and never the basis of a claim.
- **Equal results:** if BAAP-v1 never deploys on a stream, it equals P0 and the difference is exactly zero. Such pairs are counted and shown, and left out of the Wilcoxon test. With fewer than six remaining pairs, no test is made. With seven pairs, a group of six tests can no longer pass at 5%; the report will say so instead of writing "no effect". The same limit applies to the main family.
- **P3:** the report states in how many runs it equals P0. It is tested only if it updates, in a separate table.
- **Meaningful:** at least 0.5% RMSE. An indication below that size is called "not relevant". Without an indication the result is "inconclusive", unless the whole interval lies within ±0.5%.
- **Always shown:** each seed or stock, MAE, and the ratio to the zero forecast.
- **Adaptation delay:** sessions from the change to the first deployment; streams without one are shown as such and not left out.

All Version 1 results carry the label "**validation data, untuned policies, exploratory**". This label also applies to the main family.

---

## 6. Implementation work

One branch from the verified `main` `f72c862`, in a new worktree. Existing worktrees and evidence stay untouched.

### 6.1 Phase 5

| Work | Notes |
|---|---|
| Record decisions; correct README, phase status, architecture text | First commit; includes the open requirements of 2.2 |
| Version 1 experiment plan and its strict loader | New module beside the Phase 4 one. Accepts seeds only as listed in section 3.5 |
| Strong scenario file | Separate from the approved configuration |
| BAAP-v1 variants for X4 | Parameter values where possible (A1: κ=0; A2: γ=1; A5: c=1). A3 needs one new switch. The default BAAP-v1 file and loader stay unchanged |
| Statistics and adaptation delay | Section 5; writes `statistical_tests.csv`, with the family, its size and the label "exploratory" or "descriptive" in every row |
| Tables and static figures | From stored runs only |

### 6.2 Phase 6

| Work | Notes |
|---|---|
| One command-line entry point | Plan, smoke check, gate, calibrate, run, replay, tables, figures, verify |
| Output-contract tests | Every file listed in specification §10.4 |
| **Overhead summary (essential)** | Charged fitting; worker start, calibration, evaluation, policy and total time, per model family |
| Clean-environment check | On Windows |
| **Reproducibility checklist (essential)** | Code, data, settings, seeds, environment, timing traces, replays, repeats; each item with its evidence |

### 6.3 Phase 7

| Work | Notes |
|---|---|
| Read-only result reader | No write, delete or run function |
| Dashboard with the ten agreed views | Mandatory views first (7.5); Streamlit in a separate environment; standard charts |
| Consistency test | Displayed values equal engine values |
| Report, slides, demonstration guide, handover notes | Each with the limitations and open requirements |

---

## 7. Acceptance criteria

**Every criterion marked ■ is essential. It cannot be cut, weakened or postponed for the deadline.**

### 7.1 Engineering and data integrity

| ID | Criterion |
|---|---|
| ■ E1 | The full Windows suite passes with no failure. Only the three known skips, plus any new skip with a stated reason |
| ■ E2 | All leakage tests pass, including new ones: no change point, seed role or later data reaches a policy |
| ■ E3 | Stored Phase 3 and Phase 4 results are reproduced |
| ■ E4 | Each new rule has a deliberate break, and every break is caught |
| ■ E5 | No inadmissible fit; no deployment after the budget is used up; every overrun is reported |
| ■ E6 | All 170 replays are identical |
| ■ E7 | Runs of record come only from a committed, clean state, with manifest, hashes, calibration and timing trace |
| ■ E8 | The loader refuses the reserved period and seeds 2000–2029. The code of the lock is **unchanged**, shown by comparison with `f72c862` |
| ■ E9 | The approved configuration files for policies, budgets and the generator are unchanged |

### 7.2 Phase 5, Version 1

| ID | Criterion |
|---|---|
| ■ P5-1 | Gate S was decided by its fixed limits before the strong-drift runs started. If it failed, section 3.4 was followed and the negative result is reported |
| ■ P5-2 | **Every run of the final approved execution set (4.3) is stored.** All 1,280 essential runs are in it, except strong-drift runs omitted under 3.4. Every omitted or failed run is listed with date and reason |
| ■ P5-3 | Every number in tables and report can be regenerated from stored runs |
| ■ P5-4 | Counts are always given as unique runs, repeats, replays and calibrations |
| ■ P5-5 | Tests follow section 5. Every table states its family, the number of tests and "exploratory" or "descriptive". Deviations are marked |
| ■ P5-6 | Positive and negative controls are reported, whatever they show |
| P5-7 | In X3, count blocks occur in the count-only cell and time blocks in the time-only cell. Otherwise the cell is reported as not informative |
| ■ P5-8 | Every result has the label from section 5.3; the open requirements are listed |
| ■ P5-9 | Seeds follow the register in 3.5; no table mixes seed roles |

### 7.3 Phase 6, Version 1

| ID | Criterion |
|---|---|
| ■ P6-1 | A fresh Windows environment is installed from the written instructions |
| ■ P6-2 | One documented experiment is reproduced in it; deterministic values are identical |
| ■ P6-3 | Engine and tests run without Streamlit |
| ■ P6-4 | All output-contract tests pass |
| ■ P6-5 | The overhead summary is complete and generated from stored runs |
| ■ P6-6 | The reproducibility checklist is complete; every item has evidence or is marked open |

### 7.4 Phase 7, Version 1

| ID | Criterion |
|---|---|
| ■ P7-1 | An automated test confirms that displayed values equal engine values |
| ■ P7-2 | The dashboard cannot start runs, train models or change files |
| ■ P7-3a | The seven mandatory views of 7.5 work, with run selection and table export |
| P7-3b | The three further views work. Any deferred view is named in the report, the handover notes and the dashboard itself |
| ■ P7-4 | Known synthetic changes and detected alarms are clearly separated; real data never shows "true drift" |
| ■ P7-5 | Report, slides and demonstration guide exist, with limitations and open requirements |
| P7-6 | The demonstration was rehearsed once from start to end; an offline backup exists |

### 7.5 Dashboard views

All ten views of the specification are planned. **Views deferred at this moment: none.**

| # | View | Status |
|---:|---|---|
| 1 | Actual against predicted returns | **Mandatory** |
| 2 | MAE and RMSE, with the zero forecast | **Mandatory** |
| 3 | Drift events: known synthetic changes against detected alarms | **Mandatory** |
| 4 | Decisions (retrain, wait, reject) with reasons | **Mandatory** |
| 5 | Use of the update-count budget | **Mandatory** |
| 6 | Use of the fitting-time budget | **Mandatory** |
| 7 | Comparison of all adaptation strategies | **Mandatory** |
| 8 | Comparison of forecasting models | Planned; may be deferred third |
| 9 | Retraining history | Planned; may be deferred second |
| 10 | Synthetic against real results | Planned; may be deferred first |

Views 1 to 7 are enough to follow one run from forecast to decision to budget, and to compare the policies. Views 8 to 10 may be deferred only under section 8.3. Their content then appears as a static figure or table in the report, and the view becomes an open requirement.

**Version 1 is accepted when all ■ criteria hold and every other criterion holds or is listed as open.** No criterion depends on which policy is better.

---

## 8. Execution

### 8.1 Order and gates

| Step | Content | Gate |
|---|---|---|
| 1 | Worktree, decisions, code for Phases 5 to 7 | My own tests pass |
| 2 | **Gate 1** on Windows: full suite, compatibility, one smoke run per combination | E1 to E5, E8, E9 |
| 3 | **Gate S** on Windows | S1 to S5 |
| 4 | Freeze the execution set; X1 and X3, then X2, then X4, then repeats and replays | P5-2, E6 |
| 5 | Statistics, figures, Phase 5 report | P5-3 to P5-8 |
| 6 | Clean environment and reproduction | P6 |
| 7 | Dashboard with results, report, slides | P7 |
| 8 | **Gate 2** on Windows: complete acceptance of the frozen state | All ■ |
| 9 | Your comprehensive review | Your sign-off |

I stop only for a failed essential criterion, a real blocker, a change of scope or an unapproved material decision.

### 8.2 Schedule

My working time is estimated from the Phase 4 pace: about 4 to 6 hours in total for code, corrections and documents. Windows time and your review set the pace.

| Day | Work | Windows time | Evening target |
|---|---|---:|---|
| **Sat 2 Jan** | After your authorisation: step 1 begins | 15 min | Phase 5 code written |
| **Sun 3 Jan** | Step 1 completed; Gate 1; Gate S; execution set frozen; X1 and X3 at night | about 5 h | Both gates decided |
| **Mon 4 Jan** | Corrections if needed; X2 | about 5 h | X1 to X3 stored |
| **Tue 5 Jan** | X4, repeats, replays; **reserve for repeated batches**; statistics and report | 1.5 h and reserve | **Results frozen** |
| **Wed 6 Jan** | Phase 6 audit; dashboard with results; drafts | about 1 h | **Feature freeze, 21:00** |
| **Thu 7 Jan** | Gate 2; report and slides completed; rehearsal; your review begins | 2 to 3 h | Release candidate |
| **Fri 8 Jan** | **Reserve**; corrections; second rehearsal; offline backup | as needed | Ready |
| **Sat 9 Jan** | First review | – | – |

**Latest safe authorisation: Sunday 3 January, midday.** Batches last at most about 2 to 3 hours, and stored runs are kept after an interruption. The laptop needs mains power and must not sleep during runs.

### 8.3 If time becomes short

Only the optional parts in this table can be removed.

**Trigger:** Gate 1 or Gate S not decided by Monday 18:00, or X2 not stored by Tuesday 12:00. Cuts are made in this order, and each one is recorded:

| Order | Cut | Runs | Time saved | What can no longer be said |
|---:|---|---:|---:|---|
| 1 | X4 on synthetic data | 80 | 0.5 h | Component effects under known drift |
| 2 | X2 with D=5 | 120 | 0.5 h | Effect of delay under known drift |
| 3 | X1 strict | 180 | 0.6 h | Strict profile, except the Phase 4 gradient boosting results |
| 4 | Dashboard views 10, 9, 8, in this order | – | part of my time | Nothing scientific; shown as static figures or tables instead |

The time saved is small. **The real reserve is Tuesday afternoon and Friday, not the cuts.** If these are not enough, I will tell you which deliverable is late.

**Never cut:** any ■ criterion; any of the 1,280 essential runs; the ten stocks; the ten seeds; the controls; X3; the repeats and replays; the overhead summary; the reproducibility checklist; the seven mandatory views; the disclosure of open requirements.

---

## 9. What Version 1 will and will not show

| It will show | It will not show |
|---|---|
| A complete, tested and reproducible prototype | That any model forecasts real returns better than zero |
| Enforced budgets and explained decisions | That BAAP-v1 is better than simpler policies |
| Whether adaptation helps when a strong, artificial change exists (Gate S, X2) | That real markets contain such changes |
| How six configurations behave on validation data | How they perform when tuned, or on unseen data |

**Known limitations to state openly:** BAAP-v1 uses the same 40 labels for trigger and acceptance; P3 is practically silent with its approved settings; ten stocks give low statistical power; the time budget covers fitting only; most prices come from an unofficial source.

---

## 10. Protection of the final test

- No step reads, counts or displays reserved data.
- The lock code is not modified (criterion E8).
- No final-test stage is written in Version 1.
- Opening the test belongs to Version 2, needs frozen settings, and needs your explicit permission at that time.

---

## 11. Authorisation

When you authorise this plan, it covers:

1. A new local branch and worktree from `f72c862`, with local commits.
2. Implementation of section 6 and execution of section 4 on your Windows laptop.
3. The strong artificial scenario, and the first use of seeds **910–919, for Gate S only**. Seeds 900–909 are already consumed and are not part of this authorisation.
4. Recording the reduced scope and the open requirements of section 2.

It does **not** cover pushing, pull requests, merging, any change to `main`, or anything concerning the final test.

**Nothing has been implemented.** The project repository, its configurations and its evidence are unchanged.
