# Data-quality report (Phase 1)

**Status: FINAL for Phase 1 — Phase 1 signed off on 2026-12-19 at 19:29 IST (A-33).** Final build of record
`build-20261219T135331Z-b39f2445` (Windows, pipeline 1.1.2); NSE report of record `20261219T132236Z`. The
limitations in §4 are **explicitly accepted by the user as disclosed research limitations**; the evidence backlog
stays open (DECISION_LOG §5B). Every build writes its own report:
`<data_dir>/processed/<build>/reports/data_quality_report.{md,json}`. **The final figures are in §4.** §3.1–3.7
are the historical record of how this state was reached; builds named there other than the final build are
superseded (kept unchanged).

## 1. Checks implemented (what runs on every build)

| Group | Check | Severity / effect | Module |
|---|---|---|---|
| Download | empty response, missing columns, unparseable dates, start/end gap, density, symbol, Adj Close present | blocking: download REJECTED or FAILED | `checks.py` |
| Structural | date format and parsing (IST calendar dates) | blocking at download | `sources/*`, `checks.py` |
| Structural | duplicate dates (identical → info, keep once; conflicting → error, observation invalid) | per row | `quality.py` |
| Structural | unsorted dates, long gaps > 5 days (unexpected frequency), dates outside the window | warning / info | `quality.py` |
| Structural | weekend rows (with or without data) | removed from the calendar (R2a) | `quality.py`, `calendar.py` |
| Structural | null rows, partial nulls, non-finite values | info / error | `quality.py` |
| Structural | incomplete current session | removed (R1: complete only after 16:00 IST) | `calendar.py` |
| Structural | special sessions: listed (removed, R2b), official holiday list (removed), low-volume weekday sessions (flagged `SUSPECTED_SPECIAL_SESSION`, kept until confirmed) | — | `calendar.py` |
| Structural | holiday fillers: no stock volume and NIFTY null (removed, R3) | — | `calendar.py` |
| Financial | non-positive prices; high < low; close outside [low, high] | error: observation invalid | `quality.py` |
| Financial | open outside [low, high]; Adj Close above close | warning (open is not used) | `quality.py` |
| Financial | negative volume (error); missing or zero volume (warning: volume features undefined) | — | `quality.py`, `clean.py` |
| Financial | stale rows: O=H=L=C = previous close with zero volume while the market traded → data defect (R4, `MISSING_DATA`); unchanged close for 3+ rows with volume → warning | — | `clean.py`, `quality.py` |
| Financial | discontinuities: \|r\| > 0.15 flagged `EXTREME_RETURN` (R7, kept); Adj Close cross-check deviations flagged (possible missing dividend) | flag | `returns.py` |
| Corporate actions | event classification, NSE evidence, status rules | see CORPORATE_ACTION_AUDIT.md | `corporate_actions.py`, `nse.py`, `returns.py` |
| Alignment | NIFTY missing on a regular session (R5): never imputed; every origin whose NIFTY window is incomplete is excluded for all stocks and strategies | — | `clean.py`, `features/core.py` |
| Integrity | raw files re-hashed against the manifest before every build; outputs hashed into `build_manifest.json` | blocking | `raw_store.py`, `pipeline.py` |

No forward-filling, interpolation or artificial sessions anywhere. Returns are never computed across a missing
session.

## 2. Expected issues from the Phase 0 probe (hypotheses for the real run, not results)

| Expected | Dates (2015+) | Expected handling |
|---|---|---|
| empty weekend row | 2015-02-28 | R2a |
| weekend special sessions | 2019-10-27, 2020-11-14, 2025-02-01 | R2a (also listed) |
| weekday Muhurat rows | 2021-11-04, 2022-10-24, 2024-11-01, 2025-10-21 (listed, unverified); other years should be flagged by the low-volume detector | R2b / flag |
| holiday filler | 2026-01-15 | R3 |
| market-wide Yahoo defect | 2025-03-18 | R4 for each frozen stock (NIFTY moved) |
| stock defect | MARUTI 2015-08-12 | R4 |
| NIFTY nulls on trading days | 2015-01-01, 2015-04-15, 2016-01-01, 2016-08-12, 2018-01-01, 2019-01-01 | R5 |
| NIFTY volume zero on many rows | — | never used (R6) |

