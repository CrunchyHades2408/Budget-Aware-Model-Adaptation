# Phase 4 Implementation Report: BAAP-v1 and budget enforcement

**Status: DRAFT, 2027-01-01. The code is complete and tested on Linux. The final Windows acceptance and the validation runs (Sets A to C)
have not been reported yet.** Everything marked **[OPEN]** is filled in from their logs and from nothing else. Phase 4 is not complete before that.

Enforcing a budget is not the same as using it well. This report shows whether limits hold and records agree. It makes no statement about
which policy forecasts better, and none about drift detection.

## 1. Summary

| Item | State |
|---|---|
| Fit worker on Windows (M4b gate) | **verified**, 29 of 29 criteria (A-114) |
| Budget manager, profiles, custom budgets, calibration (M4c) | implemented, verified on Linux |
| BAAP-v1 and candidate acceptance (M4d) | implemented, verified on Linux |
| Records, compliance, aggregates, replay (M4e) | implemented, verified on Linux |
| Complete suite | Linux: 2,994 passed, 2 skipped, 0 failed (`850dde7`). Windows **[OPEN]** |
| Deliberate breaks | Linux: 21 of 21 detected. Windows **[OPEN]** |
| Phase 3 compatibility with the real results | **[OPEN]** |
| Sets A, B and C on validation data | **[OPEN]** |

## 2. Starting point and branch

Start: `42c34673dda14d33fe22b1b2653db00d1e3e35cf` (`main`). Local branch `phase-4-budget-baap`. Nothing was pushed or merged, and no commit was rewritten.

| Commit | Content |
|---|---|
| `6ef513f` | M4a: starting state, decisions A-104 to A-113 |
| `d91d83f`, `be4e79b`, `1c42e91`, `4654f57` | M4b: fit worker and its gate; the gate passed at `4654f57` |
| `3706e4b` | M4c, gate evidence (A-114) |
| `3bfea73` | M4d (A-115) |
| `850dde7` | M4e (A-116) |
| `f32d8a7` | M4f: driver, deliberate breaks, compatibility check; the commit under Windows test |

## 3. Milestones

M4a done. M4b passed on Windows after one failed rehearsal: `1c42e91` put the folders of the orphan trials into OneDrive, which the storage
refused; the log is kept. M4c, M4d, M4e implemented. M4f: code done, Windows part **[OPEN]**.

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
Measured values of τ_ref: **[OPEN]**.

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

A fit is stopped at its deadline, but a process does not end in the same instant, so a stopped fit can exceed the limit by the overshoot. The
excess is charged and reported, and the run then counts as **not** within its time budget. There is no allowance. The true end of a stopped fit
cannot be observed; the charge is an upper bound and its uncertainty is stored. In short: no fit starts without enough budget, no candidate that
exceeded it is used, and the total can exceed B at most once per run, by the overshoot of the last fit.

For linear and Ridge the overshoot is many times longer than a whole fit. Time budgets in the range of milliseconds can be exceeded by a large
factor if a fit is stopped. Overshoot in the validation runs: **[OPEN]**.

## 9. Charged and not charged

Charged: the time of `Pipeline.fit` of every candidate, also if it failed, was stopped or was rejected. Measured but not charged: worker start,
warm-up, calibration, initial fit, transfer, holdout evaluation, policy. The uncharged time is reported by kind in every run. For fast
families it is much larger than the charged time, so "charged seconds" is not the total computing cost.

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
| 800 real Phase 3 runs, generation `1397956e07a8dda689a81d30b0278255d2dc642aa1d9e48c47ec98bf25295178`, 40 INFY runs (Windows) | **[OPEN]** |

## 13. Ten stocks (Set B)

240 runs. Every group must have all ten stocks; the tables are checked from the raw tables by a script that uses no project code. **[OPEN]**

## 14. Validation design and results

Sets A (180 runs), B (240), C (replay of 420 and 24 repeats), D (constructed cases): EXPERIMENTAL_PROTOCOL §3.3. Validation data only.
Set D: 22 tests pass on Linux. Sets A to C: **[OPEN]**

## 15. Replay

A replay uses the recorded times instead of a clock and makes completed fits again without a worker process. Admission, charges, decisions and
acceptance are calculated, not copied. All tables, metrics and compliance values must be identical; only durations that the replay measures again
are left out (DATA_SCHEMA §9.14). A missing, surplus or changed entry stops it. Replays of Sets A and B: **[OPEN]**

## 16. Independent repeats

A second physical run has other measured times and may decide differently under a time limit. This is reported and is no error.
24 repeats: **[OPEN]**

## 17. Test suite

Linux, `850dde7`: 2,996 collected, 2,994 passed, 2 skipped (network), 0 failed, 1,216 s. Windows, with the three documented skips: **[OPEN]**

## 18. Deliberate breaks

`scripts/phase4_deliberate_breaks.py` switches off 21 rules, one at a time, in temporary copies and names the test that must fail. Linux: 21 of 21
detected, every file restored, repository unchanged. Windows: **[OPEN]**

## 19. Limitations and open questions

1. Recent window and holdout are the same 40 labels (n_r = h). This favours acceptance, and the reference of an accepted model is optimistic.
2. The starting values are not tuned, and 40 observations are few for a 1 % difference of errors.
3. A budget in seconds depends on the computer. Results under a time limit are reproducible by replay, not by running again.
4. After one timeout a run has no time left, so one unusually slow fit ends all later updates.
5. Overshoot is relevant for fast families (§8).
6. The worker is separated in the code, not a sandbox (A-111).
7. Three stocks and one scenario (Set A) are no basis for general statements. No significance test was made.
8. The detector input was not compared with others. Nothing here shows that an alarm is useful.

## 20. Recommendations for Phase 5

Separate windows for evidence and acceptance; δ_acc in {0, 0.02}; the ablations of ADAPTATION_POLICY_DESIGN; report charged and uncharged time
side by side; decide before the runs how runs with an overrun enter a comparison; replay every run that a conclusion rests on.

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
