# Version 1: acceptance, reproducibility and overhead (Phase 6)

**Status: for review by the user. Nothing here is signed off.** Criteria: [`VERSION_1_PLAN.md`](VERSION_1_PLAN.md) §7. ■ = essential. Results: [`VERSION_1_REPORT.md`](VERSION_1_REPORT.md).

Evidence on the laptop, folder `Major\version1`:

| Short name | File |
|---|---|
| Log 1 | `windows_version1_3606b8f_20270102T032045.log` (Gate 1, Gate S, calibrations, all experiments) |
| Log 2 | `windows_version1_50be8cf_20270102T163158.log` (check of the stored runs; stopped at a faulty test) |
| Log 3 | `windows_version1_42fbf67_20270102T165627.log` (repeats, replays, verification, tables, figures, checks, dashboard) |
| Evidence folder | `results_42fbf67_20270102T165627` (decisions, plans, calibrations, replays, tables `160f9d126951fcbc`, figures) |
| Review log | `windows_review_*.log`, written by `version1_review_*.ps1`. **Not yet run when this was written** |

## 1. Checklist

| ID | Result | Evidence |
|---|---|---|
| ■ E1 full Windows suite | **PASS** at `3606b8f`; repetition on the final commit **OPEN** | Log 1: 3,116 passed, 3 known skips, 0 failed. The package is unchanged since; tests and scripts were added. Gate 2 is part of the review script |
| ■ E2 leakage tests | **PASS** | Part of the suite in Log 1; also breaks "first session of the change counted as before it" and "seed roles not checked" |
| ■ E3 Phase 3 and 4 reproduced | **PASS** | Log 1: 800 Phase 3 runs, tables reproduced, 40 of 40 repeated runs identical; 444 Phase 4 runs, 24 of 24 replays identical |
| ■ E4 deliberate breaks | **PASS** | Log 1: 20 of 20 and 21 of 21 detected (`windows_breaks_*.json`). The later repeats script was checked the same way on Linux only, by hand: 13 of 13 |
| ■ E5 budget rules | **PASS** | Log 3, tables: 1,660 of 1,660 within budget, 0 overruns; independent check 5,753 admissions |
| ■ E6 replays | **PASS** | Log 3: 170 of 170 identical |
| ■ E7 clean, committed state | **PASS** | Log 3: 1,804 runs "clean commit"; every run verified again, 0 failed |
| ■ E8 lock of the reserved data | **PASS** | Log 1 and 3: code identical to `f72c862`; requests for seeds 2000 and 900 refused; 752 real runs end before the reserved period |
| ■ E9 approved settings unchanged | **PASS** | Log 1 and 3: comparison with `f72c862` |
| ■ P5-1 Gate S before the strong runs | **PASS** | `version1/gate_s.json`, decided 05:54 IST; first strong run 08:54 IST. Ridge met S2 at its limit (8 of 10 seeds) |
| ■ P5-2 execution set complete | **PASS** | Log 3: 1,660 stored = frozen = approved; 0 failed, 0 omitted |
| ■ P5-3 numbers regenerated from runs | **PASS** | Log 3: 27,034 independent checks, 0 problems; the report is generated from the tables (`scripts/version1_report.py --check`) |
| ■ P5-4 kinds of runs counted separately | **PASS** | Report §2 |
| ■ P5-5 tests as planned and labelled | **PASS** | `statistical_tests.csv`: 87 comparisons, 81 tests, 6 without a test (fewer than six differing pairs) |
| ■ P5-6 controls reported | **PASS** | Report §4 |
| P5-7 budget cells informative | **PASS** | Log 3: count-only 6,540 blocks by count, 0 by time; time-only 0 and 6,750 |
| ■ P5-8 labels and open requirements | **PASS** | Every table row; report §10 |
| ■ P5-9 seed register | **PASS**, one deviation | Log 3 "seed roles". Deviation A-121: one demonstration run used seed 1000 before Gate S |
| ■ P6-1 fresh environment | **PASS** | Log 1 `.venv-v1`, Log 3 `.venv-dash`: new, from the hash-locked files, with the commands of README §7 and §8A |
| ■ P6-2 documented experiment in a fresh environment | **OPEN** | Passed on Linux. Windows: review script |
| ■ P6-3 engine without Streamlit | **PASS** | Log 1 and 3: Streamlit absent from the engine environment in which the whole suite ran |
| ■ P6-4 output contract | **PASS** | Schema and reader tests in the suite; 1,804 runs opened and checked |
| ■ P6-5 overhead summary | **PASS** | Section 3, `overhead_summary.csv` |
| ■ P6-6 reproducibility checklist | **PASS** | Section 2; open items are marked |
| ■ P7-1 displayed values equal engine values | **PASS** | Log 3: 28 tests |
| ■ P7-2 dashboard is read-only | **PASS** | Test "using the dashboard changes no file"; the reader has no function that writes or runs |
| ■ P7-3a views 1 to 7 | **PASS**, one gap | Log 3, 28 tests. Gap: "Drift events" shows alarms of P3 only, see section 4 |
| P7-3b views 8 to 10 | **PASS** | Same tests; no view is deferred |
| ■ P7-4 known changes and alarms separated | **PASS** | Tests "real data never shows a true change", "artificial runs say so" |
| ■ P7-5 report, slides, demonstration guide | **PASS** once the user has read them | Report, this document, [`DEMONSTRATION_GUIDE.md`](DEMONSTRATION_GUIDE.md), slides "Budget-aware model adaptation: Version 1 review" |
| P7-6 demonstration rehearsed, offline backup | **OPEN** | The commands run in the review script. The rehearsal by the speaker and a saved copy of the slides remain |

