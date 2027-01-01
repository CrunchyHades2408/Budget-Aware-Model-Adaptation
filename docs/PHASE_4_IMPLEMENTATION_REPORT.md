# Phase 4 Implementation Report: BAAP-v1 and budget enforcement

**Status: final, 2027-01-01. Implementation and Windows acceptance are complete at commit `f32d8a7`. Phase 4 was signed off by the owner on 2027-01-01 (A-118).**

Enforcing a budget is not the same as using it well. This report shows whether limits hold and records agree. It makes no statement about
which policy forecasts better, and none about drift detection. All experiments use validation data up to 2021-12-31 and synthetic validation seeds.

## 1. Summary

| Item | Result |
|---|---|
| Windows acceptance of `f32d8a7` | **passed**, 2027-01-01 18:43 to 22:46 IST, no sleep event, mains power |
| Fit worker (M4b gate, `4654f57`) | passed, 29 of 29 criteria (A-114) |
| Complete suite | Windows: 2,993 passed, 3 documented skips, 0 failed. Linux (`850dde7`): 2,994 passed, 2 skipped, 0 failed |
| Deliberate breaks | 21 of 21 detected on Windows and on Linux |
| Phase 3 compatibility | 800 stored runs verified, comparison tables reproduced, 40 of 40 INFY runs identical |
| Validation runs | 444 of 444 completed (Set A 180, Set B 240, repeats 24), none failed, none missing |
| Replay | 420 of 420 identical |
| Independent repeats | 23 of 24 with the same decisions; one differs because of measured times (§16) |
| Budget compliance, Sets A and B | 419 of 420. One fit ended 43 µs after its limit; it was rejected, charged and reported (§8) |

**Three limits of this evidence.** No drift alarm occurred in any of the 444 runs, so the alarm rules were exercised only by constructed tests. No
request was blocked by the deployment limit; only the time limit blocked requests, and the deployment limit, too, is shown by constructed
tests. No fit had to be stopped by force in these runs; that is shown by the M4b gate and by tests.

### Classification

| Class | Content |
|---|---|
| Implemented and verified | M4a to M4f as listed in §3, on Windows and Linux |
| Implemented, verified only by constructed cases | drift alarm in BAAP-v1, block by the deployment limit, forced stop, crash, exception, invalid answer, custom budgets |
| Not implemented | nothing of the approved Phase 4 scope. Separate evidence and holdout windows, other δ_acc and ablations belong to Phase 5 |
| Failed acceptance criteria | none |
| Known research limitations | §19 |
| Owner decisions | sign-off given (A-118). Open: push and merge; how runs with an overrun enter Phase 5 comparisons (§20) |

### Evidence

Folder `Major\phase4_validation`. Raw runs: `bama-phase4\results\phase4_f32d8a7`.

| File | SHA-256 |
|---|---|
| `windows_final_phase4_f32d8a7_20270101T184301.log` (the complete run) | `4f62dc2ce0f1334420b06cad069a9d58bf3ec86440caa6d58d0e572af8600af0` |
| `windows_final_phase4_f32d8a7_20270101T224700.log` (second start: finished steps skipped, table checks repeated) | `b9e46c1828a260ce5239a38fb80748268b6658e96eefeb59ea53f94694a1753c` |
| `windows_breaks_phase4_f32d8a7_20270101T184301.json` | `830f2d79ec8b81351b60a74fad1b48fbbbdaa56bc7cba74dac2cc960ec5bd29c` |
| `results_f32d8a7_20270101T184301`: Set A `runs.csv` | `765cb4684d260bf4b42e54f892389163d5a264416134e3c4093efbf6bd43e62e` |
| Set B `runs.csv` | `5b622ef9e6c1cb8942aa46e2c71caf6194de7a6e519a7b62b176ee7251d3d3be` |
| `phase4_set_c\comparison.json` | `58d1d58a96982c91e02b9c95428f47f81285f06297fc4216220d33722549a8b0` |

For this report the numbers of §§6, 8, 9, 13, 14 and 16 were also counted again from the raw tables of all 444 runs, without project code. All 4,956 files match the
hashes in their manifests.

