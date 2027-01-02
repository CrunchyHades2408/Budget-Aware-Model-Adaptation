# Changelog

All meaningful code, schema, research-design and documentation changes. Dates are ISO (IST).

## [Version 1: reports for the review] — 2027-01-02
- `docs/VERSION_1_REPORT.md` (generated from the stored tables by `scripts/version1_report.py`), `docs/VERSION_1_ACCEPTANCE.md`, `docs/DEMONSTRATION_GUIDE.md`.
- `scripts/version1_review_check.py`: read-only facts for the review and the reproduction in a fresh environment. Nothing below `src` or `configs` is changed.

## [Version 1: correction of the repeats step] — 2027-01-02
- **A-124:** `scripts/version1_repeats.py` replaces `bama-v1 repeats`; `scripts/version1_resume_check.py` is a read-only check before and after.
  Nothing below `src` or `configs` is changed, so calibrations, runs and the frozen execution set stay valid. Tests: `tests/integration/test_version1_repeats.py`.
- Tests only: one new test read the held `.lock` of an open results folder, which Windows refuses. It now uses `snapshot`, moved from `test_pilot.py` to
  `tests/fixtures/runs.py`; `contents` refuses a held lock on every system; the lock of the repeats is tested separately.

## [Version 1: reduced Phases 5 to 7] — 2027-01-02
- **A-119–A-123:** scope, artificial control and Gate S, seed roles, execution set, statistics. Plan: `docs/VERSION_1_PLAN.md`; open work: `docs/VERSION_2_ROADMAP.md`.
- New package `version1/` with the command `bama-v1`; `configs/version1/`; `persistence/reader.py`; `dashboard/`; `scripts/version1_deliberate_breaks.py`.
- `experiments/decision_log_v3.py`: policies whose name begins with `p4_baap_v1_variant_` are checked by the rules of BAAP-v1. No other accepted module, and
  no approved configuration, is changed.
- Corrected documents: README, PHASE_STATUS, SOFTWARE_ARCHITECTURE §3, RESEARCH_FORMULATION §3.7.

## [Phase 4 signed off] — 2027-01-01
- **A-118:** the user signed off Phase 4 as complete. Documentation only.

## [Phase 4 Windows acceptance and final report] — 2027-01-01
- **A-117:** Windows acceptance of `f32d8a7` passed; `docs/PHASE_4_IMPLEMENTATION_REPORT.md` completed from its logs and raw results. Documentation only.

## [Phase 4 M4f: acceptance and validation code] — 2027-01-01
- `experiments/phase4_validation.py`: also `smoke`, a short test of the whole chain in a temporary folder.
- `scripts/phase4_deliberate_breaks.py`: 21 deliberate breaks in temporary copies, each with the test that must notice it.
- `scripts/phase4_phase3_compatibility.py`: the stored Phase 3 runs, their tables and 40 repeated runs, checked with the Phase 4 code.

## [Phase 4 M4e: records, compliance, replay, aggregates] — 2027-01-01
- **A-116:** runs with limits are stored with manifest version 2 (DATA_SCHEMA §9.14). The Phase 3 schemas, reader, writer, tables and their code
  fingerprint are unchanged.
- New: `persistence/schemas_phase4.py`, `runs_phase4.py`, `evaluation/metrics_phase4.py`, `compliance.py`, `experiments/phase4_storage.py`,
  `timing_trace.py` (trace and replay), `phase4_validation.py` (driver of the M4f experiments), `reporting/budget_tables.py`,
  `scripts/phase4_check_tables.py` (independent check of the tables).

## [Phase 4 M4d: BAAP-v1 and candidate acceptance] — 2027-01-01
- `policies/baap.py`, `models/holdout.py`, `configs/baap_v1.yaml`, `experiments/phase4_config.py`: BAAP-v1 with the approved starting values.
- `experiments/updates.py`, `runner.py`: the estimate reaches `admit`; a policy with an acceptance test is asked before the deployment; runs with
  limits write decision table version 3 (`experiments/decision_log_v3.py`). P0–P3 and runs without limits are unchanged.
- **A-115:** eight Phase 4 reason codes in a list of their own.

## [Phase 4 M4b gate passed; M4c: budget manager with limits] — 2027-01-01
- **A-114:** the M4b gate passed on Windows (29 of 29 criteria, commit `4654f57`).
- `budget/enforcing.py`, `profiles.py`, `calibration.py`, `records.py`, `configs/budgets_phase4.yaml`: profiles and custom budgets, seven-fit
  calibration, estimate, admission, charge, deployment count. `budget/protocol.py` and `budget/permissive.py` unchanged.

## [Phase 4 M4b: orphan trials outside OneDrive, no empty passes] — 2027-01-01
- **Windows rehearsal of `1c42e91` failed (28 of 29 criteria):** the orphan trials put their results folders below the output folder, which is in
  OneDrive, and the storage refused them as it must (A-03). No orphan trial ran, yet six orphan criteria were reported as met. Both were errors
  of the harness. 236 tests and the 22 other criteria passed on Windows.
- `scripts/phase4_worker_gate.py`: the trials use a new folder below the user's temporary folder, checked with the rule of the real storage.
  It is removed only if every trial was executed and every process has ended. A trial counts as executed only if parent and worker existed and
  the worker's own journal shows the state; an orphan criterion is met only if all planned trials of all five states were executed.
  Counts, limits, the storage code and `budget/worker.py` unchanged.

## [Phase 4 M4b: safety of the gate harness] — 2027-01-01
- `scripts/phase4_worker_gate.py`: bounded handshake with the parent of each orphan trial; every worker, parent, watch and pipe is released on
  every path; a worker that outlives its permitted time is ended by its own process handle, recorded and counted as a failure. The orphan test
  now tells a finished current fit from a refusal to exit, another job, a written file and a stored candidate. Counts and limits unchanged;
  `budget/worker.py` unchanged. New: `tests/unit/test_worker_gate.py`.

## [Phase 4 M4b: fit worker, Windows gate open] — 2027-01-01
- `budget/worker.py`: one separate process that fits models under a deadline counted from the start of `Pipeline.fit`; times in shared memory;
  every answer checked against its job. It is not used by any budget manager yet, and no existing file of the engine changed.
- `scripts/phase4_worker_gate.py`: the M4b gate. `tests/unit/test_fit_worker.py`, `tests/fixtures/worker_faults.py`.