**No criterion failed.** Open: P6-2 (essential), the repetition of E1 on the final commit (essential), P7-6.

## 2. Reproducibility checklist

| Item | State | Evidence |
|---|---|---|
| Code | fixed | experiments `3606b8f`; repeats `42fbf67`; package identical |
| Data | fixed | build `build-20261219T135331Z-b39f2445`, hash in every run; not in the repository |
| Settings | fixed | `configs/`, hash in every run |
| Seeds | fixed | 910–919 Gate S, 1000–1009 experiments; 2000–2029 reserved and refused |
| Environment | fixed | 52 hash-locked packages, 0 mismatches |
| Forecasts and decisions from stored times | **identical** | 170 of 170 replays |
| New runs of P0 and P2 | P2 identical in 9 of 9 repeats | P0 was not among the repeats; review script |
| New runs of P1 and BAAP-v1 | **not always identical** | 9 of 15 repeats made other decisions, because fit times are measured again |
| Size of this effect on the error | **OPEN** | review script, `review_facts_*.json` |
| Stored results unchanged | checked | 22,643 files with the same hashes before and after the last steps |
| Another computer | **OPEN** | Results depend on one laptop |

## 3. Computational overhead

Report §9 and `overhead_summary.csv`. The budget charges candidate fits only: 0.1 % (Ridge), 22.6 % (random forest) and 27.6 % (gradient boosting) of all measured adaptation time. Starting one process per run is the largest part.

## 4. Known faults and deviations

1. `bama-v1 repeats` stops with a wrong message; `scripts/version1_repeats.py` replaces it (A-124). It stays because a change of the package would make the stored calibrations invalid.
2. The alarm inside BAAP-v1 is not counted in the column `alarms`, nor shown under "Drift events" and in the decision timeline. It is stored with every decision and shown under "Decisions and reasons". No comparison of errors is affected.
3. Seed 1000 was used once before Gate S (A-121).

## 5. Git

Branch `version-1-prototype`, started from GitHub `main` `f72c862`, local only. Nothing was pushed, merged or proposed.