## 2. Starting point and branch

Start: `42c34673dda14d33fe22b1b2653db00d1e3e35cf` (`main`). Local branch `phase-4-budget-baap`. Nothing was pushed or merged, and no commit was rewritten.

| Commit | Content |
|---|---|
| `6ef513f` | M4a: starting state, decisions A-104 to A-113 |
| `d91d83f`, `be4e79b`, `1c42e91`, `4654f57` | M4b: fit worker and its gate; the gate passed at `4654f57` |
| `3706e4b` | M4c, gate evidence (A-114) |
| `3bfea73` | M4d (A-115) |
| `850dde7` | M4e (A-116) |
| `f32d8a7` | M4f: driver, deliberate breaks, compatibility check; the commit accepted on Windows |
| after `f32d8a7` | documentation only |

## 3. Milestones

| Milestone | State |
|---|---|
| M4a starting state, decisions | done |
| M4b worker | passed on Windows, after one failed rehearsal: `1c42e91` put the folders of the orphan trials into OneDrive, which the storage refused. The log is kept |
| M4c budget manager, profiles, custom budgets, calibration | done, accepted on Windows |
| M4d BAAP-v1, candidate acceptance | done, accepted on Windows |
| M4e records, compliance, aggregates, replay | done, accepted on Windows |
| M4f validation runs, breaks, compatibility, report | done, accepted on Windows |

## 4. Files

`git diff --name-status 42c3467 f32d8a7` is the complete list. New: 17 modules in `src`, 3 configurations, 4 scripts, 8 test modules
and fixtures. Changed Phase 3 code: `experiments/decision_log.py`, `runner.py`,
`updates.py`, `policies/base.py`, and two package descriptions. Each change is an addition that runs without limits do not reach.

Byte-identical with `42c3467`: `budget/protocol.py`, `budget/permissive.py`, `evaluation/metrics.py`, `reporting/aggregates.py`,
`reporting/generations.py`, `persistence/runs.py`, `persistence/schemas.py` and the five Phase 3 configurations with `phase3_pilot.yaml`. The
fingerprint of the code behind the Phase 3 tables is therefore unchanged.

## 5. Architecture

The runner asks the policy. A request goes to `update_model`, which takes the training rows, keeps back the holdout if the policy has an
acceptance test, and asks the budget manager. The manager implements the **unchanged six-method interface**. It admits by its own estimate, has the
fit made by a separate process and charges the observed time. Only then is the candidate compared and, if accepted, deployed. Records are written
after the run. Details: BUDGET_MANAGER_DESIGN §11, ADAPTATION_POLICY_DESIGN §11, DATA_SCHEMA §9.14.

## 6. Profiles and calibration

K = round(L / P), B = m · K · τ_ref. L is the length of the stream that is run.

| Profile | P | m | K for L = 739 (real validation) | K for L = 745 (synthetic validation) |
|---|---:|---:|---:|---:|
| strict | 126 | 0.8 | 6 | 6 |
| moderate | 63 | 1.0 | 12 | 12 |
| relaxed | 21 | 1.25 | 35 | 35 |

τ_ref is the median of seven fits, each in a new worker after an uncharged warm-up; an invalid fit is recorded and repeated once. One
calibration per stream and family is shared by every policy, delay and profile. Budgets belong to runs; streams need not have equal ones.
The 29 Windows calibrations had no invalid fit.

| Family | Calibrations | τ_ref, smallest | Median | Largest |
|---|---:|---:|---:|---:|
| Ridge | 6 | 1.96 ms | 2.36 ms | 2.69 ms |
| Random forest | 13 | 0.471 s | 0.553 s | 0.590 s |
| Gradient boosting | 10 | 0.541 s | 0.551 s | 0.638 s |

## 7. Worker on Windows (M4b gate, `4654f57`)

Log `windows_gate_m4b_4654f57_20270101T124156.log`, SHA-256 `bdebb5bfa1ee7deefb5b309f0af5925f0deb9c8577adc4cb629047276ba5a813`. Windows 10.0.26300, 12 logical processors.

