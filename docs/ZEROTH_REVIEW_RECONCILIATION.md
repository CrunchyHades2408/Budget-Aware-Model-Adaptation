# Zeroth-Review Proposal ↔ Specification Reconciliation (Phase 0, Workstream A)

**Inputs:** `docs/proposal/ZEROTH_REVIEW_PROPOSAL.pdf` (7 pages; page 1 is blank in the supplied PDF; SHA-256
`0504ea69…acea`) and `PROJECT_SPECIFICATION.md` v1.0 (SHA-256 `914dec35…32f0`).
**Rule applied:** the proposal is the original research foundation; the specification is the implementation
authority. Differences are recorded here, not silently resolved. Items needing a decision are marked **⚑** and
listed in DECISION_LOG.md.

---

## 1. Extract of the proposal

| Element | Proposal content (paraphrased) |
|---|---|
| Title | *Budget-Aware Model Adaptation for Time-Series Forecasting* |
| Research problem | Forecasting models degrade under concept drift. Continuous retraining is computationally expensive, and late adaptation leaves errors high. The question is *when* to adapt and whether an update is *worth its cost*. |
| Motivation | Balance accuracy against computational efficiency. Measure retraining cost rather than assume it. |
| Research gap | Detector signals do not decide whether to update under limited resources. There is a need to combine delayed numeric feedback, time-series forecasting, a maximum update count and a cumulative measured retraining-time limit in one policy. |
| Objectives | (1) reproducible one-step-ahead pipeline with lagged features and a **lightweight regression model**; (2) chronological streams with abrupt, gradual, recurring and absent drift, without leakage; (3) delayed-feedback tracker and retrain/wait/reject policy; (4) enforce both a maximum number of updates and a cumulative measured retraining-time budget; (5) compare with no-retraining, periodic, error-threshold and drift-detection baselines using MAE, RMSE, update count, runtime and budget compliance |
| Literature survey | 10 references: Gama 2014; Bifet & Gavaldà 2007; Joulani 2013; Lu 2019; Webb 2016; Gama 2004; Hulten 2001; Bifet 2010 (MOA); "Read et al. 2012"; Gomes 2017 |
| Methodology | 8 components: data stream (real or synthetic; stable/abrupt/gradual/recurring); feature preparation (lagged **and time-based** features; normalisation or missing-value handling); forecasting model (linear, ridge, tree-based examples); delayed-feedback tracker; adaptation policy; budget manager; model retraining with measured runtime; evaluation and logging |
| Technology | Python, Pandas, NumPy, scikit-learn, River, Matplotlib, Jupyter, Git/GitHub; datasets as **CSV** |
| Evaluation metrics | MAE, RMSE, number of updates, cumulative retraining time, budget compliance, drift/adaptation analysis; expected outcome also lists adaptation delay and monitoring overhead |
| Work plan | 4 phases: (1) environment and baseline; (2) feedback and drift simulation; (3) adaptation and budget enforcement; (4) evaluation and writing. No dates |
| Expected outcome | Working Python prototype; reproducible pipeline with logs, plots and tests; technical report; comparative evidence |
| Limitations / future scope | Multivariate and multi-step forecasting, recurring-context reuse, alternative regressors, online hyperparameter selection, broader real-world streams; CPU-based prototype |
| SDG | Indirect alignment with SDG 9 (explicitly *not* a measured impact) |

## 2. What remains unchanged

* Core question: when to adapt, and whether the update is worth the compute (spec §2.1–2.5).
* One-step-ahead, chronological, leakage-free forecasting.
* A delayed-feedback tracker with a configurable delay.
* Three decisions: retrain, wait, reject.
* **Both** budgets: maximum update count and cumulative *measured* retraining time.
* Baselines: no-retraining, periodic, error-threshold, drift-detector.
* Primary metrics: MAE, RMSE, update count, runtime, budget compliance. Secondary: adaptation delay, monitoring
  overhead.
* Accuracy and cost reported separately. Savings measured, not assumed.
* Synthetic drift types: absent, abrupt, gradual, recurring.
* Technology core: Python, Pandas, NumPy, scikit-learn, River, Matplotlib, Jupyter, Git.

## 3. What has been expanded

| Area | Proposal | Specification / Phase 0 design |
|---|---|---|
| Real-world data | "real-world time-series datasets" (unspecified) | 10 sector-diversified NSE stocks plus NIFTY 50 (spec §1.3, §4) |
| Models | "a lightweight regression model" | Four families: Linear, Ridge, Random Forest, Gradient Boosting (spec §5.1) |
| Budgets | Two constraints | Two constraints **plus** strict/moderate/relaxed profiles, budget scope, hard-stop mechanism (spec §8) |
| Evaluation | Comparisons with baselines | Repeated seeds, paired tests, sensitivity, ablations (spec §9.4) |
| Deliverable | Prototype + report | Research platform: engine, experiment management, Streamlit dashboard, exports (spec §1.3, §10) |
| Process | 4 phases | 8 phases (0–7) with acceptance gates (spec §13) |
| Quality | Unit/integration tests | Required test categories incl. leakage tests and schema regression tests (spec §12) |

## 4. What has been modified