## 3. Real-data results

### 3.1 First real build (`build-20261219T050900Z-798cf288`, Windows, pipeline 1.0.0)

Full review: `docs/PHASE_1_REAL_DATA_REVIEW.md`. 2,946 regular sessions (2015-01-01 → 2026-12-18); 9 calendar
rows removed [corrected 19:06 IST: earlier text said 11]; 11 Yahoo defects (R4: 2025-03-18 for all stocks, MARUTI 2015-08-12); 6 NIFTY gaps (R5) removing
1,049 origins; stock returns 29,416 UNVERIFIED, 32 MISSING_DATA, 12 MISSING_UNVERIFIED_EVENT; 27,607 usable
origins. No NSE evidence was applied in this build.

### 3.2 NSE priority-A sample (15 date pairs, 60 official files)

Analysis: `docs/NSE_VALIDATION_ANALYSIS.md`. Tool 1.1.0 on the same files (report copied to
`docs/nse_validation_20261219/implementation/validation_report_tool_v1.1/`):

| Status (tool 1.1.0) | Stocks | NIFTY 50 |
|---|---|---|
| OK (daily return equals NSE within 10⁻³ log) | 272 (incl. 2 dividend days, amount unchecked) | 13 |
| EVENT_UNVERIFIED / EVENT_MISMATCH | 7 / 1 | – |
| YAHOO_INVALID (stale 2025-03-18; NIFTY null 2016-08-12) | 10 | 1 |
| SPECIAL_SESSION (2024-11-01 Muhurat) | 10 | 1 |
| NO_RETURN_EVIDENCE (index files have no previous-close field) | 0 | 15 |

On OK rows the largest |ln implied factor| is 9.4×10⁻⁸; the stale rows deviate by 7.3×10⁻³ to 3.2×10⁻² (T10).
The historical price level differs from NSE by a constant basis for RELIANCE, BHARTIARTL and TATASTEEL before
their rights issues/demerger (`PRICE_BASIS_DIFF`, diagnostic only); no `UNEXPLAINED_BASIS` was found.

### 3.3 Build with the approved rules (pipeline 1.1.0, cloud verification build)

`build-20261219T062147Z-df60cbe1`: same download, code commit `baf4afb` (clean). Built in Claude's workspace from
byte-identical copies of the raw files, so that the corrected code could be checked before the laptop run (U-05);
the laptop rebuilds later superseded it (historical; final build in §4). Safeguard checks:
`docs/nse_validation_20261219/implementation/implementation_verification.json`.

| Stock returns (29,460) | Previous build | New build |
|---|---|---|
| VERIFIED | 0 | **270** (24–28 per stock) |
| UNVERIFIED | 29,416 | 29,146 |
| MISSING_DATA | 32 | 32 |
| MISSING_UNVERIFIED_EVENT | 12 | 11 |
| MISSING_EVENT_MISMATCH | 0 | 1 (TATASTEEL 2018-01-31) |
| MISSING_SOURCE_MISMATCH / MISSING_DIVIDEND_INCONSISTENT | 0 / 0 | 0 / 0 |

| NIFTY 50 index returns (2,946; counted separately) | Previous build | New build |
|---|---|---|
| VERIFIED | 0 | **13** |
| UNVERIFIED | 2,934 | 2,921 |
| MISSING_DATA | 12 | 12 |

* No usable return was lost or gained; usable values are identical (max |Δ| 1.4×10⁻¹⁷); features and targets are
  unchanged (max |Δ| 3.6×10⁻¹⁵); usable origins stay 27,607 (249 of them now have a VERIFIED target).
* The 41 basis-shifted rows no longer create missing returns (39 VERIFIED, 2 dividend days UNVERIFIED).
* The 10 stale rows of 2025-03-18 stay MISSING_DATA (R4), whatever NSE shows; NSE values are never substituted.
* All 152 dividend days stay UNVERIFIED: no NSE corporate-action amounts have been supplied.
* All 12 event days stay excluded (11 MISSING_UNVERIFIED_EVENT, 1 MISSING_EVENT_MISMATCH).
* **Scope:** 283 VERIFIED returns rest on 15 sampled dates. This does not validate the Yahoo dataset as a whole
  (A-11 rule 6); 29,146 stock returns remain UNVERIFIED (usable, labelled as such).

