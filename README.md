# Budget-Aware Model Adaptation for Financial Time-Series Forecasting in the Indian Equity Market

A research project on **when a forecasting model should be retrained** when the data drift, the true targets arrive
late (delayed feedback) and retraining is limited by hard computational budgets. The application is
next-trading-day return forecasting for NSE stocks. The main contribution under development is the budget-aware
adaptation algorithm **BAAP-v1**.

> **Research only.** This repository is not a trading bot, a trading signal or an investment-recommendation system,
> and nothing in it is investment advice. No result in this repository shows that BAAP-v1 outperforms any other
> approach. The results of Version 1 come from validation data with untuned policies and are exploratory; the final
> test is locked and has not been run. Synthetic streams (Phase 2) are
> stylised test data with known drift, not market data.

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
conventional strategies. It is compared against four baselines in a five-strategy core comparison (A-18). It is
implemented with untuned starting values; its Windows acceptance passed on 2027-01-01
([`docs/PHASE_4_IMPLEMENTATION_REPORT.md`](docs/PHASE_4_IMPLEMENTATION_REPORT.md)).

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
├── PROJECT_SPECIFICATION.md        single source of truth (v1.12)
├── .gitattributes                  LF line endings for text files (A-38)
├── pyproject.toml                  package metadata and dependencies (package: budget-adaptation)
├── requirements/
│   └── lock-py312-win_amd64.txt    hash-pinned Windows / Python 3.12 lock file
├── configs/
│   ├── data.yaml                   universe, dates, tolerances, paths (Phase 1)
│   ├── synthetic_drift.yaml        synthetic generator, drift scenarios, signal strength, feedback delays (Phase 2)
│   ├── corporate_actions.csv       corporate-action registry with source and evidence status (schema v2)
│   └── calendar/                   listed special sessions; official holiday list (empty, outstanding)
├── src/budget_adaptation/
│   ├── data/                       acquisition, raw store, quality checks, calendar, cleaning, corporate actions,
│   │                               NSE evidence, returns, partitions, pipeline, reports, diagnostics, CLI
│   ├── features/                   the 18 leakage-safe features (core18_v1)
│   ├── synthetic/                  seeded synthetic streams with controlled drift and ground truth (Phase 2)
│   ├── feedback/                   delayed-feedback tracker (Phase 2)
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

### Phase 2: synthetic streams and delayed feedback

```powershell
.venv\Scripts\bama-synth calibrate                                  # population R^2 at 0.02 / 0.05 / 0.10 (A-36)
.venv\Scripts\bama-synth generate --mechanism concept --pattern abrupt --severity medium --seed 2000
.venv\Scripts\bama-synth generate --mechanism concept --pattern abrupt --severity medium --seed 1000 --segment validation
.venv\Scripts\bama-synth generate --mechanism volatility --pattern gradual --severity high --change-points 2000
.venv\Scripts\bama-synth samples --seed 2000                        # one stream per pattern and mechanism
.venv\Scripts\bama-synth compare <run_a> <run_b>                    # A-40 reproducibility check (exit 0 = equivalent)
```

Streams go to `data\synthetic\<stream_id>\` (git-ignored): `stream.csv` (observable values), `ground_truth.csv` and
`ground_truth.json` (regimes, change points, parameters, oracle conditional mean — evaluation only). The same seed and
configuration give byte-identical files. Settings: [`configs/synthetic_drift.yaml`](configs/synthetic_drift.yaml).
In Python:

```python
from budget_adaptation.synthetic import load_synthetic_config, generate
from budget_adaptation.synthetic.features import core18_frame
from budget_adaptation.feedback import FeedbackTracker, series_label_source

cfg, _ = load_synthetic_config()
s = generate(cfg.with_overrides(**{"drift.mechanism": "concept", "drift.pattern": "abrupt",
                                   "drift.severity": "medium", "seed": 2000}))
