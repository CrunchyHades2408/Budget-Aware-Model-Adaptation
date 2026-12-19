# Phase 1 — decision and acceptance report

**Date:** 2026-12-19. **Branch:** `phase-1-data-pipeline` (sign-off tag `phase-1-complete`).
**Phase 1 status: COMPLETE — signed off by the user on 2026-12-19 at 19:29 IST (A-33)**, with the data-quality
limitations of §7 explicitly accepted as disclosed research limitations. Phase 2 was authorized afterwards
(A-34, 19:42 IST); its implementation has **not** started (§9).

This report separates five things that must not be confused:

1. **Implemented and Windows-tested functionality** (§2)
2. **Sampled, NSE-verified records** (§4)
3. **Unverified historical records** (§4)
4. **Missing or excluded observations** (§5)
5. **Outstanding external evidence** — a continuing research backlog, not a Phase 1 condition (§7)

## 0. Sign-off (A-33)

| Item | Value |
|---|---|
| Sign-off | User, 2026-12-19 19:29 IST: "I accept the documented data-quality limitations and approve Phase 1 sign-off." Confirmed 19:34 IST |
| **Final build of record** | **`build-20261219T135331Z-b39f2445`** |
| Pipeline / commit | 1.1.2 / `08d5a3f` |
| Environment | Windows 11 (10.0.26300), Python 3.12.10, the author's laptop |
| Tests (Windows, same run) | **141 collected, 139 passed, 2 skipped, 0 failed** (`data/logs/pytest_20261219T134658Z.xml`) |
| NSE validation report of record | `artifacts/nse_validation/reports/20261219T132236Z` |
| Regular sessions / stock returns / NIFTY returns | **2,944 / 29,440 / 2,944** |
| Usable forecast origins | **27,587** |
| Integrity checks by Claude | output hashes match `build_manifest.json`; manifest hash matches `builds.jsonl`; the rebuild script confirmed 619 earlier files unchanged; data outputs equal the Linux verification build `…134146Z-a2638320` (max numeric difference 3.6×10⁻¹⁵) |

## 1. Identifiers

| Item | Identifier | Status |
|---|---|---|
| Yahoo download | `yahoo-yfinance-20261219T050833Z` | Windows, 11 of 11 series ACCEPTED; raw files write-once, hash-checked |
| **Build of record** | **`build-20261219T135331Z-b39f2445`** | **FINAL** — commit `08d5a3f`, pipeline 1.1.2, Windows 11, Python 3.12.10, with the A-32 calendar |
| **NSE validation report of record** | **`artifacts/nse_validation/reports/20261219T132236Z`** | **FINAL** — NSE tool 1.1.1, Windows, 60 official NSE files (15 priority-A date pairs); unchanged by A-32 (330 of 330 rows identical) |
| `build-20261219T132239Z-3b809033` | Windows, commit `ecc8923`, pipeline 1.1.1, calendar before A-32 | **SUPERSEDED** by the final build (kept unchanged) |
| `build-20261219T134146Z-a2638320` | Claude's Linux workspace, commit `1d80ac8`, pipeline 1.1.2 | **verification only** (never the build of record); data equal to the final build |
| `build-20261219T050900Z-798cf288` | Windows, commit `6bc558f`, pipeline 1.0.0, no NSE evidence | **SUPERSEDED** (kept unchanged) |
| NSE report `20261219T054135Z` | tool 1.0.0, Windows | **SUPERSEDED** by `20261219T132236Z` (kept unchanged) |

## 2. Functionality and tests

| Scope | Result | Where |
|---|---|---|
| **Final: Windows, commit `08d5a3f` (includes all A-24–A-32 changes)** | **141 collected, 139 passed, 2 skipped (network tests disabled), 0 failed** | `data/logs/pytest_20261219T134658Z.xml` (2026-12-19 19:17 IST); copy in `docs/test_outputs/windows_20261219/` |
| Final: Windows NSE tool self-test | all checks passed | `data/logs/phase1_nse_rebuild_20261219T134658Z.log` |
| Earlier Windows run, commit `ecc8923` | 140 collected, 138 passed, 2 skipped, 0 failed | `data/logs/pytest_20261219T131852Z.xml` |
| Earlier Windows run, commit `a1f7f34` | 119 passed, 1 failed (Windows path separators, fixed by A-28), 2 skipped | `data/logs/pytest_20261219T130614Z.xml` |
| Claude's Linux workspace, commit `1d80ac8` | 141 collected, 139 passed, 2 skipped, 0 failed | `docs/test_outputs/phase1_a29_a32/pytest_full.txt` |

