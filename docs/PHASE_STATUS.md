# Phase Status

Scope (spec v1.2, A-07): **Part 1, research engine** = Phases 1–6 (highest priority, must run and validate without
any dashboard). **Part 2, local read-only Streamlit dashboard** = Phase 7 only.

| Phase | Part | Status | Gate |
|---|---|---|---|
| 0 — Research design and feasibility | — | **COMPLETED** (milestone, user 2026-12-18) | passed |
| 1 — Financial data acquisition and preprocessing (incl. environment) | Engine | **COMPLETED** (user sign-off 2026-12-19 19:29 IST, A-33); final build `build-20261219T135331Z-b39f2445`; accepted limitations and evidence backlog in DECISION_LOG §2 A-33, §5B | passed |
| 2 — Synthetic drift simulation and delayed feedback | Engine | **COMPLETED** (user sign-off 2026-12-20, A-41); merged into `main` by PR #1, merge `b59dedd`; Windows and Linux 236 passed, 2 skipped, 0 failed | passed |
| 3 — Forecasting models and adaptation baselines (+ budget interface, ADR-004) | Engine | **COMPLETED** (user sign-off 2027-01-01, A-103); accepted HEAD `0470d6c`; M0–M3k done, report `docs/PHASE_3_IMPLEMENTATION_REPORT.md`; authorized 2026-12-20 (A-42); entry decisions A-43–A-52; branch `phase-3-forecasting-baselines`; M0, M1 (A-53 follow-up) accepted; M2 plan approved (A-54–A-58); M2.1 (environment, `threadpoolctl` dependency, dependency API tests) accepted; M2.2 accepted (Windows 398 passed / 3 skipped; Linux 399 / 2); M2.3 (canonical JSON, typed Parquet tables; A-59–A-63) accepted (Windows 476 / 3); Windows-first workflow (A-64); **M2.4 Parquet determinism probe complete**: M2.4a (`4a70e89`), M2.4b (`8909b2e`) and its corrective follow-up (`1e0ab80`) accepted on Windows (581 passed / 3 skipped) and Linux (582 / 2), M2.4c documentation and decisions A-65–A-72 (report `docs/PHASE_3_M24_DETERMINISM_REPORT.md`); **M2.5 general table comparator complete**: M2.5a (`b02dee8`) accepted on Windows (664 passed / 3 skipped) and Linux (665 / 2), M2.5b documentation and decisions A-73–A-78; no Parquet variant selected at that point (approved later, A-98); **M3a** (streams and label gate, `7798bb1`; Windows 824 passed / 3 skipped) and **M3b** (prediction table, `5d5db0b`; Windows 923 / 3) accepted, A-79–A-84; **M3c** (four forecasting models, `77135a4`; Windows 1,128 / 3) accepted, A-86; **M3d COMPLETE** (fit timer `d33c82a`; run loop, permissive budget manager, decision log and P0 `012c0fc`; Windows 1,353 / 3), A-87, A-88; **M3e COMPLETE** (P1 and P2 policies `ea0b335`; shared model-update lifecycle and decision table version 2 `e41a6b3`; Windows 1,602 / 3), A-89–A-92; **M3f COMPLETE** (P3 drift-detector baseline with ADWIN or Page–Hinkley, `8fe8b73`; Windows 1,949 / 3), A-92 amendment, A-93–A-96; no real INFY run had a deployment; **close-out decisions recorded 2026-12-28** (A-97–A-102, A-44 amendment): Parquet variant `zstd3` approved; **M3g COMPLETE** (zero and training-window-mean reference forecasts, prediction table version 2, `e52a206`; Windows 2,085 / 3), A-45, A-85, A-97; **M3h COMPLETE** (run storage and manifest, Parquet variant `zstd3`, `31f1177`; Windows 2,252 / 3), A-97–A-99; **M3i COMPLETE** (metrics and comparison tables, `05bfcd8`; Windows 2,583 / 3); **M3j COMPLETE** (pilot: 720 of 720 runs completed, 80 of 80 repeats identical; `4106bb6`, correction `d41a569`; Windows 2,612 / 3); **M3k COMPLETE** (report) | passed |
| 4 — Custom BAAP-v1 algorithm and budget enforcement | Engine | **COMPLETED** (user sign-off 2027-01-01, A-118; authorized A-104); branch `phase-4-budget-baap`, merged into `main` by PR #5, merge `f72c862`; decisions A-105–A-118 | passed |
| 5 — Experiments, comparison and evaluation | Engine | **VERSION 1 IN PROGRESS** under documented reduced scope (A-119). Open: tuning and frozen settings, reserved final test, full ablations and sensitivity | not signed off |
| 6 — Research engine integration, validation and reproducibility audit | Engine | **VERSION 1 IN PROGRESS** (A-119). The audit covers Version 1 and must be repeated for Version 2 | not signed off |
| 7 — Streamlit dashboard and final research documentation | Dashboard + docs | **VERSION 1 IN PROGRESS** under documented reduced scope (A-119). Open: complete research paper | not signed off |