X = core18_frame(s.stream)                                   # the approved core18_v1 features + target
tracker = FeedbackTracker(5, series_label_source({s.stream_id: s.stream["return"].tolist()}), start_session=1735)
tracker.record("p1735", s.stream_id, 1735, y_hat=0.0, model_version="demo")
tracker.advance_to(1741)                                     # D = 5: the target of origin 1735 is revealed at 1741
```

Timing (A-37): a forecast at origin t targets session t+1 and is revealed at the completion of session t+1+D,
D ∈ {0, 1, 5, 20}. Drift placement (A-39): each stream has one drift episode, in its evaluation segment — test
seeds 2000–2029 in the test segment (the default), validation seeds 1000–1019 with `--segment validation`.
Illustrations (synthetic data only): [`docs/phase2_figures/`](docs/phase2_figures/README.md), regenerated by
`scripts/phase2_figures.py`. Details: [`docs/PHASE_2_IMPLEMENTATION_REPORT.md`](docs/PHASE_2_IMPLEMENTATION_REPORT.md).

## 8A. Version 1: experiments and dashboard

All commands run in the engine environment, from the repository folder. `BUILD` is the Phase 1 build of record, `RESULTS` a folder outside OneDrive.

```powershell
.venv\Scripts\bama-v1 plan                                          # the approved plan; reads no data
.venv\Scripts\bama-v1 demo                                          # one short run, its replay, refused requests for reserved data
.venv\Scripts\bama-v1 status --results RESULTS
.venv\Scripts\bama-v1 run x1_moderate --build BUILD --results RESULTS  # continues where it was interrupted
```

The order `calibrate gate`, `gate`, `freeze`, `calibrate all`, `run ...`, `repeats`, `replays`, `verify`, `tables`, `figures` is enforced by the
program ([`docs/VERSION_1_PLAN.md`](docs/VERSION_1_PLAN.md)). `python -m budget_adaptation.version1.cli` is the same command.

The dashboard only shows stored results. It needs an environment of its own, so that the engine never depends on Streamlit:

```powershell
py -3.12 -m venv .venv-dash
.venv-dash\Scripts\python -m pip install --require-hashes -r requirements\lock-py312-win_amd64.txt
.venv-dash\Scripts\python -m pip install --require-hashes -r requirements\dashboard-py312-win_amd64.txt
.venv-dash\Scripts\python -m pip install --no-deps -e .
powershell -ExecutionPolicy Bypass -File scripts\start_dashboard.ps1
```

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
| 2 — Synthetic drift simulation and delayed feedback | **Complete and signed off** (2026-12-20, decision A-41) — merged into `main` (PR #1, merge `b59dedd`); Windows and Linux 236 passed, 2 skipped |
| 3 — Forecasting models and adaptation baselines | **Complete and signed off** (2027-01-01, decision A-103) — published and merged into `main` (PR #2–#4, merge `42c3467`); Windows 2,612 passed, 3 skipped; entry decisions A-43–A-52; branch `phase-3-forecasting-baselines`; milestones M3a–M3k complete; validation pilot of 720 runs, report [`docs/PHASE_3_IMPLEMENTATION_REPORT.md`](docs/PHASE_3_IMPLEMENTATION_REPORT.md) ([`docs/PHASE_STATUS.md`](docs/PHASE_STATUS.md)) |
| 4 — BAAP-v1 algorithm and budget enforcement | **Complete and signed off** (2027-01-01, decision A-118) — merged into `main` (PR #5, merge `f72c862`); Windows 2,993 passed, 3 skipped; report [`docs/PHASE_4_IMPLEMENTATION_REPORT.md`](docs/PHASE_4_IMPLEMENTATION_REPORT.md) |
| 5 — Experiments, comparison and evaluation | **Version 1 in progress**, documented reduced scope (A-119). Open: tuning and frozen settings, reserved final test, full ablations |
| 6 — Research-engine integration, validation and reproducibility audit | **Version 1 in progress** (A-119); to be repeated for Version 2 |
| 7 — Streamlit dashboard and final research documentation | **Version 1 in progress**, documented reduced scope (A-119). Open: complete research paper |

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

* **Phase 2** (complete, A-41): seeded synthetic financial-like streams with known no / abrupt / gradual /
  recurring drift (concept, covariate, volatility, combined); delayed-feedback tracker (D ∈ {0, 1, 5, 20});
  OS-independent build IDs (A-38).
* **Phase 3** (complete, A-103): forecasting models (linear, Ridge, random forest, gradient boosting) and the four
  adaptation baselines under test-then-train evaluation, with the budget-manager interface (permissive) and a
  validation-only pilot (A-50) of 720 runs with preliminary settings; nothing was selected.
* **Phase 4** (complete, A-118): BAAP-v1 and hard budget enforcement (update count and cumulative retraining time).
* **Phase 5:** tuning-grid runner and selection on validation data (A-44 amendment); experiments on synthetic and real streams; accuracy, cost and compliance comparison.
* **Phase 6:** integration, validation and reproducibility audit.
* **Phase 7:** local read-only Streamlit viewer and final documentation.

Phase 2 decisions approved: A-36 (signal strength), A-37 (feedback delays), A-38 (cross-platform hashing),
A-39 (one drift episode per stream, in its evaluation segment), A-40 (cross-platform reproducibility), A-41 (Phase 2
sign-off). Phase 3 entry decisions: A-43 (per-stream budgets), A-44 (W = 750 and model configurations), A-45
(reference forecasts), A-46 (no NIFTY target in Phase 3), A-47 (Parquet/JSON/CSV), A-48 (`core18_v1` frozen), A-49
(experiment reproducibility), A-50 (validation-only pilot), A-51 (forecast eligibility), A-52 (baseline reason
codes). Phase 3 M2 decisions: A-53 (model seeds), A-54–A-58 (environment and table persistence plan), A-59–A-64
(canonical JSON and typed Parquet tables; Windows-first workflow), A-65–A-72 (Parquet determinism probe; report
`docs/PHASE_3_M24_DETERMINISM_REPORT.md`), A-73–A-78 (general table comparator).
Phase 3 M3 decisions: A-79–A-82 (streams, bounded loading and label gate), A-83–A-84 (feature reference, prediction
table), A-85 (timing of the reference forecasts), A-86 (model version and training fingerprint; implemented in M3c),
A-87–A-88 (budget interface and accounting; run loop, no-retraining baseline and decision log; implemented in M3d),
A-89–A-92 (periodic and error-threshold baselines, model-update lifecycle, unknown cost estimate, decision table version 2;
implemented in M3e), A-93–A-96 with an amendment of A-92 (drift-detector baseline with
ADWIN or Page–Hinkley; implemented in M3f; no detector selected, and no model update occurred in its real-data check).
Phase 3 close-out decisions (2026-12-28): A-97 (reference forecasts in Phase 3, implemented in M3g, report
`docs/PHASE_3_M3G_ACCEPTANCE_REPORT.md`; milestone names M3g–M3k), A-98 (Parquet variant `zstd3`) and A-99
(run storage), both implemented in M3h, report `docs/PHASE_3_M3H_ACCEPTANCE_REPORT.md`; A-100 (metrics, implemented in M3i), A-101 (both P3 settings in the pilot) and A-102 (720-run pilot), both carried out in M3j; and
an amendment of A-44 (tuning-grid runner in Phase 5).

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

* The build ID includes hashes of the referenced config files. With pipeline 1.1.2, Git's Windows line-ending
  conversion made the 8-character suffix differ between Windows and Linux for identical data. From pipeline 1.2.0
  (A-38) config files are hashed after CRLF → LF normalisation and `.gitattributes` keeps text files LF, so new builds
  get OS-independent IDs. The Phase 1 build of record keeps its original ID.
* Evidence files of the Phase 1 work that contain per-record market values, machine paths or superseded drafts
  are kept in the author's local repository and are not published here: the NSE validation working files and
  per-row tables (`docs/nse_validation_20261219/`), raw test logs (`docs/test_outputs/`), the P-36 per-row build
  comparison (`docs/phase1_decisions_20261219/`), archived specification versions (`docs/archive/`) and synthetic
  demo figures (`docs/figures/`). Documents that cite these paths refer to that local record.
* This repository (public on GitHub; A-105) starts from a single snapshot commit
  of the signed-off Phase 1 state; the full development history is kept locally.

## 14. Licence

No licence has been granted yet (see `pyproject.toml`); all rights are reserved by the author until one is chosen.