All Phase 1 code, including the A-32 calendar change and the build-ID test added in `1d80ac8`, has passed on
Windows. Implemented: acquisition with provenance; write-once raw store; quality checks; calendar R1–R3 with listed
special sessions; cleaning R4–R5; corporate-action registry (schema v2) and NSE evidence (A-24–A-27); explicit
total returns with per-record status; NIFTY alignment; 18 leakage-safe features; A-21 partitions; reports and
diagnostics; canonical '/' provenance paths (A-28); referenced config files in the build ID (pipeline 1.1.2).

## 3. Approved decisions

All approvals are recorded in `docs/DECISION_LOG.md` §2. Phase 1 decisions:

| ID | Decision | Approved |
|---|---|---|
| A-10 – A-13 | universe (10 stocks + NIFTY 50), Yahoo primary + NSE validation without hybrid records, 2015-01-01 → latest session, Python 3.12 | Phase 0 |
| A-14 | Windows NSE validation procedure | Phase 0 |
| A-20 | explicit total return; event-day returns missing unless verified | Phase 0 |
| A-21 | partitions: warm-up 30 sessions; pool → 2018; validation 2019–2021; test 2022 → | Phase 0 |
| A-22 | venv + pip, hash-pinned Windows lock file | Phase 0 |
| A-24 | NSE evidence judged on the daily return; price basis as diagnostic; dividend amount needed for VERIFIED dividend days | 2026-12-19 11:28 |
| A-25 | event VERIFIED only with the original official NSE document on file; registry schema v2 | 11:28 |
| A-26 | "CNX Nifty" = NIFTY 50 in both parsers | 11:28 |
| A-27 | TATASTEEL 2018-01-31 MISSING_EVENT_MISMATCH; RELIANCE 2023-07-20 MISSING_UNVERIFIED_EVENT until the official document is checked | 11:28 |
| A-28 | canonical relative '/' paths in all serialized provenance | 18:40 |
| A-29 | tolerances frozen unchanged: Adj Close 10⁻⁴ (ordinary), 1.5·a·(\|r\|+a)+10⁻⁴ (dividend); NSE \|ln factor\| ≤ 10⁻³ kept as a separate check | 19:06 (wording clarified with the user) |
| A-30 | calendar provisional until the official NSE holiday list is checked | 19:06 |
| A-31 | NIFTY gaps stay excluded; no NSE substitution, fill or interpolation; 1,049 origins excluded | 19:06 |
| A-32 | 2017-10-19 and 2018-11-07 listed as Muhurat sessions; 2017-07-10 kept as a regular shortened session | 19:06 |
| A-33 | Phase 1 sign-off; data-quality limitations of §7 accepted | 19:29 |

Future decisions (not Phase 1 conditions): P-40 (OS-independent build-ID hash), P-26 (synthetic signal strength),
P-32 (feature-set freeze, before Phase 3), P-18 (non-blocking) and later-phase items (§9).

**A-29 evidence** (final build): ordinary days max |δ| = 6.2038×10⁻⁷ over 29,244 checked days (tolerance 10⁻⁴);
dividend days max δ/tolerance = 0.4965 over 152 days (tolerance 1.08×10⁻⁴ … 5.13×10⁻³). No record fails either
check. (The superseded build `…132239Z-3b809033` gave the same maxima over 29,264 ordinary days.)

## 4. Verification counts (final build `build-20261219T135331Z-b39f2445`)

| Stock returns | Count |
|---|---|
| **VERIFIED** (sampled NSE dates only, 15 date pairs) | **270** (24–28 per stock) |
| **UNVERIFIED** (usable historical records; passed every automated check; not compared with NSE) | **29,126** |
| MISSING_DATA | 32 |
| MISSING_UNVERIFIED_EVENT | 11 |
| MISSING_EVENT_MISMATCH | 1 |
| **Total** | **29,440** |

| NIFTY 50 index returns | Count |
|---|---|
| **VERIFIED** | **13** |
| **UNVERIFIED** | **2,919** |
| MISSING_DATA | 12 |
| **Total** | **2,944** |

