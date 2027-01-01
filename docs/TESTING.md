# Testing Strategy

**Platform policy (from 2026-12-24, A-64):** Windows 11 is the primary development and official acceptance-testing
environment. Milestones are accepted on the results of the Phase 3 worktree `C:\Users\ASUS\projects\bama-phase3-validate`
with its `.venv-p3` (`.venv-p2` stays untouched). During implementation, focused tests are run (on Linux or Windows);
the full suite is run on Windows at meaningful milestone completion, with an enforced validation script that also
checks `pip check`, package location, protected files and that every test is accounted for. Linux remains for
implementation and occasional cross-platform verification; Linux-specific checks are kept where technically
important (notably the PyArrow read-exit regression check, DATA_SCHEMA §9.6). Differences between platforms are
reported, not hidden.

**Documentation change (2026-12-28, A-97–A-102, A-44 amendment):** no code, test or configuration changed, so no test was run. The
M3f results below describe the code of that date. The tests that asserted `SELECTED_PARQUET_VARIANT is None` were changed with M3h.

**Phase 3 status (2027-01-01, M3j accepted):** 2,615 tests collected: 2,612 passed, 3 skipped, 0 failed (Windows, `.venv-p3`), at commit
`d41a569a392b9a200efdf39935b10ee5bc5dea06`; 29 M3j tests; 39 of 39 deliberate breaks caught. Log `windows_validation_m3j_d41a569_20270101T002756.log`,
SHA-256 `a5f1b47088488a30addc2aeea0256b53a947c1a29fbaf75550371d6a00533e04`. All acceptance runs of M3i and M3j, the failed ones included:
PHASE_3_IMPLEMENTATION_REPORT §6, §7 and §9.

**Earlier Phase 3 status (2026-12-30, M3h accepted):** 2,255 tests collected. Official acceptance run on Windows (`.venv-p3`),
2026-12-30 17:44–19:36 IST, result `ALL CHECKS PASSED` (70 checks), exit code 0, at commit
`31f117750d02ae5b2568e540c5d363e49d7b14a9`. Full record with commands, environment and all hashes: PHASE_3_M3H_ACCEPTANCE_REPORT.

| | |
|---|---|
| Log | `windows_validation_m3h_31f1177_20261230T174451.log`, SHA-256 `2fcb347b4c111f7847f5f7ad3a5f731188bc220c2e0f42137d88e8ac2a84475a` |
| Script | `phase3_m3h_windows_validate.ps1`, SHA-256 `d99c72100c5b97af60de1c04e1acaca0273728086652656a57e6345eaa5d032b` |

| Check | Result |
|---|---|
| M3h tests | 167 collected, 167 passed |
| Full suite | 2,255 collected: 2,252 passed, 3 skipped, 0 failed, 0 errors; same 3 skips as below |
| Accepted M3e and M3f INFY scripts and M3g reference check, unchanged | 80 configurations, 160 runs: identical to the accepted logs |
| Stored runs | 80 INFY, 5 synthetic (development seed) and 1 failed run; digests of all six tables equal to those of another process; all 86 intact when read by a third process |
| Lock | a second writing process was refused |
| Deliberate breaks, one at a time in a scratch copy | 67 of 67 caught |

The build of record, the M2.4, P4-1 and P4-2 evidence, every earlier log, the lock file and every other branch, tag and remote
reference were unchanged. **Limitation:** INFY only on real data; no P3 run on real data had a successful deployment. No metric was
calculated and no performance claim is made.

**Earlier Phase 3 status (2026-12-29, M3g accepted):** 2,088 tests. Official acceptance run on Windows (`.venv-p3`),
2026-12-29 16:25–18:47 IST, result `ALL CHECKS PASSED`, exit code 0, at commit
`e52a206e89038d3fff423db0740467e076378af3`. Full record with commands, environment and all hashes: PHASE_3_M3G_ACCEPTANCE_REPORT.

| | |
|---|---|
| Log | `windows_validation_m3g_e52a206_20261229T162516.log`, SHA-256 `b7c7933b1f19c65040336813a4fc30a955e7832a80b1cff134abf9788d00d3cb` |
| Script | `phase3_m3g_windows_validate_corrected_v2.ps1`, SHA-256 `c8baf275b58e444cec010c13f06c6f70a9c58a824b4e43d7df5ec2e5e0014b14` |

| Check | Result |
|---|---|
| M3g tests | 136 passed |
| Full suite | 2,085 passed, 3 skipped, 0 failed, 0 errors; same 3 skips as below |
| Accepted M3e INFY script, unchanged (P0, P1, P2) | 48 configurations, 96 runs: models, forecasts, version 1 columns and decisions identical to the accepted log |
| Accepted M3f INFY script, unchanged (P3, both detectors) | 32 configurations, 64 runs: the same |
| Reference forecasts, recalculated independently | correct at all 718 forecast origins of all 80 configurations; identical in a second process |
| Scored origins | the same 717 in every run |
| Deliberate breaks, one at a time in a scratch copy | 43 of 43 caught |

The build of record, the M2.4, P4-1 and P4-2 evidence, every earlier log, the lock file and every other branch, tag and remote
reference were unchanged. **Limitation:** none of the P3 runs on real data had a successful deployment. No accuracy or other
performance figure was calculated and no performance claim is made.

**Earlier Phase 3 status (2026-12-27, M3f accepted):** 1,952 tests. Official acceptance run on Windows (`.venv-p3`),
2026-12-27 14:48–16:45 IST, result `ALL CHECKS PASSED`, script exit code 0, at commit
`8fe8b732253c66850c36ec8999633b58fa7dfccd`:

| | |
|---|---|
| Log | `windows_validation_m3f_8fe8b73_20261227T144846.log`, SHA-256 `199c417cff8dd78a7df12268be5eb09a1a9f0c8631bdc76609225085c01832fc` |
| Script | `phase3_m3f_windows_validate.ps1`, SHA-256 `5a145cd26e81517c20f37af235a919a8f6e58a0368ef94cccb3700c351e3223a` |
| INFY check | `phase3_m3f_infy_check.py`, SHA-256 `f0c0ce27257caab85caac3d99a1c4fd109e2d96523566566d17790da6443baec` |
| Deliberate breaks | `phase3_m3f_deliberate_breaks.py`, SHA-256 `5e76ec927add14b44e02f1788a208e959dc285f5c32c2fba15db5766428c5de0` |
| Bundle | `budget-aware-model-adaptation_phase3_M3f_8fe8b73.bundle`, SHA-256 `9b7d3a17e556fc66b349733748624873fb6d6e85e45281098c993cdfe33e4165` |
| Location | log and scripts in `C:\Users\ASUS\OneDrive\Desktop\Major\phase3_validation\` (outside the repository) |
| Platform | Windows 11 (10.0.26300), Python 3.12.10, AMD Ryzen 5 4600H, 12 logical cores; every lock pin installed at its exact version; NumPy 2.5.5 with OpenBLAS 0.3.34.237.2, SciPy 1.18.1, scikit-learn 1.10.0, River 0.27.0, PyArrow 26.0.1; the full environment record is in the log |

| Check | Result |
|---|---|
| P3 unit tests (detector, descriptor, policy) | 89 passed |
| P3 integration and leakage tests | 258 passed |
| Regression: the unchanged M3d and M3e tests and the River interface tests (11 files) | 508 passed |
| Full suite | 1,949 passed, 3 skipped, 0 failed, 0 errors |
| Deliberate breaks, one at a time in a scratch copy | 53 of 53 caught; the 372 focused tests pass on the unmodified copy before and after |
| Accepted M3e INFY script (P0, P1, P2) | 48 of 48 runs: fingerprints, forecasts and tables identical to the accepted M3e log |
| INFY mechanism validation of P3 | 32 of 32 runs, all internal checks passed; identical in a second process |

Same 3 skips as below. No existing test file was changed or removed. The build of record, the preserved evidence, the lock
file, the Phase 1 and Phase 2 worktrees and every other branch, tag and remote reference were unchanged; the working tree was
clean (`dirty False`).

**Policy descriptors (A-94).** The log holds the full bytes. Their SHA-256 is the `config_ref` of P3:

| Detector | SHA-256 of the descriptor |
|---|---|
| `adwin` | `d0625ca83bde82e51190a009473c9425606734fb9333af81e587d4a1b738bd69` |
| `page_hinkley` | `e0978ca9f1b333f5c5b6e4c2217bf716196b22aafc09c0e586edaa993576cef7` |

**M3f check on the build of record (INFY, validation stage): behaviour and reproducibility only.** Two detector configurations
(preliminary settings), four families and four delays (0, 1, 5, 20) make 32 runs. Checked in every run:
* 739 decisions, 718 forecasts, 21 sessions without a forecast;
* every answer of P3's detector equal to that of a separate River detector fed the same released errors, and `n_errors` equal
  to the count recomputed from the finished prediction table;
* requests, deployments and model versions as A-93 gives them; counters, events and charged time in agreement;
* forecasts and training fingerprints bit-identical to the M3c test driver with the same refit sessions;
* no label released by `finish()` shown to the policy;
* identical deterministic content when repeated in the process and in a second process, in both Parquet variants.

**Critical limitation.** *None of the 32 real INFY runs had a successful deployment.* The real-data runs therefore verified
behaviour and reproducibility, not the P3 update path. The alarm, the pending request and the model-update lifecycle were
exercised by the unit and integration tests with invented errors only. This says nothing about the usefulness of P3 or of a
detector. No forecasting accuracy or other performance figure was calculated and no performance claim is made. Detector
calibration and selection remain reserved for the validation pilot and Phase 5 (A-95). The P3 check ran no other stock.

*Supplementary Linux runs* (cloud container, not acceptance evidence, logs not kept in the folder above): full suite 1,950
passed, 2 skipped at `8fe8b73` (log SHA-256 `e5c38975702a983b94fb82fbdb16d5dc13bfadb8d98a55bcf1def0137952f804`); 53 of 53 deliberate
breaks caught (log SHA-256 `ae365af5227e00cc3f0989df101ba8a36f017de31122ed01655eabd2324ad9eb`).

**Earlier Phase 3 status (2026-12-27, M3e accepted):** 1,605 tests. Official acceptance run on Windows (`.venv-p3`),
2026-12-27 00:59–02:52 IST, result `ALL CHECKS PASSED`, script exit code 0:

| | |
|---|---|
| Log | `windows_validation_m3e_e41a6b3_20261227T005941.log`, SHA-256 `952d0cc06ce8edf7d316f8de7c87a0b13bc4583996d00b5cbac527c1bde193fd` |
| Script | `phase3_m3e_windows_validate.ps1`, SHA-256 `863966c2474a3dcfdeb9ac5cc1a2f22d8e296c8b04be26387cb207b0d023e6e1` |
| INFY check | `phase3_m3e_infy_check.py`, SHA-256 `49ee868178dde14ec638e174ccad99bfd3b77825b833bf9b0fb44fb33e22c332` |
| Deliberate breaks | `phase3_m3e_deliberate_breaks.py`, SHA-256 `589b3717ec27b1c097ae3a430af499b89d2f86ef9b1a16dcb28dc0c01e9888f8` |
| Location | `C:\Users\ASUS\OneDrive\Desktop\Major\phase3_validation\` (outside the repository) |
| Platform | Windows 11 (10.0.26300), Python 3.12.10, AMD Ryzen 5 4600H, 12 logical cores; every lock pin installed at its exact version |

| Step | Commit | Results |
|---|---|---|
| 1: policies | `ea0b33507c1db17bb43992e0dd2a5f4075bd1b6a` | 45 P1 and P2 policy tests passed |
| 2: update lifecycle | `e41a6b3a13580559c56bac2acd8424cc1206cb2a` | 45 policy tests again; 234 update, leakage and budget tests; 195 P0 regression tests in five M3d test files that did not change; the accepted M3d INFY script gave the 32 digest lines of the accepted M3d log; INFY 48 of 48 runs, identical in a second process; full suite 1,602 passed, 3 skipped, 0 failed; 54 of 54 deliberate breaks caught, applied one at a time to a scratch copy, with the 460 focused tests passing on the unmodified copy before and after |

Same 3 skips as below. The build of record, the preserved evidence, the lock file, the Phase 1 and Phase 2 worktrees and
every other branch, tag and remote reference were unchanged.

**M3e check on the build of record (INFY, validation stage): software, behaviour and reproducibility only.** Three policies
(P0, P1, P2), four families and four delays (0, 1, 5, 20) make 48 runs. Checked in every run:
* 739 decisions, 718 forecasts, 21 sessions without a forecast, and the same initial model for the three policies;
* updates exactly at the sessions that the rules give: for P1 calculated from the period, for P2 recomputed from the
  finished prediction table;
* training fingerprints and forecasts bit-identical to the M3c test driver when it refits at the same sessions;
* a new model used only after its deployment session, and trained on 750 released rows;
* attempts, deployments and charged time equal in the decision log, the counters and the events;
* identical deterministic content when repeated in the process and in a second process, in both Parquet variants, each
  passed explicitly.

P0 made no candidate fit. P1 made 11 updates in each of its 16 runs (sessions 1047, 1110, …, 1677), and P2 made 2 in each of
its 16 runs. All were successful candidate fits that were then deployed; the initial fit is not counted.

*Limits.* This is not research evidence. No MAE, RMSE, directional accuracy or other performance figure of a model or policy
was evaluated; the check recomputes P2's two window averages only to verify its triggers and does not print them. The
number of updates says nothing about benefit. The M3e check ran no other stock. No INFY run had a failed fit, a refused
admission or `W_NO_NEW_LABELS`; those paths are covered by tests with invented data only.

*Supplementary Linux runs* (cloud container, not acceptance evidence; logs in the same folder): full suite 1,603 passed, 2
skipped at `e41a6b3` (`linux_full_suite_m3e_e41a6b3.log`, SHA-256
`1cddf3efaa9c2a2e01db6239a94df77cdb1ee10935c004f5554eaf8b38b0f362`); 54 of 54 deliberate breaks caught
(`linux_deliberate_breaks_m3e_e41a6b3.log`, SHA-256 `d7c6b07775d512d061e0d7151fa1ce9553f6a7346fae88d9be4dfca4f64b60a6`).

**Earlier Phase 3 status (2026-12-25, M3d accepted):** 1,356 tests. Official acceptance run on Windows (`.venv-p3`),
2026-12-25 18:26–19:19 IST, result `ALL CHECKS PASSED`, script exit code 0:

| | |
|---|---|
| Log | `windows_validation_m3d_012c0fc_20261225T182635.log`, SHA-256 `1b17501051730193a894ca2a70a16bd718ae56259eeda47cf7c979eccdff9419` |
| Script | `phase3_m3d_windows_validate.ps1`, SHA-256 `a94c40d292b33316590e786767fd965089c02911ad12dfd1ee16ea120f98462b` |
| INFY check | `phase3_m3d_infy_check.py`, SHA-256 `5a7ac7b92f6d7b9ac1b8dc68cfe775e81d3b4f4457082c5164da5d22e1c7d6b5` |
| Deliberate breaks | `phase3_m3d_deliberate_breaks.py`, SHA-256 `f9b647c94d37527fa2cdd961ed40467d0726061e615c90ab3db53ae4c17f82b3` |
| Location | `C:\Users\ASUS\OneDrive\Desktop\Major\phase3_validation\` (outside the repository) |
| Platform | Windows 11 (10.0.26300), Python 3.12.10, AMD Ryzen 5 4600H, 12 logical cores; every lock pin installed at its exact version |

| Stage | Commit | Results |
|---|---|---|
| 1: fit timer | `d33c82aae29db8adf0918b09a0cfe1264f5ad9fc` | 205 M3c tests and 14 timer tests passed; the M3c real-build check gave the same training fingerprints, forecast and table digests and sampled forecasts as the accepted M3c log (13 lines); full suite 1,142 passed, 3 skipped, 0 failed |
| 2: M3d | `012c0fc7b43e878fad3154e6bab084fb07032be6` | 225 focused tests passed (14 timer, 211 M3d); INFY 16 of 16 runs, identical in a second process; full suite 1,353 passed, 3 skipped, 0 failed; 46 of 46 deliberate breaks caught, applied one at a time to a scratch copy, with the 225 tests passing on the unmodified copy before and after |

Same 3 skips as below. The build of record, the preserved evidence, the lock file and every other branch, tag and remote
reference were unchanged.

**M3d check on the build of record (INFY, P0, validation stage).** Four families and four delays (0, 1, 5, 20), 16 runs.
Every run has 739 decisions, 718 forecasts and 21 sessions without a forecast, one model version, no candidate activity
and 0 charged seconds. Training fingerprints and forecasts are bit-identical to those of the M3c test driver. Each run was
repeated within the process and in a second process with identical training fingerprints, forecasts and deterministic
table content, and both Parquet variants were passed explicitly. The measured times (`policy_us`, fit times) differ between runs, as A-49
allows. This is a software and reproducibility check: no accuracy was calculated, the M3d check ran no other stock, and it
says nothing about predictive performance.

*Supplementary Linux runs* (cloud container, not acceptance evidence; logs in the same folder): full suite 1,143 passed, 2
skipped at `d33c82a` (`linux_full_suite_timer_d33c82a.log`) and 1,354 passed, 2 skipped at `012c0fc`
(`linux_full_suite_m3d_012c0fc.log`); 46 of 46 deliberate breaks caught (`linux_deliberate_breaks_m3d_012c0fc.log`). The
INFY results have not been compared between Windows and Linux.

*Order of the timer gate.* The full Windows suite for the timer commit was run together with the M3d acceptance, not
before M3d was written. The script tests the timer commit first and applies M3d only if that stage passes.

**Earlier Phase 3 status (2026-12-25, M3c accepted):** 1,131 tests. At `77135a4` (M3c), Windows (acceptance, `.venv-p3`; log
`windows_validation_m3c_77135a4.log`): 1,128 passed, 3 skipped, 0 failed; all 205 new tests passed; all 30 deliberate
breaks, applied one at a time to a scratch copy, were caught. Linux (supplementary; run on the working files before the
commit, reported result, no log file kept): 1,129 passed, 2 skipped, 0 failed. Same skips as below. The read-only check
on the build of record completed on Windows and Linux: 160 initial fits (10 stocks, 4 families, 4 delays) and, for each
family, one INFY pass at D = 5 with two refits at fixed sessions, repeated with byte-identical tables within each
environment; the build was unchanged.

**M3c numerical agreement between two computational environments (A-49, A-40).** Windows 11 (Python 3.12.10) and a Linux
virtual machine on the same laptop (Python 3.12.16). Both logs report the CPU model "AMD Ryzen 5 4600H with Radeon
Graphics", with 12 and 4 logical cores. That label is what each system reports; it does not prove that the environments
are equivalent. They are treated as different, because at least the operating system, the Python build and the visible
cores differ, so A-40 applies and byte identity is not required. Discrete outcomes were compared exactly and are equal in
the two logs: model versions with their forecast origins, training windows, and the combined training fingerprint of each
family. All 88 sampled forecasts agree under the unchanged A-40 rule:

| Family | Sampled forecasts | Identical | Largest absolute difference | Outside A-40 |
|---|---|---|---|---|
| Linear | 22 | 0 | 6.25e-17 | 0 |
| Ridge | 22 | 0 | 3.45e-17 | 0 |
| Random forest | 22 | 22 | 0 | 0 |
| Gradient boosting | 22 | 22 | 0 | 0 |

For the two tree families the digests over all 718 INFY forecasts are also equal; for Linear and Ridge the digests differ
and only the sampled forecasts were compared.

*Limits of this evidence:* the M3c forecasts have not been compared between different CPU hardware. The sampled
forecasts are a software check: no accuracy was calculated, and numerical agreement is not evidence of predictive
performance or of one model being better than another.

**Earlier Phase 3 status (2026-12-24, M3b accepted):** 926 tests. At `5d5db0b` (M3b): Windows (acceptance, `.venv-p3`) 923
passed, 3 skipped, 0 failed; Linux 924 passed, 2 skipped, 0 failed. At `7798bb1` (M3a): 827 tests; Windows 824 / 3, Linux
825 / 2. Same skips as below. Deliberate breaks, applied one at a time to a scratch copy, were all caught on
Windows: 23 of 23 (M3a, `windows_validation_m3a_7798bb1.log`) and 20 of 20 (M3b, `windows_validation_m3b_5d5db0b.log`).
*Correction (2026-12-25):* this paragraph said that the breaks were caught on both platforms; no Linux record of those
runs was found, so no Linux result is claimed for them. The Linux suite totals for M3a and M3b in this paragraph are
reported results; no log file was found for them either. Read-only checks on the build of record passed on Windows for
all four delays (same two logs). For M3b, the in-memory tables were identical on Windows when repeated and after a round
trip, for both variants (zstd3, none) and all four delays (0, 1, 5, 20); the log holds the 16 digests (deterministic
columns and whole files). *Correction (2026-12-25):* this paragraph also said that these 16 digests were identical on
Windows and Linux. That comparison was reported on 2026-12-24, but no record of the Linux digests was found, so equality
between the platforms is not claimed. M3c-0 changes documentation only, so the suite was not repeated.

**Earlier Phase 3 status (2026-12-24, M2.5a accepted):** 667 tests. At `b02dee8` (M2.5a): Windows (acceptance, `.venv-p3`) 664
passed, 3 skipped, 0 failed; Linux 665 passed, 2 skipped, 0 failed. Both platforms: all 266 focused persistence tests
passed, including the 83 comparator tests. The comparator also found all 16 preserved Windows/Linux evidence file pairs
of M2.4 equivalent and the 8 deterministic pairs byte-identical (read-only). M2.5b changes documentation only, so the
suite was not repeated. Skips: the 2 live-network tests (both platforms) and, on Windows, the GNU OpenMP check (Windows
wheels use vcomp; the OpenMP limit is covered by `test_any_openmp_pool_limited`). M2.4 platform procedure (A-69):
Windows is the reference and acceptance platform; Linux gives targeted cross-platform verification (one probe run plus
the comparison). The probe's results are in `docs/PHASE_3_M24_DETERMINISM_REPORT.md`. Earlier: M2.4 at `1e0ab80`, 584
tests, Windows 581 / 3, Linux 582 / 2; M2.3 at `faf8d61`, Windows 476 passed / 3 skipped (accepted); M2.2 at `1b2d2b4`,
Windows 398 / 3, Linux 399 / 2.

**Status (2026-12-20 20:50 IST, Phase 2 complete, A-41):** 238 tests; final Phase 2 results: Windows (user, merged code,
clean working tree) 236 passed, 2 skipped, 0 failed; Linux (`40751c9`) 236 passed, 2 skipped, 0 failed; the skipped tests
are the two live-network tests. History follows.

**Earlier status (2026-12-20, Phase 2):** 227 tests. Linux runs on branch `phase-2-simulation` (2026-12-19 and again
2026-12-20): 225 passed, 2 live-network tests skipped by design, 0 failed (≈ 100–130 s). Phase 1 tests alone on
2026-12-20: 139 passed, 2 skipped. Windows run 1 of the Phase 2 branch (user, 2026-12-20): 224 passed, 2 skipped,
1 failed — the P-40 build test assumed LF fixture files, but the `cfg` fixture's `write_text` writes CRLF on
Windows; fixed in `b7ba283` (explicit LF/CRLF variants via `write_bytes`). Windows run 2 (user, 2026-12-20, `ff9ad3b`):
225 passed, 2 skipped, 0 failed; P-40 tests 12 passed; `bama-synth samples --seed 2000` byte-identical across two
Windows runs; Windows vs Linux: identical draws and ground truth, last-bit float differences, equivalent under
A-40 (report §14, §16). From A-40 on: 238 tests (11 added in `tests/unit/test_synthetic_reproducibility.py`). Phase 1 tests: 141 (final Windows sign-off run: 139 passed, 2 skipped;
`docs/TEST_CASES_PHASE1.md`). Phase 2 added 86 tests (§6). Phase 0 feasibility scripts are not unit-tested library
code.

## 1. Commands (from Phase 1)

```bash
python -m pytest                       # all tests
python -m pytest tests/leakage -q      # leakage suite (mandatory before any phase sign-off)
python -m pytest -m "not slow"         # fast suite
```

Phase 2 (synthetic streams, feedback tracker, P-40 hashing):

```bash
python -m pytest tests/unit/test_synthetic_generator.py tests/unit/test_synthetic_stylised.py \
    tests/unit/test_synthetic_config.py tests/unit/test_synthetic_io_cli.py \
    tests/leakage/test_synthetic_features_no_future.py                 # generator
