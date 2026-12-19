# Budget-Aware Model Adaptation for Financial Time-Series Forecasting in the Indian Equity Market

A research project on **when a forecasting model should be retrained** when the data drift, the true targets arrive
late (delayed feedback) and retraining is limited by hard computational budgets. The application is
next-trading-day return forecasting for NSE stocks. The main contribution under development is the budget-aware
adaptation algorithm **BAAP-v1**.

> **Research only.** This repository is not a trading bot, a trading signal or an investment-recommendation system,
> and nothing in it is investment advice. No result in this repository shows that BAAP-v1 outperforms any other
> approach: the experiments that could test this (Phases 2–5) have not been run.

* **Official (proposal) title:** *Budget-Aware Model Adaptation for Time-Series Forecasting*; working title as above
  (decision D-12 pending).
* **Single source of truth:** [`PROJECT_SPECIFICATION.md`](PROJECT_SPECIFICATION.md). Decisions:
  [`docs/DECISION_LOG.md`](docs/DECISION_LOG.md). Phase tracker: [`docs/PHASE_STATUS.md`](docs/PHASE_STATUS.md).

## 1. Research problem

A model trained on historical financial returns can degrade as market behaviour changes. Never retraining risks a
stale model; retraining often wastes computation; and because the true next-day return is only known later, the
evidence for adapting arrives with a delay. The project studies adaptation decisions — **retrain, wait or reject an
update** — under explicit limits on the **number of deployed updates** and the **cumulative measured retraining
time**, and evaluates forecasting accuracy and computational cost separately
([spec §2](PROJECT_SPECIFICATION.md)).

## 2. Research objectives (summary of spec §2.3)

1. A reproducible, chronological, one-step-ahead forecasting pipeline for 10 NSE stocks and the NIFTY 50 benchmark.
2. Return-based features without future-data leakage.
3. Synthetic financial-like streams with no, abrupt, gradual and recurring drift (known ground truth).
4. A delayed-feedback mechanism that reveals targets only after a configurable number of trading sessions.
5. Transparent baselines: no retraining, periodic, error-threshold and drift-detector-based adaptation.
6. A custom policy (BAAP-v1) choosing retrain / wait / reject from error evidence, drift signals, feedback
   availability, cooldown state and remaining budget.
7. Enforcement of an update-count budget and a cumulative retraining-time budget.
8. Comparison of accuracy, computational cost, adaptation behaviour and budget compliance.

Research questions RQ1–RQ5 (spec §2.4) are hypotheses to test, not conclusions.

## 3. What BAAP-v1 is intended to investigate

BAAP-v1 (budget-aware adaptation policy, version 1; design in
[`docs/ADAPTATION_POLICY_DESIGN.md`](docs/ADAPTATION_POLICY_DESIGN.md), budget accounting in
[`docs/BUDGET_MANAGER_DESIGN.md`](docs/BUDGET_MANAGER_DESIGN.md)) is the policy whose behaviour the project will
evaluate: whether allocating a limited retraining budget according to delayed error evidence, drift signals and the
remaining budget can keep forecasting error competitive while using fewer or better-timed updates than
conventional strategies. It is compared against four baselines in a five-strategy core comparison (A-18). **It has
not been implemented yet** (Phase 4).

## 4. Forecast target and market scope

* **Target:** next-trading-day explicit total log return of each stock,
  r = ln((C_t + D_t) / C_t−), with split/bonus-adjusted closes C and cash dividends D (A-20); end-of-day setting.
* **Universe (A-10):** ICICIBANK, INFY, RELIANCE, MARUTI, SUNPHARMA, HINDUNILVR, BHARTIARTL, TATASTEEL, LT, TITAN
  (one per sector), plus the NIFTY 50 index as benchmark.
* **Period (A-12):** 2015-01-01 to 2026-12-18 (Phase 1 snapshot). Partitions (A-21): 30-session warm-up; initial
  training pool to 2018-12-31; validation 2019–2021; test from 2022.
* **Sources (A-11):** Yahoo Finance daily bars as the primary historical source; official NSE files only for
  independent sample validation; never merged into hybrid records.

## 5. Technology stack

Python 3.12 · numpy · pandas · scipy · scikit-learn · river · pyarrow · pydantic · PyYAML · matplotlib · yfinance
(data extra) · pytest / hypothesis (dev extra). Dependencies are declared in [`pyproject.toml`](pyproject.toml); the
Windows environment is pinned with hashes in
[`requirements/lock-py312-win_amd64.txt`](requirements/lock-py312-win_amd64.txt) (A-13, A-22). A local Streamlit
viewer is planned for Phase 7 only.