## [Phase 4 M4a: starting state and decisions; documentation only] — 2027-01-01
- **A-104–A-113:** Phase 4 authorized on the local branch `phase-4-budget-baap` from `42c3467`; J1–J5 and D-06, D-07, D-09 recorded as approved.
- Corrected with dated notes: Phase 3 is published and merged (PR #2–#4); the repository is public; holdout evaluation is not charged; exact caps;
  deadline from the start of the fit; compliance without an allowance; ADR-012 implemented.
- New authoritative sections: BUDGET_MANAGER_DESIGN §11, ADAPTATION_POLICY_DESIGN §11, EXPERIMENTAL_PROTOCOL §3.3. Specification v1.26.
- No code, test, configuration or evidence changed.

## [Phase 3 signed off; documentation only] — 2027-01-01
- **A-103:** Phase 3 COMPLETED, user sign-off 2027-01-01. Accepted HEAD `0470d6c22e5596837f213232f48957596059906a`. No code, test, configuration, dependency,
  result or evidence hash changed; the accepted limitations stay in force.
- GitHub publication of the Phase 3 branch is authorized and not yet verified. Phase 4 is not started.
- Status in DECISION_LOG, PHASE_STATUS, README, PHASE_3_IMPLEMENTATION_REPORT (status paragraph only) and the specification (v1.25). Two line
  breaks in the head of the specification are written as `<br>` instead of trailing spaces, so that `git diff --check` is clean.

## [Phase 3 M3j and M3k: validation pilot, report and close-out] — 2027-01-01
### Code
- `1b95197`: `experiments/pilot.py` (plan, run and continue, repeats) and `reporting/summary.py` (tables of the report).
- `d41a569`: `pilot repeat` passes all stocks to the reader of the build; before, it stopped before the first repeat.
### Tests
- 29 new tests. `bbbaaf3`: every report column shows its own value. `4106bb6`: tests no longer read the held lock file. Windows acceptance
  at `d41a569`: 2,615 collected, 2,612 passed, 3 skipped, 0 failed; 39 of 39 deliberate breaks caught.
### Pilot
- At `4106bb6`: 720 runs completed, 0 failed; 80 of 80 repeats identical; metrics and tables agree with an independent recalculation.
  Neither P3 configuration asked for an update. Validation data and preliminary settings; nothing selected.
### Docs
- PHASE_3_IMPLEMENTATION_REPORT (new); implementation note in DECISION_LOG, no decision text changed; status in PHASE_STATUS, TESTING, README,
  EXPERIMENTAL_PROTOCOL, DATA_SCHEMA, SOFTWARE_ARCHITECTURE and the specification.

## [Phase 3 M3i accepted; M3j authorized; documentation before the pilot] — 2026-12-31
- `05bfcd8` (M3i): `evaluation/metrics.py`, `reporting/environment.py`, `reporting/aggregates.py`, `reporting/generations.py`; 331 new
  tests; no existing file changed. Windows acceptance: 2,586 collected, 2,583 passed, 3 skipped, 0 failed; all accepted digests
  reproduced; 94 runs, 3,069 metric values and 11,966 table cells agree with an independent recalculation; 109 of 109 deliberate breaks
  caught. The first run of the acceptance failed because of an error in the check script; both logs are kept.
- Written before the first pilot run: which 80 runs are repeated (EXPERIMENTAL_PROTOCOL §4.1); `planned_runs.json` (DATA_SCHEMA §9.13.14).
- DECISION_LOG: implementation note to A-97, A-99 and A-100; execution note to A-49 and A-102. No decision text changed. PHASE_STATUS.

## [Phase 3 M3i: clarification of metrics and comparison tables; documentation only] — 2026-12-30
- A-100 clarification: exact meaning of requests, sources and formulas of every metric, matching of runs, environment rules, aggregation,
  cohorts, and what a policy comparison may say. No metric added or removed.
- A-99 clarification on comparison tables: `run_metrics.csv`, exact columns, `n_runs_failed`, immutable generation folders with a complete
  generation ID, `CURRENT.json`, publishing under the M3h lock, repeated builds, experiment records.
- The approved texts are unchanged; dated notes point to the new sections. EXPERIMENTAL_PROTOCOL §3.1 (note), §3.2 (new), §8 (note);
  DATA_SCHEMA §9.13.10 (exact schema), §9.13.13 (exact columns), §9.13.14 and §9.13.15 (new); DECISION_LOG; PHASE_STATUS. No code, test or
  configuration change. M3i is not implemented.

## [Phase 3 M3h: run storage and manifest; documentation close-out] — 2026-12-30
### Code
- `31f1177`: `persistence/runs.py` (new: results folder with an exclusive lock, run ID, write-once files, manifest, verified reader, run
  index, extension point); `experiments/storage.py` (new: `run_and_store`, `config.json`, tables, checks between the stored tables);
  `persistence/schemas.py` (`MODELS`, `BUDGET_EVENTS`, `TIMINGS`, `EVENTS`); `persistence/tables.py` (`SELECTED_PARQUET_VARIANT` is
  `zstd3`, A-98).
- Unchanged: run loop, model-update lifecycle, models, streams, policies, drift detectors, budget manager, configuration, dependencies.
### Tests
- 167 new tests (80 unit, 87 integration); in eight existing test files only the assertions that no variant is selected changed; no test
  was removed. Windows acceptance: 2,255 collected, 2,252 passed, 3 skipped, 0 failed; 70 of 70 checks; the accepted M3e, M3f and M3g
  checks, unchanged, gave the accepted digests; 80 INFY, 5 synthetic and 1 failed run stored and read again; 67 of 67 deliberate breaks
  caught. Log and hashes: PHASE_3_M3H_ACCEPTANCE_REPORT.
- **Limitation:** INFY only on real data; no P3 run on real data had a successful deployment. No metric was calculated.
### Decisions
- None new. Implementation note to A-97, A-98 and A-99; their texts are unchanged.
### Docs
- PHASE_3_M3H_ACCEPTANCE_REPORT (new); TESTING (status, §7); PHASE_STATUS (M3h complete; M3i–M3k not implemented); DECISION_LOG;
  DATA_SCHEMA §9, §9.5, §9.7, §9.10–§9.13; EXPERIMENTAL_PROTOCOL (status, §8); SOFTWARE_ARCHITECTURE §3, §4, §11; README. The
  specification stays v1.24: only its status and the close-out plan change, because no decision was added.

## [Phase 3 M3h: clarification of the run storage design; documentation only] — 2026-12-30
- A-99 clarification, original text unchanged: metrics are added through one pre-finalization extension point, so that a finished folder
  is never changed; one experiment process per results folder, by an operating-system lock; `ground_truth_sha256` covers the exact
  `ground_truth.json` bytes and is provenance. DECISION_LOG; DATA_SCHEMA §9.13. No code, test or configuration change.

## [Phase 3 M3g: zero and training-window-mean reference forecasts; documentation close-out] — 2026-12-29
### Code
- `e52a206`: `models/forecaster.py` (`FittedModel.train_mean`, the exact mean of the training targets, fixed at the fit and not part of
  the fingerprint); `experiments/runner.py` (both references noted right after each model forecast, before any feedback);
  `streams/predictions.py` (`prediction_table_columns_v2` and its checks); `persistence/schemas.py` (`PREDICTIONS_V2`). A run now
  returns prediction table version 2.
- Unchanged: policies, budget manager, model-update lifecycle, label gate, version 1 of the table, configuration, dependencies.
### Tests
- 136 tests (43 unit, 93 integration); full suite 2,088. Three existing test files read version 2, or compare its version 1 columns
  with the M3c driver; no test was removed. Windows acceptance: 2,085 passed, 3 skipped, 0 failed; the accepted M3e and M3f INFY
  scripts, unchanged, gave the accepted digests (48 configurations, 96 runs; 32 configurations, 64 runs); both references correct at
  all 718 forecast origins and the same 717 scored origins in 80 configurations, identical in a second process; 43 of 43
  deliberate breaks caught. Log and hashes: PHASE_3_M3G_ACCEPTANCE_REPORT.
- **Limitation:** no P3 run on real data had a successful deployment, so a change of the mean under P3 is verified with invented data
  only. No performance was evaluated.
### Decisions
- None new. Implementation note to A-45, A-85, A-97 and A-99; their texts are unchanged. No Parquet variant selected in the code.
### Docs
- PHASE_3_M3G_ACCEPTANCE_REPORT (new); TESTING (status, §7); PHASE_STATUS (M3g complete; M3h–M3k not started); DECISION_LOG;
  FORECASTING_MODEL_DESIGN §8; EXPERIMENTAL_PROTOCOL §8; DATA_SCHEMA §9.10, §9.13; SOFTWARE_ARCHITECTURE §4, §5, §10; README. The
  specification stays v1.24: only its status and the close-out plan change, because no decision was added.

## [Phase 3 close-out decisions; documentation only] — 2026-12-28
### Decisions
- A-97 (reference forecasts confirmed for Phase 3; the internal milestone "M4" is now M3g; milestones M3g–M3k), A-98 (Parquet variant
  `zstd3`; no CSV fallback), A-99 (run storage), A-100 (Phase 3 metrics), A-101 (both P3 settings in the pilot), A-102 (720-run pilot).
- A-44: dated amendment, the tuning-grid runner moves to Phase 5. All earlier decision texts are unchanged.
- Approved, not implemented. No code, test, configuration or dependency change. Phase 3 stays in progress; Phase 4 not started.
### Docs
- Specification v1.24; DECISION_LOG; PHASE_STATUS (milestones, resolved questions); EXPERIMENTAL_PROTOCOL §3.1 (metrics) and §4.1 (pilot
  run matrix), both new, §6, §8; DATA_SCHEMA §9.5 and §9.13 (files of a run, new); SOFTWARE_ARCHITECTURE; ADR-008, ADR-012 (status);
  FORECASTING_MODEL_DESIGN (status, §3, §8); BUDGET_MANAGER_DESIGN §8, §10.4; TESTING; README.
- Left for the next code change, because this commit touches documentation only: the comment on `tuning_grids` in `configs/models.yaml`
  ("machinery built in Phase 3"; a change alters the recorded configuration hash) and the docstring of `experiments/__init__.py` ("the
  runner comes later").

## [Phase 3 M3f: P3 drift-detector retraining with ADWIN or Page–Hinkley; documentation close-out] — 2026-12-27
### Code
- `8fe8b73`: `drift/detector.py` (small River wrapper, River loaded with the first detector); `policies/drift_detector.py` (P3, one
  policy for both detector configurations; an alarm stays pending until a new model version is deployed, which also brings a new
  detector); `experiments/descriptor.py` (immutable descriptor, its SHA-256 as `config_ref`); `experiments/decision_log.py`
  expects `n_errors` for P3 too.
- Unchanged: the model-update lifecycle, the runner, the budget manager, the schema columns, P0, P1, P2, the configuration and
  the dependencies (River 0.27.0 was already pinned).
### Tests
- 347 tests (89 unit, 258 integration and leakage); full suite 1,952. Windows acceptance: 1,949 passed, 3 skipped, 0 failed; 508
  regression tests passed; the 48 M3e runs of P0, P1 and P2 identical to the accepted log; INFY 32 of 32 P3 runs, identical in a
  second process; 53 of 53 deliberate breaks caught. Log, script and descriptor hashes: TESTING.
- **Limitation:** none of the 32 real INFY runs had a successful deployment. They verified behaviour and reproducibility only; the
  update path was exercised with invented errors. No performance was evaluated and no detector selected.
### Decisions
- None new. Implementation note to A-93–A-96; their texts are unchanged. D-06 and D-07 stay pending. No Parquet variant selected.
### Docs
- TESTING (status, §7, §8); PHASE_STATUS (M3f complete; M4, tuning and the pilot not started); DECISION_LOG; EXPERIMENTAL_PROTOCOL
  §1.1, §1.2, §8; SOFTWARE_ARCHITECTURE §3, §4, §5; ADR-019 note; DATA_SCHEMA §9.1, §9.12; README. The specification stays v1.23:
  only its status line changes, because no decision was added.

## [Phase 3 M3f: clarifications of the design decisions; documentation only] — 2026-12-27
- Dated clarifications, original decision texts unchanged: A-93 (`W_NO_NEW_LABELS` does not clear a pending alarm), A-94 (descriptor
  bytes from `canonical_json_bytes`, hashed exactly as emitted), A-96 (evidence kept, checked and not reported for the 32 INFY runs).
- EXPERIMENTAL_PROTOCOL §1.2; DATA_SCHEMA §9.1; TESTING §8; PHASE_STATUS (one open question resolved). Specification stays v1.23:
  no new decision, as with the clarifications recorded on 2026-12-25. M3f is not implemented; no code, test or configuration change.

## [Phase 3 M3f: design decisions for the drift-detector baseline P3; documentation only] — 2026-12-27
### Decisions
- A-93 (an alarm stays pending until a new model version is deployed), A-94 (immutable policy descriptor and `config_ref`), A-95
  (raw absolute errors; ADWIN as an empirical heuristic; alarm directions), A-96 (M3f boundary). A-92: dated amendment, P3 uses
  decision table version 2 with `n_errors`. The original texts of A-01–A-92 are unchanged. D-06 and D-07 stay pending.
- Approved, not implemented. No code, test, configuration or dependency change; M4 and the validation pilot not started.
### Docs
- Specification v1.23; DECISION_LOG; EXPERIMENTAL_PROTOCOL §1.2 (new) and §8; DATA_SCHEMA §9.12; SOFTWARE_ARCHITECTURE §3, §5;
  ADR-019 (dated note); PHASE_STATUS (M3f design approved; one open question resolved, three recorded); TESTING §8 (new);
  README.

## [Phase 3 M3e: P1 periodic and P2 error-threshold retraining, model updates; documentation close-out] — 2026-12-27
### Code
- Policies `ea0b335`: `policies/periodic.py` (P1), `policies/error_threshold.py` (P2); optional `Diagnostics` on
  `PolicyDecision`. P0 and the reason codes unchanged.
- Update lifecycle `e41a6b3`: `experiments/updates.py` (`update_model`, `check_accounting`), used by the runner for every
  request; `est_cost_s` may be `None`; `DECISIONS_V2` added to `persistence/schemas.py`. `PREDICTIONS` and `DECISIONS`
  version 1 unchanged. No configuration or dependency change.
### Tests
- 249 tests (45 policies, 204 updates, leakage and budget); full suite 1,605. One M3d budget test changed: `None` is no longer
  refused as an estimate. Windows acceptance: 1,602 passed, 3 skipped, 0 failed; the 32 P0 digest lines of M3d identical;
  INFY 48 of 48 runs, identical in a second process; 54 of 54 deliberate breaks caught. A software and reproducibility check;
  no performance was evaluated. Log and script hashes: TESTING.
### Decisions
- A-89 (P1 and P2 rules), A-90 (update lifecycle), A-91 (unknown cost estimate), A-92 (decision table version 2). A-01–A-88
  unchanged. D-06 and D-07 stay pending. No Parquet variant selected.
### Docs
- Specification v1.22 (also adds A-87 and A-88, whose version row was missed at the M3d close-out); BUDGET_MANAGER_DESIGN
  status and §10; ADR-004 (dated note); SOFTWARE_ARCHITECTURE §3, §4, §5, §11; DATA_SCHEMA §9 introduction, §9.11 and §9.12
  (new); EXPERIMENTAL_PROTOCOL §1.1 (new) and §8; TESTING (status, §7); PHASE_STATUS (M3e complete; M3f, M4 and the pilot not
  started); DECISION_LOG; README.

## [Phase 3 M3d: run loop, permissive budget manager, decision log, P0; documentation close-out] — 2026-12-25
### Code
- Fit timer `d33c82a`: optional `fit_timer` argument of `fit_model`, around `Pipeline.fit` only. Models, training
  fingerprints and forecasts unchanged.
- M3d `012c0fc`: `src/budget_adaptation/policies/` (vocabulary, interface, P0), `budget/` (protocol,
  `PermissiveBudgetManager`), `experiments/runner.py` (`run_stream`) and `experiments/decision_log.py`; `DECISIONS`
  schema version 1 added to `persistence/schemas.py`. `PREDICTIONS` version 1 unchanged.
### Tests
- 225 tests (14 timer, 211 M3d); full suite 1,356. Windows acceptance: 1,142 passed / 3 skipped at `d33c82a`, 1,353 / 3 at
  `012c0fc`, 0 failed; INFY 16 of 16 runs, identical in a second process; 46 of 46 deliberate breaks caught. Log and script
  hashes: TESTING.
### Decisions
- A-87 (budget interface and accounting) and A-88 (run loop, P0, decision log). A-01–A-86 unchanged. D-06 and D-07 stay
  pending. No Parquet variant selected.
### Docs
- BUDGET_MANAGER_DESIGN §10 (formal amendment; the Phase 0 interface is kept in §10.6) and status; ADR-004 (dated note);
  SOFTWARE_ARCHITECTURE §3, §4, §5, §11; DATA_SCHEMA §9 introduction and §9.11 (new); EXPERIMENTAL_PROTOCOL §8; TESTING
  (status, §7); PHASE_STATUS (M3d complete; M3e, M3f, M4 and the pilot not started); DECISION_LOG; README decision list.

## [Phase 3 M3c: four forecasting models; follow-up documentation] — 2026-12-25
### Code
- M3c `77135a4`: `src/budget_adaptation/models/` (`ModelSpec`, `make_pipeline`, `fit_model`, `FittedModel`,
  `ModelError`). No existing file changed; prediction schema version 1 unchanged.
### Tests
- 205 tests (103 + 65 + 37); full suite 1,131: Windows 1,128 passed / 3 skipped (acceptance log), Linux 1,129 / 2
  (before the commit; reported, no log file kept); 0 failed. Windows: 30 of 30 deliberate breaks caught.
### Decisions
- No new decision. Dated notes below A-49 (CPU hardware as computational environment; row unchanged) and A-86
  (implemented and accepted; decision text and approval unchanged, location column updated). A-40, its tolerances and
  its implementation unchanged. No Parquet variant selected.
### Docs
- EXPERIMENTAL_PROTOCOL §8; TESTING (status, M3c evidence and its limits, §7); PHASE_STATUS; SOFTWARE_ARCHITECTURE §3
  (`models` row) and §4, §11 (marked as target architecture; no registry; reference forecasts planned for M4); README
  decision list; DECISION_LOG (dated notes; A-86 location column).
- TESTING correction: the M3a and M3b deliberate breaks (23 and 20) are recorded as caught on Windows only; no Linux
  record was found.

## [Phase 3 M3a, M3b: streams, label gate and prediction table; M3c-0 documentation] — 2026-12-24
### Code
- M3a `7798bb1`: `src/budget_adaptation/streams/` with `StreamData`, `load_real_streams`, `synthetic_stream` and
  `LabelGate` (one clock, owned `FeedbackTracker`, delay rule, release ledger, stage-boundary guard, `finish()`).
- M3b `5d5db0b`: `src/budget_adaptation/persistence/schemas.py` (`PREDICTIONS`, version 1) and
  `src/budget_adaptation/streams/predictions.py` (`prediction_table_columns`). No existing file changed in either commit.
### Tests
- M3a: 160 tests (42 + 63 + 55) and `tests/fixtures/streams.py`; full suite 827: Windows 824 passed / 3 skipped, Linux
  825 / 2. M3b: 99 tests (47 + 52); full suite 926: Windows 923 / 3, Linux 924 / 2. 0 failed throughout.
### Decisions
- A-79–A-86; spec v1.21. A-01–A-78 unchanged. A-86 is approved but not implemented. No Parquet variant selected.
### Docs (M3c-0)
- **Correction:** EXPERIMENTAL_PROTOCOL §2 described `features_ref` as "hash of the feature row". It is the logical
  reference `core18_v1@<origin_idx>`; the hash is the separate provenance column `features_sha256` (A-83).
- DATA_SCHEMA §7, §9 introduction, §9.4 and §9.10 (new); EXPERIMENTAL_PROTOCOL §2, §3, §8; FORECASTING_MODEL_DESIGN §5, §8;
  SOFTWARE_ARCHITECTURE §3; TESTING (status, §7); PHASE_STATUS (roadmap, approved but unassigned Phase 3 deliverables, two
  open questions); DECISION_LOG; PROJECT_SPECIFICATION status and change history; README decision list.
### Audit record
- During M3 planning on 2026-12-24, a read-only audit of the build of record checked whether the label of the 2021-12-31
  origin (its target is the first final-test session) exists for each of the 10 stocks. No label value was read or
  printed. The accepted loader does not make this check, and no further test-period inspection is permitted.

## [Phase 3 M2.5: general table comparator] — 2026-12-24
### Code
- M2.5a `b02dee8`: `src/budget_adaptation/persistence/compare.py`: `compare_tables`, `compare_table_files`,
  `TableComparison`, `ColumnComparison`, `Outcome`, `ColumnStatus`. Outcomes `equivalent`, `not_equivalent`, `invalid`
  from the deterministic columns (A-58, A-57 masks, A-40 `floats_agree`); byte and content identity reported
  separately; measured and provenance differences reported as diagnostics. No existing file changed.
### Tests
- `tests/unit/test_persistence_compare.py` (57) and `tests/integration/test_table_comparison.py` (26), 83 in total.
  Correction: the commit message of `b02dee8` gives the split as 52 and 31; the total there is right. Full suite 667:
  Windows 664 passed / 3 skipped, Linux 665 / 2, 0 failed.
### Decisions
- A-73–A-78; spec v1.20. No Parquet variant selected; M2.4 probe, results and evidence unchanged.
### Docs (M2.5b)
- DATA_SCHEMA §9 introduction and §9.9 (new); SOFTWARE_ARCHITECTURE §3 (persistence row, recorded exception); TESTING
  (status, §7); PHASE_STATUS; DECISION_LOG; PROJECT_SPECIFICATION change history; README decision list.

## [Phase 3 M2.4: Parquet determinism probe] — 2026-12-24
### Code
- M2.4a `4a70e89`: `src/budget_adaptation/persistence/determinism.py` (probe: fixed synthetic inputs at 0, 1, 1,230
  and 200,000 rows, seed 20261224; logical input digests; 23 conditions per variant: G01, P01–P12, C01–C10;
  `run` and probe-specific `compare`) and `scripts/phase3_determinism_probe.py` (wrapper; the only new file under
  `scripts/`). `tables.py`, `jsonio.py` unchanged; no variant selected.
- M2.4b fix `1e0ab80` (approved 04:38 IST): `compare` verifies every reference file against its report before any
  equivalence check when `--files-a`/`--files-b` are given (path, size, SHA-256, recorded decoded digests, footer,
  schema); invalid evidence is exit 2 with each file named. Corrected two source comments: the float constants are
  1.2290795231290237e-300 and 9.974612446844242e+299 (previously labelled 1e-300, 1e300); constants, inputs and
  digests unchanged.
### Tests
- M2.4b `8909b2e`: `tests/integration/test_parquet_determinism.py` (98 tests incl. one strict xfail for the `compare`
  finding); at `1e0ab80` 105 tests, xfail removed. Full suite 584: Windows 581 passed / 3 skipped, Linux 582 / 2;
  0 expected failures, 0 failed.
### Results
- Windows: both variants 23/23 conditions passed (incl. `de-DE` and `tr-TR`). Linux: 21/21 exercisable conditions
  passed (C06/C07 not exercised: locales not installed). Cross-platform: the eight deterministic files byte-identical;
  both variants logically equivalent under A-58 with the A-40 tolerance. Report:
  `docs/PHASE_3_M24_DETERMINISM_REPORT.md`.
### Decisions and evidence (M2.4c)
- A-65–A-72; spec v1.19. Compact evidence (three JSON files, byte-exact, with `SHA256SUMS.txt`):
  `docs/evidence/phase3_m24/`. The 32 reference Parquet files stay outside Git and OneDrive in `C:\bama-m24-evidence\`.
### Docs
- DATA_SCHEMA §9 introduction and §9.8 (new); TESTING (status, §7); SOFTWARE_ARCHITECTURE (persistence row, scripts);
  PHASE_STATUS; DECISION_LOG; PROJECT_SPECIFICATION change history; README roadmap.

## [Phase 3 M2.3: canonical JSON and typed Parquet tables] — 2026-12-24
### Code (new modules only)
- M2.3a `src/budget_adaptation/persistence/jsonio.py`: `canonical_json_bytes`, `write_json_once`, `read_json`,
  `JsonValueError` (sorted keys, indent 1, ASCII, UTF-8, LF, one trailing newline; exact JSON types; strict reader).
- M2.3b `src/budget_adaptation/persistence/tables.py`: `ColumnType`, `ColumnClass`, `TableKind`, `ParquetVariant`,
  `ColumnSpec`, `TableSchema`, `TableError`, `SchemaMismatchError`, `VariantSelectionPending`; `validate_columns`,
  `table_bytes`, `write_table`, `read_table`, `read_table_bytes`, `footer_summary`, `deterministic_projection_bytes`,
  `deterministic_digest`. ParquetWriter with all options explicit, `store_schema=False`, four `bama.*` footer keys;
  zstd3 and uncompressed variants, none selected; single-threaded `ParquetFile.read`; masked-array nullable contract.
- Note: `18be555` was committed with one failing test (the read-path guard matched the docstring text); fixed in the
  follow-up commit by checking the syntax tree. No code change.
### Decisions
- A-59–A-63 (M2 D-4 to D-8), A-64 (Windows-first workflow); spec v1.18.
### Tests
- `tests/unit/test_persistence_json.py` (23), `tests/unit/test_persistence_tables.py` (55, incl. the 20-process
  read-exit regression check).
### Docs
- DATA_SCHEMA §9 (new); SOFTWARE_ARCHITECTURE §3 persistence row; TESTING (platform policy, §7); PHASE_STATUS.

## [Phase 3 M2.2: environment API] — 2026-12-21
### Code (new module only)
- `src/budget_adaptation/utils/environment.py`: `experiment_environment()` (schema `bama.experiment_environment/1`):
  wraps the unchanged A-40 `numerical_environment()` and records the versions of numpy, scipy, pandas, pydantic,
  pyyaml, scikit-learn, river, pyarrow, joblib and threadpoolctl (metadata only), thread environment variables,
  native thread pools without file paths, CPU model and logical cores, and PyArrow CPU/IO pool sizes; JSON-safe.
  `single_thread()`: limits every detected BLAS/OpenMP pool to one thread with threadpoolctl, yields the effective
  limits, restores the previous limits in `finally` (normal exit, exceptions, nesting); environment variables and
  PyArrow pools are not changed.
- Recorded architecture exception: `utils/environment.py` imports `numerical_environment` from the frozen Phase 2
  module inside the function (no import-time dependency of `utils` on `synthetic`).
### Tests
- `tests/unit/test_environment.py` (20), with feature detection for platform-specific pools.
### Docs
- SOFTWARE_ARCHITECTURE §3 (utils row, recorded exception); TESTING §7; PHASE_STATUS.

## [Phase 3 M2.1: environment and dependency API validation] — 2026-12-21
### Decisions
- A-54 (D-1), A-55 (D-2), A-56 (D-3), A-57 (B-13 table persistence contract), A-58 (B-14); spec v1.17.
### Environment (Linux verification, A-56)
- All 52 Windows-lock pins installed at their exact versions (runtime, data and dev extras; 12 packages added, none
  changed); `pip check` clean; baseline suite before source changes 345 passed, 2 skipped. Record:
  `docs/PHASE_3_M2_ENVIRONMENT_LINUX.txt`.
### Dependencies
- `pyproject.toml`: `"threadpoolctl>=3.1"` declared as a direct dependency (A-54). Lock unchanged.
### Tests
- `tests/unit/test_dependency_apis.py` (34): lock versions, dependency declaration, configured scikit-learn
  estimators and grids (construction only), River 0.27.0 ADWIN / Page–Hinkley settings and behaviour.
### Docs
- SOFTWARE_ARCHITECTURE §2 (threadpoolctl reason, Phase 3 versions); TESTING §7; PHASE_STATUS; DECISION_LOG.

## [Phase 3 M1 follow-up: model seeds and provisional pilot settings (A-53)] — 2026-12-20 21:05 IST
- `configs/experiments/phase3_pilot.yaml`: `model_seeds.real = 42`, `model_seeds.synthetic = 42` (model estimator
  seeds, independent of the unchanged data-generation seeds 1000–1004); comments explain their scope.
- `configs/policies.yaml`: `pilot_status: provisional` on P1, P2 and P3; River parameter comment names the pin.
- `experiments/config.py`: model seeds are required strict integers in [0, 2³²−1] or null (pending); the
  `stream_seed` option is removed; `pilot_status` must be `provisional`.
- Tests: 30 new tests replacing 1 in `tests/unit/test_phase3_config.py` (net +29; now 109). Spec v1.16; DECISION_LOG A-53.

## [Phase 3 M1: validated Phase 3 configuration] — 2026-12-20
### Configuration (new; values only from approved decisions or documented design, each tagged in the file)
- `configs/models.yaml`: `core18_v1`, StandardScaler pipeline, W = 750 sliding labelled origins, one seed per run,
  fixed hyperparameters, reference forecasts, the four initial configurations and the validation tuning grids (A-44,
  A-45, A-48).
- `configs/policies.yaml`: P0–P3 (no BAAP-v1); P1 pilot period 63 with the 126/63/21 profile mapping and sensitivity
  grid; P2 pilot τ_e = 0.3, n_e = 40 and the 18-point grid; P3 pilot ADWIN and Page–Hinkley ("up") settings, River
  0.27.0 defaults written out, and the combined 18-point grid; ADWIN tie-break (A-23, A-50).
- `configs/budgets.yaml`: per-stream scope, permissive profile only (K and B unlimited, no enforcement), accounting
  definitions (A-04, A-43).
- `configs/experiments/phase3_pilot.yaml`: validation-only pilot (real 2019–2021, synthetic seeds 1000–1004, three
  scenarios, D ∈ {0, 5}); test data forbidden; model seeds left pending (A-50).
### Code (new module only; no Phase 1 or Phase 2 module changed)
- `src/budget_adaptation/experiments/config.py`: strict pydantic schemas (`extra="forbid"`, frozen, no research
  defaults), fixed guards from A-21/A-37/A-39/A-48, cross-checks with `configs/data.yaml` and
  `configs/synthetic_drift.yaml`, line-ending-normalised file hashes (A-38), `assert_ready_to_run`.
### Tests
- `tests/unit/test_phase3_config.py` (80).

## [Phase 3 M0: Phase 2 completion record, Phase 3 authorization and entry decisions] — 2026-12-20 20:50 IST
### Decisions (documentation only; no code or data change)
- A-41: Phase 2 COMPLETED (user sign-off 2026-12-20); merged into `main` by PR #1, merge
  `b59dedd18c4d59baf4e69b242e9ec5ed39675831` (parents `5db419d`, `40751c9`; tree `7d53456…` identical to `40751c9`);
  Windows and Linux 236 passed, 2 skipped (live network), 0 failed.
- A-42: Phase 3 authorized (2026-12-20); branch `phase-3-forecasting-baselines` created from `b59dedd`.
- A-43–A-52: Phase 3 entry decisions D-05, D-11, P-14, P-16, P-20, P-32, P-42, P-43, P-44, B-12 approved.
- A-35 correction (dated, A-35 text kept): the GitHub repository is private; README and spec wording corrected.
### Docs
- Spec v1.15 (status, change history, §4.6, §5.1, §6.2, §8.4, §11, §13 Phase 2/3); DECISION_LOG; PHASE_STATUS;
  README; PHASE_2_IMPLEMENTATION_REPORT (status line, header test rows, new §17 completion record); TESTING;
  FORECASTING_MODEL_DESIGN (§1 A-51 clarification, status tags §1, §3, §6, §8); BUDGET_MANAGER_DESIGN §3;
  EXPERIMENTAL_PROTOCOL (§2 A-51 note, §8 formats/reproducibility, §9 NIFTY decision).
- Editorial: EXPERIMENTAL_PROTOCOL §4 listed "policy (6)"; corrected to five core policies (A-18).

## [A-40: cross-platform reproducibility policy] — 2026-12-20 19:46 IST
### Decision
- A-40 (P-41 option a): byte-identical synthetic files within a platform; across platforms identical discrete content
  and floats within 1e-12 relative / 1e-15 absolute; full-precision values kept; numerical environment recorded.
  Spec v1.14.
### Code (no change to generated values)
- New `synthetic/reproducibility.py`: `compare_stream`, `compare_runs`, `floats_agree`, `numerical_environment`;
  floats parsed with Python's exact `float()`.
- `bama-synth compare DIR_A DIR_B` (exit 0 = equivalent).
- `synthetic/io.write_stream`: `provenance.json` gains `numerical_environment` (non-deterministic file only; the
  three deterministic files and their reference hashes are unchanged).
### Tests
- `tests/unit/test_synthetic_reproducibility.py` (11 tests).
### Correction
- The cross-platform difference figures recorded in `242ed02` came from a comparison run with pandas 3.0.5, whose
  CSV float parser is not exact. Exact figures (Python `float()`, confirmed by `bama-synth compare` under pandas
  3.1.2): returns ≤ 6.9e-18 absolute (≤ 402 sessions per stream); oracle mean ≤ 3.5e-18 (≤ 821 sessions); prices
  ≤ 5.35e-16 relative (≤ 272 sessions, ≤ 3 ULP). `docs/PHASE_2_CROSS_PLATFORM_DIFFS.csv` regenerated; report §14,
  DECISION_LOG (P-41 row) corrected. Conclusion unchanged.
### Docs
- DECISION_LOG (A-40), PHASE_2_IMPLEMENTATION_REPORT §14/§16, EXPERIMENTAL_PROTOCOL §8, SYNTHETIC_DRIFT_DESIGN §9,
  DATA_SCHEMA §6, TESTING, README, PHASE_STATUS.

## [Windows verification recorded; P-41 raised] — 2026-12-20 19:38 IST
- Windows run 2 (user, worktree at `ff9ad3b`): 225 passed, 2 skipped, 0 failed; P-40 tests 12 passed; config files
  LF in index and working tree.
- Reproducibility: two Windows `bama-synth samples --seed 2000` runs byte-identical (21/21). Windows vs Linux: 0/21
  byte-identical; all random draws, regimes, parameters, change points and calibration identical; derived floats
  differ in the last bits (returns ≤ 1.0e-16 absolute, prices ≤ 4 ULP). Table `docs/PHASE_2_CROSS_PLATFORM_DIFFS.csv`.
- P-41 (pending): cross-platform reproducibility criterion. No code change.

## [Fix: P-40 build-hash test failed on Windows (test setup, not production code)] — 2026-12-20
### Cause
- The `cfg` fixture writes its temporary config files with `Path.write_text` (text mode). On Windows that turns
  `\n` into `\r\n`, so the files were already CRLF when `test_crlf_checkout_gives_same_build_suffix` asserted an
  LF starting state. The tracked config files are LF in the Windows checkout (`.gitattributes` works), and the
  production hashing reads bytes and normalises CRLF correctly.
### Fix
- `tests/integration/test_p40_build_hash.py`: both tests now write an explicit LF and an explicit CRLF version of
  the same logical content with `write_bytes`, and check equal normalised hashes and build-ID suffixes, different
  exact-byte hashes, a real content change changing the hash and suffix (with LF and CRLF alike), and that builds
  leave the config files unmodified. No source module, fixture or Phase 1 file changed.

## [Phase 2 review follow-up: A-39, figures, re-verification] — 2026-12-20
### Decision
- A-39: one synthetic drift episode per stream, in its evaluation segment (validation seeds 1000–1019 → validation
  segment; test seeds 2000–2029 → test segment; never both). Spec v1.13. No generator change.
### Configuration
- `configs/synthetic_drift.yaml`: default example seed 1000 → 2000 (a test seed, so the defaults conform to A-39);
  placement comment marked APPROVED A-39. Generator and tracker code unchanged.
### Figures (synthetic data only)
- `scripts/phase2_figures.py` (plain matplotlib, DejaVu Sans) → `docs/phase2_figures/p2_drift_patterns.png`,
  `p2_distribution_drift.png`, `p2_concept_drift.png`, with `docs/phase2_figures/README.md`.
### Verification and docs
- Linux: 225 passed, 2 skipped, 0 failed; Phase 1 tests alone 139 passed, 2 skipped; reviewed seed-1000 samples
  regenerated identically (CSV byte-identical; JSON differs only in the YAML file hash).
- `docs/PHASE_2_REFERENCE_HASHES_LINUX.txt` regenerated for seed 2000.
- PHASE_2_IMPLEMENTATION_REPORT §9 (Windows pending; PowerShell `$env:TEMP` fix), §11 (A-39), §13 figures,
  §14 re-verification, §15 handover; DECISION_LOG, PHASE_STATUS, TESTING, SYNTHETIC_DRIFT_DESIGN §9, README.

## [Phase 2 implementation: synthetic streams and delayed feedback] — 2026-12-19
### Code (new modules; Phase 1 data methodology and core18_v1 unchanged)
- `synthetic/`: `process.py` (market factor, GARCH(1,1)-t, return and oracle-mean recursions), `calibration.py`
  (population R² calibration, A-36; concept severity Δ; regime B per mechanism), `schedule.py` (none / abrupt /
  gradual / recurring; explicit or seeded placement), `generator.py` (stream + ground truth + metadata; generator
  1.0.0), `features.py` (adapter to `features.core.compute_features`), `io.py` (deterministic CSV/JSON, write-once),
  `config.py` (pydantic validation of `configs/synthetic_drift.yaml`), `cli.py` (`bama-synth`).
- `feedback/tracker.py`: `FeedbackTracker` (D ∈ {0, 1, 5, 20}; reveal at t+1+D; A-37), `series_label_source`,
  feedback CSV schema.
- `utils/serialize.py`: deterministic CSV writer (shortest round-trip floats, LF).
- `pyproject.toml`: package 0.2.0; console script `bama-synth`.
### Configuration and schema
- New `configs/synthetic_drift.yaml` (values tagged APPROVED / DESIGN / IMPL).
- DATA_SCHEMA §6 (synthetic stream files), §7 (feedback table).
### Tests
- 86 new tests (generator, stylised facts, config, no-future features, outputs/CLI, feedback tracker, end-to-end,
  P-40). Linux: 227 collected, 225 passed, 2 skipped, 0 failed.
### Docs
- `docs/PHASE_2_IMPLEMENTATION_REPORT.md`, `docs/PHASE_2_REFERENCE_HASHES_LINUX.txt`; spec v1.12 status;
  DECISION_LOG, PHASE_STATUS, TESTING, SYNTHETIC_DRIFT_DESIGN §9, EXPERIMENTAL_PROTOCOL §2, SOFTWARE_ARCHITECTURE,
  README, data/README.

## [P-40 / A-38: cross-platform configuration hashing; pipeline 1.2.0] — 2026-12-19
### Code (isolated change; no data, feature or methodology change)
- `utils/hashing.py`: `normalize_line_endings` (CRLF → LF only) and `sha256_text_normalized` (reads, never writes).
- `data/pipeline.py`: `PIPELINE_VERSION` 1.1.2 → 1.2.0. `config_files()` keeps `file` and exact-byte `sha256` and adds
  `sha256_normalized`; the build-ID suffix now uses the normalised hashes, so a Windows (CRLF) and a Linux (LF)
  checkout of the same configuration give the same suffix. Data outputs are unchanged.
- `.gitattributes`: text files LF on every OS (`configs/**`, YAML, CSV, JSON, Python, Markdown); `*.ps1` CRLF;
  binaries marked; `phase0_feasibility/**` left exactly as recorded (`-text`).
### Tests
- `tests/unit/test_p40_hashing.py` (LF/CRLF equality, content change, lone-CR handling, files not modified,
  provenance format, `.gitattributes` check via `git check-attr`); `tests/integration/test_p40_build_hash.py`
  (CRLF checkout → same build suffix; content change → different suffix).
### Not changed
- The Phase 1 build of record `build-20261219T135331Z-b39f2445` (pipeline 1.1.2), its manifest and evidence. Its ID
  was computed with the 1.1.2 rule and stays as recorded; a rebuild with 1.2.0 would get a new ID by design.

## [Phase 2 started — decisions A-36–A-38] — 2026-12-19 20:09 IST
### Decisions (user, Phase 2 instructions)
- A-36 (P-26): synthetic population signal R² = 0.05, sensitivity 0.02 / 0.10; stylised, not a claim about NSE.
- A-37 (D-08): feedback delays D ∈ {0, 1, 5, 20} trading sessions, primary {0, 5}; target of origin t revealed at
  the completion of session t+1+D.
- A-38 (P-40): line-ending-normalised hashing of text config files plus `.gitattributes`; the Phase 1 build of
  record `build-20261219T135331Z-b39f2445` and its manifest are not changed.
### Docs
- Spec v1.12; DECISION_LOG (D-08, P-26, P-40 approved); PHASE_STATUS (Phase 2 in progress).
- Branch `phase-2-simulation` created from the published `main` `5db419d` (clean clone; the private development
  history is not merged).

## [Repository publication preparation; Phase 2 authorized] — 2026-12-19 19:42 IST
### Decisions
- A-34: Phase 2 authorized by the user; implementation not started (entry decisions P-40, P-26 pending).
- A-35: public GitHub repository from a clean snapshot commit of the signed-off Phase 1 state; the full development
  history stays local (contains per-record market-value excerpts and local test logs).
### Docs and repository hygiene (no code, configs, data, manifests, builds or reports changed)
- README rewritten for new researchers (problem, objectives, BAAP-v1 scope, target, stack, structure, Windows
  setup, tests, pipeline, data acquisition, status, Phase 1 summary, roadmap, limitations, licence note).
- `.gitignore`: `artifacts/`, `data/manifests/`, bundles, model files, secrets patterns, Windows/editor files, and
  the local-only research-record folders (`docs/nse_validation_*`, `docs/test_outputs/`, `docs/phase1_decisions_*`,
  `docs/archive/`, `docs/figures/`).
- New `docs/PHASE_1_PROVENANCE.json`: sanitized provenance of the build of record (IDs, versions, SHA-256 of raw
  files and outputs; no prices, no machine paths).
- `docs/NSE_VALIDATION_ANALYSIS.md`: per-row appendices A–D moved unchanged to the local record
  `docs/nse_validation_20261219/NSE_VALIDATION_ANALYSIS_appendices_A-D.md`.
- `data/README.md`: manifests are local-only (they had never been committed).
- Spec v1.11 (v1.10 archived), DECISION_LOG, PHASE_STATUS, acceptance and completion reports: Phase 2 authorized.
- Absolute local paths in docs written as `%USERPROFILE%\...`; the laptop host name removed from the acceptance
  report (privacy before publication; test fixture strings unchanged).

## [Phase 1 — final documentation consistency cleanup] — 2026-12-19 19:34 IST
### Docs only (no code, raw data, manifests, builds or validation outputs changed; no new build)
- PHASE_1_DECISION_AND_ACCEPTANCE_REPORT rewritten for the final state: §1 final build of record and superseded
  builds labelled; §2 final Windows tests (141/139/2/0) and A-32 changes Windows-tested; §4 final-build figures
  primary (superseded figures as historical comparison); §6 completed calendar-change and rebuild record (U-07
  CLOSED); §7 evidence as a continuing backlog; §8 all criteria met with limitation references; pending-sign-off
  paragraph replaced by the A-33 approval; §9 Phase 2 boundary.
- DATA_QUALITY_REPORT: final figures in §4; §3 builds labelled superseded; no "unsigned gate" or "rebuild
  outstanding" statement left. DECISION_LOG: phase table COMPLETED, V-01/V-03, U-05/U-07 CLOSED, P-40 as a
  Phase 2 entry decision. Spec status line, README, DATA_CARD header, TEST_CASES, PHASE_1_COMPLETION_REPORT,
  PHASE_1_REAL_DATA_REVIEW and NSE_VALIDATION_ANALYSIS headers aligned with A-33 (historical text marked).

## [Phase 1 — COMPLETED (A-33)] — 2026-12-19
### Sign-off
- User sign-off 19:29 IST with explicit acceptance of the data-quality limitations (A-33). Final build of record
  `build-20261219T135331Z-b39f2445` (pipeline 1.1.2, commit `08d5a3f`, Windows 11, Python 3.12.10; 141 tests:
  139 passed, 2 skipped, 0 failed); 2,944 sessions; 29,440 stock and 2,944 NIFTY return records; 27,587 usable
  origins. Integrity re-checked by Claude (hashes, `builds.jsonl`, equality with the Linux verification build).
- Evidence backlog U-01, U-02a–c, U-03, U-06 kept open and disclosed as continuing research work; U-07 closed.
### Added
- P-40 (pending; future work, a Phase 2 entry decision, not a Phase 1 blocker): build-ID suffix differs by OS because the config CSVs are checked out with CRLF on Windows;
  data outputs identical. Windows test log and rebuild transcript copied to `docs/test_outputs/windows_20261219/`.
### Docs
- Spec v1.10 (v1.9 archived; Phase 1 COMPLETED); DECISION_LOG A-33, §8 signed off, U-07 closed, P-40;
  DATA_QUALITY_REPORT §4; CORPORATE_ACTION_AUDIT; PHASE_1_COMPLETION_REPORT (status COMPLETE);
  PHASE_1_DECISION_AND_ACCEPTANCE_REPORT §0, §9; PHASE_STATUS.
### Not changed
- Code, configs, raw data, earlier builds, reports and manifests. Phase 2 not started.

## [Phase 1 — decisions A-29–A-32 and acceptance report] — 2026-12-19
### Decisions (user, 19:06 IST)
- A-29 (P-33): return tolerances frozen unchanged (Adj Close 1e-4 ordinary; 1.5·a·(|r|+a)+1e-4 dividend); the
  message's literal wording would have failed all 152 dividend days, so it was clarified with the user first.
  NSE |ln factor| ≤ 1e-3 (A-24) documented as a separate check.
- A-30 (P-34): calendar provisional; official NSE holiday list outstanding (U-06); stated as a limitation.
- A-31 (P-35): NIFTY gaps stay excluded (no NSE substitution, no fill); 1,049 origins excluded; supersedes the
  Phase 0 R5 recovery proposal.
- A-32 (P-36): `configs/calendar/nse_special_sessions.csv` + 2017-10-19 and 2018-11-07 (not present before);
  2017-07-10 kept regular.
### Changed
- Pipeline 1.1.2: referenced config files (calendar lists, registry) hashed into the build ID and listed in the
  manifest (`config_files`). Found because the A-32 build first got the same ID suffix as the build of record.
  Test `test_calendar_file_change_changes_build_hash`. 141 tests: 139 pass, 2 skipped (Linux).
- `scripts/phase1_nse_rebuild.ps1 -SkipValidate`.
### Builds
- Windows build of record `build-20261219T132239Z-3b809033` (commit `ecc8923`, 138 passed / 2 skipped on
  Windows) and NSE report `20261219T132236Z` reviewed and recorded.
- A-32 verification build `build-20261219T134146Z-a2638320` (cloud): 2,944 sessions, 29,440 stock returns,
  27,587 usable origins; Windows rebuild pending at that time (U-07 — closed 19:27 IST, see the entry above).
### Docs
- New `docs/PHASE_1_DECISION_AND_ACCEPTANCE_REPORT.md`; spec v1.9 (v1.8 archived); DECISION_LOG A-29–A-32,
  V-02 closed, V-04 → U-06, user actions U-01–U-07; DATA_QUALITY_REPORT §3.5–3.7; CORPORATE_ACTION_AUDIT;
  NSE_VALIDATION_ANALYSIS §8; PHASE_1_COMPLETION_REPORT; PHASE_STATUS; TEST_CASES; DATASET_FEASIBILITY R5 note.
- Correction: the calendar removed 9 rows (not 11) in the first real build (PHASE_1_REAL_DATA_REVIEW, DQ §3.1).
### Not changed
- Raw data, earlier reports and builds, NSE evidence rules, return formula, features, partitions.

## [Phase 1 — canonical provenance paths (A-28)] — 2026-12-19
### Fixed
- Windows rebuild of `a1f7f34` failed `test_nse_evidence_labels_records_p37_p38`: `nse_source_file` was serialized
  with `str(p.relative_to(root))`, i.e. backslashes on Windows. All serialized paths now go through
  `utils/paths.posix_relpath` (pipeline) / `posix_rel` (tool): relative, '/'-separated, never absolute.
  Affected writers: `nse.load_nse_files` (evidence `nse_source_file`, manifest `adjust.nse_files`),
  `corporate_actions.load_nse_corporate_actions` (was writing the **absolute** path; now relative, plus SHA-256),
  NSE tool fetch manifests (Yahoo and NSE), `nse_files`, `yahoo_files`.
- Registry `document_path` validated as relative '/' path (`check_relative_posix`, both parsers).
### Tests
- Integration assertion split into independent checks (prefix `raw/nse/manual/`, no backslash, SHA-256 =
  64 lowercase hex characters, manifest paths, SHA-256 re-verified against the raw files).
- `tests/unit/test_provenance_paths.py` (18 tests; Windows-style paths via `PureWindowsPath`, runs on any OS).
  140 tests: 138 pass, 2 skipped (Linux). **Not yet run on Windows** at that time (later passed on Windows:
  `ecc8923` 138 passed; final `08d5a3f` 139 passed).
### Versions
- Pipeline 1.1.1, NSE tool 1.1.1. Spec v1.8 (v1.7 archived); DECISION_LOG A-28; DATA_SCHEMA path convention.
### Not changed
- Raw data, source hashes, file locations and resolution, earlier manifests/reports/builds, methodology.

## [Phase 1 — approved NSE corrections A-24–A-27 implemented] — 2026-12-19
### Changed (methodology, approved by the user 11:28 IST)
- A-24 (P-37): NSE evidence judged on the daily return; price level/volume as diagnostics; `UNEXPLAINED_BASIS`
  flag; previous-close field used only when no removed calendar row lies in between; dividend days UNVERIFIED
  without an independent amount check; event days against official factors only. B-09 superseded.
- A-25 (P-38): registry schema v2 (`configs/corporate_actions.csv`: entitlements, issue prices, factor method,
  reference/discovered prices, source class, evidence status, document path + SHA-256); VERIFIED events need the
  original NSE document on file; press/broker sources are corroboration only.
- A-26 (P-39): "CNX Nifty" = NIFTY 50 in both parsers; original label kept as provenance.
- A-27: TATASTEEL 2018-01-31 MISSING_EVENT_MISMATCH; RELIANCE 2023-07-20 MISSING_UNVERIFIED_EVENT pending U-03.
### Added
- `tests/unit/test_nse_p37_p38_p39.py` (T1–T10, previous-close field, rights factor, provenance, alias, basis,
  regression); integration tests for P-37/P-38; tool self-test extended (13 checks). 122 tests: 120 pass, 2 skipped.
- `nse_evidence.csv` provenance/diagnostic columns; `corporate_action_registry_checks.csv`; audit §2a; stock and
  NIFTY status tables separated in the data-quality report. Pipeline 1.1.0; NSE tool 1.1.0 (`legacy_status` kept).
- `scripts/phase1_nse_rebuild.ps1` (new NSE report + new build from the existing download; preservation check).
- docs/nse_validation_20261219/implementation/ (verification JSON, status lists, tool-1.1 report, build reports);
  docs/test_outputs/phase1_p37_p38_p39/.
### Docs
- Spec v1.7 (v1.6 archived); DECISION_LOG (A-24–A-27, U-01–U-05); DATA_QUALITY_REPORT §3; CORPORATE_ACTION_AUDIT;
  NSE_VALIDATION_ANALYSIS §7; PHASE_1_COMPLETION_REPORT; TEST_CASES_PHASE1; DATA_SCHEMA; FORECASTING_MODEL_DESIGN
  §2A; tool README §6–7.
### Not changed
- Raw data, the v1.0 NSE report, the first build, the return formula, features, partitions. Phase 1 not complete.

## [Phase 1 — NSE sample validation analysed] — 2026-12-19
### Added
- docs/NSE_VALIDATION_ANALYSIS.md (+ docs/nse_validation_20261219/*.csv): all 70 non-OK rows explained; event
  factors vs official factors; P-37 dry run and tests T1–T10.
### Changed
- DECISION_LOG: B-09 assumption recorded as false; P-37 revised; P-38, P-39 added; V-01–V-03 partly done.
  No code, config, raw data or dataset changed.

## [Phase 1 — real-data build reviewed] — 2026-12-19
### Added
- docs/PHASE_1_REAL_DATA_REVIEW.md: independent check of `build-20261219T050900Z-798cf288` (hashes, statuses,
  NIFTY gaps, special sessions, features/leakage, 27,607 origins, corporate actions).
### Changed
- DECISION_LOG: V-05 and V-10 resolved; P-35 (NIFTY gaps vs A-11), P-36 (two Muhurat dates), P-37 (NSE check
  fix for Yahoo rights/demerger adjustments) added; §8 updated. No code, config or data changed.

## [Phase 1 — data pipeline (in progress)] — 2026-12-19 (branch `phase-1-data-pipeline`)
### Added
- Package `budget_adaptation`, with `data/` (config, sources yfinance/chart_api, write-once raw store and manifests,
  response checks, acquisition with retries, quality checks, calendar R1–R3, cleaning R4–R5, corporate actions,
  NSE evidence, total returns with statuses, partitions, pipeline, reports, diagnostics, CLI `bama-data`),
  `features/core.py` (core18_v1) and `utils/`.
- `configs/data.yaml`, `configs/corporate_actions.csv` (12 events with sources), `configs/calendar/*`.
- Tests: 83 (unit, integration, leakage); `docs/TEST_CASES_PHASE1.md`; output in `docs/test_outputs/`.
- `requirements/lock-py312-win_amd64.txt` (hash-pinned; B-11); `scripts/phase1_run.ps1` / `.sh`.
- Docs: DATA_ACQUISITION, DATA_SCHEMA, DATA_QUALITY_REPORT, CORPORATE_ACTION_AUDIT, PHASE_1_COMPLETION_REPORT,
  `data/README.md`.
### Changed
- Spec 1.5 → 1.6 (v1.5 archived): Phase 1 status; implemented structure. No methodology change.
- DECISION_LOG: Phase 1 in progress; B-04–B-11; P-32–P-34; V-03, V-05 updated; V-10 added; §8 sign-off conditions.
- FORECASTING_MODEL_DESIGN §2A.6: event count corrected from ≤ 10 to 12; §2A.7 implementation note.
- NSE validation tool: 4 rights ex-dates (A) and 8 dates (B) added to `sample_dates.csv`; README §1, §3.4–3.6, §6.
- DATASET_FEASIBILITY §12, DATA_CARD, TESTING, PHASE_STATUS, README, SOFTWARE_ARCHITECTURE updated.
- `pyproject.toml`: version 0.1.0, `bama-data` script, `network` marker; the deprecated license table is replaced
  by a comment (license still undecided).
### Fixed
- Spec change-history table: blank lines that split the table (left by earlier edits) removed.

## [Repository relocation recorded] — 2026-12-18 (17:19 IST request)
### Changed
- Spec 1.4 → 1.5 (v1.4 archived): repository location `%USERPROFILE%\projects\budget-aware-model-adaptation\`; A-03 retained and satisfied.
- DECISION_LOG: V-07 RESOLVED, C-01 RESOLVED, B-01 location, §7 all prerequisites met except Phase 1 instructions.
- SOFTWARE_ARCHITECTURE §1, ADR-001, NSE tool README path, PHASE_STATUS, PHASE_0_COMPLETION_REPORT §O.6.

## [Approvals D-04, D-10, B-02b, P-31] — 2026-12-18 (17:02 IST request)
### Changed
- PROJECT_SPECIFICATION.md 1.3 → 1.4 (v1.3 archived): A-20–A-23 recorded; exact return formula in §4.5; approved
  partitions in §6.2; detector baseline in §5.3.
- FORECASTING_MODEL_DESIGN §2A approved, with new §2A.7 (exact formula, step-by-step procedure, status codes,
  tolerances). Correction: the Adj Close cross-check tolerance was mis-stated as second order; now
  ≈ a|r| + a² with a 1e-4 rounding floor (found while writing §2A.7).
- §5 approved; DECISION_LOG (A-20–A-23, §7 prerequisite table, V-07 user-reported/unverified, P-18 non-blocking).
- EXPERIMENTAL_PROTOCOL, ARCHITECTURE_DECISIONS (ADR-005, ADR-019 accepted), SOFTWARE_ARCHITECTURE, DATASET_FEASIBILITY,
  DATA_CARD, SYNTHETIC_DRIFT_DESIGN, ADAPTATION_POLICY_DESIGN, BUDGET_MANAGER_DESIGN, PHASE_STATUS, README,
  PHASE_0_COMPLETION_REPORT §O.
### Not changed
- Later-phase decisions (D-05–D-09, D-11, D-12, P-13–P-26 except P-23/25/27–31) remain pending.

## [Final Phase 0 decisions] — 2026-12-18 (16:42 IST request)
### Added
- `tools/nse_validation/`: standalone, standard-library NSE sample-validation procedure (README, sample_dates.csv,
  nse_validate.py with selftest / fetch-yahoo / plan / download-nse / validate). Self-tested on synthetic files
  only; no real NSE data downloaded.
- FORECASTING_MODEL_DESIGN §2A: D-04 recommendation (explicit total return; event validation; leakage rules).
- DATASET_FEASIBILITY §5A: Phase 0 findings restricted to the approved 2015+ window.
- ADR-018 (accepted), ADR-019 (proposed). Spec archive v1.1 and v1.2.
### Changed
- PROJECT_SPECIFICATION.md 1.2 → 1.3: D-01, D-02, D-03, Python 3.12, NSE procedure, dashboard boundaries and the
  five-strategy core approved (A-10–A-19).
- DECISION_LOG.md restructured into phase completion / approved / delegated / pending / blocked / superseded;
  B-02 split into B-02a (approved) and B-02b (pending).
- D-10 recommendation revised for 2015+ (warm-up / initial pool → 2018 / validation 2019–2021 / test 2022→).
- EXPERIMENTAL_PROTOCOL: five core strategies; the two detector variants merged into one baseline with
  validation-selected detector (P-31); run counts and compute estimate revised.
- BUDGET_MANAGER_DESIGN: K rule and provisional values 10 / 20 / 59; pilot-implied B values recomputed.
- SYNTHETIC_DRIFT_DESIGN, ADAPTATION_POLICY_DESIGN, LITERATURE_REVIEW, SOFTWARE_ARCHITECTURE, PHASE_STATUS,
  PHASE_0_COMPLETION_REPORT, TESTING, DATA_CARD, README updated for consistency.
### Not changed
- BAAP-v1 design, research questions, hypotheses, all Phase 0 evidence.

## [Scope clarification] — 2026-12-18 (16:37 IST request)
### Changed
- PROJECT_SPECIFICATION.md 1.1 → 1.2: research engine = primary deliverable (Phases 1–6), dashboard = supporting
  local read-only Streamlit viewer (Phase 7); explicit non-goals (no commercial product, auth, production backend,
  REST APIs, cloud, complex DB, unnecessary frontend); main contribution = BAAP-v1 development and evaluation; phase
  titles aligned to the user's roadmap; new §10.4 engine–dashboard output contract; Phase 5/6/7 deliverables and
  gates updated.
- SOFTWARE_ARCHITECTURE.md: `reporting` module, read-only `RunReader`/`RunIndex`, dashboard as a Part 2 consumer,
  §11 output contract, §12 non-goals.
- EXPERIMENTAL_PROTOCOL.md §8: `events.parquet`, `results/index.csv`, aggregate tables, static figures.
- ARCHITECTURE_DECISIONS.md: ADR-014, ADR-015 (accepted), ADR-016, ADR-017 (proposed).
- DECISION_LOG.md: A-07–A-09 (approved), P-27–P-30 (pending), P-21 re-centred on the algorithm.
- PHASE_STATUS.md, README.md, TESTING.md, RESEARCH_FORMULATION.md §4, pyproject.toml (`dashboard` extra = streamlit only).
### Not changed
- BAAP-v1 design, research questions and hypotheses, data and model proposals, budget design, phase order, all
  Phase 0 evidence.

## [Phase 0] — 2026-12-18
### Added
- Phase 0 design documents: ZEROTH_REVIEW_RECONCILIATION, RESEARCH_FORMULATION, LITERATURE_REVIEW,
  DATASET_FEASIBILITY, DATA_CARD (draft), SYNTHETIC_DRIFT_DESIGN, FORECASTING_MODEL_DESIGN,
  ADAPTATION_POLICY_DESIGN (BAAP-v1), BUDGET_MANAGER_DESIGN, EXPERIMENTAL_PROTOCOL, SOFTWARE_ARCHITECTURE,
  ARCHITECTURE_DECISIONS (ADR-001…013), DECISION_LOG, PHASE_STATUS, TESTING, PHASE_0_COMPLETION_REPORT.
- `phase0_feasibility/`: Yahoo browser probe + results (D-01/D-03), pilot fit-time script + results on two
  machines (D-06), hard-stop watchdog probe (D-07), dependency checks (River API, Windows wheels).
- Repository skeleton: README.md, .gitignore, pyproject.toml (dependency declaration only).
- Original proposal preserved at docs/proposal/; specification v1.0 archived at docs/archive/.
### Changed
- PROJECT_SPECIFICATION.md 1.0 → 1.1: records user-approved decisions A-01…A-05 only (see its change history).
### Not changed
- Research question, target, market, model set, baselines, budget constraints, phase order, acceptance gates.