| Measured | Median | Maximum |
|---|---:|---:|
| Deadline to confirmed end | 27.7 ms (p90 34.2) | 42.7 ms; approved limit 250 ms |
| Deadline noticed | 7.1 ms | 15.6 ms |
| Worker start with warm-up, 431 starts | 3.36 s | 4.60 s |
| Worker replacement | 3.43 s | 4.25 s |
| Fit: linear, Ridge | 1.97 ms, 2.07 ms | – |
| Fit: random forest, gradient boosting | 0.525 s, 0.571 s | 0.917 s, 0.620 s |

## 8. Overshoot and uncertainty

A fit that is stopped at its deadline does not end in the same instant, and a fit can also end by itself just after its deadline. Both exceed
the limit. The excess is charged and reported, and the run then counts as **not** within its time budget. There is no allowance. The true end of a stopped fit
cannot be observed; the charge is an upper bound and its uncertainty is stored. In short: no fit starts without enough budget, no candidate that
exceeded it is used, and the total can exceed B at most once per run, by the excess of the last fit.

For linear and Ridge the overshoot is many times longer than a whole fit. Time budgets in the range of milliseconds can be exceeded by a large
factor if a fit is stopped.

**In the 420 runs of Sets A and B** one of 1,292 fits exceeded its allowance: Ridge, P1, synthetic `concept_abrupt_medium` seed 1002, D = 5, moderate, attempt 10.
Estimate 3.092 ms, remaining 3.223 ms, measured 3.266 ms: an excess of 0.043 ms. The fit ended by itself, so nothing was stopped. The candidate was
not deployed, the whole time was charged, no later fit was admitted, and the run is reported as not compliant. This is the specified
behaviour; it is no failed criterion. No fit in the 444 runs was admitted without enough remaining budget.

## 9. Charged and not charged

Charged: the time of `Pipeline.fit` of every candidate, also if it failed, was stopped or was rejected. Measured but not charged: worker start,
warm-up, calibration, initial fit, transfer, holdout evaluation, policy. The uncharged time is reported by kind in every run. For fast
families it is much larger than the charged time, so "charged seconds" is not the total computing cost. Sums over Sets A and B:

| Family | Charged | Measured, not charged |
|---|---:|---:|
| Ridge | 0.45 s | 312.9 s |
| Random forest | 181.0 s | 750.0 s |
| Gradient boosting | 452.2 s | 1,199.9 s |

Most of it is the start of the worker: 748 s in Set A and 1,007 s in Set B. Calibration is not included.

## 10. BAAP-v1

Name of this project, not an established algorithm. Starting values, not tuned: n_min = 40, n_r = 40, h = 40, c = 20, τ_0 = 0.05, κ = 0.1, γ = 0.5,
δ_acc = 0.01, Page–Hinkley on standardised errors. The loader refuses any other value. Gates in this order: feedback, cooldown, both limits,
evidence, deterioration against a threshold that rises with the share of the remaining time that a fit would cost. An alarm lowers the threshold.
It never causes a request by itself.

## 11. Acceptance and rejection

The latest 40 labels are kept out of the candidate's training rows. Candidate and current model forecast them in one batch each. The candidate is
deployed only if its error is at least 1 % smaller. A rejected candidate is charged, starts the cooldown and uses no deployment.

## 12. Records and Phase 3 compatibility

Runs with limits have manifest version 2 and a store of their own. Neither reader accepts the other version, and nothing is converted.

| Check | Result |
|---|---|
| 40 runs on invented data, untouched `42c3467` against the Phase 4 code | identical, all tables and metrics |
| 800 stored dry-run results, tables and 40 repeats with the Phase 4 code (Linux, invented data) | reproduced |
| 800 real Phase 3 runs, generation `1397956e07a8dda689a81d30b0278255d2dc642aa1d9e48c47ec98bf25295178`, 40 INFY runs (Windows) | 800 verified, tables reproduced with the same code and environment, 40 of 40 identical, original folder unchanged |

## 13. Ten stocks (Set B)

240 runs in 24 groups; every group has all ten stocks, none failed or missing, all 240 compliant. `scripts/phase4_check_tables.py`, which uses no project
code, calculated 4,416 values of the tables again from the raw tables (Set A: 3,900) and found no difference.