## 6. Repository structure

```text
├── PROJECT_SPECIFICATION.md        single source of truth (v1.10)
├── pyproject.toml                  package metadata and dependencies (package: budget-adaptation)
├── requirements/
│   └── lock-py312-win_amd64.txt    hash-pinned Windows / Python 3.12 lock file
├── configs/
│   ├── data.yaml                   universe, dates, tolerances, paths (Phase 1)
│   ├── corporate_actions.csv       corporate-action registry with source and evidence status (schema v2)
│   └── calendar/                   listed special sessions; official holiday list (empty, outstanding)
├── src/budget_adaptation/
│   ├── data/                       acquisition, raw store, quality checks, calendar, cleaning, corporate actions,
│   │                               NSE evidence, returns, partitions, pipeline, reports, diagnostics, CLI
│   ├── features/                   the 18 leakage-safe features (core18_v1)
│   └── utils/                      hashing, write-once I/O, paths, environment capture, logging
├── tests/                          unit, integration and leakage tests; synthetic fixtures (no market data)
├── tools/nse_validation/           standalone, stdlib-only NSE sample-validation tool (Windows procedure)
├── scripts/                        Phase 1 end-to-end run and rebuild scripts (PowerShell; bash equivalent)
├── phase0_feasibility/             Phase 0 feasibility probes and pilots (never imported by the engine)
├── data/README.md                  data-directory conventions (data itself is not in Git)
└── docs/                           design, decisions, data card, quality and audit reports, phase reports
```

## 7. Installation (Windows, Python 3.12)