### 3.4 Open items before the data-quality gate (historical, as of 11:28 IST; all resolved, decided or moved to the evidence backlog — see §4)

Official NSE documents (U-02, U-03), priority-B NSE files (U-01), optional 2024-10-30 files (U-04), the laptop
rebuild (U-05), the holiday list (V-04), and decisions P-33 (tolerances), P-34/P-36 (calendar), P-35 (NIFTY gaps).

### 3.5 Windows build with the A-24–A-28 code (`build-20261219T132239Z-3b809033`) — SUPERSEDED by the final build (§4)

Run by the user with `scripts\phase1_nse_rebuild.ps1` at commit `ecc8923` (Windows 11, Python 3.12.10):
pytest 140 collected, **138 passed, 2 skipped, 0 failed**; NSE tool self-test passed; NSE report
`artifacts/nse_validation/reports/20261219T132236Z` (tool 1.1.1); 587 earlier files unchanged (script check).
Checked by Claude (read-only): the 8 output hashes re-checked match `build_manifest.json`; the manifest hash matches
`builds.jsonl`; stock/NIFTY statuses, returns, features and origins equal the cloud verification build of the same
code (max numeric difference 3.6×10⁻¹⁵); provenance paths are '/'-separated.

### 3.6 Approved data decisions (A-29–A-32, 19:06 IST)

* **A-29 tolerances frozen unchanged.** Adj Close cross-check: ordinary days 10⁻⁴ (observed max |δ| 6.2038×10⁻⁷
  over 29,264 days); dividend days 1.5·a·(|r|+a)+10⁻⁴ (observed max δ/tolerance 0.4965 over 152 days). Separate
  check: NSE return/event-factor |ln factor| ≤ 10⁻³ (A-24).
* **A-30 provisional calendar.** The official NSE holiday-list cross-check (V-04, U-06) has not been done; this is an
  accepted, disclosed limitation (A-33) and the list stays in the evidence backlog. Weekday
  special sessions are removed only when listed with a source (9 listed, all `unverified`); holiday fillers are
  found by rule R3; the holiday file is empty. Complete official calendar verification is **not** claimed.
* **A-31 NIFTY gaps.** The 6 missing NIFTY observations stay missing (no NSE substitution, no forward-fill or
  interpolation); 12 NIFTY returns are MISSING_DATA and 1,049 forecast origins are excluded
  (`FEATURE_NAN:NIFTY_WINDOW`). NSE's 2016-08-12 close (8,672.15) is reported as evidence only.
* **A-32 special sessions.** 2017-10-19 and 2018-11-07 (Muhurat) are now listed; 2017-07-10 (NSE outage,
  shortened) stays regular and remains flagged as a low-volume session.

**Did A-32 require a new build? Yes.** Cloud verification build `build-20261219T134146Z-a2638320` (commit
`1d80ac8`, pipeline 1.1.2, same raw files) vs the then build of record `…132239Z-3b809033` (now superseded):

| Quantity | `…132239Z-3b809033` (Windows, SUPERSEDED) | `…134146Z-a2638320` (A-32, verification; equal to the final build) |
|---|---|---|
| Regular sessions | 2,946 | 2,944 |
| Stock-return rows | 29,460 | 29,440 |
| Stock VERIFIED / UNVERIFIED / MISSING_DATA / MISSING_UNVERIFIED_EVENT / MISSING_EVENT_MISMATCH | 270 / 29,146 / 32 / 11 / 1 | 270 / 29,126 / 32 / 11 / 1 |
| NIFTY VERIFIED / UNVERIFIED / MISSING_DATA | 13 / 2,921 / 12 | 13 / 2,919 / 12 |
| Usable forecast origins | **27,607** | **27,587** |
| Origins excluded by NIFTY windows | 1,049 | 1,049 |