D = 0. Each row adds up ten stocks. "Blocked" counts sessions, not fits: a request that is blocked may be repeated in every following session.

| Family, profile | Policy | Deployed of allowed | Fits | Rejected | Blocked by time | Charged of allocated |
|---|---|---:|---:|---:|---:|---:|
| GB strict | P1 | 41 of 60 | 41 | – | 998 | 83.6 % |
| GB strict | P2 | 21 of 60 | 21 | – | 103 | 45.8 % |
| GB strict | BAAP-v1 | 10 of 60 | 23 | 13 | 48 | 49.1 % |
| GB moderate | P1 | 107 of 120 | 107 | – | 138 | 90.8 % |
| GB moderate | P2 | 22 of 120 | 22 | – | 0 | 18.7 % |
| GB moderate | BAAP-v1 | 25 of 120 | 43 | 18 | 0 | 36.3 % |
| GB relaxed | P1 | 350 of 350 | 350 | – | 0 | 81.9 % |
| GB relaxed | P2 | 22 of 350 | 22 | – | 0 | 5.1 % |
| GB relaxed | BAAP-v1 | 27 of 350 | 61 | 34 | 0 | 14.2 % |
| RF moderate | P1 | 105 of 120 | 105 | – | 264 | 92.2 % |
| RF moderate | P2 | 21 of 120 | 21 | – | 0 | 17.9 % |
| RF moderate | BAAP-v1 | 6 of 120 | 6 | 0 | 0 | 5.0 % |
| all four | P0, P3 ADWIN, P3 Page–Hinkley | 0 | 0 | – | 0 | 0 % |

P3 made no fit because no alarm occurred; its runs therefore forecast exactly like P0.

## 14. Validation design and results

Sets A (180 runs), B (240), C (replay of 420 and 24 repeats), D (constructed cases): EXPERIMENTAL_PROTOCOL §3.3. Validation data only; the plan of each set
was stored before its first run.

**Set A**, moderate, sums over 30 runs per configuration (three stocks and three synthetic seeds, D = 0 and 5):

| Policy | Fits | Deployed | Rejected | Blocked by time | Charged of 118.0 s | Compliant |
|---|---:|---:|---:|---:|---:|---:|
| P0, P3 ADWIN, P3 Page–Hinkley (each) | 0 | 0 | – | 0 | 0 s | 30 of 30 |
| P1 | 307 | 306 | – | 1,321 | 105.7 s | 29 of 30 |
| P2 | 53 | 53 | – | 0 | 19.1 s | 30 of 30 |
| BAAP-v1 | 110 | 39 | 71 | 0 | 36.4 s | 30 of 30 |

**Set B:** §13. **Set D:** 22 tests, passed on Windows and Linux. There were no failed fits, worker crashes or invalid answers in the 444 runs.

**Forecast errors** are stored in every run but are not compared here: Phase 4 was not designed for that. One fact limits every later reading. In Set B the mean
ratio of the model's MAE to that of the zero forecast is above 1 in all 24 groups (1.010 to 1.079): on average no configuration was better than forecasting zero.

## 15. Replay

A replay uses the recorded times instead of a clock and makes completed fits again without a worker process. Admission, charges, decisions and
acceptance are calculated, not copied. All tables, metrics and compliance values must be identical; only durations that the replay measures again
are left out (DATA_SCHEMA §9.14). A missing, surplus or changed entry stops it.

**Windows:** Set A 180 of 180 and Set B 240 of 240 identical, in predictions, decisions, attempts, events, charges, metrics and compliance.

## 16. Independent repeats

A second physical run has other measured times and may decide differently under a time limit. This is reported and is no error. The 24 runs were fixed in the
configuration beforehand: ICICIBANK, all runs of Set B, with the same budgets.

* 23 of 24 repeats have the same decisions and forecasts, and the same tables apart from measured times.
* One differs: random forest, P1, moderate. In the repeat the fits before session 1614 took longer (6.13 s against 5.06 s). At that session the remaining 0.504 s was below the estimate of
  0.899 s, so the request was blocked; in the first run 1.575 s was left against an estimate of 0.752 s, and the model was replaced. 108 of its forecasts differ.