## Status categories (A-19)

* **Phase completion:** Phases 0, 1, 2, 3 and 4 completed; Phases 5–7 not completed: Version 1 with reduced scope in progress (A-119).
* **Confirmed decisions:** DECISION_LOG §2 (A-01 … A-124, plus the dated A-35 correction, A-44 amendment, A-49 clarification, A-86 implementation note, A-92 amendment, the clarifications of A-93, A-94 and A-96, the two A-99 clarifications, the A-100 clarification and the implementation notes to A-93–A-96, to A-45, A-85, A-97 and A-99, and to A-97, A-98 and A-99). Delegated: §3 (B-01 … B-11; B-12 approved as A-52).
* **Pending decisions:** DECISION_LOG §4 (later-phase items: D-12, P-13, P-15, P-17–P-19, P-21, P-22, P-24). Phase 3 entry items D-05, D-11, P-14, P-16, P-20, P-32, P-42–P-44 decided (A-43–A-51). Evidence backlog: §5B (U-01, U-02a–c, U-03, U-06; optional U-04).
* **Blocked or open verification tasks:** DECISION_LOG §5 (V-01–V-04 NSE validation, corporate actions, holiday
  list; V-05 Yahoo on Windows; V-10 Windows install; …).

## Next gate (2027-01-02): review of Version 1 by the user

All Windows steps of the experiments passed on 2027-01-02. Results: `docs/VERSION_1_REPORT.md`; checklist with open items: `docs/VERSION_1_ACCEPTANCE.md`; demonstration: `docs/DEMONSTRATION_GUIDE.md`.

Plan and acceptance criteria: `docs/VERSION_1_PLAN.md`. What stays open: `docs/VERSION_2_ROADMAP.md`. No phase is accepted before the user's sign-off.

## Earlier gate: Phase 4 (signed off 2027-01-01, merged into `main` the same day)

Its milestones:

| Milestone | Content | Status |
|---|---|---|
| M4a | Git state verified; documents and decisions reconciled | done, `6ef513f` |
| M4b | Worker process and its Windows gate | **passed on Windows**, 29 of 29 criteria, commit `4654f57` (A-114) |
| M4c | Enforcing budget manager, profiles, custom budgets, calibration | accepted on Windows with M4f |
| M4d | BAAP-v1 and candidate acceptance | accepted on Windows with M4f |
| M4e | Records, metrics, compliance and aggregate reports | accepted on Windows with M4f |
| M4f | Validation runs, replay, acceptance and report | **passed on Windows** 2027-01-01, commit `f32d8a7`: 2,993 passed, 3 skipped, 0 failed; 444 runs; 420 of 420 replays identical; report `docs/PHASE_4_IMPLEMENTATION_REPORT.md` (A-117) |

Results and limitations: `docs/PHASE_4_IMPLEMENTATION_REPORT.md`.

## Earlier next gate (2027-01-01, Phase 3 signed off)

**Phase 3 is COMPLETED and SIGNED OFF** by the user on 2027-01-01 (A-103). Final accepted implementation and documentation HEAD:
`0470d6c22e5596837f213232f48957596059906a`.

| | |
|---|---|
| Windows acceptance | 2,612 passed, 3 skipped, 0 failed |
| Deliberate breaks | 39 of 39 caught |
| Pilot | 720 of 720 runs completed |
| Repeats | 80 of 80 identical |
| GitHub publication of the Phase 3 branch | authorized by the user; at the sign-off not yet verified. **Verified 2027-01-01:** published and merged, PR #2–#4, `main` = `42c3467` |
| Phase 4 | at the sign-off not started; authorized later the same day (A-104) |

