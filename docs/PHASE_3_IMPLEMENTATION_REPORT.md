# Phase 3 Implementation Report — Forecasting Models and Adaptation Baselines

**Status: COMPLETED — signed off by the user on 2027-01-01 (A-103).** Every approved part of Phase 3 (M0–M3k) is implemented and its Windows
acceptance checks have passed. Accepted HEAD: `0470d6c22e5596837f213232f48957596059906a`. Phase 4 is not started. State at the sign-off:
nothing of M3h–M3k has been pushed, and nothing of Phase 3 has been merged into `main`; publication is authorized, not yet verified.

> **Dated correction, 2027-01-01 (A-104):** the last sentence was wrong or is out of date. Parts of Phase 3 had already been merged by PR #2
> and PR #3. The complete Phase 3 is published and was merged by PR #4 (`main` = `42c3467`).

| | |
|---|---|
| Branch | `phase-3-forecasting-baselines`, from `b59dedd` |
| Last code commit | `d41a569a392b9a200efdf39935b10ee5bc5dea06` |
| Commit that carried out the pilot | `4106bb657e09a62f836790088dd277ea36063665` |
| Tables of the pilot | generation `1397956e07a8dda689a81d30b0278255d2dc642aa1d9e48c47ec98bf25295178` |
| Pilot | 720 of 720 runs completed, 0 failed; 80 of 80 repeats identical |
| Full test suite (Windows) | 2,615 collected: 2,612 passed, 3 skipped, 0 failed |

**How to read the results.** They describe preliminary settings on validation data. Nothing is ranked or selected, and no superiority or
effectiveness is claimed (A-101, EXPERIMENTAL_PROTOCOL §3.2.8). The final test period and the test seeds were not used.

## 1. Objective

Build the four forecasting models and the baselines P0–P3, run them in time order with delayed labels behind the budget-manager interface,
store every run, and carry out one validation-only pilot (specification §13, Phase 3).

## 2. Scope and milestones

| Milestone | Content | Last code commit |
|---|---|---|
| M0–M1 | entry decisions; validated configurations | `8779eee` |
| M2 | environment record, canonical JSON, typed Parquet tables, determinism probe, table comparator | `b02dee8` |
| M3a, M3b | streams, label gate; prediction table | `7798bb1`, `5d5db0b` |
| M3c | linear regression, Ridge, random forest, gradient boosting | `77135a4` |
| M3d | run loop, permissive budget manager, decision log, P0 | `012c0fc` |
| M3e | P1 periodic, P2 error threshold, model updates | `e41a6b3` |
| M3f | P3 with ADWIN or Page–Hinkley | `8fe8b73` |
| M3g | zero and training-window-mean reference forecasts | `e52a206` |
| M3h | run storage and manifest | `31f1177` |
| M3i | metrics and comparison tables | `05bfcd8` |
| M3j | pilot, repeats, report tables | `1b95197`, `bbbaaf3`, `4106bb6`, `d41a569` |
| M3k | this report and the status documents | documentation only |

**M3i:** `evaluation/metrics.py`; `reporting/environment.py`, `aggregates.py`, `generations.py`. **M3j:** `experiments/pilot.py` (plan, run
and continue, repeat), `reporting/summary.py` (the tables of the appendix). No file of M3g, M3h or M3i was changed by M3j.

## 3. Acceptance gate (specification §13)

| Gate | Evidence | Result |
|---|---|---|
| G1. All four models run on approved data and synthetic streams | 100 real runs per family; synthetic: 150 each for Ridge and random forest, 10 each for linear and gradient boosting (Table 1) | met |
| G2. Same forecast times and fair controls | independent check: in every stream, family and delay all five configurations start from the same initial model and have the same origins, labels and zero forecasts (144 initial models) | met |
| G3. Every baseline uses the budget-manager interface | the run loop owns every call; tests with a refusing manager and failing fits (M3d–M3f). Limits are permissive, as approved (A-04) | met |
| G4. Results are reproducible | 80 repeats bit-identical in everything except measured times; the 40 INFY runs of the pilot have the table digests of the accepted M3h log | met |
| G5. No tuning on test data | all runs in the validation stage, last real session 2021-12-31, generation seeds 1000–1004; settings fixed before the first run; nothing selected | met |

Deliverables: model factory (`models/forecaster.py`), baselines (`policies/`, `drift/`), configurations (`configs/`), prediction and event
logs (every run folder), first comparison results (appendix), tests, this report. The tuning-grid runner belongs to Phase 5 (A-44 amendment).

## 4. What the pilot shows

Descriptive statements only. A ratio below 1 means a smaller error than the forecast "zero return".

1. **On real data the models did not beat the zero forecast on average.** In every real row of Table 2 the mean MAE and RMSE ratios are
   above 1. Of the 400 single runs, 5 have an MAE ratio and 20 an RMSE ratio below 1. Hyperparameters were not tuned.
2. **On synthetic data the mean ratios lie on both sides of 1:** MAE from 0.971 to 1.051. These streams contain a built-in predictable part.
3. **P3 never asked for an update.** With ADWIN and with Page–Hinkley, all 288 runs had 0 requests and 0 deployments. MAE and RMSE therefore
   equal those of P0 in all 288 cases. This was a known risk of the preliminary settings (A-101). It does not make P3 equivalent to P0 in
   general, and it **says nothing about the effectiveness of a detector**.
4. **P1 deployed 1,584 updates** (11 in each of 144 runs), **P2 278** (16 of 144 runs had none). No fit failed and no request was blocked.
5. **The pilot gives no comparison of an active drift detector.** For that, Phase 5 has to choose detector settings on validation data.

## 5. Measured cost (input for P-24)

All 720 runs took 75.4 minutes of measured run time in one process; with storage, checks and tables the step took 82.5 minutes.

| Family | Mean time of one candidate fit | Mean run time, real | Mean run time, synthetic |
|---|---|---|---|
| linear | 0.002 s | 0.27 s | 0.29 s |
| Ridge | 0.002 s | 0.27 s | 0.29 s |
| random forest | 0.51 s | 16.1 s | 17.1 s |
| gradient boosting | 0.49 s | 2.2 s | 2.3 s |