Requirements: Windows 10/11, [Python 3.12](https://www.python.org/downloads/) with the `py` launcher, Git. Clone the
repository **outside any OneDrive-synced folder** (A-03: sync can corrupt write-once files).

```powershell
git clone https://github.com/CrunchyHades2408/Budget-Aware-Model-Adaptation.git
cd Budget-Aware-Model-Adaptation
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --require-hashes -r requirements\lock-py312-win_amd64.txt
.venv\Scripts\python -m pip install --no-deps -e .
.venv\Scripts\bama-data doctor
```

On Linux/macOS (reproduction outside Windows; the lock file targets Windows):

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e ".[data,dev]"
```

## 8. Running the tests and the Phase 1 pipeline

```powershell
.venv\Scripts\python -m pytest -q            # offline; 2 live-network tests are skipped
```

The network tests run only with `BAMA_NETWORK_TESTS=1`. All other tests use synthetic fixtures and need no data
or network.

End-to-end Phase 1 run (creates the environment, runs the tests, downloads, builds, writes reports and diagnostics):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\phase1_run.ps1
```

Or step by step:

```powershell
.venv\Scripts\bama-data download                       # Yahoo Finance -> data\raw\ (write-once, hashed)
.venv\Scripts\bama-data build                          # calendar, cleaning, returns, features, reports
.venv\Scripts\bama-data diagnostics --build-id <id>    # descriptive figures for that build
```

Every download and build gets a new ID; nothing is overwritten. Outputs go to `data\processed\<build-id>\`.

## 9. Data acquisition (no data are published here)

Market data are **not** in this repository: Yahoo Finance data are subject to its terms of use, and NSE files to
NSE's terms. Each user downloads their own copy:

* **Yahoo Finance** (primary): `bama-data download` (yfinance; stdlib chart-API fallback). See
  [`docs/DATA_ACQUISITION.md`](docs/DATA_ACQUISITION.md) and [`docs/DATA_SCHEMA.md`](docs/DATA_SCHEMA.md).
* **Official NSE files** (sample validation only): follow
  [`tools/nse_validation/README.md`](tools/nse_validation/README.md); files go to `data\raw\nse\`.

A re-download will not be byte-identical to the Phase 1 snapshot (Yahoo revises history). The provenance of the
Phase 1 snapshot (download and build IDs, SHA-256 of every raw file and build output) is recorded in
[`docs/PHASE_1_PROVENANCE.json`](docs/PHASE_1_PROVENANCE.json).

## 10. Project status

| Phase | Status |
|---|---|
| 0 — Research design and feasibility | **Complete** (2026-12-18) |
| 1 — Financial data acquisition and preprocessing | **Complete and signed off** (2026-12-19, decision A-33) |
| 2 — Synthetic drift simulation and delayed feedback | **Authorized; implementation pending** |
| 3 — Forecasting models and adaptation baselines | Not started |
| 4 — BAAP-v1 algorithm and budget enforcement | Not started |
| 5 — Experiments, comparison and evaluation | Not started |
| 6 — Research-engine integration, validation and reproducibility audit | Not started |
| 7 — Streamlit dashboard and final research documentation | Not started |

## 11. Completed Phase 1 summary

Final build of record `build-20261219T135331Z-b39f2445` (pipeline 1.1.2; Windows 11, Python 3.12.10; 141 tests:
139 passed, 2 skipped, 0 failed). Full record:
[`docs/PHASE_1_DECISION_AND_ACCEPTANCE_REPORT.md`](docs/PHASE_1_DECISION_AND_ACCEPTANCE_REPORT.md),
[`docs/PHASE_1_COMPLETION_REPORT.md`](docs/PHASE_1_COMPLETION_REPORT.md),
[`docs/DATA_QUALITY_REPORT.md`](docs/DATA_QUALITY_REPORT.md),
[`docs/CORPORATE_ACTION_AUDIT.md`](docs/CORPORATE_ACTION_AUDIT.md), [`docs/DATA_CARD.md`](docs/DATA_CARD.md).

| Quantity | Value |
|---|---|
| Regular trading sessions | 2,944 |
| Stock-return records (10 stocks) | 29,440 — 270 verified against official NSE files on 15 sampled date pairs, 29,126 unverified, 32 missing data, 12 corporate-action event days excluded |
| NIFTY 50 return records | 2,944 — 13 verified, 2,919 unverified, 12 missing |
| Usable forecast origins | 27,587 (initial pool 8,553; validation 7,117; test 11,917) |

Implemented: provenance-tracked acquisition; write-once raw store; structural and financial quality checks; trading
calendar with listed special sessions; cleaning without forward-fill; corporate-action registry with official-evidence
rules; explicit total returns with a status per record; NIFTY alignment; 18 leakage-safe features; chronological
partitions with an evaluation mask; reports and diagnostics; a standalone NSE validation tool.

## 12. Roadmap (Phases 2–7)

* **Phase 2** (authorized, not started): seeded synthetic financial-like streams with known no / abrupt / gradual /
  recurring drift; delayed-feedback tracker with configurable delay; tests of label visibility and ordering.
* **Phase 3:** forecasting models (linear, Ridge, random forest, gradient boosting) and the four adaptation
  baselines under test-then-train evaluation.
* **Phase 4:** BAAP-v1 and hard budget enforcement (update count and cumulative retraining time).
* **Phase 5:** experiments on synthetic and real streams; accuracy, cost and compliance comparison.
* **Phase 6:** integration, validation and reproducibility audit.
* **Phase 7:** local read-only Streamlit viewer and final documentation.

Open entry decisions for Phase 2: P-40 (OS-independent build-ID hash) and P-26 (synthetic signal strength).

## 13. Known data limitations and reproducibility notes

Accepted at the Phase 1 sign-off (A-33) and to be disclosed in all results:

1. Yahoo Finance is the primary, unofficial historical source.
2. 29,126 stock returns are unverified against NSE (only sampled dates were compared).
3. Six NIFTY observations are missing in Yahoo; they are not filled or replaced, and 1,049 forecast origins are excluded.
4. All 12 corporate-action event-day returns are excluded (no original official NSE documents on file; one
   established and one suspected Yahoo adjustment error).
5. All 152 dividend days are unverified (amounts not checked against NSE records).
6. The trading calendar is provisional pending the official NSE holiday list.
7. RELIANCE, BHARTIARTL and TATASTEEL show documented historical price-basis differences (diagnostic only).
8. The fixed 10-stock universe has survivorship and selection bias.

Reproducibility notes:

* The build ID includes hashes of the referenced config files; Git's Windows line-ending conversion makes the
  8-character suffix differ between Windows and Linux for identical data (P-40, open).
* Evidence files of the Phase 1 work that contain per-record market values, machine paths or superseded drafts
  are kept in the author's local repository and are not published here: the NSE validation working files and
  per-row tables (`docs/nse_validation_20261219/`), raw test logs (`docs/test_outputs/`), the P-36 per-row build
  comparison (`docs/phase1_decisions_20261219/`), archived specification versions (`docs/archive/`) and synthetic
  demo figures (`docs/figures/`). Documents that cite these paths refer to that local record.
* This public repository starts from a single snapshot commit of the signed-off Phase 1 state; the full
  development history is kept locally.

## 14. Licence

No licence has been granted yet (see `pyproject.toml`); all rights are reserved by the author until one is chosen.
