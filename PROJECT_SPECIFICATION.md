# Budget-Aware Model Adaptation for Financial Time-Series Forecasting

**Single Source of Truth (SSOT) — Project Specification**  
**Version:** 1.26<br>
**Status:** Phase 0 COMPLETED. **Phase 1 COMPLETED** (signed off by the user 19 Dec 2026, 19:29 IST, A-33; final build of record `build-20261219T135331Z-b39f2445`; accepted data-quality limitations in §13). **Phase 2 COMPLETED** (signed off by the user 20 Dec 2026, A-41; merged into `main` by PR #1, merge `b59dedd`). **Phase 3 COMPLETED** (signed off by the user 1 Jan 2027, A-103; accepted HEAD `0470d6c`; report `docs/PHASE_3_IMPLEMENTATION_REPORT.md`; merged into `main` by PR #2–#4, merge `42c3467`; authorized 20 Dec 2026, A-42; entry decisions A-43–A-53; branch `phase-3-forecasting-baselines`; M2.4 Parquet determinism probe complete, A-65–A-72; M2.5 general table comparator complete, A-73–A-78; M3a streams and label gate and M3b prediction table accepted, A-79–A-84; M3c forecasting models accepted, A-86; M3d run loop, permissive budget manager and P0 complete, A-87–A-88; M3e periodic and error-threshold baselines complete, A-89–A-92; M3f drift-detector baseline complete, A-92 amendment and A-93–A-96, no detector selected; close-out decisions A-97–A-102 and the A-44 amendment recorded; M3g reference forecasts complete, A-45, A-85, A-97; M3h run storage complete, A-97–A-99; M3i metrics, M3j validation pilot and M3k report complete). **Phase 4 IN PROGRESS** (authorized 1 Jan 2027, A-104; D-06, D-07 and D-09 approved, A-105–A-113). Statuses: `docs/DECISION_LOG.md`<br>
**Primary market:** India — National Stock Exchange (NSE)  
**Forecast target:** Next-trading-day stock returns  
**Last updated:** 1 January 2027 (v1.26)

### Change history

| Version | Date | Change summary | Approval |
|---|---|---|---|
| 1.0 | 18 Dec 2026 | Baseline specification | User |
| 1.1 | 18 Dec 2026 | Recorded user-approved Phase 0 clarifications (§1.5): Phase 0 feasibility experiments (A-01); data-check honesty rule (A-02); Git repository outside OneDrive (A-03); Phase 3 budget-manager interface / Phase 4 enforcement sequencing (A-04); end-of-day forecast origin with same-day NSE/NIFTY close (A-05); preserve proposal (A-06). Recorded delegated decisions B-01–B-03 (repository root, Python 3.12, alignment conventions). Added cross-references to Phase 0 proposals. **No change** to research question, target, market, models, baselines, budget constraints, phase order or acceptance gates. | User (A-01–A-06); delegated (B-01–B-03) |
| 1.2 | 18 Dec 2026 | **Scope clarification (A-07–A-09):** the research engine is the primary deliverable and must run, be tested and be validated without the dashboard; the dashboard is a lightweight, local, read-only Streamlit viewer of engine outputs, built only in Phase 7; explicit non-goals added (commercial product, authentication, production backend, REST APIs, cloud deployment, complex database infrastructure, unnecessary frontend work); main contribution = development and experimental evaluation of the budget-aware adaptation algorithm (BAAP-v1); phase titles aligned with the user's roadmap (order and content unchanged); new §10.4 engine–dashboard output contract. BAAP-v1 design, research objectives and all Phase 0 work retained. | User (A-07–A-09) |
| 1.3 | 18 Dec 2026 | **Final Phase 0 decisions (A-10–A-19):** stock universe approved, with TITAN final (A-10); Yahoo primary plus official NSE validation, with no hybrid records (A-11); study window 2015-01-01 → latest complete and verified session (A-12); Python 3.12 (A-13); NSE validation procedure prepared for the user to run (A-14); dashboard execution, data-access and visualisation boundaries (A-15–A-17); five-strategy core comparison (A-18); separate status tracking (A-19). D-04, D-10, B-02b and the drift-detector instantiation (P-31) remain **pending**. | User (A-10–A-19) |
| 1.4 | 18 Dec 2026 | **Approvals A-20–A-23:** D-04 explicit total-return methodology (exact formula and procedure in §4.5 and `docs/FORECASTING_MODEL_DESIGN.md` §2A.7); D-10 partitions (§6.2); B-02b environment tooling; P-31 single drift-detector baseline selected on validation (ADWIN breaks ties). No change to research question, models, BAAP-v1 or later-phase decisions. | User (A-20–A-23) |
| 1.5 | 18 Dec 2026 | Repository location recorded: `%USERPROFILE%\projects\budget-aware-model-adaptation\` (outside OneDrive). A-03 retained and satisfied; V-07 and C-01 resolved. No methodology change. | User (17:19 IST), verified |
| 1.6 | 19 Dec 2026 | Phase 1 started; implementation recorded (§10.3 note, §13 Phase 1 status). **No change to approved methodology.** Factual correction: the known share-basis events in 2015+ are 12, not ≤ 10 (two rights issues found: BHARTIARTL 2019-04-23, RELIANCE 2020-05-13). Delegated implementation choices B-04–B-11 and new pending items P-32–P-34 are in DECISION_LOG | Claude (Phase 1, instructions 19 Dec 2026) |
| 1.7 | 19 Dec 2026 | **Approvals A-24–A-26 (user, 11:28 IST):** NSE evidence is judged on the daily return, not the historical price level (P-37 → A-24); a share-basis event can be VERIFIED only with its terms supported by the original official NSE document on file (P-38 → A-25); "CNX Nifty" = NIFTY 50 in NSE index files (P-39 → A-26). Event classifications: TATASTEEL 2018-01-31 = MISSING_EVENT_MISMATCH; RELIANCE 2023-07-20 = MISSING_UNVERIFIED_EVENT until the official discovered-price document is checked. §4.5 procedure step 2 refined accordingly. Research question, return formula, features, partitions and later phases unchanged. Correction of a factual assumption: NSE's previous-close field is **not** adjusted on ex-dates (B-09 superseded) | User (A-24–A-26) |
| 1.8 | 19 Dec 2026 | **A-28 (user, 18:40 IST):** every file path written into provenance (manifests, `nse_evidence.csv`, reports) is relative to the data/repository root and '/'-separated on every operating system; registry `document_path` must be written that way. Prompted by the Windows test failure of `a1f7f34`. Pipeline 1.1.1, NSE tool 1.1.1. Methodology unchanged | User (A-28) |
| 1.9 | 19 Dec 2026 | **A-29–A-32 (user, 19:06 IST):** return tolerances frozen at their current values (A-29); trading calendar accepted as provisional pending the official NSE holiday list (A-30); NIFTY gaps stay excluded, no NSE substitution, no fill (A-31, supersedes the Phase 0 R5 recovery proposal); 2017-10-19 and 2018-11-07 listed as Muhurat sessions, 2017-07-10 kept (A-32). Pipeline 1.1.2 hashes referenced config files into the build ID. §4.7 and §13 updated | User (A-29–A-32) |
| 1.10 | 19 Dec 2026 | **Phase 1 COMPLETED (A-33, user sign-off 19:29 IST).** Final build of record `build-20261219T135331Z-b39f2445`; accepted data-quality limitations listed in §13 Phase 1; evidence backlog kept open. New pending item P-40 (OS-independent build-ID hash). No methodology change | User (A-33) |
| 1.11 | 19 Dec 2026 | **A-34:** Phase 2 authorized (implementation not started). **A-35:** public GitHub repository from a clean snapshot of the signed-off Phase 1 state; full history kept locally. Status lines updated; no methodology change | User (A-34, A-35) |
| 1.12 | 19 Dec 2026 | **A-36:** synthetic population signal R² = 0.05, sensitivity 0.02 / 0.10, stylised (P-26). **A-37:** feedback delays D ∈ {0, 1, 5, 20}, primary {0, 5}; reveal at the completion of session t+1+D (D-08). **A-38:** cross-platform config hashing with line-ending normalisation and `.gitattributes`; the Phase 1 build of record is unchanged (P-40). Phase 2 implemented on `phase-2-simulation` (synthetic generator, drift scenarios, feedback tracker, `configs/synthetic_drift.yaml`, pipeline 1.2.0; `docs/PHASE_2_IMPLEMENTATION_REPORT.md`); no methodology change to Phase 1 | User (20:09 IST) |
| 1.13 | 20 Dec 2026 | **A-39:** one synthetic drift episode per stream, in its evaluation segment: validation seeds 1000–1019 → validation segment, test seeds 2000–2029 → test segment (no episodes in both). Phase 2 documentation figures added (synthetic data only). No methodology change | User (18:20 IST) |
| 1.14 | 20 Dec 2026 | **A-40** (P-41 option a): synthetic outputs byte-identical within a platform; across platforms identical discrete content and floats within 1e-12 relative / 1e-15 absolute (`bama-synth compare`); full-precision values kept; OS, Python and numerical-library versions recorded with every stream and every experiment run | User (19:46 IST) |
| 1.15 | 20 Dec 2026 | **A-41:** Phase 2 COMPLETED (merge `b59dedd`, tests Windows and Linux 236 passed / 2 skipped). **A-42:** Phase 3 authorized. **Phase 3 entry decisions A-43–A-52:** per-stream budgets (D-05); W = 750 and the documented model configurations, one seed per run, fixed hyperparameters, tuning grids implemented in Phase 3 and frozen selection in Phase 5 (D-11); zero and training-mean reference forecasts (P-14); NIFTY not a target in Phase 3 (P-16); Parquet/JSON/CSV with a determinism test and CSV fallback (P-20); `core18_v1` frozen (P-32); experiment reproducibility (P-42); validation-only pilot (P-43); forecast eligibility (P-44); baseline reason codes (B-12). Correction: the GitHub repository is private (A-35 correction). Editorial: EXPERIMENTAL_PROTOCOL §4 lists five core policies. No change to the research question, target, market, models, baselines, budgets, phase order or acceptance gates | User (20:16, 20:50 IST) |
| 1.16 | 20 Dec 2026 | **A-53:** Phase 3 pilot model estimator seeds = 42 (real and synthetic), independent of the synthetic data-generation seeds; P1 63-session period and written-out River 0.27.0 detector parameters marked as provisional pilot settings. No methodology change | User (21:05 IST) |
| 1.17 | 21 Dec 2026 | Phase 3 M2 decisions **A-54** (`threadpoolctl` direct dependency, D-1), **A-55** (clean Windows `.venv-p3`, D-2), **A-56** (Linux verification environment from the exact lock versions, D-3), **A-57** (table persistence contract, B-13), **A-58** (cross-platform Parquet byte identity recorded, not required, B-14). No methodology change | User (2026-12-21 19:45/19:49 IST) |
| 1.18 | 24 Dec 2026 | Phase 3 M2.3 persistence decisions **A-59** (ParquetWriter write path with four `bama.*` footer keys), **A-60** (single-threaded reads; observed Linux read-exit behaviour), **A-61** (strict input types; measurement-table rule), **A-62** (footer values), **A-63** (mask placeholders); **A-64** Windows 11 as the primary development and official acceptance-testing environment. No methodology change | User (2026-12-24 02:08 IST) |
| 1.19 | 24 Dec 2026 | Phase 3 M2.4 Parquet determinism probe decisions **A-65** (probe module and CLI), **A-66** (probe inputs: two tables at 0/1/1,230/200,000 rows, software-test seed 20261224), **A-67** (23 conditions per variant, one change per child process, `not_exercised` never `pass`; Linux locale limitation), **A-68** (masked-value and measurement identity rules), **A-69** (Windows reference, targeted Linux verification), **A-70** (A-58 criteria with the A-40 tolerance), **A-71** (`compare` verifies reference files against their reports), **A-72** (evidence preservation; variant selection remains a separate decision). M2.4a/M2.4b accepted on Windows and Linux; report `docs/PHASE_3_M24_DETERMINISM_REPORT.md`. No methodology change; no Parquet variant selected | User (2026-12-24 03:10, 04:38, 05:10 IST) |
| 1.20 | 24 Dec 2026 | Phase 3 M2.5 general table comparator decisions **A-73** (module and scope), **A-74** (outcomes; schema mismatch and damaged files `invalid`; self-comparison `equivalent`), **A-75** (A-58 criteria with the unchanged A-40 tolerance and A-57 masks), **A-76** (byte and content identity reported separately, no variant needed), **A-77** (measured and provenance differences as diagnostics), **A-78** (deferred use of the Phase 2 `floats_agree`; probe comparator separate). M2.5a accepted on Windows and Linux. No methodology change; no Parquet variant selected | User (2026-12-24 05:34, 06:05 IST) |
| 1.21 | 24 Dec 2026 | Phase 3 M3 decisions recorded: **A-79** (initial fit at the stage start, initial-pool origins only), **A-80** (label of the last validation origin withheld; `finish()` for scoring only), **A-81** (bounded loading; no test row parsed), **A-82** (private eligibility, release ledger, one clock), **A-83** (`features_ref` logical, `features_sha256` provenance; protocol wording corrected), **A-84** (one `predictions` table, schema version 1), **A-85** (reference forecasts of A-45 and schema version 2 in M4), **A-86** (model version and training fingerprint; approved, not implemented). M3a and M3b accepted on Windows and Linux. All Phase 3 deliverables of §13 stay approved; those without a milestone are listed in `docs/PHASE_STATUS.md`. No Parquet variant selected | User (2026-12-24 15:56–20:41 IST) |
| 1.22 | 27 Dec 2026 | Phase 3 M3d and M3e decisions recorded. M3d: **A-87** (budget interface and accounting: `run_initial_fit`, no `estimate_cost`, only `Pipeline.fit` of candidates charged), **A-88** (run loop, P0, decision table version 1); this row was missed at the M3d close-out of 25 Dec. M3e: **A-89** (rules of P1 and P2), **A-90** (shared model-update lifecycle), **A-91** (an unknown cost estimate is passed as `None`), **A-92** (decision table version 2 for P1 and P2; P0 keeps version 1). M3c (A-86), M3d and M3e accepted on Windows. D-06 and D-07 stay pending; M3f, M4 and the validation pilot not started. No methodology change; no Parquet variant selected | User (2026-12-25 12:40 IST – 2026-12-27 03:05 IST) |
| 1.23 | 27 Dec 2026 | Phase 3 M3f design decisions recorded, approved and **not implemented**: **A-92 amendment** (P3 uses decision table version 2 with `n_errors`), **A-93** (a P3 alarm stays pending until a new model version is deployed), **A-94** (immutable policy descriptor with a SHA-256 `config_ref`), **A-95** (raw absolute errors kept; ADWIN as an empirical heuristic without formal guarantees; alarm directions), **A-96** (M3f boundary and the 32-run INFY mechanism validation). A-23, A-50, A-53 and ADR-019 unchanged; D-06 and D-07 stay pending; M4 and the validation pilot not started. No change to the forecast target, models, baselines or detector settings; no Parquet variant selected | User (2026-12-27 03:39 IST) |
| 1.24 | 28 Dec 2026 | Phase 3 close-out decisions recorded, **not implemented**: **A-97** (reference forecasts confirmed for Phase 3; the internal milestone "M4" renamed M3g; milestones M3g–M3k), **A-98** (Parquet variant `zstd3` under the A-57 rule; no CSV fallback), **A-99** (run storage with `timings.parquet`, `events.parquet` and run index; schemas), **A-100** (Phase 3 metrics and their rules), **A-101** (both P3 settings kept as separate pilot configurations), **A-102** (720-run pilot matrix). **A-44 amendment:** the tuning-grid runner moves from Phase 3 to Phase 5, with execution and selection. No change to the research question, target, models, baselines, detector settings, partitions, phase order or acceptance gates. Phase 3 stays in progress | User (2026-12-28 23:50 IST) |
| 1.25 | 1 Jan 2027 | **A-103:** Phase 3 COMPLETED (accepted HEAD `0470d6c`; Windows 2,612 passed / 3 skipped / 0 failed; pilot 720 of 720 runs completed, 80 of 80 repeats identical). Publication of the Phase 3 branch on GitHub authorized, not yet verified. Phase 4 not started. No methodology change | User (2027-01-01) |
| 1.26 | 1 Jan 2027 | **A-104–A-113:** Phase 4 authorized; Phase 3 verified as published and merged (`main` = `42c3467`); the repository is public (A-105). Approved: budget profiles and custom budgets (D-06), admission and worker deadline (D-07), BAAP-v1 starting values (D-09), worker timing, replay, isolation, records and the validation design. Charged time stays the candidate fit only (A-87). No change to the research question, target, models, baselines, partitions, phase order or acceptance gates | User (2027-01-01) |

Previous versions are archived unchanged: `docs/archive/PROJECT_SPECIFICATION_v1.0.md` … `_v1.10.md` (local research record; not in the GitHub repository, A-35). From v1.11 on, earlier versions are kept in the GitHub repository's Git history (v1.11 = commit `5db419d`). The GitHub repository was private on 2026-12-20 (A-35 correction) and is public (A-105, 2027-01-01).

---

## 0. How to use this document

This document is the authoritative specification for the project. Claude Code/Claude Pro must read it before starting any phase and must keep the implementation aligned with it.

### Source-of-truth rules

1. Treat this document as authoritative for confirmed decisions.
2. Do not silently change the research question, forecast target, market, model scope, baseline methods, budget constraints, phase order, or acceptance gates.
3. Record any proposed change in `docs/DECISION_LOG.md` with: current decision, proposed change, reason, evidence, impact, and approval status. Do not implement material changes until the user approves them.
4. Keep this file updated only when an approved decision changes. Record the version, date, and change summary at the top of the document.
5. Keep a clear distinction between **confirmed decisions**, **Phase 0 decisions awaiting approval**, and **optional extensions**.
6. Never fabricate datasets, citations, experimental results, metrics, screenshots, or claims of improvement.
7. The user's original zeroth-review proposal is the research starting point. This specification specializes it to Indian equity-return forecasting while preserving its central contribution: adaptation decisions under delayed feedback and explicit retraining budgets.

### Status labels

- **CONFIRMED:** Explicitly selected by the user.
- **PHASE 0 APPROVAL REQUIRED:** Claude researches and proposes a choice; the user must approve it before implementation depends on it.
- **OPTIONAL / STRETCH:** Not required for the minimum viable research contribution.

---

## 1. Project identity and overview

### 1.1 Working title

**Budget-Aware Model Adaptation for Financial Time-Series Forecasting in the Indian Equity Market**

The title is a working title. The original zeroth-review title, *Budget-Aware Model Adaptation for Time-Series Forecasting*, should remain recorded as the proposal title unless the user or supervisor approves a formal title change.

### 1.2 Project summary

Financial time series change over time. A forecasting model trained on earlier market behaviour may become less accurate when return distributions, volatility, market regimes, or relationships among input variables change. Retraining can help the model adapt, but frequent retraining consumes compute time. Waiting too long can allow forecast error to remain elevated. Delayed availability of actual target values makes the decision harder because reliable error measurements arrive only after a delay.

This project will develop and evaluate a reproducible, budget-aware adaptation framework for one-step-ahead forecasting of Indian equity returns. It will use both real-world NSE market data and synthetic financial-like streams with controlled drift. The framework will track delayed feedback and decide whether to retrain, wait for more evidence, or reject an update. A budget manager will enforce both a maximum model-update count and a cumulative measured retraining-time budget.

The proposed policy will be compared with transparent baselines under consistent chronological evaluation. Forecasting accuracy and computational cost will be reported separately. The work is a forecasting and resource-allocation research project, **not a trading bot or an investment recommendation system**.

**Scope priority (CONFIRMED, A-07):** this is a research-oriented machine-learning major project. **Part 1, the research engine, has the highest priority**: a complete, independently executable Python implementation (data ingestion and preprocessing, forecasting models, synthetic data and drift generation, delayed feedback, adaptation baselines, the custom BAAP-v1 algorithm, the computational budget manager, experiment execution and evaluation, logging, testing and reproducibility) that produces structured results, logs, metrics and static visualisations. **Part 2, a lightweight local Streamlit dashboard, is a supporting deliverable** developed only after the engine is implemented, tested and validated (Phase 7). It reads the engine's outputs to make results understandable and easy to demonstrate during university evaluation; it never re-implements forecasting or adaptation logic.

### 1.3 Confirmed project decisions

| Area | Confirmed decision |
|---|---|
| Application domain | Stock / financial time-series forecasting |
| Market | India, NSE |
| Scope | General-purpose framework evaluated across multiple stocks, not one company only |
| Initial stock universe | **APPROVED (A-10):** ICICIBANK, INFY, RELIANCE, MARUTI, SUNPHARMA, HINDUNILVR, BHARTIARTL, TATASTEEL, LT, TITAN (TITAN final), across 10 sectors |
| Market benchmark | NIFTY 50 index data, subject to source/availability validation |
| Forecasting target | Next-trading-day returns |
| Data types | Both real-world and synthetic data |
| Real-data sources | **APPROVED (A-11):** Yahoo Finance primary; official NSE files for independent validation; no hybrid records |
| Historical range | **APPROVED (A-12):** 2015-01-01 → latest complete and verified NSE session (Phase 0 snapshot end 2026-12-17) |
| Python | **APPROVED (A-13, A-22):** 3.12; venv + pip; dependencies in `pyproject.toml`; fully pinned Windows Python 3.12 lock file generated and committed in Phase 1 |
| Return definition | **APPROVED (A-20):** explicit total return with event-by-event validation (§4.5) |
| Partitions | **APPROVED (A-21):** 2015 warm-up (30 sessions) / 2015–2018 initial training / 2019–2021 validation / 2022 → latest verified session final test (§6.2) |
| Model comparison level | Intermediate |
| Forecasting models | Linear Regression, Ridge Regression, Random Forest, Gradient Boosting |
| Adaptation approach | Existing baselines plus a custom budget-aware policy (Option C) |
| Resource constraints | Both maximum update count and cumulative retraining time |
| Budget profiles | Configurable strict, moderate, and relaxed profiles |
| Final deliverable | **Primary:** independently executable, tested and validated Python research engine (modular package, CLI/config-driven experiment management with a file-based run registry, structured results, logs, metrics, static figures, exportable outputs). **Supporting:** lightweight local Streamlit dashboard that reads engine outputs (A-07) |
| Build order | Research engine first, validated in Phase 6; dashboard only in Phase 7 (A-07) |
| Main research contribution | Development and experimental evaluation of the budget-aware adaptation algorithm (BAAP-v1); the framework is the enabling vehicle (A-08) |
| Overall objective | Strong university major project and a research-paper-quality study |
| Development workflow | Complete one phase, test it, document it, submit a report, and wait for user approval before the next phase |

### 1.4 Confirmed sector-diversification requirement

The 10-stock universe must represent multiple NSE sectors. Do not choose all stocks from one sector or select companies solely because they are popular. In Phase 0, propose a diversified list with coverage across sectors such as:

- Banking / financial services
- Information technology
- Energy / oil and gas
- Automobiles
- Pharmaceuticals / healthcare
- FMCG / consumer staples
- Telecommunications
- Metals / mining
- Industrials / capital goods / infrastructure
- Consumer discretionary / another suitable distinct sector

**Approved universe (A-10, v1.3):**

| Stock | NSE symbol | Sector |
|---|---|---|
| ICICI Bank | ICICIBANK | Banking |
| Infosys | INFY | Information Technology |
| Reliance Industries | RELIANCE | Energy / diversified |
| Maruti Suzuki | MARUTI | Automobiles |
| Sun Pharmaceutical | SUNPHARMA | Pharmaceuticals |
| Hindustan Unilever | HINDUNILVR | FMCG |
| Bharti Airtel | BHARTIARTL | Telecommunications |
| Tata Steel | TATASTEEL | Metals |
| Larsen & Toubro | LT | Capital goods |
| Titan Company | TITAN | Consumer discretionary |

TITAN is final; NTPC is not used. NIFTY 50 (^NSEI) is the benchmark and is separate from the 10-stock universe.
Stock-specific data-quality limitations are documented in `docs/DATASET_FEASIBILITY.md` §5A and §8.

The sector list above was the selection guide (kept for traceability); it was not a pre-approved ticker list. The exact 10 stocks and tickers are **PHASE 0 APPROVAL REQUIRED**. A sector may have more than one stock only when the selection rationale is documented and overall coverage remains diversified.

### 1.5 Decisions approved during Phase 0 (v1.1–v1.3)

| ID | Decision | Status |
|---|---|---|
| A-01 | Limited, temporary feasibility experiments for D-01, D-03 and D-06 are permitted in Phase 0, kept in `phase0_feasibility/`, never integrated into the research engine, and never reported as research results. | **CONFIRMED** |
| A-02 | Data availability must be genuinely checked; if network access is blocked, report it and request sample files. Never assume availability or invent coverage. | **CONFIRMED** |
| A-03 | The active Git repository lives outside OneDrive (`%USERPROFILE%\projects\budget-aware-model-adaptation\`; path updated in v1.5, principle unchanged). OneDrive is used only for backups and archived snapshots. | **CONFIRMED** |
| A-04 | Phase 3 introduces a minimal budget-manager interface/protocol (a permissive implementation is allowed); Phase 4 implements actual update-count and cumulative-runtime enforcement. Recorded as ADR-004. | **CONFIRMED** |
| A-05 | Initial forecasting assumption: end-of-day prediction of the next-trading-day return. A prediction may use same-day NSE and NIFTY 50 closing information only after that information is available (see §4.5). | **CONFIRMED** |
| A-06 | The zeroth-review proposal is preserved (`docs/proposal/`) as the original research foundation; this document remains the implementation authority. | **CONFIRMED** |
| B-01 | Repository root `budget-aware-model-adaptation/` (delegated to Claude; reversible). | DECIDED (delegated) |
| B-02 | Python 3.12 x64, venv + pip, committed lock file (delegated; reversible). | DECIDED (delegated) |
| B-03 | Alignment conventions: one regular-session calendar; per-asset validity; no forward-fill; no returns across missing sessions; NIFTY aligned by session date; origins with missing NIFTY excluded identically for all policies (delegated; reversible). | DECIDED (delegated) |

| A-33 | Phase 1 sign-off with explicitly accepted data-quality limitations (v1.10). Full text in `docs/DECISION_LOG.md` §2 | **CONFIRMED** |
| A-29 – A-32 | Phase 1 data decisions (v1.9): tolerances frozen (A-29); provisional calendar (A-30); NIFTY gaps excluded, no hybrid (A-31); Muhurat 2017-10-19, 2018-11-07 removed, 2017-07-10 kept (A-32). Full text in `docs/DECISION_LOG.md` §2 | **CONFIRMED** |
| A-27 – A-28 | Event classifications (A-27); canonical relative '/' paths in all serialized provenance (A-28, v1.8) | **CONFIRMED** |
| A-24 – A-26 | NSE evidence rules (v1.7): return-level verdicts with price basis as diagnostics (A-24); official NSE documents required for VERIFIED event days (A-25); CNX Nifty alias (A-26). Full text in `docs/DECISION_LOG.md` §2 | **CONFIRMED** |
| A-20 – A-23 | D-04 total-return methodology; D-10 partitions; B-02b tooling; P-31 single detector baseline (v1.4). Full text in `docs/DECISION_LOG.md` §2 | **CONFIRMED** |
| A-10 – A-19 | Final Phase 0 decisions (v1.3): universe; sources; date range; Python 3.12; NSE validation procedure; dashboard boundaries; five-strategy core; status separation. Full text in `docs/DECISION_LOG.md` §2 | **CONFIRMED** |

Phase 0 is **COMPLETED** as a research-design and feasibility milestone. That does not approve the pending items
(A-19). Every other Phase 0 output remains a **proposal awaiting approval** and is listed in `docs/DECISION_LOG.md`
§4, with blocked verification tasks in §5.

---

## 2. Research problem and objectives

### 2.1 Problem statement

A forecasting model trained on historical financial observations can degrade as market behaviour changes. Static models may become stale; frequent retraining may be computationally wasteful; and delayed labels can postpone error-based adaptation. The project investigates how an adaptation policy can balance forecast quality and retraining cost while complying with explicit resource limits.

### 2.2 Overall aim

Design, implement, and experimentally evaluate a general-purpose budget-aware model-adaptation framework for next-trading-day NSE stock-return forecasting under delayed feedback and explicit retraining constraints.

### 2.3 Specific objectives

1. Build a reproducible, chronological, one-step-ahead forecasting pipeline for multiple NSE stocks and a NIFTY 50 benchmark series.
2. Generate return-based features without future-data leakage.
3. Simulate no-drift, abrupt, gradual, and recurring drift in synthetic financial-like streams.
4. Implement a delayed-feedback mechanism that reveals actual target values only after a configurable number of trading steps.
5. Implement transparent no-retraining, periodic, error-threshold, and drift-detector-based adaptation baselines.
6. Develop a custom policy that can choose to retrain, wait, or reject an update request using error evidence, drift signals, feedback availability, cooldown state, and remaining budget.
7. Enforce both a maximum number of deployed model updates and a cumulative measured retraining-time limit.
8. Compare forecasting accuracy, computational cost, adaptation behaviour, and budget compliance.
9. Deliver a tested, independently executable research engine with config/CLI-driven experiment management, reproducible structured outputs (results, logs, metrics, static figures) and research documentation; then, as a supporting deliverable, a lightweight local Streamlit dashboard that visualises those outputs (A-07).

### 2.4 Research questions

- **RQ1:** Under controlled drift and real NSE return streams, can a budget-aware adaptation policy maintain competitive forecasting error while using fewer or more efficiently allocated retraining resources than conventional baselines?
- **RQ2:** How do delayed target labels affect the timing and effectiveness of model adaptation?
- **RQ3:** How do update-count and cumulative-time budgets affect forecasting error, update frequency, and budget compliance?
- **RQ4:** How consistently does the framework behave across stocks from different sectors and under different drift patterns?
- **RQ5:** Which policy inputs or decision components materially influence the accuracy-cost trade-off?

These are questions to test, not conclusions. Do not write that the proposed policy is superior until the experiments support that statement.

### 2.5 Intended contribution

The intended contribution is a reproducible framework that combines:

- chronological financial-return forecasting;
- controlled and naturally occurring distribution changes;
- delayed numeric feedback;
- adaptation decisions among retrain / wait / reject;
- hard limits on model-update count and cumulative retraining time; and
- evaluation that reports predictive performance and computational cost separately.

Do not claim that this combination is novel in the entire literature without a verified literature review. Phase 0 must identify the closest related work and state the contribution conservatively.

**Emphasis (CONFIRMED, A-08):** the main research contribution is the development and experimental evaluation of the budget-aware adaptation algorithm (BAAP-v1, `docs/ADAPTATION_POLICY_DESIGN.md`). The dashboard is not a research contribution. Novelty and superiority claims remain subject to the literature review (`docs/LITERATURE_REVIEW.md` §4) and Phase 5 evidence.

---

## 3. Scope and non-goals

### 3.1 In scope

- Daily-frequency historical data for 10 diversified NSE stocks.
- NIFTY 50 index series as a market benchmark where data access permits.
- Next-trading-day log-return prediction as the primary task.
- Real-world and synthetic experiments.
- Lagged return, volume, and rolling-statistic features, subject to availability and leakage checks.
- Four intermediate regression model families.
- Delayed feedback simulation.
- Drift-aware and budget-aware adaptation.
- Runtime and update-budget tracking.
- Repeated experiments, sensitivity analysis, result exports, and engine-generated static figures.
- A lightweight, local, read-only Streamlit dashboard over engine outputs (Phase 7 only; supporting deliverable).

### 3.2 Explicitly out of scope for the core project

- Automated buying, selling, portfolio construction, or trading execution.
- Claims of investment profitability or financial advice.
- Intraday, tick-level, options, futures, or high-frequency market modelling.
- Multi-step forecasting as a required feature.
- Deep learning, Transformers, reinforcement learning, or complex online ensembles as mandatory components.
- Live broker integration, brokerage credentials, or paid market-data services as a core dependency.
- A public production service or multi-user authentication system.
- A commercial software product; user authentication of any kind; a production backend; REST/HTTP APIs; cloud deployment; complex database infrastructure (results are files plus a file-based run index); and frontend development beyond the lightweight local dashboard (A-07).

These may be considered only as future work after the core research is complete.

---

## 4. Data specification

### 4.1 Real-world data

**Universe (APPROVED, A-10):** the 10 stocks in §1.4, plus NIFTY 50 (^NSEI) as a separate market benchmark.

**Frequency:** Daily observations (trading sessions), unless Phase 0 documents a strong reason otherwise.

**Candidate fields:**

- Trading date
- Open, high, low, close
- Adjusted close or an appropriately corporate-action-adjusted price series
- Volume
- Symbol and sector metadata
- Market-index data for NIFTY 50, when available

Only fields that are genuinely provided and correctly interpreted by the chosen source may be used. Do not assume all sources expose an adjusted-close field in the same way.

### 4.2 Stock selection protocol

In Phase 0, Claude must:

1. Identify candidate stocks across the sector groups in Section 1.4.
2. Check that each candidate has a usable historical daily data source and adequate overlapping history.
3. Consider liquidity, missingness, corporate actions, ticker-symbol changes, and source reliability.
4. Avoid choosing stocks solely because their historical performance looks good.
5. Explain selection criteria before presenting the list.
6. Present a table with company, NSE symbol, sector, source, available date range, missing-data rate, and selection rationale.
7. Flag limitations such as survivorship bias or incomplete historical constituents.
8. Obtain the user's approval for the exact 10-stock list before the Phase 1 pipeline treats it as fixed.

Use point-in-time historical universe membership where practical. If that is unavailable, explicitly state that using a fixed selected universe can introduce survivorship or selection bias; do not describe the sample as a complete representation of the Indian market.

### 4.3 Data source protocol

**Approved strategy (A-11, v1.3):** (1) Yahoo Finance is the primary source for the historical dataset and the
initial pipeline; (2) official NSE historical files are used for independent validation wherever accessible;
(3) records from the two sources are never silently combined into a hybrid dataset; (4) source-specific differences
in prices, adjustments, timestamps and missing records are documented; (5) if official NSE access is incomplete,
verified records are clearly distinguished from unverified Yahoo records; (6) matching sample dates never justifies
calling the full Yahoo dataset officially validated. The validation procedure is in `tools/nse_validation/`
(A-14); the user runs it.

Original requirement (kept): the exact source was PHASE 0 APPROVAL REQUIRED. Evaluate lawful, accessible, reproducible sources. Potential routes may include official exchange data, reputable public historical-data providers, or static research datasets. A Python library such as `yfinance` may be considered only after checking current access behaviour, data coverage, attribution requirements, and applicable terms. Do not assume that a convenient library grants redistribution rights or guarantees data availability.

For every source, document:

- Provider and access method
- Relevant terms / rate limits / restrictions
- Fields and adjustment methodology
- Retrieval timestamp
- Query or download parameters
- Coverage and missingness
- Any cleaning or corporate-action handling
- Whether data can be redistributed with the repository

Do not commit large raw datasets or data that cannot legally be redistributed. Provide a reproducible download/import script and clear user instructions where redistribution is restricted.

### 4.4 Historical date range

**Approved range (A-12, v1.3):** 1 January 2015 → the latest complete **and verified** NSE trading session at
acquisition time (Phase 0 snapshot: 17 December 2026). All 10 stocks and NIFTY 50 use one common evaluation period
after cleaning and validation. No backward extension to earlier years, not even for feature warm-up.

Original requirement (kept): the exact start and end dates were PHASE 0 APPROVAL REQUIRED. Recommend a common, sufficiently long window based on verified data availability across all selected stocks. The end date must be the latest complete trading session available from the selected provider at retrieval time. Record the actual retrieved coverage; never fabricate a complete date range.

### 4.5 Forecast target

**Approved methodology (D-04, A-20):** the target is the explicit **total** log return
\[
y_{i,t}=r^{TR}_{i,t+1}=\ln\!\left(\frac{C^{s}_{i,t+1}+D_{i,t+1}}{C^{s}_{i,t}}\right),
\]
where \(C^{s}\) is the split/bonus-adjusted close (Yahoo `close`), \(D_{i,t+1}\) is the cash dividend per share with
ex-date \(t+1\) on the same basis, and \(t, t+1\) are consecutive regular sessions. Features use the same return
series. Procedure (`docs/FORECASTING_MODEL_DESIGN.md` §2A.7):
1. Every return gets one status: `VERIFIED`, `UNVERIFIED`, or a `MISSING_*` reason.
2. Share-basis event days (splits, bonuses, rights issues, demergers) are usable only if the NSE validation confirms
   the adjustment factor. Otherwise the return is **missing**. (v1.7, A-24/A-25) "Confirms" means: Yahoo's applied
   factor, measured from NSE's raw closes, equals the **official** factor (ratio; NSE F&O rights factor from the
   official terms; demerger discovered price) AND the original official NSE document is on file
   (`configs/corporate_actions.csv`, SHA-256 checked). Press or broker sources and Yahoo's own split ratios never
   establish VERIFIED; a mismatch against an NSE-sourced factor gives `MISSING_EVENT_MISMATCH`.
   Ordinary days are labelled from the daily return against NSE; historical price-level (basis) differences are
   diagnostics. Dividend days are VERIFIED only if the dividend amount is also checked against an NSE record.
3. Yahoo Adj Close is a cross-check only.
4. Unadjusted prices are never substituted into the dataset, and no corporate action is assumed verified.
5. Missing returns remove the affected origins identically for every strategy.

Close and Adj Close are never treated as equivalent. The generic formula below remains the definition, with
\(P^{adj}\) realised as above.

The primary target is the next-trading-day log return calculated from a corporate-action-adjusted closing-price series:

\[
r_t = \ln\left(\frac{P_t^{adj}}{P_{t-1}^{adj}}\right)
\]

At the end of trading session \(t\), the model predicts:

\[
\widehat{r}_{t+1} = f(X_{\leq t})
\]

where all features in \(X_{\leq t}\) must be available no later than the forecast origin. Trading sessions, not calendar days, define the one-step horizon. The exact return definition and price field must be consistent across all assets and documented.

**Forecast timestamp (CONFIRMED, A-05):** the forecast origin for session \(t\) is the end of day, after the official session-\(t\) closing data of the stocks and of NIFTY 50 are available (NSE regular session closes 15:30 IST). Same-session NSE stock data (close, high, low, volume) and the same-session NIFTY 50 close may be used as features; nothing from session \(t+1\) or later may be used. Formal definitions: `docs/RESEARCH_FORMULATION.md` §3.3.

### 4.6 Feature engineering

Initial candidate features:

- Lagged returns: 1, 2, 5, and 10 trading sessions.
- Rolling return mean and standard deviation: windows such as 5, 10, and 20 sessions.
- Volume level (for example, log-volume) and volume change, if consistently available.
- Lagged NIFTY 50 return as a market-context feature, if available at the forecast origin.
- Optional rolling volatility or range-based features, only if the calculation and timestamp are valid.

All feature windows must be backward-looking. Fit scalers and other learned preprocessing on training data only. Use a pipeline or equivalent mechanism so preprocessing is refitted consistently during retraining. Do not use future high/low/close/volume values for a forecast made before those values are known.

**Frozen feature set (v1.15, APPROVED A-48):** `core18_v1`, the 18 features of `docs/FORECASTING_MODEL_DESIGN.md` §1 as implemented in `src/budget_adaptation/features/core.py`. No calendar features and no other predictors; any change requires a separately approved feature-set version. NIFTY 50 is a market-context feature, not a prediction target, in Phase 3 (A-46).

### 4.7 Missing data and corporate actions

- Sort data by trading date and remove duplicates using a documented rule.
- Distinguish exchange holidays from missing observations.
- Do not forward-fill target returns.
- Do not create artificial trading sessions to fill gaps.
- Validate splits, bonuses, dividends, and other corporate actions according to the source's adjustment methodology.
- Never mix raw close with adjusted close without an explicit reason and documented calculation.
- Keep raw downloaded data immutable; write cleaned outputs separately.
- Record every excluded row and reason.
- (v1.9, A-31) Missing benchmark (NIFTY 50) observations are never filled, interpolated or replaced from another
  source; every forecast origin whose benchmark window is incomplete is excluded for all stocks and strategies.
- (v1.9, A-30/A-32) The trading calendar is provisional until the official NSE holiday list is checked; special
  sessions (e.g. Diwali Muhurat) are removed only when listed with a source, and this is reported as a limitation.
- (v1.9, A-29) Return cross-check tolerances are frozen: Adj Close cross-check 10⁻⁴ (ordinary days) and
  1.5·a·(|r|+a)+10⁻⁴ (dividend days); the NSE return/event-factor check uses |ln factor| ≤ 10⁻³ (A-24).

### 4.8 Synthetic financial-like streams

Synthetic streams are required for controlled evaluation. Include:

1. **No drift:** stable generating process.
2. **Abrupt drift:** a defined change at a known point.
3. **Gradual drift:** a controlled transition between regimes.
4. **Recurring drift:** a previously observed regime returns later.

The generator should create return-like series with configurable mean, volatility, dependence/autocorrelation, noise, and drift magnitude. It need not reproduce every feature of real markets; document its assumptions and limitations. Each generated stream must store its seed, parameters, drift type, transition locations, and ground-truth regime labels.

Use multiple seeds and parameter settings. Synthetic drift labels are known ground truth; real-world drift periods must not be labelled as certain unless independently justified.

---

## 5. Forecasting models and baselines

### 5.1 Required forecasting models

The confirmed intermediate model set is:

1. Linear Regression
2. Ridge Regression
3. Random Forest Regressor
4. Gradient Boosting Regressor

Use scikit-learn implementations unless Phase 0 documents a version-compatible reason to choose a close equivalent. Keep model hyperparameters configurable and record them in each run. Hyperparameter tuning must use training/validation data only and must not inspect the final test period.

**Approved configurations (v1.15, A-44):** the initial configurations of `docs/FORECASTING_MODEL_DESIGN.md` §3, each in `Pipeline([("scale", StandardScaler()), ("model", estimator)])`; training window = the most recent W = 750 labelled origins for the initial fit and every retrain; one deterministic random seed per experiment run, reused for every (re)fit; hyperparameters fixed during retraining. Phase 3 pilot model seeds: 42 for real and synthetic streams (A-53), independent of the synthetic data-generation seeds. The validation tuning grids are defined in `configs/`; the runner, its execution and the frozen selection belong to Phase 5 (v1.24, A-44 amendment). Phase 3 uses the fixed initial configurations only. Zero-return and training-window-mean reference forecasts are recorded for evaluation only and never influence a policy (A-45). Values: `configs/models.yaml`.

### 5.2 Fair model/policy comparisons

- Compare adaptation policies with the same underlying estimator, data stream, feature set, initial training period, forecast schedule, feedback delay, random seed, and budget configuration.
- Report model-family comparisons separately from adaptation-policy comparisons.
- Do not attribute a gain to the adaptation policy when the model family or data split also changed.
- Use the same evaluation protocol and metric definitions for every baseline.
- Ensure stochastic estimators use controlled random states.

### 5.3 Required adaptation baselines

1. **No retraining:** fit once on initial training data and never update.
2. **Periodic retraining:** update at a configured fixed interval, subject to the same budgets.
3. **Error-threshold retraining:** trigger from a defined rolling error statistic crossing a threshold.
4. **Drift-detector retraining:** use a justified detector such as ADWIN and/or Page-Hinkley on a numeric error/residual stream. Verify the selected River API and version. Do not apply a classification-specific detector to regression errors without a clear, justified transformation. *(v1.4: this is **one** baseline in the mandatory five-strategy core (A-18). APPROVED instantiation (A-23): ADWIN and Page–Hinkley configurations are compared on validation and the better one is selected by the documented procedure; ADWIN breaks ties. No sixth strategy.)*
5. **Proposed budget-aware policy:** custom policy defined in Phase 0 and evaluated against the above.

All baselines must respect the same update-count and runtime limits. If a baseline requests an update after the budget is exhausted, log the blocked request rather than silently exceeding the budget.

---

## 6. Delayed-feedback and evaluation protocol

### 6.1 Delayed feedback

The feedback tracker stores each prediction with:

- Asset / stream identifier
- Forecast origin date
- Target date
- Predicted return
- Model version
- Feature/configuration reference
- Expected label-availability step
- Actual return once revealed
- Prediction error once calculable

Actual values must enter the adaptation policy only when the configured feedback delay has elapsed. A delay of zero may be used as a control experiment, but delayed settings must also be tested. The delay unit should normally be trading sessions.

### 6.2 Prequential / walk-forward protocol

Use chronological test-then-train evaluation:

1. Train on the initial historical training window.
2. At each forecast origin, build features only from information available at that time.
3. Produce and log the next-session forecast.
4. Reveal the actual target only after its configured delay.
5. Update error statistics and drift detectors only when feedback is revealed.
6. Let the adaptation policy decide whether to wait, reject, or request retraining.
7. Retrain only on permitted, already-labelled historical observations.
8. Continue forward without shuffling time.

Use chronological train/validation/test partitions or a clearly documented initial-training-plus-streaming-test design. Thresholds and hyperparameters may be selected using validation data only. The final test stream must not be used to tune the policy.

**Approved partitions (D-10, A-21):** first 30 regular sessions of 2015 = feature warm-up (no forecasts); rest of
2015 → 2018-12-31 = initial training pool; 2019-01-01 → 2021-12-31 = validation stream (all hyperparameter, policy,
baseline and detector selection); 2022-01-01 → latest complete verified session = final test stream, reserved from
all selection and run once per frozen configuration. Prequential walk-forward within each stream. The same
boundaries and calendar apply to all stocks and strategies (`docs/FORECASTING_MODEL_DESIGN.md` §5).

**Forecast eligibility (v1.15, APPROVED A-51):** a forecast is made at every origin whose 18 features are all available at that origin; whether the future target will exist is never used to decide whether to forecast. A missing actual label is released as `unavailable` at its reveal time and excluded from training, error calculations and evaluation metrics, identically for every policy.

### 6.3 Required leakage controls

- No random row splitting for time-series evaluation.
- No features computed from future observations.
- No fitting preprocessing on future data.
- No use of actual targets before feedback arrival.
- No tuning on final test results.
- No using future market-index values or same-day fields unavailable at the forecast timestamp.
- Add automated tests for these rules where possible.

---

## 7. Proposed budget-aware policy

### 7.1 Required decisions

The custom policy must support three explicit outcomes:

- **WAIT:** evidence or feedback is not yet sufficient, a minimum sample requirement is not met, or a cooldown rule says to continue monitoring.
- **RETRAIN:** evidence supports adaptation, enough already-revealed labelled data is available, and the budget manager permits a candidate update.
- **REJECT:** an update request is not worthwhile or cannot be accepted under the policy (for example, the candidate fails a predefined acceptance test or the relevant budget is exhausted). Log the precise reason.

Do not use these labels interchangeably. Every decision must have a machine-readable reason code and supporting values.

### 7.2 Inputs the policy may consider

- Rolling absolute error / rolling RMSE computed only from revealed labels.
- Change in recent error relative to a historical reference window.
- Drift-detector signals computed only from revealed feedback.
- Number of newly available labelled observations.
- Feedback delay and label backlog.
- Minimum training sample requirement.
- Time since last successful update / cooldown state.
- Remaining update allowance.
- Remaining cumulative retraining-time allowance.
- Measured historical fit times or a documented estimate of candidate fit cost.
- Candidate-model acceptance evidence evaluated on a historical validation window that is already labelled at decision time.

### 7.3 Policy design requirement

Phase 0 must specify the first transparent, deterministic version of the policy, including:

- Mathematical or pseudocode definition of every signal.
- Error-window definitions and thresholds.
- Drift-signal combination logic.
- Minimum feedback/sample rule.
- Cooldown rule.
- Budget admission rule.
- Candidate acceptance/rejection rule, if used.
- Priority when signals conflict.
- Reason codes and logging schema.

Keep the first version interpretable. Avoid adding many arbitrary weighted factors or tuning dozens of thresholds. Use validation data or controlled synthetic experiments to choose parameters. Conduct ablation/sensitivity tests to understand which components matter.

### 7.4 Research integrity

Describe the method as a proposed custom policy until it is fully implemented and evaluated. Do not claim theoretical optimality, guaranteed savings, novelty, or superiority without formal proof or experimental evidence.

---

## 8. Budget manager and resource measurement

### 8.1 Required constraints

Each experiment must support both:

1. **Maximum model-update count** — a configurable cap on successfully deployed model replacements.
2. **Cumulative retraining-time budget** — a configurable cap in seconds, measured from actual wall-clock retraining time.

### 8.2 Measurement and accounting

- Use a monotonic high-resolution clock (for example, `time.perf_counter`) for duration measurement.
- Record each candidate fit's start/end time and elapsed time.
- Track attempted fits, successful fits, deployed updates, rejected candidates, failed fits, and blocked requests separately.
- A fit that runs but is rejected or fails still consumed compute and must count toward cumulative measured fit time.
- Only successful model replacements count toward the deployed-update count; also report attempted-fit count so this distinction is visible.
- Define the primary measured interval (fit operation) and separately record end-to-end update overhead where practical.
- Record hardware/software environment, package versions, thread settings, and relevant estimator parameters because wall-clock timings are hardware-dependent.

### 8.3 Enforcement requirement

The runtime limit must not be merely a number checked after all work is complete. Before an update, the manager must check remaining time and use a documented admission-control / timeout strategy. If a strict upper bound cannot be guaranteed for the selected training process, explicitly document the limitation, quantify any overshoot, and do not describe the limit as perfectly hard-enforced. A candidate must not be deployed after the runtime budget is exceeded.

### 8.4 Budget profiles

Provide configurable **strict**, **moderate**, and **relaxed** profiles. Exact values are **PHASE 0 APPROVAL REQUIRED** and must be calibrated from pilot fit-time measurements, machine capacity, dataset size, and experiment duration. Do not invent arbitrary seconds or update limits. Also allow explicit custom values.

The scope of a budget (per asset/model stream versus shared across the full multi-asset experiment) is **PHASE 0 APPROVAL REQUIRED**. Claude must recommend a simple, unambiguous default and show how aggregate consumption across the 10 stocks will be reported.

**Budget scope (v1.15, APPROVED A-43):** per-stream budgets. Each run has its own budget state; consumption is reported in aggregate across streams (`docs/BUDGET_MANAGER_DESIGN.md` §3). Phase 3 uses only the permissive profile (no limits, A-04); the strict/moderate/relaxed values (D-06) remain pending for Phase 4.

### 8.5 Budget compliance outputs

Every experiment must report:

- Configured update cap and runtime cap
- Deployed update count
- Attempted / completed / failed / rejected fit counts
- Cumulative measured fit time
- Remaining budget over time
- Blocked update requests
- Whether each constraint was respected
- Any runtime overshoot and its cause

---

## 9. Metrics and reporting

### 9.1 Primary forecasting metrics

- Mean Absolute Error (MAE)
- Root Mean Squared Error (RMSE)

Compute these over the same forecast timestamps for fair comparisons. Also report per-asset results and aggregate summaries. Explain how missing predictions or delayed labels are handled.

**Phase 3 metrics (v1.24, APPROVED A-100):** MAE and RMSE, also relative to the zero and the training-window-mean reference forecasts; update and deployment counts; fit times and compute measurements; missing-label counts. Rules for scoring, aggregation and zero denominators: `docs/EXPERIMENTAL_PROTOCOL.md` §3.1.

### 9.2 Required resource and adaptation metrics

- Number of deployed model updates
- Number of attempted retraining operations
- Cumulative measured retraining time
- Runtime budget compliance
- Update-count budget compliance
- Adaptation delay after known synthetic drift
- Rolling error trajectory before and after updates
- Number of blocked / rejected updates
- Monitoring / policy overhead, measured separately where practical

### 9.3 Optional secondary metrics

Directional accuracy or sign accuracy may be reported as a secondary descriptive metric, with a clear definition. It must not replace MAE/RMSE and must not be interpreted as trading profitability. Additional financial metrics are optional and out of scope unless approved.

### 9.4 Statistical and sensitivity analysis

- Run multiple seeds for synthetic experiments.
- Use paired configurations/seeds across policies where feasible.
- Report means and dispersion (standard deviation or confidence intervals) rather than only a best run.
- Use suitable paired statistical tests only when assumptions and sample size justify them; state limitations.
- Vary feedback delays, drift severity/type, update-count caps, runtime caps, and policy thresholds.
- Include ablations for the major custom-policy components.
- Preserve all run-level data so aggregated tables can be regenerated.

---

## 10. Technical architecture and technology

### 10.1 Confirmed / proposal-aligned stack

- Language: Python
- Data processing: Pandas, NumPy
- Machine learning: scikit-learn
- Drift detection: River (version and APIs verified during Phase 0)
- Visualization: Matplotlib (and optionally Plotly for dashboard interactivity)
- Research notebooks: Jupyter
- Dashboard: Streamlit
- Testing: pytest
- Version control: Git and GitHub

Additional dependencies require a documented reason. Prefer open-source, free-to-use components. Do not make paid APIs or cloud services a mandatory dependency.

### 10.2 Architecture principles

- Research engine first; dashboard last.
- Modular backend package with clear separation of ingestion, validation, feature engineering, forecasting, feedback tracking, drift detection, adaptation policy, budget management, evaluation, persistence, and experiment orchestration.
- Notebooks are for exploration and presentation; reusable logic belongs in importable Python modules.
- (APPROVED, A-15–A-17) Dashboard is a read-only consumer of engine outputs: it loads saved run files and engine-computed aggregates through the engine's read-only Python results reader (no HTTP), and only filters, selects and plots them. It must not re-implement or re-run forecasting, adaptation, budget or metric logic (A-07; §10.4).
- The research engine must run, be tested and be validated without the dashboard or its dependencies installed.
- Every experiment must be configurable and reproducible from a saved configuration.
- Raw data, processed data, model artefacts, experiment logs, and generated reports must be kept in separate locations.

No HTTP/REST API server, database server, authentication layer or cloud service is part of the project (A-07). The modular Python package, its command-line entry points and configuration files form the "backend" and experiment-management layer.

### 10.3 Suggested repository structure

Claude may refine names during Phase 0, but preserve these architectural boundaries:

```text
budget-aware-model-adaptation/
├── README.md
├── PROJECT_SPECIFICATION.md
├── pyproject.toml                 # or requirements / lock file
├── .gitignore
├── configs/
│   ├── defaults.yaml
│   ├── data.yaml
│   ├── models.yaml
│   ├── policies.yaml
│   └── budgets.yaml
├── data/
│   ├── raw/                       # never edit in place
│   ├── processed/
│   ├── synthetic/
│   └── README.md
├── src/
│   └── budget_adaptation/
│       ├── data/
│       ├── features/
│       ├── models/
│       ├── feedback/
│       ├── drift/
│       ├── policies/
│       ├── budget/
│       ├── evaluation/
│       ├── experiments/
│       ├── persistence/
│       └── utils/
├── dashboard/
│   └── app.py
├── notebooks/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── leakage/
├── artifacts/
│   ├── models/
│   ├── figures/
│   └── reports/
├── results/                       # immutable run outputs
├── docs/
│   ├── DECISION_LOG.md
│   ├── PHASE_STATUS.md
│   ├── DATA_CARD.md
│   ├── EXPERIMENT_PROTOCOL.md
│   ├── ALGORITHM.md
│   ├── TESTING.md
│   └── CHANGELOG.md
└── scripts/
```

Do not create empty directories without purpose. Keep generated data and large artefacts out of Git unless their size and usage justify versioning.

**Implemented in Phase 1 (v1.6; registry schema v2 in v1.7):** `configs/` (data.yaml, corporate_actions.csv, calendar/), `src/budget_adaptation/`
(`data/`, `features/`, `utils/`), `tests/` (`unit/`, `integration/`, `leakage/`, `fixtures/`), `scripts/`
(phase1_run.ps1/.sh), `requirements/lock-py312-win_amd64.txt`, `data/` (git-ignored except `data/manifests/`).
Schemas: `docs/DATA_SCHEMA.md`; commands: `docs/DATA_ACQUISITION.md`.

**Implemented in Phase 2 (v1.12):** `configs/synthetic_drift.yaml`; `src/budget_adaptation/synthetic/` (generator,
calibration, drift schedules, `core18_v1` adapter, `bama-synth` CLI) and `src/budget_adaptation/feedback/` (delayed-
feedback tracker); `.gitattributes`; `data/synthetic/` (git-ignored). Schemas: `docs/DATA_SCHEMA.md` §6–§7.

**Repository location (CONFIRMED, A-03; RESOLVED V-07, C-01):** the active working tree is `%USERPROFILE%\projects\budget-aware-model-adaptation\` (outside OneDrive; verified 2026-12-18 17:19 IST by the user and re-checked read-only by Claude: branch `phase-0-design`, HEAD `611a2f6`, clean working tree, up to date with `origin/phase-0-design`, `git fsck --full` passed (190 objects). `origin` = the backup bundle in OneDrive `Desktop\Major\backups` (backups only); `main` is kept as `origin/main`). Phase 0 additionally creates `phase0_feasibility/` (isolated feasibility work, A-01), `docs/proposal/` and `docs/archive/`. The proposed refined layout is in `docs/SOFTWARE_ARCHITECTURE.md` §8.

### 10.4 Engine–dashboard output contract (CONFIRMED principle, A-07; file details proposed)

The engine writes everything the dashboard shows; the dashboard computes nothing research-relevant. Detailed schema: `docs/EXPERIMENTAL_PROTOCOL.md` §8 and `docs/SOFTWARE_ARCHITECTURE.md` §11.

| Dashboard view (Phase 7) | Engine output it reads |
|---|---|
| Actual vs predicted returns | `results/<run_id>/predictions.parquet` |
| Forecasting-model comparisons | `results/aggregates/<experiment_id>/model_comparison.csv` |
| MAE and RMSE | `results/<run_id>/metrics.json`; aggregate tables |
| Concept drift events | synthetic ground truth (`ground_truth_ref.json` + generator files); detected alarms and triggers in `results/<run_id>/events.parquet` (real data: detected events only, never labelled as ground truth) |
| Retraining decisions (RETRAIN / WAIT / REJECT) | `results/<run_id>/decisions.parquet` |
| Retraining history | `results/<run_id>/models.parquet`, `events.parquet` |
| Update-count and cumulative retraining-time budget consumption | `results/<run_id>/budget_events.parquet` |
| Comparison of all adaptation strategies | `results/aggregates/<experiment_id>/policy_comparison.csv`, `statistical_tests.csv` |
| Synthetic vs real-world results | aggregate tables keyed by `data_kind` |
| Run selection | `results/index.csv` (file-based run registry; no database) |

The engine also generates the corresponding static figures (`artifacts/figures/`) so that all results can be reviewed and reported without the dashboard.

---

## 11. Experiment management and reproducibility

Every experiment run must have a unique ID and save:

- Run ID and timestamp
- Git commit hash (if available)
- Configuration snapshot
- Dataset/source/version identifiers and date coverage
- Asset / synthetic stream ID
- Random seed
- Feature and model configuration
- Adaptation policy and thresholds
- Feedback delay
- Budget profile and exact budget values
- Environment metadata and package versions
- Per-step predictions and revealed targets
- Error and drift signals
- Adaptation decisions with reason codes
- Fit timings and budget-accounting events
- Final metrics and paths to generated figures

Results must be append-only or immutable by run ID. Rerunning an experiment must create a new run, not silently overwrite prior output. Export machine-readable CSV/JSON summaries so all report tables and charts can be regenerated.

**Formats and reproducibility (v1.15, APPROVED A-47, A-49):** Parquet for structured run tables, JSON for manifests, configurations and metrics, CSV for indexes and aggregate exports; the byte-determinism test of the Parquet writer passed on Windows and Linux, so the CSV fallback is not used; run tables use Parquet with Zstandard level 3 (v1.24, A-98). Files of a run: `docs/DATA_SCHEMA.md` §9.13 (A-99). Deterministic run outputs are byte-identical on the same platform for equivalent inputs and environment; across platforms, discrete outcomes must match exactly and numbers agree within the A-40 tolerances. Timestamps, run IDs, environment-specific provenance and measured timings are recorded but excluded from byte-identity checks. Unexplained differences are reported, never concealed or tuned away.

---

## 12. Testing and quality requirements

### 12.1 Required test categories

- Unit tests for return calculations and feature windows.
- Unit tests for chronological splits and date alignment.
- Unit tests for delayed-feedback arrival timing.
- Tests proving labels are unavailable before their reveal time.
- Tests for drift-generator change points and deterministic seeds.
- Unit tests for each adaptation decision and reason code.
- Budget-manager tests for update-count and runtime limits.
- Tests proving failed/rejected fits still contribute to measured compute time.
- Integration tests for end-to-end synthetic streams.
- Regression tests for saved experiment schemas.
- Leakage tests for target/feature timestamp alignment.

### 12.2 Code quality

- Type hints for public APIs where practical.
- Clear docstrings for research-critical functions.
- Structured logging; avoid relying only on print statements.
- Centralized configuration and validated parameters.
- Explicit random-state handling.
- Useful error messages and graceful failure handling.
- Formatting/linting may be added if lightweight and documented.

### 12.3 Completion standard

A phase is complete only when its acceptance criteria pass, tests are run and results recorded, documentation is updated, generated artefacts are identified, and a phase report is delivered. Claude must then stop and wait for the user's approval.

---

## 13. Phase plan and acceptance gates

### Phase 0 — Research design, feasibility, and architecture — **COMPLETED (milestone, 2026-12-18)**

**Purpose:** Convert the proposal and this specification into an implementation-ready, evidence-backed plan before building the research engine.

**Tasks:**
- Review the original zeroth-review proposal and this SSOT.
- Conduct a focused literature and technical review of delayed feedback, concept drift, financial time series, stream evaluation, and resource-aware retraining.
- Verify feasible data sources and terms; propose the 10-stock diversified universe and NIFTY 50 source.
- Recommend historical coverage based on actual availability.
- Finalize the return definition, feature timing, split/evaluation protocol, model configurations, drift detectors, and delayed-feedback settings.
- Formalize the custom policy with pseudocode/equations and reason codes.
- Specify budget scope, profiles, and runtime enforcement mechanics.
- Finalize architecture, dependencies, repository structure, experiment schema, test plan, and phase-wise milestones.
- Present open decisions for user approval.

**Deliverables:** `PROJECT_SPECIFICATION.md` (updated only for approved choices), `docs/DECISION_LOG.md`, `docs/EXPERIMENT_PROTOCOL.md`, `docs/ALGORITHM.md`, `docs/DATA_CARD.md` draft, architecture diagram, dependency plan, and Phase 0 report.

**Acceptance gate:** No major research/implementation ambiguity remains hidden. The proposed stock list, source, date range, budget semantics, policy definition, and architecture are presented with evidence and await user approval where required. No major model or experiment implementation begins before approval.

**Approved Phase 0 clarification (A-01):** small, temporary feasibility experiments for D-01 (data-source accessibility), D-03 (coverage/quality) and D-06 (pilot fit times) are permitted, stored in `phase0_feasibility/`, separate from the research engine, and not reported as experimental results.

### Phase 1 — Financial data acquisition and preprocessing (including environment setup) — **COMPLETED (signed off 19 Dec 2026, A-33)**

**Status (v1.10): COMPLETED — signed off by the user on 19 December 2026, 19:29 IST (A-33).** Final build of
record `build-20261219T135331Z-b39f2445` (pipeline 1.1.2, commit `08d5a3f`, Windows 11, Python 3.12.10; 141 tests:
139 passed, 2 skipped, 0 failed); NSE report of record `20261219T132236Z`; 2,944 regular sessions; 29,440
stock-return records (270 VERIFIED on sampled NSE dates, 29,126 UNVERIFIED, 44 missing); 2,944 NIFTY return records
(13 VERIFIED); 27,587 usable forecast origins.

**Accepted data-quality limitations (A-33; to be disclosed in every report and the paper):** Yahoo Finance is the
primary unofficial source; 29,126 stock returns are UNVERIFIED against NSE; six NIFTY observations are missing and
1,049 forecast origins excluded; all 12 corporate-action event-day returns are excluded; all 152 dividend days are
UNVERIFIED (amounts not checked against NSE); the trading calendar is provisional pending the official NSE holiday
list; RELIANCE, BHARTIARTL and TATASTEEL show documented historical price-basis differences (diagnostic); the fixed
10-stock universe has survivorship and selection bias. **Evidence backlog** (DECISION_LOG §5B): U-01, U-02a–c, U-03,
U-06; no corporate-action event may become VERIFIED without the original official documents. See
`docs/PHASE_1_DECISION_AND_ACCEPTANCE_REPORT.md`.


**Tasks:** Create a reproducible Python environment; implement data-source adapters; download/import approved data; validate symbols, dates, fields and corporate actions; preserve raw files; clean and align data; calculate next-day log returns; build leakage-safe lagged/rolling features; create chronological partitions; save a data manifest and data card.

**Deliverables:** Working ingestion scripts, raw/processed data conventions, validated sample datasets, data-quality report, feature pipeline, baseline chronological split, tests, and Phase 1 report.

**Acceptance gate:** All 10 approved stocks and benchmark handling are documented; data coverage/missingness is measured; return calculations are independently tested; feature timestamps are valid; no future information enters features; pipeline is reproducible from documented instructions. (v1.3) Additionally: data restricted to the approved universe and range (A-10, A-12); records labelled verified or unverified against the user-run NSE validation without creating hybrid records (A-11); the approved D-04 methodology implemented, with the point-in-time adjustment leakage test passing.

### Phase 2 — Synthetic drift simulation and delayed feedback — **COMPLETED (signed off 20 Dec 2026, A-41)**

**Status (v1.15): COMPLETED — signed off by the user on 20 December 2026 (A-41).** Merged into `main` by PR #1: merge commit `b59dedd18c4d59baf4e69b242e9ec5ed39675831` (parents `5db419d` and the branch tip `40751c916b6fa597e4716eb3f5581257e253dc50`; tree `7d53456df1450816e3581e07186c912ca164f638`, identical to the branch tip). Tests: Windows 236 passed, 2 skipped, 0 failed (clean working tree); Linux 236 passed, 2 skipped, 0 failed; the skipped tests are the live-network tests. Decisions A-34, A-36–A-40. Report: `docs/PHASE_2_IMPLEMENTATION_REPORT.md` (§17 completion record).

**Tasks:** Implement seeded synthetic financial-like generators for no, abrupt, gradual, and recurring drift; persist ground-truth regimes; implement prediction/label queue with configurable trading-session delay; write tests for label visibility, ordering, and delay semantics.

**Deliverables:** Generator module and configurations, example streams/plots, feedback tracker, tests, and Phase 2 report.

**Acceptance gate:** Same seed/config generates the same stream; drift locations and regimes are known and verifiable; labels are not accessible before reveal; zero-delay and positive-delay behaviours are tested; no real-world drift is falsely assigned exact ground truth.

### Phase 3 — Forecasting models and adaptation baselines — **COMPLETED (signed off 1 Jan 2027, A-103)**

**Status (v1.25): COMPLETED — signed off by the user on 1 January 2027 (A-103).** Accepted HEAD `0470d6c22e5596837f213232f48957596059906a`. Windows: 2,612 passed, 3 skipped, 0 failed; 39 of 39 deliberate breaks caught. Pilot: 720 of 720 runs completed; 80 of 80 repeats identical. Report, gate evidence and limitations: `docs/PHASE_3_IMPLEMENTATION_REPORT.md`. The budget manager is permissive; hard enforcement is Phase 4 work and is not delivered.

**Earlier status (v1.15):** authorized 20 December 2026 (A-42); entry decisions A-43–A-52 approved; work on branch `phase-3-forecasting-baselines` from `b59dedd`. Pilots use validation data only (A-50); BAAP-v1 and hard budget enforcement stay in Phase 4.

**Close-out plan (v1.24, A-97–A-102):** M3a–M3h are accepted (M3g reference forecasts: 29 Dec 2026, `docs/PHASE_3_M3G_ACCEPTANCE_REPORT.md`; M3h run storage: 30 Dec 2026, `docs/PHASE_3_M3H_ACCEPTANCE_REPORT.md`). Open, in this order: M3i metrics, M3j validation pilot (720 runs), M3k Phase 3 report and close-out. "Model registry/factory" is delivered as the factory in `models/forecaster.py` (`FAMILIES`, `make_pipeline`). The tuning-grid runner is no longer part of Phase 3 (A-44 amendment).

**Close-out (1 Jan 2027; no decision changed; version 1.24 at that point):** M3i metrics, M3j pilot (720 of 720 runs completed, 80 of 80 repeats identical) and M3k report are done; gate evidence in `docs/PHASE_3_IMPLEMENTATION_REPORT.md` §3.

**Tasks:** Implement Linear Regression, Ridge, Random Forest, and Gradient Boosting pipelines; establish initial training; implement no-retraining, periodic, error-threshold, and detector-based baselines; evaluate with test-then-train chronological logic; log predictions and decisions.

**Deliverables:** Model registry/factory, baseline policy implementations, baseline experiment configs, prediction/event logs, initial comparison results, tests, and Phase 3 report.

**Acceptance gate:** All four models run on approved data and synthetic streams; all baselines use the same forecasting timestamps and fair comparison controls; every baseline respects budget-manager interface (even if initial limits are generous); results are reproducible; no test-set tuning occurs.

**Sequencing (CONFIRMED, A-04 / ADR-004):** Phase 3 introduces the minimal budget-manager interface (protocol) and may use a permissive test implementation, so that all baselines integrate with the interface before complete enforcement exists. The interface is not postponed to Phase 4.

### Phase 4 — Custom BAAP-v1 algorithm and budget enforcement

**Tasks:** Implement the approved transparent policy; implement WAIT/RETRAIN/REJECT states and reason codes; implement update-count and cumulative fit-time accounting; configure strict/moderate/relaxed/custom budgets; add admission control and runtime-overrun handling; log candidate acceptance/rejection.

**Deliverables:** Policy module, budget manager, state/decision logs, policy unit and integration tests, pilot results, updated algorithm documentation, and Phase 4 report.

**Acceptance gate:** Both limits are checked; successful deployments never exceed the configured update cap; attempted/failed/rejected fit time is accounted for; runtime enforcement limitations are documented honestly; each decision has a reason; budget-exhaustion behaviour is tested; no candidate is deployed after budget exhaustion.

**Sequencing (CONFIRMED, A-04 / ADR-004):** Phase 4 implements the actual update-count and cumulative-runtime enforcement behind the interface introduced in Phase 3.

### Phase 5 — Experiments, comparison and evaluation

**Dated note, 2027-01-02 (A-119; the text below is unchanged):** Version 1 delivers this phase under a documented reduced scope. Not completed: tuning grids and frozen settings, the reserved final test, and the full set of ablations, delays and scenarios. See `docs/VERSION_1_PLAN.md` §2.

**Tasks:** Implement and run the validation tuning grids and freeze the selected configurations before any test run (v1.24, A-44 amendment); run matched experiments over real and synthetic datasets; evaluate across all 10 stocks and NIFTY benchmark where available; repeat synthetic experiments across seeds; vary feedback delay, drift type/severity, update/time budgets and policy parameters; perform ablations; generate metrics, statistical summaries and plots.

**Deliverables:** Reproducible experiment configs, immutable run outputs (incl. `events.parquet`), file-based run index, engine-computed aggregate tables (model and policy comparisons, synthetic vs real, statistical tests), engine-generated static figures, sensitivity/ablation analysis, and Phase 5 report. These outputs must satisfy the §10.4 contract so that Phase 7 needs no new computation.

**Acceptance gate:** Every reported metric is regenerable from saved run outputs; all methods are compared under documented matched conditions; failures and missing runs are disclosed; results distinguish synthetic ground truth from real-market observations; no unsupported superiority claims appear.

### Phase 6 — Research engine integration, validation and reproducibility audit

**Dated note, 2027-01-02 (A-119; the text below is unchanged):** Version 1 carries out this phase for the state of Version 1. It must be repeated for Version 2.

**Tasks:** Consolidate reusable APIs; validate configuration and experiment registry; test end-to-end runs; verify clean-environment setup; check result persistence and export; profile runtime and monitoring overhead; perform reproducibility audit; freeze a research-engine release candidate.

**Deliverables:** Integrated research engine, stable CLI/scripts, validated experiment store, documentation, test report, reproducibility checklist, and Phase 6 report.

**Acceptance gate:** A new user can set up the project and reproduce a documented representative experiment; all critical tests pass; configuration, outputs, logs, and artefacts are linked; no dashboard dependency is required to run research experiments (verified by running the engine and its tests in an environment without Streamlit installed); the §10.4 output contract is validated by schema tests.

### Phase 7 — Streamlit dashboard and final research documentation

**Dated note, 2027-01-02 (A-119; the text below is unchanged):** Version 1 delivers dashboard, technical report, presentation and demonstration guide. The complete research paper is not delivered and stays open.

**Tasks:** Build a lightweight, local, read-only Streamlit dashboard over engine outputs (§10.4) with these views: actual vs predicted returns; forecasting-model comparisons; MAE and RMSE; concept drift events (synthetic ground truth vs detected alarms); retraining decisions (RETRAIN/WAIT/REJECT with reason codes); retraining history; update-count budget consumption; cumulative retraining-time budget consumption; comparison of all adaptation strategies; synthetic vs real-world results; plus run selection, filters and export of displayed tables. Prepare the final technical report, paper draft, presentation and demonstration. **Approved boundaries (A-15–A-17):** experiments are launched exclusively through command-line scripts or commands. The dashboard must not launch experiments, retrain models or execute experiment configurations. It may select, filter, sort and compare persisted runs. It reads outputs through a read-only Python loader that reuses the engine's tested data structures and schemas without mutable access, and never uses network requests, REST APIs or a separate backend. It prefers Streamlit's built-in charts and engine-generated visualisations, using Plotly only where an interactive view genuinely requires it.

**Deliverables:** Dashboard, exportable experiment reports, final report, research paper draft, presentation, demo instructions, and final handover.

**Acceptance gate:** Dashboard values match engine outputs exactly (automated consistency test); it does not recompute research logic; it runs locally with no authentication, API server, database or cloud service; users can inspect and export run data; all claims are traceable to experiment IDs; real-data drift is never presented as ground truth; limitations and threats to validity are stated; project runs from documented setup instructions.

---

## 14. Required project documentation files

Claude must maintain these throughout development:

- `PROJECT_SPECIFICATION.md` — this authoritative specification.
- `docs/DECISION_LOG.md` — approved and pending decisions.
- `docs/PHASE_STATUS.md` — current phase, completed tasks, blockers, next gate.
- `docs/CHANGELOG.md` — meaningful code/schema/research changes.
- `docs/DATA_CARD.md` — source, coverage, fields, transformations, limitations.
- `docs/EXPERIMENT_PROTOCOL.md` — splits, feedback timing, metrics, comparison rules.
- `docs/ALGORITHM.md` — policy design, equations, pseudocode, thresholds, reason codes.
- `docs/TESTING.md` — test commands, coverage, known limitations.
- `README.md` — setup, usage, reproducibility, repository overview.

At the end of every phase, provide a concise phase report containing: objective, work completed, files changed, commands run, test results, experiment results (only if actually run), known issues, decisions needed, acceptance-gate status, and exact next step. Then stop.

---

## 15. Open decisions register at the start of Phase 0

The following are intentionally unresolved and must not be guessed:

| ID | Decision | Required Phase 0 output |
|---|---|---|
| D-01 | Exact 10 NSE stocks and symbols | Diversified candidate table and user approval |
| D-02 | Data provider / access method | Source comparison, terms and recommendation |
| D-03 | Historical date range | Common-coverage analysis and recommendation |
| D-04 | Corporate-action adjustment source/method | Field-level documented rule |
| D-05 | Per-asset versus experiment-global budget scope | Recommended semantics and examples |
| D-06 | Strict/moderate/relaxed numerical limits | Pilot-calibrated proposal and user approval |
| D-07 | Runtime hard-stop/admission-control mechanism | Tested or technically justified design |
| D-08 | Exact delayed-feedback settings | Recommended trading-session delays and rationale |
| D-09 | Exact policy thresholds and acceptance rule | Transparent equations/pseudocode and validation plan |
| D-10 | Exact chronological train/validation/test scheme | Proposed dates/windows and leakage rationale |
| D-11 | Model hyperparameter defaults | Configurable, reproducible initial settings |
| D-12 | Final title | Retain proposal title or approve working-title change |

Claude should batch these decisions into a Phase 0 decision document, explain trade-offs, and ask the user to approve the decisions together where possible. Do not interrupt the user for minor choices that can safely be deferred.

**Status (v1.12):** D-01, D-02, D-03, D-04, D-10 and D-08 **APPROVED** (A-10–A-12, A-20, A-21, A-37). D-05, D-06, D-07, D-09, D-11 and D-12 remain **PENDING** until their phases. See `docs/DECISION_LOG.md` §2, §4, §5 and §7.

**Status (v1.26):** D-05, D-06, D-07, D-09 and D-11 are **APPROVED** too (A-43, A-44, A-106–A-109); D-12 remains PENDING.

**Status after final Phase 0 decisions (v1.3, historical):** D-01, D-02 and D-03 APPROVED; others pending at that time.

**Status after Phase 0 (v1.1, historical):** proposals for every item D-01 to D-12 are documented with evidence in `docs/DECISION_LOG.md` §C (and the referenced design documents). All remain **PHASE 0 APPROVAL REQUIRED** until the user approves them; this specification will be updated only for approved choices. Additional proposals P-13 to P-26 are listed in `docs/DECISION_LOG.md` §D.

---

## 16. Final definition of success

The project is successful when it delivers a reproducible implementation and a fair experimental answer to the research questions—not merely when it produces a dashboard or a low error score.

A successful result may show that the proposed policy helps, helps only under certain drift/budget conditions, performs similarly to a baseline, or does not improve the trade-off. All outcomes are acceptable research findings when measured and reported honestly.

The final project must make it possible to trace every reported result back to its dataset, configuration, random seed, policy decisions, runtime measurements, and experiment run ID.