| Area | Proposal | Specification | Note |
|---|---|---|---|
| Domain | Generic time series | Financial returns, Indian equities (NSE) | Confirmed by user |
| Target | Generic next value | Next-trading-day **log return** from adjusted close (spec §4.5) | Confirmed |
| Features | Lagged **and time-based** features | Lagged returns, rolling statistics, volume, market index (spec §4.6). No calendar or time-based features proposed (FORECASTING_MODEL_DESIGN §1) | **⚑ I-4** |
| Missing values | "normalisation or missing-value handling" | No forward-fill of targets, no artificial sessions; rows with undefined features or targets excluded (spec §4.7) | Stricter; consistent with the proposal's leakage aim |
| Data format | CSV | Raw downloads kept as received (CSV/JSON); processed data and results in Parquet + JSON (proposed) | Minor; **⚑ I-9** |
| Title | *Budget-Aware Model Adaptation for Time-Series Forecasting* | Working title adds "Financial … in the Indian Equity Market" (spec §1.1) | **⚑ D-12** |

## 5. What has been removed or deferred

Nothing in the proposal's objectives was removed. Items deferred, consistent with the proposal's own "future scope":
multivariate and multi-step forecasting, recurring-context reuse, alternative regressors beyond the four families,
online hyperparameter selection. The SDG 9 statement is not in the specification. It should be **kept** in the final
report as written (indirect alignment only); it does not affect implementation.

## 6. Newly introduced research objectives (not in the proposal)

1. Sector diversification and survivorship-bias handling for the stock universe.
2. Corporate-action-aware adjusted-price targets and data-quality validation (spec §4.7; DATASET_FEASIBILITY).
3. Hard runtime enforcement with a measured overshoot (BUDGET_MANAGER_DESIGN §6).
4. Explicit separation of volatility drift from concept drift (SYNTHETIC_DRIFT_DESIGN; hypothesis H4). This is a
   Phase 0 design addition, motivated by return stylised facts.
5. Statistical testing, ablations and pre-registered tuning (EXPERIMENTAL_PROTOCOL §6–7).
6. Experiment registry, immutable run outputs and dashboard (spec §10–11).

## 7. Inconsistencies and items requiring approval

| ID | Issue | Evidence | Proposed resolution | Status |
|---|---|---|---|---|
| I-1 | Title differs | §4 | Keep the proposal title as the official title until the supervisor approves a change. Use the working title internally (D-12) | **⚑ awaiting approval** |
| I-2 | Phase structure: 4 (proposal) vs 8 (spec) | §3 | Mapping: proposal P1 → spec P1 (+ no-retraining baseline moved to P3); proposal P2 → spec P2; proposal P3 → spec P3 + P4; proposal P4 → spec P5 + P7. Report progress to the supervisor using this mapping | **⚑ confirm** |
| I-3 | "Lightweight regression model" vs four families incl. RF/GB | Pilot fit times: RF/GB ≈ 0.3–0.8 s per fit at W=750 vs ≈ 1–2 ms for linear (BUDGET_MANAGER_DESIGN §4.3) | Already confirmed by the user. Note in the report that tree models are *not* lightweight in compute, which is useful because it makes time budgets bind | Confirmed (record only) |
| I-4 | Proposal includes time-based features; spec and design do not | §4 | Exclude calendar features from the core (overfitting and multiple-testing risk with weak daily signal). Optionally test day-of-week as a single sensitivity feature | **⚑ awaiting approval** |
| I-5 | Proposal reference "Read et al. (2012), *On the Evaluation of Data Stream Classification Algorithms*, ML 90, 1–30" could not be found | LITERATURE_REVIEW Z9 | Replace with Gama, Sebastião & Rodrigues (2013), *On evaluating stream learning algorithms*, ML 90:317–346 | **⚑ awaiting approval** |
| I-6 | Proposal's gap statement implies the combination is uncovered. Phase 0 found close prior work (Žliobaitė et al. 2015; Mahadevan & Mathioudakis 2024; Regol et al. 2025; Dasari 2026 preprint) | LITERATURE_REVIEW §4 | Narrow the contribution statement as in LITERATURE_REVIEW §4 | **⚑ awaiting approval** |
| I-7 | Spec §14 names `docs/ALGORITHM.md` and `docs/EXPERIMENT_PROTOCOL.md`; Phase 0 instructions name `ADAPTATION_POLICY_DESIGN.md` and `EXPERIMENTAL_PROTOCOL.md` | spec §14 vs Phase 0 brief §4 | Make the Phase 0 names canonical. Keep the spec names as short pointer files until the spec is amended | **⚑ awaiting approval** |
| I-8 | Proposal's literature table summarises Gomes et al. (2017) as evaluating delayed-label settings | Verified (repository abstract mentions a delayed labelling evaluation) | None | Consistent |
| I-9 | CSV vs Parquet | §4 | Raw as received; processed and results in Parquet (typed, compact) with CSV/JSON exports for every report table (spec §9.4 requires CSV/JSON summaries) | **⚑ minor, confirm** |
| I-10 | Proposal methodology diagram (8 components) vs spec architecture (more modules) | §1 | SOFTWARE_ARCHITECTURE.md maps all 8 proposal components to modules (traceability table) | Resolved by mapping |