Values are for W = 750, one laptop (AMD Ryzen 5 4600H) and the validation stage (739 real, 745 synthetic sessions per run). Windows
recorded no sleep during the pilot. The random forest run time is mostly forecasting, not fitting. P-24 stays open; sizing the Phase 5 grid is its own decision.

## 6. Verification (Windows)

| Step | Commit | Result |
|---|---|---|
| M3i acceptance | `05bfcd8` | 2,583 passed, 3 skipped, 0 failed; 109 of 109 deliberate breaks caught |
| M3j acceptance | `4106bb6` | 2,611 passed, 3 skipped, 0 failed; 38 of 38 breaks caught |
| Pilot, repeats and checks | `4106bb6` | all checks passed |
| Acceptance of the last correction | `d41a569` | 2,612 passed, 3 skipped, 0 failed; 39 of 39 breaks caught |

The 3 skips are the known ones: two network tests, and one check of a library that is not used on Windows.

**Independent recalculation** with separate code that imports nothing of the project: 23,760 metric values and 50,928 table cells agree.

**Repeats.** Which 80 runs are repeated was fixed before the first run (EXPERIMENTAL_PROTOCOL §4.1). They are stored as `phase3_pilot_repeat`
and are not part of the 720.

**Earlier evidence is intact.** The accepted M3g and M3h code is byte-identical. The build of record and the M2.4, P4-1 and P4-2 evidence
were unchanged before and after every run.

## 7. Failures on the way

All logs are kept. None of these failures changed a result, a setting or accepted code.

| What failed | Cause | Correction |
|---|---|---|
| First M3i acceptance | the check script read the lock file while holding the lock, which Windows refuses | check script only |
| M3j acceptance at `bbbaaf3` | the same mistake in four tests | test file, `4106bb6` |
| M3j acceptance at `4106bb6`, first run | one test passed its 900 s limit because the computer slept for 8,257 s | none; the test needs about 16 s. Later scripts ask Windows not to sleep and measure sleep |
| Repeats, first attempt | the command `pilot repeat` gave the reader one stock instead of all ten and stopped before the first repeat | `d41a569`, with a test |

**Deviation to know about.** The 80 repeats were not started with the faulty command of `4106bb6`, but with the external script
`phase3_m3j_repeat.py`. It calls the same functions of the same commit with the streams of all stocks, and replaces nothing. All 800 runs
therefore carry commit `4106bb6`. The correction `d41a569` changes only which streams are loaded, not how a run is calculated.

## 8. Limitations

1. **Validation data and preliminary settings.** No statement about the final test period, about other settings or about significance.
2. **P3 was not exercised by real or pilot data.** Its update path is verified with invented errors only.
3. **Permissive budget only.** Limits, a cost estimate and enforcement belong to Phase 4 (D-06, D-07).
4. **Metrics relative to the training mean** depend on the policy and are diagnostics, not comparisons. They are left out of the tables here.
5. **One model seed** (42) and five generation seeds; the spread over model seeds is not measured.
6. **Same-platform reproducibility only.** In a rehearsal on Linux the 80 repeats had the same decisions as on Windows; forecasts differed by up
   to 7e-11 relative. That is above the numerical tolerance of A-49 (1e-12), so no cross-platform claim is made.
7. **Data limitations of Phase 1** (A-33) apply to all real results.
8. **Open:** the tie rule for selecting the P3 detector in Phase 5, and detector settings that behave identically (PHASE_STATUS).

## 9. Evidence