The limitations of PHASE_3_IMPLEMENTATION_REPORT §8 stay in force. Hard budget enforcement is not delivered; it belongs to Phase 4.

## Earlier next gate (2027-01-01, Phase 3 implemented)

*Then open: the user's final review of Phase 3 (PHASE_3_IMPLEMENTATION_REPORT), given the same day as A-103.*

* **M3j code** accepted at `4106bb6` (log `windows_validation_m3j_4106bb6_20261231T203517.log`) and, with one correction, at `d41a569` (log
  `windows_validation_m3j_d41a569_20270101T002756.log`, SHA-256 `a5f1b47088488a30addc2aeea0256b53a947c1a29fbaf75550371d6a00533e04`; 2,615 tests collected, 2,612 passed, 3 skipped, 0 failed).
* **Pilot** at `4106bb6`: 720 runs completed, 0 failed; 80 repeats identical; log `windows_pilot_m3j_4106bb6_20270101T001031.log`, SHA-256
  `ba1bc707a20764eb91158ee1870f1686cdfc0becdeb8aabef35fd2e65873f837`.
* **Result to keep in mind for Phase 5:** neither P3 configuration asked for an update in any of its 288 runs. This is no statement about
  a detector (A-101).

## Earlier next gate (2026-12-31, M3i accepted)

M3i (metrics and comparison tables, `05bfcd8`) passed the Windows acceptance on 2026-12-31: log
`windows_validation_m3i_05bfcd8_20261231T005114.log`, SHA-256 `05979411c82736a29dcc0419d72e5ccf43b863b23846904abdda1998e96e7e4c`
(`ALL CHECKS PASSED`; 2,586 tests collected, 2,583 passed, 3 skipped, 0 failed). The user authorized the rest of Phase 3, M3j and M3k, as
one continuous phase with one review at the end. **Phase 3 is not complete.**

## Earlier next gate (2026-12-30, M3h accepted)

M3a (streams and label gate), M3b (prediction table), M3c (four forecasting models), M3d (run loop, permissive budget
manager, decision log, P0), M3e (P1, P2 and model updates), M3f (P3), M3g (reference forecasts) and M3h (run storage) are
accepted on Windows and documented (A-45, A-79–A-99). The close-out decisions A-97–A-102 and the A-44 amendment were recorded on
2026-12-28; of them, the M3g and M3h parts are implemented. **Next: M3i;** its
specification is approved (EXPERIMENTAL_PROTOCOL §3.2, DATA_SCHEMA §9.13.10, §9.13.13–§9.13.15). Every milestone needs its own authorization. Hyperparameter
tuning, detector calibration and selection, and any test-period evaluation belong to Phase 5. **Phase 3 is not complete.**

**Milestone names (A-97).** The internal milestone formerly called "M4" is now **M3g**. It never meant project Phase 4. Earlier
decisions, changelog entries and commit messages keep the old name.

M3h was recorded as the accepted local baseline on 2026-12-30, on the Windows acceptance evidence: the log
`windows_validation_m3h_31f1177_20261230T174451.log` (`ALL CHECKS PASSED`; SHA-256
`2fcb347b4c111f7847f5f7ad3a5f731188bc220c2e0f42137d88e8ac2a84475a`; report: PHASE_3_M3H_ACCEPTANCE_REPORT). The accepted commit is
`31f117750d02ae5b2568e540c5d363e49d7b14a9`. A run can now be stored in a write-once folder with a manifest. The run loop, the models and P0–P3
are unchanged. No metric is calculated and no experiment has been carried out.

M3g was accepted following independent review of the Windows acceptance evidence on 2026-12-29: the log
`windows_validation_m3g_e52a206_20261229T162516.log` (`ALL CHECKS PASSED`; report: PHASE_3_M3G_ACCEPTANCE_REPORT). Every run
now returns the zero and the training-window-mean forecast next to the model forecast. Nothing was stored at that point and no metric is
calculated. P0–P3 are unchanged. No P3 run on real data had a successful deployment, so a change of the mean under P3 is verified with invented data only.

M3f acceptance: user, 2026-12-27 17:04 IST, on the Windows log `windows_validation_m3f_8fe8b73_20261227T144846.log`
(`ALL CHECKS PASSED`; full results and hashes in TESTING). Design approved 03:39 IST and clarified 13:01 IST, implementation
authorized 13:06 IST, all on 2026-12-27. *Complete* means the approved implementation and its Windows acceptance, nothing more.

