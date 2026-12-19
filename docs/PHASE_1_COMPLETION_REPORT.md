# Phase 1 Completion Report — Financial data acquisition and preprocessing

# PHASE 1 STATUS: COMPLETE (signed off by the user, 2026-12-19 19:29 IST, A-33)

> **Final build of record:** `build-20261219T135331Z-b39f2445` (pipeline 1.1.2, commit `08d5a3f`, Windows 11,
> Python 3.12.10; tests 141 collected, 139 passed, 2 skipped, 0 failed). NSE report of record `20261219T132236Z`. 2,944 regular
> sessions; 29,440 stock-return records (270 VERIFIED on sampled dates, 29,126 UNVERIFIED, 32 MISSING_DATA,
> 12 event days excluded); 2,944 NIFTY return records (13 VERIFIED, 2,919 UNVERIFIED, 12 MISSING_DATA);
> **27,587 usable forecast origins.**
>
> **Accepted limitations (A-33):** Yahoo is the primary unofficial source; 29,126 stock returns unverified against
> NSE; six NIFTY observations missing → 1,049 origins excluded; all 12 corporate-action event-day returns excluded;
> all 152 dividend days unverified; provisional calendar pending the official NSE holiday list; documented
> price-basis differences (RELIANCE, BHARTIARTL, TATASTEEL); survivorship/selection bias of the fixed universe.
> Windows rebuilds U-05 and U-07 are closed. The evidence backlog U-01, U-02a–c, U-03, U-06 continues as research
> work, not as a Phase 1 sign-off condition (DECISION_LOG §5B). Decisions and acceptance:
> `docs/PHASE_1_DECISION_AND_ACCEPTANCE_REPORT.md`.
> Phase 2 is authorized (A-34) but has not started; P-40 and P-26 are Phase 2 entry
> decisions, not Phase 1 blockers.
>
> The sections below are the historical record of the phase (interim text kept; statements about pending work
> there describe the state at the time and are superseded by this status block).

*[Historical interim status, superseded by the COMPLETE status at the top]* **Report status: INTERIM (2026-12-19, updated after approvals A-24–A-27). Phase 1 was not complete at that time.** The pipeline
is implemented and tested; the real-data run on Windows is done and reviewed (PHASE_1_REAL_DATA_REVIEW.md); the NSE
priority-A sample is analysed (NSE_VALIDATION_ANALYSIS.md) and the approved corrections are implemented and
verified on a cloud build (§9). Official NSE documents, priority-B files, the laptop rebuild and the data-quality
gate review remain (§12). Sections 1–8 and 10–16 below were written before the real-data run unless marked
otherwise.

Branch `phase-1-data-pipeline`, created from the approved Phase 0 commit `fd0f3e1` (history preserved;
`phase-0-design` and `main` untouched).

## 1. Executive summary

* **Built:** a reusable, configuration-driven data package (`src/budget_adaptation/`) with a CLI (`bama-data`). It
  covers acquisition (yfinance default, chart-API fallback), the write-once raw store and provenance manifests,
  response acceptance checks, structural and financial quality checks, the trading calendar (R1–R3), cleaning
  (R4–R5), corporate-action records, NSE evidence labelling, explicit total returns with per-return status (A-20),
  NIFTY alignment, the 18 leakage-safe features, A-21 partitions with an evaluation mask, Markdown/JSON reports and
  descriptive diagnostics.
* **Tested:** 83 automated tests (unit, integration, leakage). On 2026-12-19, in Claude's workspace (Python
  3.12.3), **81 passed, 0 failed, 2 skipped** (live-network tests, disabled by design). They include the
  mandatory point-in-time adjustment test and a future-perturbation leakage test.
* **Not done yet:** the first real Yahoo download. Claude's workspace is refused by the proxy for Yahoo and NSE
  hosts, so it must run on your Windows machine (one script, §11). No NSE files have been supplied, so **no record
  is VERIFIED**. The final data-quality approval remains pending (brief §15).
