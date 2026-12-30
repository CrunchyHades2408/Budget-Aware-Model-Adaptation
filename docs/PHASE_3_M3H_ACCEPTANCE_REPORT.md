# Phase 3 M3h — Run storage and manifest: acceptance report

**Status:** M3h is **COMPLETE and ACCEPTED**: recorded as the accepted local baseline on 2026-12-30, on the Windows acceptance evidence
below. Phase 3 is not complete: M3i, M3j and M3k are not implemented. Phase 4 is not started.

| | |
|---|---|
| Accepted commit | `31f117750d02ae5b2568e540c5d363e49d7b14a9`, branch `phase-3-forecasting-baselines`; code and tests |
| Its parent | `fcaffb5a447c5600e38ec7368d7cf3a2460d0d0e`: the A-99 clarification of 2026-12-30, documentation only; parent `873b39b` |
| Acceptance log | `windows_validation_m3h_31f1177_20261230T174451.log` |
| SHA-256 of the log | `2fcb347b4c111f7847f5f7ad3a5f731188bc220c2e0f42137d88e8ac2a84475a` |
| Run | 2026-12-30 17:44:51 to 19:36:57 IST, 1 h 52 min 5 s |
| Result | `ALL CHECKS PASSED`, exit code 0; 70 checks passed, 0 failed |

Decisions: A-97 (milestone), A-98 (Parquet variant), A-99 and its clarification of 2026-12-30 (files, extension point, lock, ground-truth
hash). No decision was added or changed by the implementation.

This report describes software behaviour. **It makes no statement about predictive performance:** no error metric was calculated, and
no model, policy or detector was compared.

## 1. Objective

Store every finished run in one folder that is never changed afterwards, with a manifest that says what was run, with what, where and
when, and with the hash of every file. Later milestones calculate metrics and tables only from these files.

## 2. Implementation summary

| File | Content |
|---|---|
| `src/budget_adaptation/persistence/runs.py` | new: results folder with an exclusive lock, run ID, write-once files, manifest, verified reader, run index, extension point. Knows no model and no policy |
| `src/budget_adaptation/experiments/storage.py` | new: `run_and_store` calls the unchanged `run_stream`, builds `config.json` and the tables, checks the stored tables against each other |
| `src/budget_adaptation/persistence/schemas.py` | new table schemas `MODELS`, `BUDGET_EVENTS`, `TIMINGS`, `EVENTS`, version 1; existing schemas unchanged |
| `src/budget_adaptation/persistence/tables.py` | `SELECTED_PARQUET_VARIANT` is `zstd3` (A-98); otherwise comments and messages only |
| `src/budget_adaptation/experiments/__init__.py` | description only |
| `tests/unit/test_run_tables.py`, `tests/unit/test_run_storage.py`, `tests/integration/test_stored_runs.py` | new: 13, 67 and 87 tests |
| `tests/fixtures/runs.py` | new: helper for short temporary folders |
| Eight existing test files | only assertions that no Parquet variant is selected were changed; no test was removed |

Unchanged since `873b39b`, checked in the acceptance run: run loop, model-update lifecycle, models, streams, policies, drift detectors,
budget manager, feedback, configuration and dependencies.

## 3. Behaviour

* **Files and schemas** are those of DATA_SCHEMA §9.13. `metrics.json` is not written; it belongs to M3i.
* **Write once.** Files are collected in a temporary folder, read back and compared with their hashes, the manifest is written last, and
  the folder is renamed. An existing run is never replaced. Nothing is deleted or resumed.
* **One writer.** An exclusive operating-system lock admits one process per results folder. It is released when the process ends for
  any reason. The manifest records this as `load`.
* **Failed runs** keep only `config.json` and a manifest with the error (A-88). An interrupted attempt leaves only its temporary folder,
  which is never a run.
* **Reading** accepts a run only if its manifest, list of files, every hash and every table are right. The run index is rebuilt from the
  manifests; a damaged or unknown folder stops it.
* **Extension point** (A-99 clarification). It is called once, for completed runs only, after the tables are cross-checked and before the
  manifest. It gets copies without a path and may return only `metrics.json`. M3h leaves it unused.
* **Ground truth** is read only after a synthetic run has ended, and only for its reference file.
* **No influence.** Nothing of the storage runs between the first and the last session of a run.

## 4. Test results (Windows)

| Check | Collected | Passed | Skipped | Failed | Errors |
|---|---|---|---|---|---|
| M3h tests | 167 | 167 | 0 | 0 | 0 |
| Full suite, including them | **2,255** | **2,252** | **3** | **0** | **0** |

Duration: 2 min 52 s and 28 min 39 s. The 3 skips are the known ones: two network tests, which are disabled, and one check of the GNU
OpenMP library, which is not used on Windows.

## 5. Regression replays

The accepted INFY scripts of M3e and M3f and the accepted reference check of M3g ran **unchanged**. They expect that no Parquet variant
is selected, as at their time. A wrapper therefore set the variant to `None` while they ran and restored it afterwards. It restored the
variant and the runner after success, an exception, `sys.exit`, an interrupt and a syntax error (5 of 5 cases).

| Replay | Configurations | Runs | Result |
|---|---|---|---|
| M3e: P0, P1, P2 | 48 | 96 | model fingerprints, forecasts, version 1 prediction columns and decisions identical to the accepted M3f log |
| M3f: P3 with ADWIN and with Page–Hinkley | 32 | 64 | the same, and identical policy descriptors |
| M3g references, in both replays | 80 | 160 | reference forecasts and version 2 prediction tables identical to the accepted M3g log |

## 6. Stored runs