python -m pytest tests/unit/test_feedback_tracker.py tests/integration/test_phase2_end_to_end.py   # feedback
python -m pytest tests/unit/test_p40_hashing.py tests/integration/test_p40_build_hash.py           # A-38
bama-synth samples --seed 2000 --out <dir>   # one stream per pattern/mechanism; run twice and compare SHA-256
                                             # with docs/PHASE_2_REFERENCE_HASHES_LINUX.txt
python scripts/phase2_figures.py --out <dir> # documentation figures (synthetic data only)
bama-synth compare <dir_a> <dir_b>           # A-40 check, e.g. a Windows run against a Linux run (exit 0 = equivalent)
```

## 2. Required categories (spec §12.1) → phase and concrete tests

| Category | Phase | Concrete tests (examples) |
|---|---|---|
| Return calculations | P1 | hand-computed log returns; NaN across a missing session; no return across holidays; adjusted vs unadjusted split-day test |
| Feature windows | P1 | each feature equals a reference implementation; NaN when any window input is missing; scale-invariance (multiplying all prices before date d by k leaves features after d unchanged) |
| Chronological splits / date alignment | P1 | partitions disjoint and ordered; NIFTY aligned by session; special sessions excluded |
| Delayed-feedback arrival | P2 | label for origin t released exactly at t+1+D; D = 0 and D > 0 |
| Labels unavailable before reveal | P2 | no API path returns unreleased labels (property-based test over random D and origins) |
| Drift generator change points and seeds | P2 | same seed → identical bytes; change points match config; regime-specific invariants (SYNTHETIC_DRIFT_DESIGN §7) |
| Decisions and reason codes | P3/P4 | one test per reason code in ADAPTATION_POLICY_DESIGN §4; baselines' trigger rules |
| Budget manager: count and runtime | P4 (interface P3) | N never exceeds K; blocked requests logged; C ≤ B + ε; deployment refused after exhaustion |
| Failed/rejected fits charged | P4 | injected failing estimator and rejected candidate both increase C |
| Hard stop | P4 | over-long fit is killed near the deadline; charged = T_rem; worker restarts; Windows run required |
| End-to-end synthetic integration | P3/P4 | short stream through every policy; outputs validate against the schema |
| Experiment-schema regression | P3 | saved run directory matches `SCHEMA_VERSION` fixtures |
| Engine independent of dashboard | P6 | engine CLI and full test suite pass in a clean environment **without Streamlit installed**; an import-graph test asserts that no module under `src/` imports `streamlit` or `dashboard` |
| Output contract (spec §10.4) | P3/P5/P6 | every dashboard-facing file exists with its schema for a sample experiment; `results/index.csv` is consistent with the run directories |
| Dashboard consistency | P7 | values displayed by each dashboard view equal the engine files they come from (metrics, decision counts, budget totals); real-data drift events are labelled `detected` |
| Point-in-time adjustment (D-04) | P1 | features computed with only prices and corporate actions known up to s equal the features from the fully adjusted history |
| NSE validation tool | P0 (done, synthetic) | `python tools/nse_validation/nse_validate.py selftest`: 9 checks passed on 2026-12-18 (synthetic files only) |
| Leakage (target/feature timestamps) | P1–P4 | every training row satisfies t+1+D ≤ s; feature-hash comparison for perturbed future data (changing data after s must not change any feature or decision at s) |

## 3. Phase 0 verification performed (not unit tests)

| Check | Result | Evidence |
|---|---|---|
| Same pilot measurement code on both machines | Cloud run used `pilot_fit_time.py` SHA-256 `c575186d…`; laptop runs used `4ce741c8…`. The only difference is the added `--windows` CLI option (same patch applied on both copies; checksums matched after patching) | d06_fit_time logs |
| Laptop results transfer integrity | SHA-256 `a3166388…` identical on device and workspace | d06_fit_time |
| River API smoke test | ADWIN and PH alarms after a synthetic mean shift | dependency_checks/river_api_check.md |
| Hard-stop probe | 3/3 deadlines enforced on both Linux environments | runtime_enforcement/results_*.json |

## 4. Known limitations

* Wall-clock tests are environment-sensitive. Timing assertions use tolerances and are marked `slow`.
* Windows hard-stop behaviour is untested until Phase 4.

## 5. Phase 1 test suite

| Folder | Content |
|---|---|
| `tests/unit/` | parsing, acquisition and failure handling, quality/calendar/cleaning rules, returns and status rules, corporate actions, features and partitions, config and paths |
| `tests/integration/` | end-to-end pipeline on synthetic raw files (`tests/fixtures/synth.py`), reproducible rebuild, NSE evidence, CLI and diagnostics; optional live Yahoo test (`-m network`, needs `BAMA_NETWORK_TESTS=1`) |
| `tests/leakage/` | point-in-time (as-of) adjustment test (D-04 mandatory), future-perturbation test, target alignment, "data layer fits nothing" |

The fixtures are synthetic and contain injected anomalies. They are not market data.

## 6. Phase 2 test suite (2026-12-19)

| File | Tests | Covers (instructions §13) |
|---|---|---|
| `tests/unit/test_synthetic_generator.py` | 25 | generator 1–12 and 14: identical bytes for the same seed/config, different seeds differ, no-drift has no change points, exact abrupt point and random placement window, gradual start/end and weights, recurring return to A (incl. 3 switches), concept / covariate / volatility / combined invariants, ground truth = schedule and oracle = g(x), valid prices and volumes (with shocks), shocks not drift, population R² at 0.02 / 0.05 / 0.10 (calibrated exactly; independent 200k sample within 10 %), GARCH long-run variance and constraints |
| `tests/unit/test_synthetic_stylised.py` | 3 | excess kurtosis > 1, ACF1(|r|) > 0.1, |ACF1(r)| < 0.1, volume–volatility link, market sd (no drift, 20,000 sessions, seeds 1000–1002) |
| `tests/unit/test_synthetic_config.py` | 13 | approved values present (A-36, A-37, design defaults); invalid combinations and unknown keys rejected; config hash LF = CRLF |
| `tests/leakage/test_synthetic_features_no_future.py` | 7 | generator 13: core18_v1 used unchanged via the adapter; oracle is a function of the features; features at origin n unchanged by truncating or perturbing sessions > n |
| `tests/unit/test_synthetic_io_cli.py` | 3 | write-once files, exact float round trip, provenance hashes, no timestamps in deterministic files, CLI |
| `tests/unit/test_feedback_tracker.py` | 20 | feedback 1–12: reveal at t+1+D for D = 0/1/5/20, configured delays only, no early visibility (randomised origins), pending records hold no actuals, deterministic same-session order, duplicate ids, invalid delays and records, exactly-once release, error and unavailable labels, CSV schema |
| `tests/integration/test_phase2_end_to_end.py` | 3 | integration: deterministic stream → fixture forecast → tracker → reveal at t+1+D → error, checked against ground truth (D = 0, 5, 20) |
| `tests/unit/test_p40_hashing.py` | 10 | hashing 1–5: LF = CRLF, content change, lone CR kept, files not modified, provenance format, `.gitattributes` via `git check-attr` |
| `tests/integration/test_p40_build_hash.py` | 2 | CRLF checkout gives the same build suffix; a content change gives a different one |

Mechanics tests use a 100,000-step calibration sample for speed; the R² accuracy test uses the production setting
(500,000 steps). All random inputs use fixed seeds, so results are deterministic on a given platform.
| `tests/unit/test_synthetic_reproducibility.py` | 11 | A-40: same-platform byte identity; last-bit differences equivalent; out-of-tolerance and discrete changes detected; missing files/streams; CLI exit codes; tolerance rule; `numerical_environment` in `provenance.json`; full-precision output |

## 7. Phase 3 test suite (from 2026-12-20; milestones M1, M2.1, M2.2, M2.3, M2.4, M2.5, M3a, M3b, M3c, M3d, M3e, M3f, M3g, M3h, M3i, M3j)

| File | Tests | Covers |
|---|---|---|
| `tests/integration/test_pilot.py` | 15 | M3j pilot on a small invented experiment: plan first, continuation, failed runs kept, repeats compared, another plan refused, lock, report tables, loading one stock from a build of several |
| `tests/unit/test_pilot_plan.py` | 14 | M3j run matrix: exactly the approved 720 runs and 80 repeats; changed or pending settings refused |
| `tests/integration/test_run_metrics.py` | 84 | M3i metrics written with a complete run and verified again from the stored tables |
| `tests/unit/test_metrics.py` | 93 | M3i formulas of §3.2, null reasons, percentiles, reconciliation of times and deployments |
| `tests/unit/test_aggregates.py` | 35 | M3i comparison tables: expected matrix, matching, aggregation, cohorts |
| `tests/unit/test_generations.py` | 46 | M3i immutable generations, `CURRENT.json`, repeated and interrupted builds |
| `tests/unit/test_experiment_environment.py` | 73 | M3i experiment records and environment rules |
| `tests/unit/test_run_tables.py` | 13 | M3h table schemas and values: models, budget events, timings, timeline (one alarm per model, every request), null values, configuration of every policy |
| `tests/unit/test_run_storage.py` | 67 | M3h run folders: run ID, OneDrive and path length refused, lock between processes and after a killed process, write once, manifest last, repeated rename, every kind of damage refused by reader and index, extension point (only `metrics.json`, once, only with tables, no change of other files) |
| `tests/integration/test_stored_runs.py` | 87 | M3h complete runs of P0–P3, four families, real-like and synthetic streams: stored equals calculated; no influence on the run; repeat in a second process; failed and interrupted runs; contradictions between tables; ground truth not read before the end; no local path, no final-test value |
| `tests/unit/test_reference_forecasts.py` | 43 | M3g schema and values: version 2 is version 1 plus two columns; the exact mean; the mean is outside the fingerprint and the measured fit; invalid targets and too few labels refused; references with wrong origins, versions or values refused |
| `tests/integration/test_reference_forecasts.py` | 93 | M3g in complete runs of P0–P3, four families, four delays, real-like and synthetic streams: both references recalculated from the private labels; change only at a deployment; failed and refused updates; the same scored origins in every run; no influence on any decision; errors put in on purpose (unreleased label, wrong window, wrong snapshot, shifted origin, invalid value, influence on policy or budget) are noticed |
| `tests/unit/test_drift_detector.py` | 54 | M3f wrapper and descriptor: every River constructor parameter explicit, with its exact type; alarm and no alarm at the preliminary settings, rising and falling errors; the same answers as a bare River detector; River loaded with the first detector only; exact descriptor bytes, hashes, equivalent and different descriptors, separate process |
| `tests/unit/test_policy_drift_detector.py` | 35 | M3f P3: asks from the alarm on; the answer is read after every error; the request outlives River's own reset; further errors still processed; a new model version brings a new detector, no request and a count of 0; old-model and missing feedback ignored; duplicate or reordered feedback refused |
| `tests/integration/test_drift_updates.py` | 198 | M3f P3 in the run loop, invented returns: both detectors, four families, four delays, against a rule written out separately with bare River detectors and the M3c test driver; refused admission, failed fits and `W_NO_NEW_LABELS` (forced through the gate) leave the alarm pending; last session; `n_errors`; without an alarm the forecasts of P0; repeats, both variants and separate processes |
| `tests/leakage/test_drift_no_future.py` | 60 | M3f isolation: later data, unreleased labels, labels of `finish()` and final-test content have no influence; the detector gets exactly the released errors of the current model; training rows of every model, the initial one included, are released; nothing the policy holds leads to the gate or to labels |
| `tests/unit/test_policy_periodic.py` | 16 | M3e P1: approved period; waits at 62 elapsed sessions, asks at 63; only a deployment resets the clock; asks again until then; a skipped session or a second run refused |
| `tests/unit/test_policy_error_threshold.py` | 29 | M3e P2: approved parameters; 79 and 80 errors; strict threshold to the last bit; hand-calculated windows; exact summation; several items in one session; missing labels; late feedback of an old model; new history per model; duplicate or reordered feedback refused |
| `tests/integration/test_model_updates.py` | 152 | M3e updates: P1 and P2 for four families, four delays, real-like and synthetic streams, against rules written out separately and the M3c test driver; approved settings at full synthetic size; order of calls; first use of a new model; last session; no newer label; refused admission; failed fits; errors that stop a run; accounting; `DECISIONS` version 2; P0 never reaches the lifecycle; repeats, both variants and separate processes |
| `tests/leakage/test_model_updates_no_future.py` | 51 | M3e isolation: later data and unreleased labels change no earlier decision, diagnostic or model; training rows of every update are released; late feedback of an old model does not count for P2; nothing a policy holds leads to the gate or to labels; final-test content has no influence |
| `tests/unit/test_fit_timer.py` | 14 | M3d fit timer: encloses exactly `Pipeline.fit`, inside the thread limit; changes no model, fingerprint or forecast; a failed fit is timed and reported as before; not started for refused input; optional and keyword-only |
| `tests/unit/test_fit_worker.py` | 63 | Phase 4 M4b fit process: same models as in the parent for four families; times, deadline from the start of the fit, stopped, late and just-ended fits; exception, crash, hang, 12 damaged or wrong answers, other code, other clock; one thread, no file written, no storage code loaded; the worker ends itself after its parent was killed. Faulty workers in `tests/fixtures/worker_faults.py` |
| `scripts/phase4_worker_gate.py` | – | the M4b gate with real fits and process ends. Only a full run on Windows is evidence; `--quick` is a rehearsal |
| `tests/unit/test_worker_gate.py` | 41 | The gate itself: the orphan trials run outside OneDrive wherever the output is (A-03); a trial counts only if its state is shown by the journal of its worker, and no orphan criterion is met unless every planned trial was executed; every wait for the parent of an orphan trial is bounded; a worker that stays, takes another job, writes a file or stores a candidate after its parent's end is recognised; a worker that had to be ended by the gate is never a success; an error in a test leaves no process and no lock; counts and limits of the official gate |
| `tests/unit/test_budget_profiles.py` | 58 | Phase 4 M4c: caps from actual lengths, time budgets, custom budgets, every refused form |
| `tests/unit/test_enforcing_manager.py` | 49 | Phase 4 M4c: estimate, both limits and their boundaries, charge of every outcome, overrun, lapse of a rejected candidate, restart, calibration; one test with the real worker. Artificial times from `tests/fixtures/budget.py` |
| `tests/unit/test_policy_baap.py` | 57 | Phase 4 M4d: every gate and formula of BAAP-v1, boundaries, cooldown, alarm, configuration refused unless approved |
| `tests/integration/test_enforced_runs.py` | 34 | Phase 4 M4d: complete runs against an independent calculation of all decisions; holdout, acceptance, every outcome |
| `tests/integration/test_phase4_storage.py` | 57 | Phase 4 M4e: storage and both readers, tampered runs, contradicting tables, compliance, replay and forged traces, driver, aggregates |
| `tests/integration/test_phase4_stress.py` | 22 | Phase 4 M4f, Set D: constructed stress cases, each stored, recalculated and replayed; two with real workers |
| `scripts/phase4_check_tables.py` | – | independent check of the aggregate tables from the raw tables of the runs |
| `scripts/phase4_deliberate_breaks.py` | – | 21 deliberate breaks of Phase 4 rules in temporary copies; Linux: 21 of 21 detected |
| `scripts/phase4_phase3_compatibility.py` | – | Phase 3 results read and reproduced with the Phase 4 code |
| `tests/unit/test_policies.py` | 25 | M3d policies: exactly the approved codes, each with its own decision; P0 always waits; the context is immutable and holds three fields; importing `policies` loads no model, budget, stream or experiment code |
| `tests/unit/test_budget_manager.py` | 31 | M3d budget manager, M3e nullable estimate (an unknown estimate is admitted and recorded as unknown, not as 0; the M3d test that refused `None` was changed for this, A-91): the interface is §10 with the approved additions and agrees with `configs/budgets.yaml`; the initial fit is recorded and not charged, attempted or deployed; a second one is refused; a candidate is charged for `Pipeline.fit` only, also if it fails; refused input is not an attempt; a failed candidate cannot be deployed; never blocks, deadline recorded only; calls out of order, for another stream or an earlier session refused |
| `tests/unit/test_decision_log.py` | 28 | M3d `DECISIONS` schema and builder: exact columns, types and classes; no outcomes; `PREDICTIONS` unchanged; one row per session with or without a forecast; inconsistent rows and unexplained version changes refused |
| `tests/integration/test_run_loop.py` | 88 | M3d runner: P0 for four families, four delays, real-like and synthetic streams, equal to the M3c test driver; order of calls; one initial fit and no candidate call; missing labels do not stop a run; a failure at any step stops it without a result; repeats, round trips in both variants and separate processes identical apart from measured times; nothing is written |
| `tests/leakage/test_run_loop_no_future.py` | 40 | M3d isolation: validation labels cannot change P0; later data cannot change earlier rows; a policy sees a label only from its release on and never those of `finish()`; nothing it holds leads to the gate or to labels; final-test content has no influence |
| `tests/unit/test_models.py` | 103 | M3c models: the approved pipelines and parameters, every other library setting pinned; seed handling; identical refits; Linear and Ridge against independent solutions; scaler fitted on exactly the given rows; a failed fit raises and returns no model; refused input; every fingerprint component and the documented byte layout |
| `tests/integration/test_model_prequential.py` | 65 | M3c models through `LabelGate` to a stored table: four families, four delays, real-like and synthetic streams; a refit is first used at the next eligible origin; a failed refit leaves the caller's model unchanged; both Parquet variants, each passed explicitly; separate processes; last-bit input differences within A-40 |
| `tests/leakage/test_model_no_future.py` | 37 | M3c isolation: later data, unreleased labels and final-test content cannot change earlier models or forecasts; scaling uses the training window only; a fitted model holds no route to labels |
| `tests/unit/test_prediction_table.py` | 47 | M3b schema and builder: the exact approved columns, types, nullability and classes; the masked-array contract, also for masks that are all false or all true, and a zero-row table; every row holds its own forecast, target, label and error (unique sentinels, four delays); the three label outcomes; the feature hash of the row the gate handed out; only after `finish()`; complete history whatever was collected; private labels never read, tracker unchanged; altered, missing, pending or duplicated records refused |
| `tests/integration/test_stream_prequential.py` | 52 | M3b from stream to stored table and back: round trips in `zstd3` and `none`, each passed explicitly; no variant selected or assumed; write once; byte-identical repeats, also from separate processes with other hash seeds and time zones; comparator: a last-bit feature change is a `features_sha256` diagnostic only, a last-bit forecast change is within A-40, any changed outcome or association is not equivalent; final-test numbers in neither the table nor its file |
| `tests/unit/test_streams.py` | 42 | M3a `StreamData` and adapters: boundaries, exact values and feature order, eligibility; no public label field; read-only arrays; constants equal to the project configuration; changed files, wrong universe, malformed rows and wrong stage metadata refused without reading a test row; synthetic boundaries and refused test seeds |
| `tests/unit/test_label_gate.py` | 63 | M3a `LabelGate`: every released label belongs to its own forecast origin (unique sentinels, four delays); initial rows; exact training rows at every session; pool labels mature without forecasts; enforced order; one clock; approved delays only; `finish()` semantics; separate unavailable reasons; the same scored set for every delay |
| `tests/leakage/test_stream_no_future.py` | 55 | M3a isolation: an unreadable first test row or withheld target changes nothing and is never parsed; no access to synthetic rows from `stage_end` or to ground truth; prefix invariance; attempts to bypass the tracker's release ledger refused; the boundary guard runs before any label lookup |
| `tests/unit/test_persistence_compare.py` | 57 | M2.5a comparator on in-memory columns: equal, zero-row, all-null and self-compared tables; one changed value in each of the five types, nullable and not, with the right column and row; code-point strings; integers beyond 2⁵³; mask differences in both directions; values under masks ignored; A-40 boundaries, signed zero and overflow; only `floats_agree` decides, with its default tolerances; row counts and row order; measured and provenance differences reported but never decisive, without tolerance; missing, extra, wrongly typed, unequal-length and NaN columns `invalid` on either side; bad schema argument raises; canonical-JSON results; importing loads neither the probe nor Phase 2 |
| `tests/integration/test_table_comparison.py` | 26 | M2.5a comparator on files (at most 1,230 rows): both variants and one against the other; a file with a copy and with itself; process values as diagnostics; empty, non-Parquet, truncated and page-damaged files `invalid`, also when compared with themselves; missing file, directory, wrong version, column set and table; inputs only read; the same verdict as the M2.4 probe's `compare` in 12 cases (the probe is a test oracle only) |
| `tests/integration/test_parquet_determinism.py` | 105 | M2.4b determinism probe (`persistence/determinism.py`), both variants: pinned logical input digests at the approved sizes 0/1/1,230/200,000 (identical on Windows and Linux), exact types, special values, nulls, cardinality and the dictionary fallback at 200,000 rows; digests and writer ignore values under masks, detect mask and unmasked changes; measurement identity excludes measured and provenance columns; P01–P12 pass and catch a nondeterministic and an environment-dependent writer; footer violations; Arrow pool restore after errors and nesting; one real 10-child run (hash seed, time zone, Arrow pools, one change each; C06/C07 exercised exactly when the locale exists, else `not_exercised`); 24 controlled child results (fail / not exercised / pass rules); output-folder guard; exit codes 0/1/2 of `run`, `compare` and the child command incl. `--require-exercised` and write-once output; `compare` validity, A-58 criteria, A-40 boundaries (1 ULP, 5e-13 and 2e-12 relative, 5e-16 and 2e-15 absolute at zero), null masks, missing entries and variants, and verification of reference files against their reports (A-71: missing file, altered bytes, wrong size, wrong or outside path, recorded footer mismatch) |
| `tests/unit/test_persistence_json.py` | 23 | M2.3a canonical JSON: exact bytes for a fixed object; sorted keys at every level, indent 1, ASCII, LF, exactly one trailing newline; order-independent stable bytes; exact round trip (−0.0, large ints, subnormal, max double, bool vs int); rejection of NaN, ±∞, non-str keys, tuples, sets, bytes, NumPy scalars/arrays, dates and subclasses with the offending path in the message; write-once (and nothing written for an invalid value); strict reader rejects NaN/Infinity tokens and duplicate keys |
| `tests/unit/test_persistence_tables.py` | 55 | M2.3b typed Parquet tables, both variants (zstd3, none) where relevant: schema and table-kind rules; strict input (dtypes, 1-D, column set, lengths, unmasked NaN/±∞/NaT, non-str and non-UTF-8 strings, plain vs masked arrays); round trips of all five types with nulls (masks exact, int stays int64, bit-exact floats incl. −0.0/subnormals/extremes, Unicode, dates incl. 1969-12-31); placeholders under masks and full mask arrays; all-null and no-null nullable columns; zero-row tables (pyarrow 26.0.1: one row group); footer (exactly four `bama.*` keys, no `ARROW:schema`, created_by, one row group, compression per variant, statistics); writer options cover every parameter of `pq.write_table` and `pq.ParquetWriter`; no variant selected (`VariantSelectionPending`); single-threaded `ParquetFile.read` (spy) and a syntax-tree guard against `pq.read_table`/datasets; read validation (name, version, kind, column classes, types, nullability, order, foreign or extra footer keys, row groups, non-Parquet bytes); write-once; deterministic digest (file hash for deterministic tables, ignores measured/provenance, detects deterministic changes); in-process repeat smoke; 20-process write-read-exit regression (10 per variant, every exit code 0) |
| `tests/unit/test_environment.py` | 20 | M2.2 `utils/environment.py`: all record fields present; package versions equal the installed distributions; JSON-safe without NaN/Infinity; Phase 2 `numerical_environment()` wrapped with unchanged output and shape; no file paths recorded; thread env vars, CPU (model, source, logical cores) and PyArrow CPU/IO pool sizes recorded; pools equal threadpoolctl's; importing the module loads neither the synthetic package nor scikit-learn/joblib. `single_thread()`: every detected BLAS/OpenMP pool at one thread inside (report and live state agree); NumPy's and SciPy's OpenBLAS pools detected and limited where their builds report OpenBLAS; GNU OpenMP (libgomp) limited where loaded, any OpenMP runtime otherwise; restore after normal exit, after an outer two-thread limit, after an exception and with nesting, each starting from a known two-thread state (a disabled restore fails all four); environment variables never modified; PyArrow pools recorded, not changed. Platform-specific checks use feature detection and skip with a stated reason |
| `tests/unit/test_dependency_apis.py` | 34 | M2.1 dependency validation: installed scikit-learn, river, pyarrow, joblib, threadpoolctl, numpy, scipy, pandas, pydantic and pyyaml equal the Windows lock; `threadpoolctl` declared and `joblib` not (A-54); the four configured estimators accept the `models.yaml` parameters and every tuning-grid point (construction only, no fitting); `random_state` only injected for RF and GB, Ridge keeps `solver="auto"`; River 0.27.0 ADWIN and Page–Hinkley accept the pilot settings and all 18 grid points, the written-out parameters equal River's constructor defaults, `mode="up"` alarms on an increase and not on a decrease, alarms are deterministic and repeat on a fresh instance and on `clone()`, no alarm before the change |
| `tests/unit/test_phase3_config.py` | 109 | M1 configuration validation (80) and the A-53 follow-up (30 new tests replacing 1, net +29: both model seeds required, strict integers in [0, 2³²−1], loaded as 42, null blocks execution, generation seeds unchanged; `pilot_status: provisional` on P1–P3 and cannot claim `selected`; River pinned in `pyproject.toml` and the lock file): approved values of `configs/models.yaml` (A-44, A-45, A-48), `policies.yaml` (A-50, A-23, EXPERIMENTAL_PROTOCOL §1), `budgets.yaml` (A-04, A-43) and `experiments/phase3_pilot.yaml` (A-50); fixed guards equal the approved decisions (A-21, A-37, A-39); unknown and missing keys rejected in every file (no Python defaults); invalid model, policy and budget values rejected (incl. `n_jobs` ≠ 1, grids without the configured value, PH `mode` ≠ "up", tie-break ≠ ADWIN, any non-permissive profile or limit); the pilot refuses the test stage, test-data access, real dates from 2022-01-01 or before 2019-01-01, synthetic test seeds 2000–2029 and non-validation seeds, test placement, unapproved delays and BAAP-v1; cross-file checks against `configs/data.yaml` (A-21 boundaries, A-10 universe) and `configs/synthetic_drift.yaml` (A-37 delays, valid scenarios); pending model seeds block runs; hashes ignore line endings (A-38) |

Phase 3 tests copy the configuration files into a temporary directory before changing them; the repository's files
are never edited by tests. The M3 tests use small invented builds and short development-seed streams
(`tests/fixtures/streams.py`), never market data. The M2.4b tests run the probe battery at 0, 1 and 1,230 rows (`PROBE_SIZES` patched in the
tests only) and, because pytest's temporary folders on the Windows laptop lie inside the working tree of the
home-folder repository `C:\Users\ASUS\.git`, restrict the probe's Git guard to pytest's temporary tree through
`monkeypatch` (undone after each use; `test_production_guard_is_never_left_patched` checks the production guard).

## 8. M3f acceptance plan (approved 2026-12-27, A-94, A-96 and their clarifications; carried out 2026-12-27)

The plan is kept as approved. The results are at the top of this document. The case named under *Limit* occurred: no real INFY
run had a successful deployment, and the log says so for both detectors.

* **Tests:** unit, integration, leakage, regression and reproducibility tests of P3 with both detector configurations. Invented
  errors large enough to alarm exercise the update path.
* **INFY mechanism validation, 32 runs:** ADWIN and Page–Hinkley × linear, Ridge, random forest and gradient boosting × D = 0, 1, 5
  and 20, on validation data under the permissive manager. It checks the mechanism; no accuracy or other performance value is
  computed.
* **Regression:** the 48 accepted M3e runs of P0, P1 and P2 keep their digests.
* **Descriptor (A-94 clarification):** serialized with `canonical_json_bytes` and hashed over exactly those bytes. Tests verify that
  equivalent descriptors give identical bytes and hashes, and that the ADWIN and Page–Hinkley descriptors give distinct hashes.
* **Evidence in the Windows log:** the full descriptor of each detector configuration and its SHA-256, the project commit, the
  dirty state of the working tree and the computational environment.
* **Evidence for each of the 32 INFY runs (A-96 clarification):** detector identifier; model family; delay; full descriptor and hash,
  or an unambiguous reference to the descriptor already printed; whether any successful deployment occurred; output digests of the
  decision and prediction tables; result of the second process.
* **Verified internally for each run:** every alarm against an independently instantiated River detector fed the same eligible
  released errors; pending-alarm behaviour, including that `W_NO_NEW_LABELS` does not clear it (A-93 clarification; covered by tests
  where the real build does not reach it); model versions and deployments; budget accounting; output reproducibility.
* **Not reported:** aggregate alarm counts, first-alarm positions, detector rankings, comparative conclusions, forecasting accuracy
  metrics. INFY results are not used to select a detector (Phase 5). The digests of the two detectors differ in any case, because
  both tables hold `config_ref`; such a difference says nothing about their decisions.
* **Limit:** with the preliminary settings the real build may show no P3 update. That would be no finding about P3. The log must
  then distinguish explicitly between the INFY reproducibility checks and the tests with invented errors, which alone would
  exercise the update path.