**Limitation of M3f:** none of the 32 real INFY runs had a successful deployment. They verified behaviour and reproducibility,
not the P3 update path; the alarm, the pending request and the model updates were exercised by tests with invented errors
only. No accuracy or performance claim is made. P3 uses preliminary detector settings; no detector has been calibrated or
selected.

M3e acceptance: user, 2026-12-27 03:05 IST, on the Windows log `windows_validation_m3e_e41a6b3_20261227T005941.log`
(`ALL CHECKS PASSED`; full results and hashes in TESTING). P1 and P2 run on one stream in memory under the permissive
budget manager: nothing is capped, no cost is estimated, and D-06 and D-07 stay pending. No model or policy performance has
been evaluated.

M3d acceptance: user, 2026-12-25 20:06 IST, on the Windows log `windows_validation_m3d_012c0fc_20261225T182635.log`
(`ALL CHECKS PASSED`; full results and hashes in TESTING). M3d runs one stream in memory with the no-retraining policy
only. M3d itself contains no model update, run folder, manifest, metrics or persisted budget events.

| Milestone | Content |
|---|---|
| M3c | Four forecasting models: linear, Ridge, random forest, gradient boosting (A-44, A-86); **accepted** 2026-12-25, `77135a4` |
| M3d | Run loop, permissive budget interface (A-04, A-87), decision log, no-retraining baseline (A-88); **COMPLETE**, accepted 2026-12-25, `d33c82a` and `012c0fc` |
| M3e | Periodic (P1) and error-threshold (P2) retraining baselines, shared model-update lifecycle, decision table version 2 (A-89–A-92); **COMPLETE**, accepted 2026-12-27, `ea0b335` and `e41a6b3` |
| M3f | One drift-detector baseline (P3) supporting ADWIN and Page–Hinkley, without selection (A-92 amendment, A-93–A-96); **COMPLETE** (implementation and Windows acceptance), accepted 2026-12-27, `8fe8b73`; no deployment in the real INFY runs |
| M3g | Zero and training-window-mean reference forecasts with prediction schema version 2 (A-45, A-85, A-97; formerly "M4"); **COMPLETE** (implementation and Windows acceptance), accepted 2026-12-29, `e52a206` |
| M3h | Run storage: run folders, manifest, run index, the remaining table schemas, Parquet variant `zstd3` in the code (A-98, A-99); **COMPLETE** (implementation and Windows acceptance), accepted 2026-12-30, `31f1177` |
| M3i | Metrics and first comparison tables, calculated from stored runs (A-100, A-99 and their clarifications of 2026-12-30); **COMPLETE** (implementation and Windows acceptance 2026-12-31), `05bfcd8` |
| M3j | Validation-only pilot, 720 runs (A-50, A-53, A-101, A-102); **COMPLETE**, 2027-01-01: 720 of 720 runs completed, 80 of 80 repeats identical; `1b95197`, `bbbaaf3`, `4106bb6`, `d41a569` |
| M3k | Phase 3 report, acceptance gate and status change; **COMPLETE**, 2027-01-01; Phase 3 signed off the same day (A-103) |

**Approved Phase 3 deliverables and their milestones.** None is dropped. One is moved out of Phase 3 by a dated amendment.

| Deliverable | Basis | Milestone |
|---|---|---|
| Reference forecasts | A-45, A-85, A-97 | M3g, **complete** |
| Run folders (write-once `results/<run_id>/`), run index, run manifest | EXPERIMENTAL_PROTOCOL §8; A-47, A-49, A-98, A-99; schemas in DATA_SCHEMA §9.13 | M3h, **complete** |
| Metrics | EXPERIMENTAL_PROTOCOL §3, §3.1; A-47, A-100 | M3i, **complete** |
| Validation-only pilot and first comparison results | A-50, A-53, A-101, A-102; run matrix in EXPERIMENTAL_PROTOCOL §4.1 | M3j, **complete** |
| Phase 3 report | specification §13, Phase 3 | M3k, **complete** |
| Tuning-grid runner | A-44 and its amendment of 2026-12-28 | **moved to Phase 5** |

**Open questions, resolved only by the user (nothing is chosen here):**
* *Cost estimate:* M3e passes `None` (A-91), which settles Phase 3 under the permissive manager only. The estimation rule and
  its use in admission (D-07) and the budget values (D-06) are open. Needed before constrained budgets in Phase 4.