The 20 rows of the two Muhurat sessions are removed; the 20 returns of the next sessions (2017-10-23,
2018-11-09) are recomputed from the previous regular session (all UNVERIFIED); 420 usable origins between
2017-10-18 and 2018-12-07 have changed feature windows or targets; no other value changes
(`docs/phase1_decisions_20261219/p36_build_comparison.json`). The NSE sample result is identical under the new
calendar (330 of 330 rows), so report `20261219T132236Z` stays current. **The Windows rebuild (U-07) is CLOSED:**
it produced the final build of record `build-20261219T135331Z-b39f2445` (§4), whose data equal the verification
build.

### 3.7 Record categories at 19:06 IST (superseded build `…132239Z-3b809033`; A-32 effect in brackets — the bracketed values are the final figures, §4)

| Category | Stocks | NIFTY 50 |
|---|---|---|
| Sampled, NSE-verified returns (15 sample date pairs only) | 270 | 13 |
| Unverified historical returns (usable, passed every automated check) | 29,146 (29,126) | 2,921 (2,919) |
| Missing: Yahoo defects / first session / sessions after defects (MISSING_DATA) | 32 | 12 (6 gaps) |
| Missing: corporate-action event days (11 unverified + 1 mismatch) | 12 | – |
| Excluded calendar rows (weekend, listed special sessions, holiday filler) | 9 rows (11) | same calendar |
| Usable forecast origins | 27,607 (27,587) | – |

Evidence backlog (continuing research work, not a Phase 1 condition): U-01 (eight NSE files for the four unsampled events), U-02a/U-02b (official
RELIANCE 2020 and BHARTIARTL 2021 rights documents), U-02c (original TATASTEEL 2018 and BHARTIARTL 2019
circular files), U-03 (official RELIANCE 2023 discovered price), U-06 (official NSE holiday list); optional U-04.

## 4. Final Phase 1 state and accepted limitations (A-33, 2026-12-19 19:29 IST)

**Final build of record `build-20261219T135331Z-b39f2445`** (pipeline 1.1.2, commit `08d5a3f`, Windows 11, Python
3.12.10; tests 141 collected, 139 passed, 2 skipped, 0 failed); NSE report of record
`artifacts/nse_validation/reports/20261219T132236Z`; 2,944 regular sessions. Its data outputs equal the A-32
verification build of §3.6. The data-quality gate is **signed off** (A-33); the Windows rebuild U-07 is **closed**.

| Category | Stocks | NIFTY 50 |
|---|---|---|
| Records | 29,440 | 2,944 |
| Sampled, NSE-verified (15 date pairs) | 270 | 13 |
| Unverified historical (usable) | 29,126 | 2,919 |
| MISSING_DATA | 32 | 12 |
| Corporate-action event days excluded (11 unverified + 1 mismatch) | 12 | – |
| Usable forecast origins | 27,587 | – |

**Accepted limitations** (user, A-33; disclose, do not conceal or silently resolve):

1. Yahoo Finance remains the primary unofficial historical data source.
2. 29,126 stock returns remain UNVERIFIED against NSE.
3. Six missing NIFTY observations remain excluded → 1,049 excluded forecast origins.
4. All 12 corporate-action event-day returns remain excluded.
5. All 152 dividend days remain UNVERIFIED (amounts not checked against official NSE records).
6. The trading calendar remains provisional pending the official NSE holiday list.
7. Historical price-basis differences for RELIANCE, BHARTIARTL and TATASTEEL remain documented diagnostics.
8. The fixed 10-stock universe has survivorship and selection-bias limitations.

**Continuing evidence backlog** (open and disclosed; not a Phase 1 sign-off condition): U-01 four unsampled event dates + previous sessions (eight NSE files);
U-02a RELIANCE 2020 rights; U-02b BHARTIARTL 2021 rights; U-03 RELIANCE 2023 discovered price; U-02c original
TATASTEEL 2018 and BHARTIARTL 2019 circulars; U-06 official NSE holiday list.

**Reproducibility note (P-40, future work — a Phase 2 entry decision, not a Phase 1 blocker):** the build-ID suffix differs between Windows (`b39f2445`) and Linux
(`a2638320`) for identical data, because Git checks out the config CSVs with CRLF line endings on Windows. Data
outputs are unaffected.