* **New finding (corporate actions):** the Phase 0 event list missed two rights issues inside the window:
  **BHARTIARTL 2019-04-23** (19:67) and **RELIANCE 2020-05-13** (1:15, partly paid). The ex-dates of the
  TATASTEEL 2018 and BHARTIARTL 2021 rights issues were found in public sources. There are now 12 known share-basis
  events, all unverified (§7). Under A-20 their event-day returns are missing until NSE confirms them.

## 2. Preflight (brief §2)

| Check | Result |
|---|---|
| Documents read | PROJECT_SPECIFICATION v1.5, DECISION_LOG, PHASE_0_COMPLETION_REPORT, DATASET_FEASIBILITY, FORECASTING_MODEL_DESIGN, SOFTWARE_ARCHITECTURE |
| Repository | `%USERPROFILE%\projects\budget-aware-model-adaptation` (outside OneDrive): branch `phase-0-design`, HEAD `fd0f3e1`, clean tree, `git fsck --full` OK (checked read-only at the start of the session) |
| Decision gate | D-04 → A-20, D-10 → A-21, B-02b → A-22: all **approved**; no recommendation was treated as approved |
| Branch | `phase-1-data-pipeline` from `fd0f3e1` (in Claude's workspace; delivered via the backup bundle, §11) |
| Python | 3.12 (A-13); tests ran on 3.12.3 |

## 3. Repository structure (Phase 1 additions)

```
configs/  data.yaml · corporate_actions.csv · calendar/{nse_special_sessions.csv, nse_trading_holidays.csv, README.md}
src/budget_adaptation/
  data/  config · schema · sources/{base, yfinance_source, chart_api} · raw_store · checks · acquire · load ·
         quality · calendar · clean · corporate_actions · nse · returns · partitions · pipeline · reports ·
         diagnostics · cli
  features/core.py      utils/{hashing, io, paths, env, log}
tests/  unit/ (7 files) · integration/ (2) · leakage/ (1) · fixtures/synth.py · conftest.py
scripts/  phase1_run.ps1 · phase1_run.sh          requirements/lock-py312-win_amd64.txt
data/README.md (data/ is git-ignored except data/manifests/)
docs/  DATA_ACQUISITION · DATA_SCHEMA · DATA_QUALITY_REPORT · CORPORATE_ACTION_AUDIT · TEST_CASES_PHASE1 ·
       PHASE_1_COMPLETION_REPORT · test_outputs/ · figures/phase1_synthetic_demo/
```

## 4. Implemented modules (what each does)

| Stage (CLI) | Module | Key behaviour |
|---|---|---|
| `download` | `acquire`, `sources/*`, `checks`, `raw_store` | one request per symbol; 5 attempts; rate-limit wait; ACCEPTED / REJECTED / FAILED (a failure is never an empty dataset); raw files write-once with SHA-256; manifest with every field from brief §4 |
| `validate-raw` | `quality` | duplicates, dates, weekends, nulls, non-finite, OHLC bounds, negative prices/volume, zero volume, stale runs, Adj Close > Close |
| `calendar` | `calendar` | R1 (incomplete session), R2a (weekends), R2b (listed special sessions; official holiday list), R3 (holiday fillers); low-volume weekday sessions flagged |
| `clean` | `clean` | per-stock validity; R4 stale-defect rule; R5 NIFTY gaps; raw values kept; no forward fill |
| `align` | `pipeline` | one session index for 10 stocks + NIFTY; missing NIFTY preserved |
| `adjust` | `corporate_actions`, `nse` | three event sources kept separate; event classes; NSE evidence per record (if files exist) |
| `returns` | `returns` | r_TR = ln((C^s_t + D_t)/C^s_{t−}); one status per return; Adj Close cross-check; NIFTY price returns |
| `features` | `features/core`, `partitions` | 18 features (P-32 pending); target = next session's usable return; A-21 partitions; `origin_ok` mask shared by every strategy |
| `build` | `pipeline`, `reports` | all stages; write-once build folder; `build_manifest.json` hashes every output; Markdown/JSON reports |
| `diagnostics` | `diagnostics` | 6 charts and descriptive statistics by partition (test period shaded; descriptive only) |

Feature documentation (name, calculation, required sessions, source, availability timestamp, missing-data
treatment) is in `features/core.py::SPECS`, written to `feature_specs.json` and summarised in DATA_SCHEMA.md.
The data layer fits nothing: no scalers or normalisers, which a test enforces.

## 5. Commands executed (Claude's workspace, 2026-12-19)

| Command | Outcome |
|---|---|
| `git checkout -b phase-1-data-pipeline fd0f3e1` | branch created |
| `curl https://query1/query2.finance.yahoo.com, fc.yahoo.com, nsearchives.nseindia.com` | **refused by proxy (HTTP 403, host not allowed)** |
| `python3.12 -m venv …; pip install -e .` + numpy, pandas, pydantic, pyyaml, pytest, yfinance 1.9.0, matplotlib, scipy | OK |
| `python -m pytest -v` | 83 collected: 81 passed, 2 skipped (`docs/test_outputs/phase1_pytest_2026-12-19.txt`) |
| `uv pip compile … --python-platform x86_64-pc-windows-msvc --generate-hashes` | 52 pinned packages with hashes (numpy 2.5.5, pandas 3.1.2, scikit-learn 1.10.0, river 0.27.0, yfinance 1.9.0, …) |
| `pip download --platform win_amd64 --python-version 312 --only-binary=:all: --require-hashes -r requirements/lock-py312-win_amd64.txt` | all 52 Windows cp312 wheels downloaded and **hash-verified** (131 MB); the install itself still has to run on Windows |
| fresh `git clone` of the branch + new Python 3.12 venv + `pip install -e .[data,dev]` + `pytest` | 81 passed, 2 skipped (reproduction from committed files only) |
| `python tools/nse_validation/nse_validate.py selftest` | ALL PASSED (synthetic) |
| synthetic full-length build (12 years × 11 series, fixture data) | build 32 s, diagnostics 3 s: a performance check only, not data |

## 6. Dataset coverage

**Not yet measured on real data.** The approved design gives 2015-01-01 → the latest complete verified session,
about 2,950 regular sessions. The real counts (rows, regular sessions, missing observations per stock, origins per
partition) will come from the first real `build_manifest.json`.

## 7. Data-quality and corporate-action findings

* **Data quality:** checks implemented (DATA_QUALITY_REPORT.md §1). The Phase 0 issues to look for are listed
  there (§2) as hypotheses, not results.
* **Corporate actions:** 12 known share-basis events in 2015+ (CORPORATE_ACTION_AUDIT.md §2): 7 splits/bonuses,
  4 rights issues (2 new) and 1 demerger. None is NSE-verified yet. Partly-paid series are excluded. One
  assumption needs confirming with the first real NSE file: that NSE's previous-close field is adjusted on
  ex-dates (CORPORATE_ACTION_AUDIT §4). If it is not, the outcome is conservative: rights and demerger days stay
  missing.

## 8. Test results

TEST_CASES_PHASE1.md maps each brief §10 category to its tests (expected vs actual). Summary (a test can count in
more than one category): date parsing 4, duplicates 2, missing sessions 5, invalid values 2, NIFTY alignment 3,
missing data 3, returns 4, corporate actions 24, features 2, leakage 8, partitions 4, download failures 8,
manifests 4, integration 9, configuration 4; all passed.
The live-network test is skipped unless `BAMA_NETWORK_TESTS=1`. A successful download is not counted as a
quality test.

## 9. NSE validation status

**Update 2026-12-19 (A-24–A-27):** the priority-A sample (15 date pairs, 60 official files) was run by the user,
analysed, and the approved corrections implemented (pipeline 1.1.0, tool 1.1.0, commit `baf4afb`; 120 tests pass,
2 skipped). Cloud verification build `build-20261219T062147Z-df60cbe1` (same download): stock returns 270 VERIFIED,
29,146 UNVERIFIED, 32 MISSING_DATA, 11 MISSING_UNVERIFIED_EVENT, 1 MISSING_EVENT_MISMATCH; NIFTY 13 VERIFIED,
2,921 UNVERIFIED, 12 MISSING_DATA. Details: DATA_QUALITY_REPORT §3, NSE_VALIDATION_ANALYSIS §7. No corporate
action is VERIFIED (no official document on file). The laptop rebuild (`scripts\phase1_nse_rebuild.ps1`, U-05)
will produce the build of record. **18:40 IST:** the first laptop attempt stopped at pytest (119 passed, 1 failed,
2 skipped): serialized NSE source paths used Windows backslashes. Fixed under A-28 (canonical relative '/' paths;
pipeline and tool 1.1.1); 138 of 140 tests pass in Claude's Linux workspace (2 skipped); the Windows re-run is
pending. The text below is the original pre-sample status.

**(Original, before the sample)** Not performed. No official NSE files have been supplied (V-01). The procedure is ready:
`tools/nse_validation/README.md`, now with 15 priority-A dates (including the four rights issues) and 26 priority-B
dates. Corporate-action exports (§3.4) and the holiday list (§3.5) are optional inputs. The pipeline uses any
file placed under `data\raw\nse\` automatically. **No official verification is claimed.**

## 10. Sample diagnostic visualisations

`docs/figures/phase1_synthetic_demo/*.png` show the six diagnostics (price history, return distributions,
rolling volatility, missing data, correlation, stock vs NIFTY) on the **synthetic test fixture**. Each chart is
stamped "SYNTHETIC TEST FIXTURE – NOT MARKET DATA". They demonstrate the tooling only. The real charts are made
by `bama-data diagnostics` after the real build.

## 11. What you need to run (Windows)

```powershell
cd %USERPROFILE%\projects\budget-aware-model-adaptation
git fetch origin
git checkout phase-1-data-pipeline
powershell -ExecutionPolicy Bypass -File scripts\phase1_run.ps1
```

`origin` is the backup bundle in `OneDrive\Desktop\Major\backups`, refreshed with this branch. The script installs
from the hash-pinned lock, runs the tests, downloads, builds and makes diagnostics. Everything lands in `data\`
inside the repository, which Claude can read (read-only) to finish the Phase 1 review. For the NSE sample, follow
`tools\nse_validation\README.md` §3–4 and save the files in `data\raw\nse\manual\`.

## 12. Acceptance criteria (brief §15)

| # | Criterion | Status |
|---|---|---|
| 1 | Repository and environment verified | Repository ✅; Python 3.12 environment ✅ in Claude's workspace; Windows install ✅ (V-10, later update) |
| 2 | 10 approved stocks + NIFTY 50 supported | ✅ (config, tests; universe enforced) |
| 3 | Yahoo acquisition works or limitations documented | Implemented and tested offline; limitation documented (workspace blocked); **real download ⏳** (V-05) |
| 4 | Raw data preserved | ✅ write-once + hash re-check (tested) |
| 5 | Provenance recorded | ✅ manifests (tested) |
| 6 | Data-quality checks execute successfully | ✅ on fixtures; **real data ⏳** |
| 7 | Trading-session alignment implemented | ✅ (calendar provisional until V-04; P-34) |
| 8 | Corporate-action handling follows A-20 | ✅ implemented; **event verification ⏳** (V-01, V-03) |
| 9 | Adjusted return series generated where approved | ✅ implemented; **real series ⏳** |
| 10 | Features respect availability timestamps | ✅ (point-in-time and perturbation tests) |
| 11 | Partitions follow A-21 | ✅ |
| 12 | Automated tests pass | ✅ 81/81 runnable offline; **Windows run ⏳** |
| 13 | Reports and diagnostics generated | ✅ on fixtures; **real ⏳** |
| 14 | NSE comparison if files supplied | Priority-A supplied and applied with A-24–A-27 (cloud build); **laptop rebuild ⏳ (U-05); official documents and priority-B ⏳ (U-01–U-03)** |
| 15 | Documentation consistent with implementation | ✅ (this update) |
| 16 | Reproduction instructions verified | Linux ✅ (tests); **Windows script ⏳** |

**Remaining external dependencies:** your Windows run and the NSE sample files. Final data-quality approval
stays pending until both are done.

## 13. Outstanding decisions (DECISION_LOG §4)

* **P-32:** freeze the 18-feature set `core18_v1` (before Phase 3).
* **P-33:** freeze the return tolerances after the first real build. The 1e-4 Adj Close tolerance on ordinary
  days may be too tight for low-priced stocks because of Yahoo's price rounding.
* **P-34:** accept a provisional calendar until the official holiday list (V-04) arrives, or require V-04 before
  sign-off.
* Delegated implementation choices for your review: B-04–B-11 (data directory, yfinance options, thresholds,
  write-once ids, rule details, NSE verification criteria, conservative fallbacks, the lock-file method).

## 14. Known limitations

* No real data yet. Yahoo is an unofficial source (personal-use terms) whose adjustments are unverified until the
  NSE check.
* Calendar: weekday Muhurat sessions are removed only when listed. The other years depend on the low-volume flag
  and the official list (V-04).
* The corporate-action list may be incomplete until the NSE exports are supplied. The registry ex-dates come
  from secondary sources and search snippets.
* The NSE corporate-action export parser and the NSE file formats were tested on synthetic files only.
* The lock file was resolved cross-platform, not frozen from a Windows install (B-11).
* Survivorship and selection bias of the fixed universe (DATASET_FEASIBILITY §8.3).

## 15. Review 1 (9 January 2027) readiness and critical path

**Demonstrable now:** the CLI pipeline on fixture data (download with a fake source, build, reports,
diagnostics), the test suite including the leakage tests, the corporate-action audit and the NSE procedure.
**After your Windows run:** the same on real NSE data, with real coverage and quality figures.

Critical path to a **preliminary synthetic-drift adaptation experiment** before 9 January. Each phase still needs
your approval and separate instructions. The scope below is the minimum needed for a credible demonstration.

| Dates | Work | Output |
|---|---|---|
| 19–22 Dec | You: Windows run (≈ 30 min) + NSE sample files (≈ 1–2 h). Claude: review real build, P-33/P-34, final Phase 1 report | Phase 1 sign-off |
| 23–28 Dec | Phase 2 (minimal): synthetic generator (no drift, abrupt, gradual; 3–5 seeds) + delayed-feedback tracker (D ∈ {0, 5, 20}) with reveal-time tests | streams with ground truth |
| 29 Dec–3 Jan | Phase 3 (minimal): Ridge + zero/mean references; strategies no-retrain, periodic, error-threshold, ADWIN; permissive budget accounting; prequential runner; run schema | baseline runs on synthetic streams |
| 4–7 Jan | Phase 4 (minimal): BAAP-v1 default configuration + count/time budget enforcement (Linux); one preliminary synthetic experiment (all five strategies × 2–3 drift types × 3 seeds × 1 budget) | preliminary tables and figures, clearly labelled *preliminary* |
| 8 Jan | Review slides from engine outputs; no claims beyond the preliminary runs | Review 1 deck |

Risks: Windows hard-stop behaviour (V-06) is not needed for the preliminary run. RF/GB models, the full grid and
real-data experiments come after Review 1.

## 16. Recommendation for Phase 2

Start Phase 2 only after the Phase 1 sign-off conditions (DECISION_LOG §8). Recommended Phase 2 scope: the
synthetic generator and the delayed-feedback tracker as designed in SYNTHETIC_DRIFT_DESIGN.md and
EXPERIMENTAL_PROTOCOL.md, consuming `features.csv` through a stream interface. Decision D-08 (delay values) should
be settled at the start of Phase 2.

**STOP.** Phase 2 has not been started.