* *Phase 5 selection of the P3 detector:* EXPERIMENTAL_PROTOCOL §6 breaks ties by lower mean charged time, A-23 in favour of
  ADWIN; and with `clock` = 32 the ADWIN grid values `grace_period` 10 and 30 behave identically, so the 18 configurations hold
  15 different ones. Needed before Phase 5.

*Resolved 2026-12-28:*
* *Reference forecasts:* they belong to Phase 3 and come before the pilot (A-97).
* *P3 detector settings before the pilot:* both preliminary settings are kept as separate configurations (A-101). Known risk, kept
  for the report: in the M3f design audit they raised no alarm on invented errors of assumed daily-return size (1.5%) up to a
  threefold increase, and none of the 32 accepted INFY runs had a deployment. Neither observation compares or rates the detectors.
* *Parquet variant:* `zstd3` (A-98). `SELECTED_PARQUET_VARIANT` is `zstd3` since M3h.

*Resolved 2026-12-27:* the earlier questions on the drift detector for M3f and on its descriptor. M3f supports both configurations within one policy
(A-96), as A-23 and A-50 already provide; both are unchanged. The byte form of the P3 descriptor is that of
`persistence/jsonio.py` (A-94 clarification).

## Earlier next gate (2026-12-24, after M2.5)

M2.5 (general table comparator, `persistence/compare.py`) is complete and documented (A-73–A-78). It was carried out
before the Parquet variant recommendation, on which it does not depend. Next, only on approval: that written
recommendation under the A-57 rule (`SELECTED_PARQUET_VARIANT` stays `None` until then) and the following Phase 3
milestones. Phase 3 is not complete.

## Earlier next gate (2026-12-24, after M2.4)

M2.4 (Parquet determinism probe) is complete and documented (A-65–A-72). Both variants passed every condition on
Windows and every exercisable condition on Linux; the eight deterministic probe files were byte-identical across
platforms. Next, only on approval: a written Parquet variant recommendation under the A-57 rule
(`SELECTED_PARQUET_VARIANT` stays `None` until then), then M2.5 (table comparator). Phase 3 is not complete.

## Earlier next gate (2026-12-20 20:50 IST)

Phase 2 signed off (A-41) and merged (`b59dedd`). Phase 3 authorized (A-42) with entry decisions A-43–A-52. M0 (branch
`phase-3-forecasting-baselines` from `b59dedd`; status reconciliation) and M1 (validated configurations
`configs/models.yaml`, `policies.yaml`, `budgets.yaml`, `experiments/phase3_pilot.yaml`; 80 validation tests) done.
M1 follow-up (A-53, 21:05 IST): model estimator seeds set to 42 (real and synthetic), independent of the synthetic
data-generation seeds; P1 period and written-out River parameters marked provisional. Next: user review of the M0/M1 handover before M2 (environment, River API check, Parquet
determinism probe).

## Earlier next-gate text (2026-12-20 19:38 IST, kept)

Windows verification done by the user: tests pass after the P-40 test-setup fix; samples byte-identical across two
Windows runs; Windows and Linux agree on all random draws and ground truth, with last-bit differences in derived
floats (report §14). Open before Phase 2 can be marked complete: push of `phase-2-simulation` to GitHub and its
verification; final approval. P-41 was decided as A-40 (19:46 IST). Phase 3 does not start without approval.

## Earlier next-gate text (2026-12-20 18:20 IST, kept)

Open then: Windows run, push, final approval.

## Earlier next-gate text (2026-12-19 20:09 IST, kept)

Phase 2 implementation complete on branch `phase-2-simulation`; open: push, Windows run, user review incl. the
placement question (now A-39).

## Earlier next-gate text (2026-12-19 19:42 IST, kept)

Phase 2 was authorized (A-34); entry items P-40 and P-26 were to be decided.

## Earlier next-gate text (A-24–A-27, kept)



Phase 1 sign-off (DECISION_LOG §8):
1. the user runs `scripts\phase1_run.ps1` on Windows (install, tests, download, build, diagnostics);
2. the user supplies the NSE sample files (and optionally the corporate-action exports and holiday list);
3. Claude reviews the real build, freezes the tolerances (P-33) and records the calendar decision (P-34);
4. the user approves Phase 1.