In a second process, 80 INFY runs (5 policy configurations × 4 families × 4 delays, validation stage), 5 synthetic runs with the
development seed 7 and one run that was made to fail were stored in a temporary results folder.

* All six tables of all 80 INFY runs have the deterministic digests of the same runs held in memory by the other process.
* The stored prediction tables are those of the accepted M3g log.
* Every manifest names commit `31f1177…` and a clean working tree. A second writing process was refused.
* A third process read all 86 runs again: intact, tables consistent with each other, index reproduced. The last session is 2021-12-31;
  no final-test data was used.
* The longest path of a file had 166 characters, with a results folder of 52. Windows allows 259.

The temporary folder was removed at the end. The runs are not experiment results.

## 7. Deliberate breaks

67 errors were put into a scratch copy, one at a time. **67 of 67 were caught.** They cover the lock, write-once behaviour, read-back
checks, the extension point, the reader, the index, every new table, the cross-checks, failed runs, ground truth and the manifest. The
191 focused tests passed on the unmodified copy before and after.

## 8. Windows environment (from the log)

| | |
|---|---|
| System | Windows 11, 10.0.26300; AMD Ryzen 5 4600H, 12 logical cores; PowerShell 5.1.26100.10248 |
| Python | 3.12.10, CPython, MSC v.1943 64 bit (AMD64), `.venv-p3` |
| Packages | NumPy 2.5.5, SciPy 1.18.1, pandas 3.1.2, scikit-learn 1.10.0, River 0.27.0, PyArrow 26.0.1, joblib 1.6.0, threadpoolctl 3.8.0, pydantic 2.14.4, PyYAML 6.0.5 |
| BLAS | OpenBLAS 0.3.34.237.2 (NumPy) and 0.3.31.dev (SciPy); no thread variable was set |
| Lock file | every pin of `requirements/lock-py312-win_amd64.txt` installed at its exact version; `pip check` passed |

**Commands**, run in a temporary clone at `31f1177` with `PYTHONPATH` set to its `src` folder:

```text
python -B -m pytest -q -rsx -p no:cacheprovider tests/unit/test_run_tables.py tests/unit/test_run_storage.py tests/integration/test_stored_runs.py
python -B -m pytest -q -rsx -p no:cacheprovider
python -B phase3_m3h_storage_check.py restore
python -B phase3_m3h_storage_check.py replay phase3_m3g_reference_check.py phase3_m3e_infy_check.py CLONE BUILD
python -B phase3_m3h_storage_check.py replay phase3_m3g_reference_check.py phase3_m3f_infy_check.py CLONE BUILD
python -B phase3_m3h_storage_check.py store CLONE BUILD NEW_RESULTS_FOLDER
python -B phase3_m3h_storage_check.py reread RESULTS_FOLDER
python -B phase3_m3h_deliberate_breaks.py CLONE PYTHON SCRATCH
```

## 9. Evidence

| File in `C:\Users\ASUS\OneDrive\Desktop\Major\` (outside the repository) | SHA-256 |
|---|---|
| `phase3_validation\windows_validation_m3h_31f1177_20261230T174451.log` | `2fcb347b4c111f7847f5f7ad3a5f731188bc220c2e0f42137d88e8ac2a84475a` |
| `phase3_validation\phase3_m3h_windows_validate.ps1` (the script that ran) | `d99c72100c5b97af60de1c04e1acaca0273728086652656a57e6345eaa5d032b` |
| `phase3_validation\phase3_m3h_storage_check.py` | `7e5427ec99a0ac19180dfd2c91264e738eb929488069081be013d63c52532999` |
| `phase3_validation\phase3_m3h_deliberate_breaks.py` | `1318c88975eacb39379a0f4d31cccd5c1cfa68101d11ebf419f2119b379670ec` |
| `phase3_validation\phase3_m3g_reference_check.py` | `0ac46359518bf5b196f0dd0353399791b51e318868f33c8d2c3ff858439c5207` |
| `phase3_validation\phase3_m3e_infy_check.py` | `49ee868178dde14ec638e174ccad99bfd3b77825b833bf9b0fb44fb33e22c332` |
| `phase3_validation\phase3_m3f_infy_check.py` | `f0c0ce27257caab85caac3d99a1c4fd109e2d96523566566d17790da6443baec` |
| `backups\budget-aware-model-adaptation_phase3_M3h_31f1177.bundle` | `397c2be01b8f70c7f05a046d4c85682046d75c7f23c831087b18b10c0cf723fd` |

**Unchanged before and after the run** (file names and contents): the build of record `build-20261219T135331Z-b39f2445` (29 files), the M2.4
evidence (34), the P4-1 evidence (15), the frozen P4-2 evidence (14), every earlier file of `phase3_validation`, the Windows lock file,
the Phase 1 and Phase 2 working trees and every other branch, tag and remote reference. The local branch was advanced only after all
acceptance checks had passed. Nothing was pushed or merged.

## 10. Known limitations

1. **No metric and no experiment.** Metrics and comparison tables belong to M3i, the validation pilot to M3j.
2. **One stock.** The real-data runs cover INFY only, in the validation stage.
3. **P3 had no deployment on real data,** as in M3f and M3g. The update path of P3 is verified with invented data only.
4. **Reach of the lock.** It binds only programs that use it, and one results folder. Changes by other programs are found by the hashes.
5. **Permissive budget only.** Limits and their events belong to Phase 4.
6. **One platform.** Windows only; no claim of cross-platform reproducibility.
7. **Final-test stage.** The handling of labels that fall due after its last session is still not decided (A-80).

## 11. Conclusion

M3h meets its acceptance criteria and is complete. The accepted behaviour of P0–P3, of the models and of the reference forecasts is
unchanged. The next milestone is M3i (metrics and comparison tables).