| NSE report `20261219T132236Z` (330 pairs) | Stocks | NIFTY |
|---|---|---|
| OK (return matches NSE) | 272 (2 of them dividend days, amount unchecked → UNVERIFIED in the build) | 13 |
| EVENT_UNVERIFIED / EVENT_MISMATCH | 7 / 1 | – |
| YAHOO_INVALID / SPECIAL_SESSION | 10 / 10 | 1 / 1 |
| NO_RETURN_EVIDENCE | 0 | 15 |

The 283 VERIFIED returns rest on 15 sampled dates; they do **not** validate the Yahoo dataset as a whole (A-11).

**Usable forecast origins: 27,587** — initial pool 8,553, validation 7,117, test 11,917; 249 with a VERIFIED
target.

*Historical comparison — superseded build `…132239Z-3b809033` (calendar before A-32):* stock VERIFIED 270,
UNVERIFIED 29,146, MISSING_DATA 32, event days 12 (total 29,460); NIFTY 13 / 2,921 / 12; usable origins 27,607
(initial pool 8,573).

## 5. Missing and excluded observations (final build)

* **Yahoo defects (R4):** 2025-03-18 for all 10 stocks (stale, zero volume; NSE shows trading) and MARUTI
  2015-08-12. With the first session and the sessions after defects: 32 MISSING_DATA stock returns.
* **NIFTY gaps (A-31):** 2015-01-01, 2015-04-15, 2016-01-01, 2016-08-12, 2018-01-01, 2019-01-01 stay missing;
  12 NIFTY returns MISSING_DATA; 1,049 origins excluded for all stocks (`FEATURE_NAN:NIFTY_WINDOW`).
* **Corporate-action event days (A-20, A-25, A-27):** all 12 excluded — TATASTEEL 2018-01-31 mismatch; the other
  11 unverified (6 with factors that match but no original NSE document on file; 4 not sampled; RELIANCE
  2023-07-20 suspected mismatch). **None is VERIFIED.**
* **Calendar rows removed:** 11 (4 weekend rows, 6 listed Muhurat sessions including 2017-10-19 and 2018-11-07,
  1 holiday filler).
* **Other origin exclusions:** warm-up 300, other feature NaN 460, undefined targets 44 (22 after MISSING_DATA,
  11 + 1 after event days, 10 last session).

## 6. Calendar change and rebuild record (A-32 / P-36) — CLOSED

