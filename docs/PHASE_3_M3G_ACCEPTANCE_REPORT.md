# Phase 3 M3g — Reference forecasts: acceptance report

**Status:** M3g is **COMPLETE and ACCEPTED**. It was accepted following independent review of the Windows acceptance evidence on 2026-12-29
(log below). Phase 3 is not complete: M3h, M3i, M3j and M3k are not started. Phase 4 is not started.

| | |
|---|---|
| Implementation commit | `e52a206e89038d3fff423db0740467e076378af3`, branch `phase-3-forecasting-baselines`, parent `5ee07ef` |
| Acceptance log | `windows_validation_m3g_e52a206_20261229T162516.log` |
| SHA-256 of the log | `b7c7933b1f19c65040336813a4fc30a955e7832a80b1cff134abf9788d00d3cb` |
| Run | 2026-12-29 16:25:16 to 18:47:20 IST, 2 h 22 min, `ALL CHECKS PASSED`, exit code 0 |

Decisions: A-45 (content), A-85 (timing), A-97 (milestone), A-99 (columns), A-100 (evaluation, M3i). No decision was added or changed.

This report describes software behaviour. **It makes no statement about predictive performance:** no error of a model or of a
reference forecast was calculated, and no model, policy or detector was compared.

## 1. Objective

Record two trivial forecasts next to every model forecast, so that later evaluation can show whether a model does better than them:
the zero forecast and the training-window-mean forecast. They are evaluation references. They are not models, not policies, and
nothing may depend on them during a run.

## 2. Implementation summary

| File | Change |
|---|---|
| `src/budget_adaptation/models/forecaster.py` | `FittedModel.train_mean`, calculated in `fit_model` from the rows of the fit |
| `src/budget_adaptation/experiments/runner.py` | notes both references right after each model forecast; a run returns prediction table version 2 |
| `src/budget_adaptation/streams/predictions.py` | `ZERO_FORECAST`, `ReferenceRow`, `prediction_table_columns_v2` with its checks |
| `src/budget_adaptation/persistence/schemas.py` | `PREDICTIONS_V2`; `PREDICTIONS` (version 1) unchanged |
| `tests/unit/test_reference_forecasts.py` | new, 43 tests |
| `tests/integration/test_reference_forecasts.py` | new, 93 tests |
| `tests/integration/test_run_loop.py`, `test_model_updates.py`, `test_drift_updates.py` | read version 2, or compare its version 1 columns with the M3c test driver; no test removed |

Unchanged since `5ee07ef`, checked in the acceptance run: policies, budget manager, model-update lifecycle, label gate, feedback
tracker, configuration, dependencies and documentation.

## 3. Zero forecast

`y_hat_zero` is exactly `0.0` at every forecast origin. It is a constant: no fit, no data, no dependence on the policy, the model
family or the delay. The table builder refuses any other value, `-0.0` included.

## 4. Training-window-mean forecast

For a forecast made by the deployed model with training rows \(W\), \(|W| = n\) (n = W = 750 in the approved configuration):

\[ \hat y_{mean} = \frac{1}{n} \sum_{i \in W} y_i \]

calculated as `math.fsum(y) / n`.

* **Window.** Exactly the rows the deployed model was fitted on. There is no second window definition.
* **When it changes.** It is fixed at the fit. The first forecast of a newly deployed model is the first one with a new mean. A
  request that is refused, or a candidate fit that fails, leaves it unchanged.
* **Policy dependence.** Different policies deploy at different sessions, so their means differ after the first update. The mean also
  differs between delays, because the initial window ends at `stage_start` − 1 − D (A-79). It is a reference for its own run; its
  values are not comparable across policies or delays.
* **Family.** With the same deployment sessions, all four families have the same mean.

## 5. Pipeline integration

At each session of the stage the run loop (1) makes and records the model forecast and notes both references, (2) takes the released
feedback, (3) asks the policy, (4) carries out an update if one is requested, and (5) advances the clock. The references are therefore
fixed before any feedback of the session is read. They are kept in the runner, apart from the feedback tracker, and enter the
prediction table after `finish()`.

The builder requires that references and model forecasts agree one to one in origin and model version, and that the mean is finite and
constant within one model version. Otherwise the run stops with `RunError`, and no table is returned.

## 6. Prediction schema version 2

The 19 columns of version 1, unchanged and in the same order, then:

| Column | Type | Nullable | Class |
|---|---|---|---|
| `y_hat_zero` | float64 | no | deterministic |
| `y_hat_train_mean` | float64 | no | deterministic |

Both exist also where the label is missing or withheld (DATA_SCHEMA §9.13.1). Nothing is written to disk by a run, and
`SELECTED_PARQUET_VARIANT` is still `None`; both belong to M3h.

## 7. Policy isolation