* Charged time, repeat divided by first run, for the 11 pairs with fits: 0.949 to 1.216, median 1.006.

24 runs of one stock on one computer are an example, not an estimate of how often decisions change.

## 17. Test suite

Linux, `850dde7`: 2,996 collected, 2,994 passed, 2 skipped (network), 0 failed, 1,216 s.

Windows, `f32d8a7`, Python 3.12.10: 2,996 collected, **2,993 passed, 3 skipped, 0 failed**, 2,785 s. The three documented skips: two network tests
(`test_network_yahoo.py`) and one test of GNU OpenMP, which Windows does not use (`test_environment.py`).

## 18. Deliberate breaks

`scripts/phase4_deliberate_breaks.py` switches off 21 rules, one at a time, in temporary copies and names the test that must fail. Linux: 21 of 21
detected, every file restored, repository unchanged. Windows: 21 of 21 detected by the expected test file, every file restored, repository unchanged. They cover all 17 required breaks and four more.

| Break | Break | Break |
|---|---|---|
| admission bypass | deployment limit exceeded | time limit exceeded |
| failed fit not charged | rejected candidate deployed | timed-out candidate accepted |
| unreleased labels exposed | holdout inside the training rows | cooldown one session short |
| wrong reason code | missing timeline event | blocked request not logged |
| invalid worker answer accepted | worker with other code accepted | replay difference not reported |
| replay does not compare the job with the trace | damaged trace accepted | missing stock hidden in an aggregate |
| custom budget read as a multiple of τ_ref | Phase 3 run read as a Phase 4 run | overrun hidden in the compliance report |

## 19. Limitations and open questions

1. Recent window and holdout are the same 40 labels (n_r = h). This favours acceptance, and the reference of an accepted model is optimistic.
2. The starting values are not tuned, and 40 observations are few for a 1 % difference of errors.
3. A budget in seconds depends on the computer. Results under a time limit are reproducible by replay, not by running again.
4. After one timeout a run has no time left, so one unusually slow fit ends all later updates.
5. Overshoot is relevant for fast families (§8).
6. The worker is separated in the code, not a sandbox (A-111).
7. Three stocks and one scenario (Set A) are no basis for general statements. No significance test was made.
8. No alarm occurred in 444 runs, neither for P3 (ADWIN, Page–Hinkley) nor in BAAP-v1. With the present settings P3 is the same as P0 on these streams, and
   BAAP-v1 worked without its drift signal. Nothing here shows that an alarm is useful, or that the detectors can find the changes in these streams.
9. The deployment limit blocked no request. The estimate is 1.25 times the largest recent fit, so for strict and moderate budgets the time limit acts first. A study
   of the deployment limit needs other budgets.
10. In Set B the average error was not below that of the zero forecast (§14). Savings of fitting time say little without that context.
11. 136 of 243 candidates of BAAP-v1 in Sets A and B were rejected. Whether the rejections were right was not examined.

## 20. Recommendations for Phase 5

Separate windows for evidence and acceptance; δ_acc in {0, 0.02}; the ablations of ADAPTATION_POLICY_DESIGN; report charged and uncharged time
side by side; decide before the runs how runs with an overrun enter a comparison; examine why no detector raised an alarm, on validation data,
before P3 and the drift part of BAAP-v1 are compared with anything; use budgets in which the deployment limit can act; replay every run that a conclusion rests on.

## 21. Reproduction

```
python -m pytest -q
python scripts/phase4_deliberate_breaks.py --out NEW.json
python scripts/phase4_phase3_compatibility.py --phase3-results P3 --build BUILD --work NEW
python -m budget_adaptation.experiments.phase4_validation ACTION --build BUILD --results NEW
        ACTION in this order: calibrate, run a, run b, replay, repeat, tables a, tables b
python scripts/phase4_check_tables.py RESULTS phase4_set_b --streams 10
```

Results folders must be outside OneDrive, and the runs need a clean working tree. The Windows script with all steps is
`phase4_final_windows_f32d8a7.ps1`.