Files are in `C:\Users\ASUS\OneDrive\Desktop\Major\`, outside the repository.

| Log in `phase3_validation\` | SHA-256 |
|---|---|
| `windows_validation_m3i_05bfcd8_20261230T214401.log` (failed) | `bc60230f7c2363cdc51dd68627d94fb6c6a12b4e936420bfa78543da073981ba` |
| `windows_validation_m3i_05bfcd8_20261231T005114.log` | `05979411c82736a29dcc0419d72e5ccf43b863b23846904abdda1998e96e7e4c` |
| `windows_validation_m3j_bbbaaf3_20261231T043457.log` (failed) | `e7fbc1e6070743971843a8c3cb40367215ea101e115446225d3826dba6521557` |
| `windows_validation_m3j_4106bb6_20261231T134630.log` (failed) | `09d4ae82a01689f821c077f5f7ef62fbf0e36a4a8941d4d7916a75440353dd47` |
| `windows_diagnosis_m3j_timeout_20261231T203226.log` | `f77a1e2170a471d30a1fbbc9af5b96bb2b93bff63a61f3ff44a231141e545f22` |
| `windows_validation_m3j_4106bb6_20261231T203517.log` | `9567a0dd6edc03804cf73507de2775ebb43200c20165b64caf94613a9602e108` |
| `windows_pilot_m3j_4106bb6_20261231T215801.log` (720 runs; repeats failed) | `4648aa8573d65c6ed60c598f09b365f7d8125ebf39bd4977f1659df26150fb1e` |
| `windows_pilot_m3j_4106bb6_20270101T001031.log` | `ba1bc707a20764eb91158ee1870f1686cdfc0becdeb8aabef35fd2e65873f837` |
| `windows_validation_m3j_d41a569_20270101T002756.log` | `a5f1b47088488a30addc2aeea0256b53a947c1a29fbaf75550371d6a00533e04` |

M3g and M3h: PHASE_3_M3G_ACCEPTANCE_REPORT and PHASE_3_M3H_ACCEPTANCE_REPORT. Copy of the tables, the plan and the run index:
`phase3_pilot_evidence_4106bb6_20270101T001031\`. The 800 run folders are in `results\` of the Phase 3 worktree; Git ignores them.

## Appendix. Tables of the pilot

Written by `budget_adaptation.reporting.summary` and copied without a change (SHA-256 of the file
`132736e2d119a3962c95313a1964b51df380ecbaffa9ed40b28e044b5d3abd08`). P1: 63 sessions. P2: threshold 0.3, window 40.

Generation `1397956e07a8dda689a81d30b0278255d2dc642aa1d9e48c47ec98bf25295178` of `phase3_pilot`, tables built by commit `4106bb657e09a62f836790088dd277ea36063665`. The recorded power state did not change between the experiment records.

### Table 1. Runs

| Data | Family | Runs | Completed | Failed |
| --- | --- | --- | --- | --- |
| real | linear | 100 | 100 | 0 |
| real | Ridge | 100 | 100 | 0 |
| real | random forest | 100 | 100 | 0 |
| real | gradient boosting | 100 | 100 | 0 |
| synthetic, concept_abrupt_medium | Ridge | 50 | 50 | 0 |
| synthetic, concept_abrupt_medium | random forest | 50 | 50 | 0 |
| synthetic, none | linear | 10 | 10 | 0 |
| synthetic, none | Ridge | 50 | 50 | 0 |
| synthetic, none | random forest | 50 | 50 | 0 |
| synthetic, none | gradient boosting | 10 | 10 | 0 |
| synthetic, volatility_abrupt_medium | Ridge | 50 | 50 | 0 |
| synthetic, volatility_abrupt_medium | random forest | 50 | 50 | 0 |
| **all** |  | 720 | 720 | 0 |

### Table 2. Errors per policy configuration

Mean (standard deviation) over streams: stocks for real data, generation seeds for synthetic data.

| Data | Family | D | Configuration | Streams | MAE | RMSE | MAE / zero forecast | RMSE / zero forecast |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| real | linear | 0 | P0 | 10 | 0.015461 (0.002748) | 0.022817 (0.003283) | 1.0375 (0.0264) | 1.0484 (0.0457) |
| real | linear | 0 | P1 | 10 | 0.015683 (0.002681) | 0.023217 (0.003411) | 1.0531 (0.0341) | 1.0667 (0.0703) |
| real | linear | 0 | P2 | 10 | 0.016393 (0.003004) | 0.025204 (0.004541) | 1.0994 (0.0584) | 1.1550 (0.1219) |
| real | linear | 0 | P3 with ADWIN | 10 | 0.015461 (0.002748) | 0.022817 (0.003283) | 1.0375 (0.0264) | 1.0484 (0.0457) |
| real | linear | 0 | P3 with Page–Hinkley | 10 | 0.015461 (0.002748) | 0.022817 (0.003283) | 1.0375 (0.0264) | 1.0484 (0.0457) |
| real | linear | 5 | P0 | 10 | 0.015530 (0.002650) | 0.023021 (0.003042) | 1.0437 (0.0372) | 1.0608 (0.0751) |
| real | linear | 5 | P1 | 10 | 0.015697 (0.002666) | 0.023212 (0.003389) | 1.0542 (0.0335) | 1.0664 (0.0666) |
| real | linear | 5 | P2 | 10 | 0.016195 (0.003161) | 0.024598 (0.004617) | 1.0844 (0.0541) | 1.1260 (0.1115) |
| real | linear | 5 | P3 with ADWIN | 10 | 0.015530 (0.002650) | 0.023021 (0.003042) | 1.0437 (0.0372) | 1.0608 (0.0751) |
| real | linear | 5 | P3 with Page–Hinkley | 10 | 0.015530 (0.002650) | 0.023021 (0.003042) | 1.0437 (0.0372) | 1.0608 (0.0751) |
| real | Ridge | 0 | P0 | 10 | 0.015454 (0.002746) | 0.022803 (0.003280) | 1.0369 (0.0261) | 1.0478 (0.0453) |
| real | Ridge | 0 | P1 | 10 | 0.015666 (0.002678) | 0.023195 (0.003406) | 1.0520 (0.0339) | 1.0657 (0.0699) |
| real | Ridge | 0 | P2 | 10 | 0.016378 (0.002999) | 0.025161 (0.004510) | 1.0985 (0.0578) | 1.1531 (0.1202) |
| real | Ridge | 0 | P3 with ADWIN | 10 | 0.015454 (0.002746) | 0.022803 (0.003280) | 1.0369 (0.0261) | 1.0478 (0.0453) |
| real | Ridge | 0 | P3 with Page–Hinkley | 10 | 0.015454 (0.002746) | 0.022803 (0.003280) | 1.0369 (0.0261) | 1.0478 (0.0453) |
| real | Ridge | 5 | P0 | 10 | 0.015522 (0.002648) | 0.023005 (0.003039) | 1.0432 (0.0369) | 1.0601 (0.0747) |
| real | Ridge | 5 | P1 | 10 | 0.015682 (0.002664) | 0.023190 (0.003384) | 1.0532 (0.0334) | 1.0654 (0.0661) |
| real | Ridge | 5 | P2 | 10 | 0.016021 (0.002783) | 0.024266 (0.004075) | 1.0757 (0.0511) | 1.1136 (0.1082) |
| real | Ridge | 5 | P3 with ADWIN | 10 | 0.015522 (0.002648) | 0.023005 (0.003039) | 1.0432 (0.0369) | 1.0601 (0.0747) |
| real | Ridge | 5 | P3 with Page–Hinkley | 10 | 0.015522 (0.002648) | 0.023005 (0.003039) | 1.0432 (0.0369) | 1.0601 (0.0747) |
| real | random forest | 0 | P0 | 10 | 0.015079 (0.002652) | 0.021963 (0.003199) | 1.0117 (0.0107) | 1.0078 (0.0070) |
| real | random forest | 0 | P1 | 10 | 0.015053 (0.002625) | 0.021921 (0.003122) | 1.0100 (0.0057) | 1.0062 (0.0048) |
| real | random forest | 0 | P2 | 10 | 0.015097 (0.002642) | 0.021972 (0.003165) | 1.0130 (0.0116) | 1.0083 (0.0079) |
| real | random forest | 0 | P3 with ADWIN | 10 | 0.015079 (0.002652) | 0.021963 (0.003199) | 1.0117 (0.0107) | 1.0078 (0.0070) |
| real | random forest | 0 | P3 with Page–Hinkley | 10 | 0.015079 (0.002652) | 0.021963 (0.003199) | 1.0117 (0.0107) | 1.0078 (0.0070) |
| real | random forest | 5 | P0 | 10 | 0.015094 (0.002650) | 0.021968 (0.003196) | 1.0128 (0.0107) | 1.0080 (0.0071) |
| real | random forest | 5 | P1 | 10 | 0.015061 (0.002642) | 0.021924 (0.003131) | 1.0104 (0.0049) | 1.0063 (0.0045) |
| real | random forest | 5 | P2 | 10 | 0.015110 (0.002651) | 0.022006 (0.003180) | 1.0138 (0.0106) | 1.0098 (0.0062) |
| real | random forest | 5 | P3 with ADWIN | 10 | 0.015094 (0.002650) | 0.021968 (0.003196) | 1.0128 (0.0107) | 1.0080 (0.0071) |
| real | random forest | 5 | P3 with Page–Hinkley | 10 | 0.015094 (0.002650) | 0.021968 (0.003196) | 1.0128 (0.0107) | 1.0080 (0.0071) |
| real | gradient boosting | 0 | P0 | 10 | 0.015798 (0.002685) | 0.022746 (0.003395) | 1.0613 (0.0317) | 1.0435 (0.0232) |
| real | gradient boosting | 0 | P1 | 10 | 0.015776 (0.002648) | 0.022706 (0.003245) | 1.0596 (0.0218) | 1.0422 (0.0192) |
| real | gradient boosting | 0 | P2 | 10 | 0.016066 (0.002761) | 0.023194 (0.003484) | 1.0788 (0.0398) | 1.0640 (0.0380) |
| real | gradient boosting | 0 | P3 with ADWIN | 10 | 0.015798 (0.002685) | 0.022746 (0.003395) | 1.0613 (0.0317) | 1.0435 (0.0232) |
| real | gradient boosting | 0 | P3 with Page–Hinkley | 10 | 0.015798 (0.002685) | 0.022746 (0.003395) | 1.0613 (0.0317) | 1.0435 (0.0232) |
| real | gradient boosting | 5 | P0 | 10 | 0.015875 (0.002705) | 0.022798 (0.003388) | 1.0664 (0.0315) | 1.0460 (0.0242) |
| real | gradient boosting | 5 | P1 | 10 | 0.015802 (0.002654) | 0.022781 (0.003247) | 1.0613 (0.0212) | 1.0457 (0.0206) |
| real | gradient boosting | 5 | P2 | 10 | 0.015896 (0.002589) | 0.022864 (0.003118) | 1.0687 (0.0370) | 1.0504 (0.0263) |
| real | gradient boosting | 5 | P3 with ADWIN | 10 | 0.015875 (0.002705) | 0.022798 (0.003388) | 1.0664 (0.0315) | 1.0460 (0.0242) |
| real | gradient boosting | 5 | P3 with Page–Hinkley | 10 | 0.015875 (0.002705) | 0.022798 (0.003388) | 1.0664 (0.0315) | 1.0460 (0.0242) |
| synthetic, concept_abrupt_medium | Ridge | 0 | P0 | 5 | 0.012233 (0.000558) | 0.016716 (0.000951) | 0.9987 (0.0138) | 1.0022 (0.0098) |
| synthetic, concept_abrupt_medium | Ridge | 0 | P1 | 5 | 0.012202 (0.000511) | 0.016704 (0.000923) | 0.9963 (0.0146) | 1.0016 (0.0102) |
| synthetic, concept_abrupt_medium | Ridge | 0 | P2 | 5 | 0.012246 (0.000518) | 0.016767 (0.000888) | 0.9999 (0.0119) | 1.0054 (0.0077) |
| synthetic, concept_abrupt_medium | Ridge | 0 | P3 with ADWIN | 5 | 0.012233 (0.000558) | 0.016716 (0.000951) | 0.9987 (0.0138) | 1.0022 (0.0098) |
| synthetic, concept_abrupt_medium | Ridge | 0 | P3 with Page–Hinkley | 5 | 0.012233 (0.000558) | 0.016716 (0.000951) | 0.9987 (0.0138) | 1.0022 (0.0098) |
| synthetic, concept_abrupt_medium | Ridge | 5 | P0 | 5 | 0.012251 (0.000560) | 0.016745 (0.000948) | 1.0002 (0.0147) | 1.0039 (0.0109) |
| synthetic, concept_abrupt_medium | Ridge | 5 | P1 | 5 | 0.012203 (0.000501) | 0.016714 (0.000910) | 0.9964 (0.0130) | 1.0022 (0.0091) |
| synthetic, concept_abrupt_medium | Ridge | 5 | P2 | 5 | 0.012262 (0.000524) | 0.016797 (0.000906) | 1.0012 (0.0127) | 1.0072 (0.0091) |
| synthetic, concept_abrupt_medium | Ridge | 5 | P3 with ADWIN | 5 | 0.012251 (0.000560) | 0.016745 (0.000948) | 1.0002 (0.0147) | 1.0039 (0.0109) |
| synthetic, concept_abrupt_medium | Ridge | 5 | P3 with Page–Hinkley | 5 | 0.012251 (0.000560) | 0.016745 (0.000948) | 1.0002 (0.0147) | 1.0039 (0.0109) |
| synthetic, concept_abrupt_medium | random forest | 0 | P0 | 5 | 0.012106 (0.000454) | 0.016552 (0.000874) | 0.9886 (0.0029) | 0.9925 (0.0033) |
| synthetic, concept_abrupt_medium | random forest | 0 | P1 | 5 | 0.012110 (0.000457) | 0.016582 (0.000886) | 0.9889 (0.0037) | 0.9943 (0.0040) |
| synthetic, concept_abrupt_medium | random forest | 0 | P2 | 5 | 0.012143 (0.000434) | 0.016614 (0.000856) | 0.9917 (0.0045) | 0.9963 (0.0055) |
| synthetic, concept_abrupt_medium | random forest | 0 | P3 with ADWIN | 5 | 0.012106 (0.000454) | 0.016552 (0.000874) | 0.9886 (0.0029) | 0.9925 (0.0033) |
| synthetic, concept_abrupt_medium | random forest | 0 | P3 with Page–Hinkley | 5 | 0.012106 (0.000454) | 0.016552 (0.000874) | 0.9886 (0.0029) | 0.9925 (0.0033) |
| synthetic, concept_abrupt_medium | random forest | 5 | P0 | 5 | 0.012098 (0.000467) | 0.016551 (0.000883) | 0.9879 (0.0036) | 0.9924 (0.0031) |
| synthetic, concept_abrupt_medium | random forest | 5 | P1 | 5 | 0.012106 (0.000452) | 0.016575 (0.000869) | 0.9886 (0.0032) | 0.9939 (0.0037) |
| synthetic, concept_abrupt_medium | random forest | 5 | P2 | 5 | 0.012110 (0.000471) | 0.016595 (0.000867) | 0.9889 (0.0046) | 0.9951 (0.0037) |
| synthetic, concept_abrupt_medium | random forest | 5 | P3 with ADWIN | 5 | 0.012098 (0.000467) | 0.016551 (0.000883) | 0.9879 (0.0036) | 0.9924 (0.0031) |
| synthetic, concept_abrupt_medium | random forest | 5 | P3 with Page–Hinkley | 5 | 0.012098 (0.000467) | 0.016551 (0.000883) | 0.9879 (0.0036) | 0.9924 (0.0031) |
| synthetic, none | linear | 0 | P0 | 1 | 0.012697 (–) | 0.017740 (–) | 1.0104 (–) | 1.0040 (–) |
| synthetic, none | linear | 0 | P1 | 1 | 0.012678 (–) | 0.017845 (–) | 1.0088 (–) | 1.0099 (–) |
| synthetic, none | linear | 0 | P2 | 1 | 0.012591 (–) | 0.017705 (–) | 1.0019 (–) | 1.0020 (–) |
| synthetic, none | linear | 0 | P3 with ADWIN | 1 | 0.012697 (–) | 0.017740 (–) | 1.0104 (–) | 1.0040 (–) |
| synthetic, none | linear | 0 | P3 with Page–Hinkley | 1 | 0.012697 (–) | 0.017740 (–) | 1.0104 (–) | 1.0040 (–) |
| synthetic, none | linear | 5 | P0 | 1 | 0.012709 (–) | 0.017753 (–) | 1.0113 (–) | 1.0047 (–) |
| synthetic, none | linear | 5 | P1 | 1 | 0.012635 (–) | 0.017815 (–) | 1.0054 (–) | 1.0083 (–) |
| synthetic, none | linear | 5 | P2 | 1 | 0.012594 (–) | 0.017744 (–) | 1.0021 (–) | 1.0042 (–) |
| synthetic, none | linear | 5 | P3 with ADWIN | 1 | 0.012709 (–) | 0.017753 (–) | 1.0113 (–) | 1.0047 (–) |
| synthetic, none | linear | 5 | P3 with Page–Hinkley | 1 | 0.012709 (–) | 0.017753 (–) | 1.0113 (–) | 1.0047 (–) |
| synthetic, none | Ridge | 0 | P0 | 5 | 0.012255 (0.000481) | 0.016683 (0.000932) | 0.9820 (0.0168) | 0.9905 (0.0077) |
| synthetic, none | Ridge | 0 | P1 | 5 | 0.012257 (0.000482) | 0.016712 (0.000918) | 0.9822 (0.0159) | 0.9923 (0.0108) |
| synthetic, none | Ridge | 0 | P2 | 5 | 0.012253 (0.000441) | 0.016714 (0.000867) | 0.9819 (0.0135) | 0.9926 (0.0067) |
| synthetic, none | Ridge | 0 | P3 with ADWIN | 5 | 0.012255 (0.000481) | 0.016683 (0.000932) | 0.9820 (0.0168) | 0.9905 (0.0077) |
| synthetic, none | Ridge | 0 | P3 with Page–Hinkley | 5 | 0.012255 (0.000481) | 0.016683 (0.000932) | 0.9820 (0.0168) | 0.9905 (0.0077) |
| synthetic, none | Ridge | 5 | P0 | 5 | 0.012265 (0.000473) | 0.016702 (0.000926) | 0.9828 (0.0171) | 0.9917 (0.0076) |
| synthetic, none | Ridge | 5 | P1 | 5 | 0.012259 (0.000472) | 0.016723 (0.000902) | 0.9823 (0.0141) | 0.9930 (0.0097) |
| synthetic, none | Ridge | 5 | P2 | 5 | 0.012258 (0.000432) | 0.016736 (0.000875) | 0.9823 (0.0138) | 0.9938 (0.0072) |
| synthetic, none | Ridge | 5 | P3 with ADWIN | 5 | 0.012265 (0.000473) | 0.016702 (0.000926) | 0.9828 (0.0171) | 0.9917 (0.0076) |
| synthetic, none | Ridge | 5 | P3 with Page–Hinkley | 5 | 0.012265 (0.000473) | 0.016702 (0.000926) | 0.9828 (0.0171) | 0.9917 (0.0076) |
| synthetic, none | random forest | 0 | P0 | 5 | 0.012136 (0.000405) | 0.016559 (0.000885) | 0.9726 (0.0110) | 0.9833 (0.0077) |
| synthetic, none | random forest | 0 | P1 | 5 | 0.012176 (0.000502) | 0.016605 (0.000926) | 0.9755 (0.0068) | 0.9859 (0.0062) |
| synthetic, none | random forest | 0 | P2 | 5 | 0.012136 (0.000425) | 0.016588 (0.000893) | 0.9725 (0.0112) | 0.9850 (0.0093) |
| synthetic, none | random forest | 0 | P3 with ADWIN | 5 | 0.012136 (0.000405) | 0.016559 (0.000885) | 0.9726 (0.0110) | 0.9833 (0.0077) |
| synthetic, none | random forest | 0 | P3 with Page–Hinkley | 5 | 0.012136 (0.000405) | 0.016559 (0.000885) | 0.9726 (0.0110) | 0.9833 (0.0077) |
| synthetic, none | random forest | 5 | P0 | 5 | 0.012119 (0.000436) | 0.016549 (0.000895) | 0.9711 (0.0097) | 0.9827 (0.0068) |
| synthetic, none | random forest | 5 | P1 | 5 | 0.012176 (0.000505) | 0.016610 (0.000912) | 0.9755 (0.0081) | 0.9862 (0.0063) |
| synthetic, none | random forest | 5 | P2 | 5 | 0.012122 (0.000449) | 0.016579 (0.000894) | 0.9713 (0.0091) | 0.9845 (0.0075) |
| synthetic, none | random forest | 5 | P3 with ADWIN | 5 | 0.012119 (0.000436) | 0.016549 (0.000895) | 0.9711 (0.0097) | 0.9827 (0.0068) |
| synthetic, none | random forest | 5 | P3 with Page–Hinkley | 5 | 0.012119 (0.000436) | 0.016549 (0.000895) | 0.9711 (0.0097) | 0.9827 (0.0068) |
| synthetic, none | gradient boosting | 0 | P0 | 1 | 0.013020 (–) | 0.018158 (–) | 1.0361 (–) | 1.0276 (–) |
| synthetic, none | gradient boosting | 0 | P1 | 1 | 0.013029 (–) | 0.018140 (–) | 1.0367 (–) | 1.0266 (–) |
| synthetic, none | gradient boosting | 0 | P2 | 1 | 0.013206 (–) | 0.018467 (–) | 1.0509 (–) | 1.0451 (–) |
| synthetic, none | gradient boosting | 0 | P3 with ADWIN | 1 | 0.013020 (–) | 0.018158 (–) | 1.0361 (–) | 1.0276 (–) |
| synthetic, none | gradient boosting | 0 | P3 with Page–Hinkley | 1 | 0.013020 (–) | 0.018158 (–) | 1.0361 (–) | 1.0276 (–) |
| synthetic, none | gradient boosting | 5 | P0 | 1 | 0.012976 (–) | 0.018205 (–) | 1.0326 (–) | 1.0303 (–) |
| synthetic, none | gradient boosting | 5 | P1 | 1 | 0.013037 (–) | 0.018197 (–) | 1.0373 (–) | 1.0299 (–) |
| synthetic, none | gradient boosting | 5 | P2 | 1 | 0.013191 (–) | 0.018419 (–) | 1.0496 (–) | 1.0424 (–) |
| synthetic, none | gradient boosting | 5 | P3 with ADWIN | 1 | 0.012976 (–) | 0.018205 (–) | 1.0326 (–) | 1.0303 (–) |
| synthetic, none | gradient boosting | 5 | P3 with Page–Hinkley | 1 | 0.012976 (–) | 0.018205 (–) | 1.0326 (–) | 1.0303 (–) |
| synthetic, volatility_abrupt_medium | Ridge | 0 | P0 | 5 | 0.016082 (0.001148) | 0.022145 (0.001695) | 0.9962 (0.0127) | 1.0008 (0.0069) |
| synthetic, volatility_abrupt_medium | Ridge | 0 | P1 | 5 | 0.016073 (0.001107) | 0.022220 (0.001556) | 0.9958 (0.0130) | 1.0046 (0.0101) |
| synthetic, volatility_abrupt_medium | Ridge | 0 | P2 | 5 | 0.016076 (0.001140) | 0.022234 (0.001588) | 0.9958 (0.0069) | 1.0051 (0.0052) |
| synthetic, volatility_abrupt_medium | Ridge | 0 | P3 with ADWIN | 5 | 0.016082 (0.001148) | 0.022145 (0.001695) | 0.9962 (0.0127) | 1.0008 (0.0069) |
| synthetic, volatility_abrupt_medium | Ridge | 0 | P3 with Page–Hinkley | 5 | 0.016082 (0.001148) | 0.022145 (0.001695) | 0.9962 (0.0127) | 1.0008 (0.0069) |
| synthetic, volatility_abrupt_medium | Ridge | 5 | P0 | 5 | 0.016095 (0.001138) | 0.022170 (0.001693) | 0.9970 (0.0123) | 1.0020 (0.0066) |
| synthetic, volatility_abrupt_medium | Ridge | 5 | P1 | 5 | 0.016082 (0.001118) | 0.022235 (0.001555) | 0.9963 (0.0111) | 1.0053 (0.0088) |
| synthetic, volatility_abrupt_medium | Ridge | 5 | P2 | 5 | 0.016065 (0.001148) | 0.022235 (0.001602) | 0.9951 (0.0078) | 1.0052 (0.0053) |
| synthetic, volatility_abrupt_medium | Ridge | 5 | P3 with ADWIN | 5 | 0.016095 (0.001138) | 0.022170 (0.001693) | 0.9970 (0.0123) | 1.0020 (0.0066) |
| synthetic, volatility_abrupt_medium | Ridge | 5 | P3 with Page–Hinkley | 5 | 0.016095 (0.001138) | 0.022170 (0.001693) | 0.9970 (0.0123) | 1.0020 (0.0066) |
| synthetic, volatility_abrupt_medium | random forest | 0 | P0 | 5 | 0.015923 (0.001185) | 0.021995 (0.001655) | 0.9861 (0.0085) | 0.9941 (0.0072) |
| synthetic, volatility_abrupt_medium | random forest | 0 | P1 | 5 | 0.015927 (0.001252) | 0.021990 (0.001686) | 0.9861 (0.0088) | 0.9938 (0.0080) |
| synthetic, volatility_abrupt_medium | random forest | 0 | P2 | 5 | 0.015893 (0.001207) | 0.021976 (0.001618) | 0.9842 (0.0056) | 0.9934 (0.0067) |
| synthetic, volatility_abrupt_medium | random forest | 0 | P3 with ADWIN | 5 | 0.015923 (0.001185) | 0.021995 (0.001655) | 0.9861 (0.0085) | 0.9941 (0.0072) |
| synthetic, volatility_abrupt_medium | random forest | 0 | P3 with Page–Hinkley | 5 | 0.015923 (0.001185) | 0.021995 (0.001655) | 0.9861 (0.0085) | 0.9941 (0.0072) |
| synthetic, volatility_abrupt_medium | random forest | 5 | P0 | 5 | 0.015910 (0.001220) | 0.021987 (0.001686) | 0.9852 (0.0087) | 0.9937 (0.0075) |
| synthetic, volatility_abrupt_medium | random forest | 5 | P1 | 5 | 0.015942 (0.001268) | 0.022004 (0.001670) | 0.9870 (0.0078) | 0.9945 (0.0065) |
| synthetic, volatility_abrupt_medium | random forest | 5 | P2 | 5 | 0.015886 (0.001219) | 0.021968 (0.001635) | 0.9837 (0.0071) | 0.9930 (0.0061) |
| synthetic, volatility_abrupt_medium | random forest | 5 | P3 with ADWIN | 5 | 0.015910 (0.001220) | 0.021987 (0.001686) | 0.9852 (0.0087) | 0.9937 (0.0075) |
| synthetic, volatility_abrupt_medium | random forest | 5 | P3 with Page–Hinkley | 5 | 0.015910 (0.001220) | 0.021987 (0.001686) | 0.9852 (0.0087) | 0.9937 (0.0075) |

### Table 3. Requests, fits and deployments, summed over the runs used

| Data | Family | D | Configuration | Runs used / expected | Requests | No new labels | Attempted fits | Failed fits | Deployed | Charged s per run |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| real | linear | 0 | P0 | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | linear | 0 | P1 | 10 / 10 | 110 | 0 | 110 | 0 | 110 | 0.023 |
| real | linear | 0 | P2 | 10 / 10 | 21 | 0 | 21 | 0 | 21 | 0.004 |
| real | linear | 0 | P3 with ADWIN | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | linear | 0 | P3 with Page–Hinkley | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | linear | 5 | P0 | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | linear | 5 | P1 | 10 / 10 | 110 | 0 | 110 | 0 | 110 | 0.022 |
| real | linear | 5 | P2 | 10 / 10 | 21 | 0 | 21 | 0 | 21 | 0.004 |
| real | linear | 5 | P3 with ADWIN | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | linear | 5 | P3 with Page–Hinkley | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | Ridge | 0 | P0 | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | Ridge | 0 | P1 | 10 / 10 | 110 | 0 | 110 | 0 | 110 | 0.022 |
| real | Ridge | 0 | P2 | 10 / 10 | 21 | 0 | 21 | 0 | 21 | 0.004 |
| real | Ridge | 0 | P3 with ADWIN | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | Ridge | 0 | P3 with Page–Hinkley | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | Ridge | 5 | P0 | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | Ridge | 5 | P1 | 10 / 10 | 110 | 0 | 110 | 0 | 110 | 0.022 |
| real | Ridge | 5 | P2 | 10 / 10 | 21 | 0 | 21 | 0 | 21 | 0.004 |
| real | Ridge | 5 | P3 with ADWIN | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | Ridge | 5 | P3 with Page–Hinkley | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | random forest | 0 | P0 | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | random forest | 0 | P1 | 10 / 10 | 110 | 0 | 110 | 0 | 110 | 5.588 |
| real | random forest | 0 | P2 | 10 / 10 | 21 | 0 | 21 | 0 | 21 | 1.022 |
| real | random forest | 0 | P3 with ADWIN | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | random forest | 0 | P3 with Page–Hinkley | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | random forest | 5 | P0 | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | random forest | 5 | P1 | 10 / 10 | 110 | 0 | 110 | 0 | 110 | 5.452 |
| real | random forest | 5 | P2 | 10 / 10 | 21 | 0 | 21 | 0 | 21 | 1.028 |
| real | random forest | 5 | P3 with ADWIN | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | random forest | 5 | P3 with Page–Hinkley | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | gradient boosting | 0 | P0 | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | gradient boosting | 0 | P1 | 10 / 10 | 110 | 0 | 110 | 0 | 110 | 5.426 |
| real | gradient boosting | 0 | P2 | 10 / 10 | 22 | 0 | 22 | 0 | 22 | 1.091 |
| real | gradient boosting | 0 | P3 with ADWIN | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | gradient boosting | 0 | P3 with Page–Hinkley | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | gradient boosting | 5 | P0 | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | gradient boosting | 5 | P1 | 10 / 10 | 110 | 0 | 110 | 0 | 110 | 5.449 |
| real | gradient boosting | 5 | P2 | 10 / 10 | 23 | 0 | 23 | 0 | 23 | 1.123 |
| real | gradient boosting | 5 | P3 with ADWIN | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| real | gradient boosting | 5 | P3 with Page–Hinkley | 10 / 10 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | Ridge | 0 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | Ridge | 0 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 0.024 |
| synthetic, concept_abrupt_medium | Ridge | 0 | P2 | 5 / 5 | 5 | 0 | 5 | 0 | 5 | 0.002 |
| synthetic, concept_abrupt_medium | Ridge | 0 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | Ridge | 0 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | Ridge | 5 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | Ridge | 5 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 0.023 |
| synthetic, concept_abrupt_medium | Ridge | 5 | P2 | 5 / 5 | 5 | 0 | 5 | 0 | 5 | 0.002 |
| synthetic, concept_abrupt_medium | Ridge | 5 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | Ridge | 5 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | random forest | 0 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | random forest | 0 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 5.601 |
| synthetic, concept_abrupt_medium | random forest | 0 | P2 | 5 / 5 | 6 | 0 | 6 | 0 | 6 | 0.648 |
| synthetic, concept_abrupt_medium | random forest | 0 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | random forest | 0 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | random forest | 5 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | random forest | 5 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 5.728 |
| synthetic, concept_abrupt_medium | random forest | 5 | P2 | 5 / 5 | 8 | 0 | 8 | 0 | 8 | 0.832 |
| synthetic, concept_abrupt_medium | random forest | 5 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, concept_abrupt_medium | random forest | 5 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | linear | 0 | P0 | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | linear | 0 | P1 | 1 / 1 | 11 | 0 | 11 | 0 | 11 | 0.024 |
| synthetic, none | linear | 0 | P2 | 1 / 1 | 2 | 0 | 2 | 0 | 2 | 0.004 |
| synthetic, none | linear | 0 | P3 with ADWIN | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | linear | 0 | P3 with Page–Hinkley | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | linear | 5 | P0 | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | linear | 5 | P1 | 1 / 1 | 11 | 0 | 11 | 0 | 11 | 0.023 |
| synthetic, none | linear | 5 | P2 | 1 / 1 | 2 | 0 | 2 | 0 | 2 | 0.004 |
| synthetic, none | linear | 5 | P3 with ADWIN | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | linear | 5 | P3 with Page–Hinkley | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | Ridge | 0 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | Ridge | 0 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 0.023 |
| synthetic, none | Ridge | 0 | P2 | 5 / 5 | 5 | 0 | 5 | 0 | 5 | 0.002 |
| synthetic, none | Ridge | 0 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | Ridge | 0 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | Ridge | 5 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | Ridge | 5 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 0.026 |
| synthetic, none | Ridge | 5 | P2 | 5 / 5 | 5 | 0 | 5 | 0 | 5 | 0.003 |
| synthetic, none | Ridge | 5 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | Ridge | 5 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | random forest | 0 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | random forest | 0 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 5.618 |
| synthetic, none | random forest | 0 | P2 | 5 / 5 | 6 | 0 | 6 | 0 | 6 | 0.677 |
| synthetic, none | random forest | 0 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | random forest | 0 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | random forest | 5 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | random forest | 5 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 5.499 |
| synthetic, none | random forest | 5 | P2 | 5 / 5 | 8 | 0 | 8 | 0 | 8 | 0.804 |
| synthetic, none | random forest | 5 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | random forest | 5 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | gradient boosting | 0 | P0 | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | gradient boosting | 0 | P1 | 1 / 1 | 11 | 0 | 11 | 0 | 11 | 5.649 |
| synthetic, none | gradient boosting | 0 | P2 | 1 / 1 | 2 | 0 | 2 | 0 | 2 | 1.018 |
| synthetic, none | gradient boosting | 0 | P3 with ADWIN | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | gradient boosting | 0 | P3 with Page–Hinkley | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | gradient boosting | 5 | P0 | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | gradient boosting | 5 | P1 | 1 / 1 | 11 | 0 | 11 | 0 | 11 | 5.502 |
| synthetic, none | gradient boosting | 5 | P2 | 1 / 1 | 3 | 0 | 3 | 0 | 3 | 1.486 |
| synthetic, none | gradient boosting | 5 | P3 with ADWIN | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, none | gradient boosting | 5 | P3 with Page–Hinkley | 1 / 1 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | Ridge | 0 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | Ridge | 0 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 0.024 |
| synthetic, volatility_abrupt_medium | Ridge | 0 | P2 | 5 / 5 | 12 | 0 | 12 | 0 | 12 | 0.005 |
| synthetic, volatility_abrupt_medium | Ridge | 0 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | Ridge | 0 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | Ridge | 5 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | Ridge | 5 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 0.024 |
| synthetic, volatility_abrupt_medium | Ridge | 5 | P2 | 5 / 5 | 12 | 0 | 12 | 0 | 12 | 0.005 |
| synthetic, volatility_abrupt_medium | Ridge | 5 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | Ridge | 5 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | random forest | 0 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | random forest | 0 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 5.813 |
| synthetic, volatility_abrupt_medium | random forest | 0 | P2 | 5 / 5 | 13 | 0 | 13 | 0 | 13 | 1.287 |
| synthetic, volatility_abrupt_medium | random forest | 0 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | random forest | 0 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | random forest | 5 | P0 | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | random forest | 5 | P1 | 5 / 5 | 55 | 0 | 55 | 0 | 55 | 5.572 |
| synthetic, volatility_abrupt_medium | random forest | 5 | P2 | 5 / 5 | 13 | 0 | 13 | 0 | 13 | 1.365 |
| synthetic, volatility_abrupt_medium | random forest | 5 | P3 with ADWIN | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |
| synthetic, volatility_abrupt_medium | random forest | 5 | P3 with Page–Hinkley | 5 / 5 | 0 | 0 | 0 | 0 | 0 | 0.000 |

### Table 4. Completed runs without a deployment

| Configuration | Completed runs | Runs without a deployment | Runs without a request |
| --- | --- | --- | --- |
| P0 | 144 | 144 | 144 |
| P1 | 144 | 0 | 0 |
| P2 | 144 | 16 | 16 |
| P3 with ADWIN | 144 | 144 | 144 |
| P3 with Page–Hinkley | 144 | 144 | 144 |

### Table 5. Measured wall time per run

| Data | Family | Completed runs | Shortest s | Mean s | Longest s | Sum min |
| --- | --- | --- | --- | --- | --- | --- |
| real | linear | 100 | 0.22 | 0.27 | 0.44 | 0.4 |
| real | Ridge | 100 | 0.22 | 0.27 | 0.44 | 0.5 |
| real | random forest | 100 | 13.89 | 16.08 | 22.77 | 26.8 |
| real | gradient boosting | 100 | 0.82 | 2.23 | 7.36 | 3.7 |
| synthetic | Ridge | 150 | 0.24 | 0.29 | 0.47 | 0.7 |
| synthetic | random forest | 150 | 15.37 | 17.12 | 22.61 | 42.8 |
| synthetic | linear | 10 | 0.24 | 0.29 | 0.43 | 0.0 |
| synthetic | gradient boosting | 10 | 0.92 | 2.32 | 6.67 | 0.4 |