No policy, update or budget call receives a reference. Tests replace the mean by 0, 10⁶ and −10⁶ for P0, P1, P2 and P3 (ADWIN and
Page–Hinkley), with all four families, on real-like and synthetic streams: forecasts, decisions, model fingerprints, budget counters
and events stay identical. The mean is not part of the pipeline or of the training fingerprint, and it is calculated outside the
measured fit time, so it is never charged.

## 8. Delayed-feedback behaviour

The mean uses the training rows that the label gate released: a label of origin t is used at session s only if t + 1 + D ≤ s. Changing
labels that are not yet released changes no earlier mean (tested for D = 0, 1, 5, 20). Forecast origins do not depend
on the delay, the policy or the family.

**Scored origins.** For completed validation-stage runs, the set of scored origins is identical across policies, model families and
feedback delays within each stream (A-21, A-80); `finish()` moves the clock to the end of the stage plus D and releases the last labels
for scoring only. This is a statement per stream: the sets of different stocks can differ. A run that stops with an error returns no table and
has no scored set. The corresponding behaviour of the final-test stage remains unresolved (§15).

**Invalid inputs.** Too few released labels: refused by the gate; the window is never shortened. Missing labels: never training rows.
Non-finite targets: refused by the label store and again by `fit_model`. A sum that overflows: `ModelError`. In every case the run
stops with an error; no value is substituted.

## 9. Test results (Windows)

| Check | Result |
|---|---|
| M3g tests | 136 passed (12 min 58 s) |
| Full suite, 2,088 tests | **2,085 passed, 3 skipped, 0 failed, 0 errors** (35 min 7 s) |
| Warnings reported by pytest | 0 |

The 3 skips are the known ones: two network tests, which are disabled, and one check of the GNU OpenMP library, which is not used on
Windows.

## 10. Regression replay of M3e and M3f

The accepted INFY scripts of M3e and M3f ran **unchanged**. They received the version 1 columns of each run. Their digests were
compared with the accepted M3f log (SHA-256 `199c417cff8dd78a7df12268be5eb09a1a9f0c8631bdc76609225085c01832fc`).

| Script | Configurations | Runs | Result |
|---|---|---|---|
| M3e: P0, P1, P2 | 48 | 96 | model fingerprints, forecasts, version 1 prediction columns and decisions identical to the accepted log |
| M3f: P3 with ADWIN and with Page–Hinkley | 32 | 64 | the same, and identical policy descriptors |

Each configuration runs twice in one process. This is the evidence that M3g did not change P0, P1, P2 or P3.

## 11. Reference replay

`phase3_m3g_reference_check.py` recalculates both references from `features.csv` and the timing rule alone, without the label gate,
the model or `math.fsum`. It stops at the first row of 2021-12-31 and uses no final-test target.

* 80 configurations: 5 policy configurations × 4 families × 4 delays (0, 1, 5, 20), INFY, validation stage. 160 runs in the two replays
  and 80 more in a new process.
* Both references are correct at all **718** forecast origins of every run.
* The **717** scored origins are the same set in every run (SHA-256 of the list
  `0be3caff96ad5eea148211cae1634e75129eb8a5de31fbf39d9cecea8a1273e9`). The one unscored origin is the withheld last one (A-80).
* P0 and P1 give one mean series per delay, whatever the family.

## 12. Deliberate breaks

43 errors were put into a scratch copy, one at a time. **43 of 43 were caught.** They cover: a wrong zero forecast; a wrong mean
(rows left out, a short window, median, rounding, a plain sum); the mean of another model or one that follows the released labels;
unreleased labels; shifted, missing or extra origins; removed checks; influence on a policy, an update or the budget; and schema
errors. The 310 focused tests passed on the unmodified copy before and after. Six slow repetition and driver tests were left out of
these focused runs; they are part of the 136.

## 13. Windows environment (from the log)

| | |
|---|---|
| System | Windows 11, 10.0.26300; AMD Ryzen 5 4600H, 12 logical cores; PowerShell 5.1.26100.10248 |
| Python | 3.12.10, CPython, MSC v.1943 64 bit (AMD64), `.venv-p3` |
| Packages | NumPy 2.5.5, SciPy 1.18.1, pandas 3.1.2, scikit-learn 1.10.0, River 0.27.0, PyArrow 26.0.1, joblib 1.6.0, threadpoolctl 3.8.0, pydantic 2.14.4, PyYAML 6.0.5 |
| BLAS | OpenBLAS 0.3.34.237.2 (NumPy) and 0.3.31.dev (SciPy); no thread variable was set |
| Lock file | all 52 pins of `requirements/lock-py312-win_amd64.txt` installed at their exact version; `pip check` passed |

**Commands**, run in a temporary clone at `e52a206` with `PYTHONPATH` set to its `src` folder:

```text
python -B -m pytest -q -rsx -p no:cacheprovider tests/unit/test_reference_forecasts.py tests/integration/test_reference_forecasts.py
python -B -m pytest -q -rsx -p no:cacheprovider
python -B phase3_m3g_reference_check.py replay phase3_m3e_infy_check.py CLONE BUILD
python -B phase3_m3g_reference_check.py replay phase3_m3f_infy_check.py CLONE BUILD
python -B phase3_m3g_reference_check.py again CLONE BUILD
python -B phase3_m3g_deliberate_breaks.py CLONE PYTHON SCRATCH
```

## 14. Reproducibility evidence

* **A-49:** every configuration gave identical deterministic content when repeated in one process. In a second process the references
  and the deterministic digests of the version 2 tables of all 80 configurations were identical again.
* **A-40:** the two new columns are compared with the approved tolerance, which is unchanged. This run is on one Windows machine and
  shows nothing about other platforms.
* **Measured times** (fit and decision times) differ between runs and are not part of these comparisons.

| File in `C:\Users\ASUS\OneDrive\Desktop\Major\` (outside the repository) | SHA-256 |
|---|---|
| `phase3_validation\M3g_review\phase3_m3g_windows_validate_corrected_v2.ps1` (the script that ran) | `c8baf275b58e444cec010c13f06c6f70a9c58a824b4e43d7df5ec2e5e0014b14` |
| `phase3_validation\phase3_m3g_reference_check.py` | `0ac46359518bf5b196f0dd0353399791b51e318868f33c8d2c3ff858439c5207` |
| `phase3_validation\phase3_m3g_deliberate_breaks.py` | `424b0436683632dd12a364a53009acb071712178d816ff3a681dee3fee11a5e6` |
| `phase3_validation\phase3_m3e_infy_check.py` | `49ee868178dde14ec638e174ccad99bfd3b77825b833bf9b0fb44fb33e22c332` |
| `phase3_validation\phase3_m3f_infy_check.py` | `f0c0ce27257caab85caac3d99a1c4fd109e2d96523566566d17790da6443baec` |
| `backups\budget-aware-model-adaptation_phase3_M3g_e52a206.bundle` | `9c769fec286e2f58ae9ae73440172ccdae609d1496c0c89b422282cc5f76093e` |

An earlier version of the script, `phase3_m3g_windows_validate.ps1` (`2a62a227…`), was corrected in review. It is not the script of this
acceptance.

**Unchanged before and after the run** (file names and contents): the build of record `build-20261219T135331Z-b39f2445` (29 files), the M2.4
evidence (34), the P4-1 evidence (15), the frozen P4-2 evidence (14), every earlier file of `phase3_validation`, the Windows lock file,
the Phase 1 and Phase 2 working trees and every other branch, tag and remote reference. The local branch was advanced only after all
acceptance checks had passed.

## 15. Known limitations

1. **P3 had no deployment on real data.** Neither ADWIN nor Page–Hinkley led to a successful deployment in the INFY replays. In those
   runs the training-window mean therefore never changed. A change of the mean under P3 is verified with invented data only; on real
   data it is verified with the updates of P1 and P2. This says nothing about the usefulness of P3 or of a detector.
2. **One stock.** The real-data replay covers INFY only. The other nine stocks are not covered by it.
3. **No predictive evidence.** Metrics belong to M3i and the validation pilot to M3j.
4. **Nothing is stored.** Run folders, manifest and Parquet output belong to M3h.
5. **Validation stage only.** How labels that fall due after the last session of the final-test stage are handled is not decided (A-80) and
   not implemented.
6. **One platform.** Windows only; no claim of cross-platform reproducibility.

## 16. Acceptance criteria

| Criterion | Evidence | Met |
|---|---|---|
| Zero forecast exactly 0.0 at every origin, for every policy, family and delay | §3, §11 | yes |
| Mean of the deployed model's training rows, changed only by a deployment | §4, §11 | yes |
| Only released labels; the delay is respected | §8, §12 | yes |
| One-to-one alignment with the model forecasts | §5, §12 | yes |
| No influence on forecasts, decisions, updates or budget | §7, §12 | yes |
| P0–P3 and the four model families unchanged | §10 | yes |
| Scored origins the same across policies, families and delays | §11 | yes |
| No substituted value for an invalid input | §8, §12 | yes |
| Repeatable under A-49 | §14 | yes |
| Full Windows suite without failure | §9 | yes |
| Evidence and build of record unchanged | §14 | yes |

## 17. Conclusion

M3g meets its acceptance criteria and is complete. Both reference forecasts are available for every forecast of a run, and the accepted
behaviour of P0–P3 is unchanged. The next milestone is M3h (run storage and manifest), which needs its own authorization.