| Step | Record |
|---|---|
| Decision | A-32, 2026-12-19 19:06 IST: list 2017-10-19 and 2018-11-07 as Muhurat sessions; keep 2017-07-10 as a regular shortened session |
| Config change | `configs/calendar/nse_special_sessions.csv` + 2 rows (neither present before), commit `1d80ac8` |
| Build-ID fix | the build-ID hash covered `data.yaml` only, so a first verification attempt (uncommitted code, Claude's workspace only, discarded) got the same suffix as the build of record; pipeline 1.1.2 hashes the calendar lists and the registry into the build ID (test `test_calendar_file_change_changes_build_hash`) |
| Verification build | `build-20261219T134146Z-a2638320` (Linux, commit `1d80ac8`) |
| **Windows rebuild (U-07)** | **CLOSED:** `scripts\phase1_nse_rebuild.ps1 -SkipValidate` at commit `08d5a3f`, 2026-12-19 19:17–19:27 IST → `build-20261219T135331Z-b39f2445`; tests 139 passed, 2 skipped, 0 failed; 619 earlier files unchanged |
| Effect | regular sessions 2,946 → 2,944; stock-return rows 29,460 → 29,440 (20 rows of the two sessions removed); 20 returns of 2017-10-23 and 2018-11-09 recomputed from the previous regular session (all UNVERIFIED); 420 usable origins between 2017-10-18 and 2018-12-07 have changed feature windows or targets; usable origins 27,607 → 27,587; verification counts unchanged |
| NSE report | not re-run: the sample result is identical under the new calendar (330 of 330 rows) |
| Detail | `docs/phase1_decisions_20261219/p36_build_comparison.json` (verification build vs superseded build) |

## 7. Accepted limitations and continuing evidence backlog

**Accepted data-quality limitations (A-33; to be disclosed in every report and the research paper):**

1. Yahoo Finance remains the primary unofficial historical data source.
2. 29,126 stock returns remain UNVERIFIED against NSE.
3. Six missing NIFTY observations remain excluded, resulting in 1,049 excluded forecast origins.
4. All 12 corporate-action event-day returns remain excluded (Yahoo's adjustment is demonstrably wrong for
   TATASTEEL 2018 and probably for RELIANCE 2023; the registry may still miss events).
5. All 152 dividend days remain UNVERIFIED (amounts not checked against official NSE records).
6. The trading calendar remains provisional pending the official NSE holiday list (special sessions removed only
   when listed; attributions from secondary sources).
7. Historical price-basis differences for RELIANCE, BHARTIARTL and TATASTEEL remain documented diagnostics
   (returns unaffected).
8. The fixed 10-stock universe has survivorship and selection-bias limitations.

Also recorded: legacy provenance lines from the first NSE tool run use Windows backslashes (preserved unchanged,
A-28); the build-ID suffix differs by operating system for identical data (P-40, future work).

**Continuing research backlog (not a Phase 1 sign-off condition; absence disclosed; DECISION_LOG §5B):**

| ID | Item | Status |
|---|---|---|
| U-01 | Eight NSE files: ICICIBANK 2017-06-20 + 2017-06-19, LT 2017-07-13 + 2017-07-12, RELIANCE 2017-09-07 + 2017-09-06, INFY 2018-09-04 + 2018-09-03 | open |
| U-02a | Official RELIANCE 2020 rights-issue documentation | open |
| U-02b | Official BHARTIARTL 2021 rights-issue documentation | open |
| U-03 | Official RELIANCE 2023 demerger discovered-price documentation | open |
| U-02c | Original NSE circular files: TATASTEEL 2018 (FAOP36811/FAOP36862), BHARTIARTL 2019 (FAOP40799) | open |
| U-06 | Official NSE holiday list | open |
| U-04 | Optional: 2024-10-30 NSE files | open (optional) |
| U-05, U-07 | Windows rebuilds | **CLOSED** |

No corporate-action event may become VERIFIED without the original official NSE documentation (A-25).

## 8. Acceptance criteria (brief §15) — all met; limitations as accepted under A-33

| # | Criterion | Status |
|---|---|---|
| 1 | Repository and environment verified | ✅ Windows, hash-pinned lock file |
| 2 | 10 approved stocks + NIFTY 50 supported | ✅ |
| 3 | Yahoo acquisition works | ✅ Windows download ACCEPTED (limitation 1: unofficial source) |
| 4 | Raw data preserved | ✅ write-once, hash-checked; 619 earlier files unchanged in the final rebuild |
| 5 | Provenance recorded | ✅ manifests, canonical paths (A-28), config files in the build ID (note: P-40) |
| 6 | Data-quality checks execute | ✅ final Windows build |
| 7 | Trading-session alignment | ✅ A-32 calendar in the final build (limitation 6: provisional calendar) |
| 8 | Corporate actions follow A-20 | ✅ all 12 event days excluded (limitation 4; backlog U-01–U-03) |
| 9 | Adjusted return series generated | ✅ (limitations 2, 5) |
| 10 | Features respect availability | ✅ point-in-time and perturbation tests |
| 11 | Partitions follow A-21 | ✅ |
| 12 | Automated tests pass | ✅ Windows, `08d5a3f`: 139 passed, 2 skipped, 0 failed |
| 13 | Reports and diagnostics | ✅ final Windows build |
| 14 | NSE comparison with supplied files | ✅ priority-A applied (limitation 2; backlog U-01) |
| 15 | Documentation consistent | ✅ (final consistency cleanup) |
| 16 | Reproduction instructions verified | ✅ Windows script run end to end |

**Phase 1 completion approved by the user under A-33 (2026-12-19 19:29 IST).** The limitations above are accepted
research limitations; the backlog in §7 continues as research work outside the Phase 1 gate.

## 9. Phase 2 boundary

Phase 2 (synthetic drift simulation and delayed feedback) is **authorized** (A-34, 2026-12-19 19:42 IST) but its
implementation has **not started**; it begins with the Phase 2 work instructions. Decisions to settle at or before
its start:
P-40 (OS-independent build-ID hash), P-26 (synthetic signal strength); P-18 is non-blocking; P-32 is needed before
Phase 3. None of these is a Phase 1 blocker. The evidence backlog (§7) continues independently of Phase 2.
