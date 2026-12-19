# NSE sample validation — discrepancy and corporate-action analysis

**Inputs (read-only):**
* the validation run `artifacts/nse_validation/reports/20261219T054135Z/` (tool 1.0.0; 330 pairs: 260 OK,
  68 CHECK, 2 NSE_MISSING);
* `data/raw/MANIFEST_validation.jsonl` (511 downloads, all HTTP 200);
* 60 NSE files (30 bhavcopies, 30 index files) for the 15 priority-A dates and their previous sessions;
* 451 Yahoo validation responses;
* the research build `build-20261219T050900Z-798cf288`;
* `configs/corporate_actions.csv`.

**Nothing was modified:** not raw data, not the tool's report, not the validation logic, not the dataset.
The statuses in §5 are a dry run. **Phase 1 was not complete when this was written** (it was completed and signed
off on 2026-12-19 at 19:29 IST, A-33; final figures in §7–§8 and PHASE_1_DECISION_AND_ACCEPTANCE_REPORT).

Scope: these are 15 sample dates. They label at most 1 % of the dataset as VERIFIED. They do **not** make the
Yahoo dataset officially validated (A-11 rule 6).

## 1. Summary

| Category | Rows | Flags carried | Verdict |
|---|---|---|---|
| **S** stale Yahoo rows (2025-03-18) | 10 | YAHOO_STALE_ZERO_VOLUME 10, CLOSE_MISMATCH 9, EVENT_FACTOR_MISMATCH 9 | **Genuine Yahoo defect.** NSE shows real trading (volumes 0.37–38 million; returns −0.73 % to +3.17 %). The build already marks these MISSING_DATA (R4). Correct |
| **B** historical price basis (RELIANCE, BHARTIARTL, TATASTEEL) | 41 | CLOSE_MISMATCH 41, VOLUME_MISMATCH 36 | **Not daily errors.** Yahoo back-adjusted these histories for rights issues and the demerger without split events. The gap is one constant per segment. Daily returns match NSE |
| **E1** rights events, Yahoo factor = official factor | 3 | EVENT_FACTOR_MISMATCH 3, CLOSE 2, VOLUME 1 | BHARTIARTL 2019-04-23, RELIANCE 2020-05-13, BHARTIARTL 2021-09-27: Yahoo's adjustment equals the standard NSE rights adjustment (log gap ≤ 4×10⁻⁷) |
| **E2** events, Yahoo factor ≠ official factor | 2 | EVENT_FACTOR_MISMATCH 2 | TATASTEEL 2018-01-31 (Yahoo ignored the partly-paid component) and RELIANCE 2023-07-20 (Yahoo's demerger factor ≠ the discovered-price factor). Yahoo's event-day returns are off by 1.09 % and 1.65 % |
| **P** previous NSE file not supplied | 11 | PREV_SESSION_DIFFERS 11 | 2024-10-31 for all 11 series. The 2024-10-30 file was not in the sample, so the tool skipped the return. Prices match exactly. Not a discrepancy |
| **N** index renamed | 2 | NSE_SYMBOL_MISSING 2 | NIFTY 2015-06-12/15. The 2015 NSE files call the index "CNX Nifty" (7,982.90 and 8,013.90, identical to Yahoo). It is a parser naming gap, not missing data |
| **Y** Yahoo NIFTY gap | 1 | YAHOO_NULL 1 | NIFTY 2016-08-12. Yahoo is null; NSE's official close is 8,672.15. This confirms the known R5 gap |
| **Total** | **70** (68 CHECK + 2 NSE_MISSING) | all 127 flags reconciled | |

Supporting checks:
* Yahoo values in the validation files equal the research build's values for all 318 shared pairs (largest
  difference 4×10⁻¹²). The other 11 pairs are 2024-11-01, the Muhurat session that the build removes.
* For the seven stocks without rights or demergers, excluding stale rows: closes match NSE within
  5.2×10⁻⁸ and volumes within 4.5×10⁻⁵.
* NIFTY: 27 index closes match within 4.8×10⁻⁸.
* Ordinary-day returns: the largest |ln implied factor| over 145 comparisons is 8.7×10⁻⁸.

## 2. Flag categories explained

**CLOSE_MISMATCH (52).** 41 are price basis (B). 9 are stale rows (S); RELIANCE's stale row is within
tolerance because its NSE price barely moved (−0.004 %). Two of the 41 basis cases are event days in E1. In
category B the relative gap is **one number per segment**:

| Stock | Segment | NSE / Yahoo | Explained by Yahoo factors after the segment |
|---|---|---|---|
| RELIANCE | before 2020-05-13 | 1.093694 | rights 0.990610 × demerger 0.923000 |
| RELIANCE | 2020-05-13 … 2023-07-19 | 1.083424 | demerger 0.923000 |
| BHARTIARTL | before 2019-04-23 | 1.109561 | rights 0.918178 × rights 0.981571 |
| BHARTIARTL | 2019-04-23 … 2021-09-24 | 1.018775 | rights 0.981571 |
| TATASTEEL | before 2018-01-31 | 1.049608 | rights 0.952737 |
| all three | after their last event | 1.000000 | — |

The tool converts Yahoo prices to the traded share basis using Yahoo **split** events only. These rights and
demerger adjustments have no split event, so older prices stay scaled. This is an **absolute price-basis
mismatch, not a return mismatch.** Treatment: compare returns; report the basis as a diagnostic (P-37).

**VOLUME_MISMATCH (37).** Every case is a basis case. Yahoo scales volume by the inverse factor, so the volume gap
equals the price gap (e.g. RELIANCE +9.369 %). BHARTIARTL's 2019–2021 segment (+1.88 %) falls below the 2 %
tolerance, which is why only 37 are flagged. Volume features use log differences within a window, so they are
unaffected. Treatment: diagnostic only.

**EVENT_FACTOR_MISMATCH (14).** 9 are stale rows (the "factor" is a missing price move). 5 are rights or demerger
days: Yahoo applied an adjustment while the tool expected 1 because Yahoo has no split event. Three equal the
official factor (E1); two do not (E2). See §3.

**PREV_SESSION_DIFFERS (11).** All on 2024-10-31 (10 stocks and NIFTY). That date was fetched only as the
session before the 2024-11-01 Muhurat sample. Its own previous session, 2024-10-30, was not downloaded, so the
tool's nearest NSE file (2024-10-28) differs from Yahoo's previous session (2024-10-30). Prices match within
4×10⁻⁸. The build's dry run verifies these returns through NSE's previous-close field.

**YAHOO_STALE_ZERO_VOLUME (10).** 2025-03-18. Yahoo shows O=H=L=C = previous close and volume 0 for all 10 stocks.
NSE shows full trading: ICICIBANK +3.17 %, LT +3.02 %, SUNPHARMA +2.52 %, TITAN +2.11 %, TATASTEEL +1.86 %,
MARUTI +1.38 %, HINDUNILVR +1.38 %, INFY +1.21 %, BHARTIARTL −0.73 %, RELIANCE −0.004 %. Treatment: keep
MISSING_DATA (R4). The NSE value is **not** substituted (A-11).

**NSE_MISSING (2) / NSE_SYMBOL_MISSING.** NIFTY 2015-06-12 and 2015-06-15. Present in NSE's file as "CNX Nifty".
Treatment: accept that name in both parsers (with approval).

**YAHOO_NULL (1).** NIFTY 2016-08-12: Yahoo null, NSE 8,672.15. Stays missing under R5 unless P-35 allows
official index closes.

## 3. Corporate-action validation

Method: the official adjustment factor (multiplier for pre-event prices) is compared with the factor Yahoo
applied, and the official adjusted event-day return with Yahoo's.
* Splits and bonuses use the ratio.
* Rights issues use NSE's F&O method: AF = (P − E)/P, E = Σ(P − Sᵢ)·Aᵢ/(ΣA + B), with P = NSE close on the last
  cum date.
* The demerger uses the special pre-open discovered price.

**Finding: NSE's previous-close field is not adjusted on ex-dates.** On all 8 event days, the field equals the raw
previous close, in both the legacy and UDiFF formats. DECISION_LOG B-09's assumption is therefore false, and the
current rule can never verify a rights issue or demerger.

| Event | Official factor (source of terms) | Yahoo factor | Event-day return: official / Yahoo | Finding |
|---|---|---|---|---|
| INFY 2015-06-15 bonus 1:1 | 0.500000 (ratio) | 0.500000 | +0.296 % / +0.296 % | matches |
| TATASTEEL 2018-01-31 rights 4:25 @510 + 2:25 @615 | **0.942411** (NSE F&O circulars; E = 44.680645 reproduces the circular's value exactly) | **0.952737** | −3.638 % / −4.727 % | **mismatch.** Yahoo's factor equals the fully-paid component alone; the partly-paid rights were ignored |
| BHARTIARTL 2019-04-23 rights 19:67 @220 | 0.918179 (NSE F&O circular FAOP40799 terms) | 0.918178 | −1.353 % / −1.353 % | matches |
| RELIANCE 2020-05-13 rights 1:15 @1,257 | 0.990610 (broker bulletin quoting NSE) | 0.990610 | +2.100 % / +2.099 % | matches; terms not yet from an official document |
| BHARTIARTL 2021-09-27 rights 1:14 @535 | 0.981571 (press/broker reports) | 0.981571 | −0.445 % / −0.445 % | matches; terms not yet official |
| TATASTEEL 2022-07-28 split 10:1 | 0.100000 | 0.100000 | +4.494 % / +4.494 % | matches |
| RELIANCE 2023-07-20 demerger (Jio Financial) | **0.907859** (2,580.00 / 2,841.85; NSE prev close confirmed, discovered price from press) | **0.923000** | +1.533 % / −0.121 % | **mismatch** |
| RELIANCE 2024-10-28 bonus 1:1 | 0.500000 | 0.500000 | +0.488 % / +0.488 % | matches |
| ICICIBANK 2017-06-20, LT 2017-07-13, RELIANCE 2017-09-07, INFY 2018-09-04 | — | — | — | **not sampled** (priority-B dates not downloaded) |

All 12 event-day returns **stay excluded** (as instructed).
* Recommended labels after approval: 2 × MISSING_EVENT_MISMATCH (TATASTEEL 2018, RELIANCE 2023).
* 6 candidates for VERIFIED: the 3 splits/bonuses now; the 3 rights issues once official NSE documents for their
  terms are on file. BHARTIARTL 2019's terms come from an NSE circular seen only as a search snippet.
* 4 events remain unverified (not sampled).

Consequences for the dataset:
* Yahoo's two wrong factors affect **only** those two event-day returns. Returns on other days are ratios within a
  constant basis, and the price checks above confirm them.
* Dividends on the same basis (cross-check passed in the build) keep total returns correct.

## 4. P-37 review and supporting tests

**Proposed P-37 (revised after this evidence):**
1. **Ordinary and dividend days.** The verdict comes from the **return**:
   * Primary check: implied factor exp(r_Yahoo − r_NSE) within 10⁻³ of 1, using NSE files for t and the previous
     regular session.
   * Fallback: Yahoo's return against ln(NSE close / NSE previous-close field), used only when no removed special
     session or holiday row lies between the two sessions.
   * The price-level and volume gaps become diagnostics. A basis must be constant between documented events, or
     it is flagged `UNEXPLAINED_BASIS`.
   * A dividend day is at most UNVERIFIED unless the dividend amount is checked (NSE corporate-action export).
2. **Share-basis event days.** Require Yahoo's factor to equal the **official** factor within 10⁻³ (log):
   * the split/bonus ratio from the registry;
   * the rights factor computed from official terms and NSE's last-cum close;
   * the official discovered price for demergers.

   Only terms from official NSE documents can give VERIFIED. A mismatch gives MISSING_EVENT_MISMATCH; no official
   terms give MISSING_UNVERIFIED_EVENT. The unadjusted previous-close criterion is dropped.

**Is it weaker on event days? No, it is stricter.** The current rule accepts a split day if Yahoo's return matches
Yahoo's own split ratio (self-referential), and cannot handle rights issues. The proposal compares against an
independent official factor, and it detects both E2 errors.

| Test (on the real NSE sample unless stated) | Current rule | P-37 | Expected |
|---|---|---|---|
| T1 basis-shifted ordinary days (41) | CONTRADICTS (false) | CONFIRMS; max \|ln factor\| 8.7×10⁻⁸ | CONFIRMS ✅ |
| T2 stale rows 2025-03-18 (9 with a price move) | CONTRADICTS | CONTRADICTS (factor gaps 0.73–3.2 %) | CONTRADICTS ✅ |
| T3 RELIANCE stale row (price unchanged) | CONFIRMS on price | CONFIRMS on price | stays MISSING_DATA through R4 (volume 0). The return check cannot see a zero-volume defect; R4 stays as a separate safeguard ✅ |
| T4 splits/bonuses (3) | CONFIRMS (Yahoo ratio) | CONFIRMS (official ratio), log gap ≤ 4×10⁻⁸ | CONFIRMS ✅ |
| T5 rights matching the official factor (3) | CONTRADICTS (unadjusted prev-close field) | CONFIRMS, log gap ≤ 4.1×10⁻⁷ | CONFIRMS when the terms are official ✅ |
| T6 events not matching (TATASTEEL 2018, RELIANCE 2023) | CONTRADICTS (for the wrong reason) | CONTRADICTS, log gap 1.09×10⁻², 1.65×10⁻² | CONTRADICTS ✅ |
| T7 event with no official factor | — | NONE → MISSING_UNVERIFIED_EVENT | ✅ (4 unsampled events) |
| T8 dividend days with a matching price return (BHARTIARTL 2016-08-11, 2018-01-30) | CONTRADICTS (basis) | price confirmed → UNVERIFIED (amount unchecked) | UNVERIFIED ✅ |
| T9 the day after a removed special session (synthetic case; none in the sample) | prev-field check used | prev-field check skipped | NONE (to add as a unit test) |
| T10 separation margin | — | ordinary ≤ 8.7×10⁻⁸ vs stale ≥ 7.3×10⁻³; tolerance 10⁻³ | clear separation ✅ |

Unit tests to add with the implementation (after approval):
* T1–T9 as fixtures;
* "previous-close field is unadjusted" fixture (split, rights);
* the "CNX Nifty" alias;
* the TERP / F&O factor formula reproducing E = 44.680645 for TATASTEEL;
* a registry schema test for rights terms and official-source class.

## 5. Updated status list (dry run; the dataset was not regenerated)

| Status (stock returns, 29,460) | Build (no NSE) | Current rules + NSE | P-37 + NSE |
|---|---|---|---|
| VERIFIED | 0 | 234 | **270** |
| UNVERIFIED | 29,416 | 29,144 | **29,146** |
| MISSING_DATA | 32 | 32 | 32 |
| MISSING_UNVERIFIED_EVENT | 12 | 4 | 10 |
| MISSING_EVENT_MISMATCH | 0 | 5 | 2 |
| MISSING_SOURCE_MISMATCH | 0 | **41 (false)** | 0 |

* Under the current rules, the 41 false MISSING_SOURCE_MISMATCH cases would remove 41 good returns, and three
  correctly adjusted rights days would be mislabelled.
* VERIFIED by stock (P-37): 25–28 sessions each.
* NIFTY: 12 index returns would be VERIFIED; 2015 needs the "CNX Nifty" alias.
* The full per-record list is in Appendix D (`docs/nse_validation_20261219/nse_dry_run_status_P37.csv`).

## 6. Recommended correction plan (each item needs your approval)

1. **P-37 (revised):** implement §4 in `data/nse.py` and `returns.py`, with tests T1–T9. Update B-09.
2. **P-38:** event verification requires official NSE documents for terms. Store the circulars under
   `data/raw/nse/circulars/`. Extend the registry with entitlement/issue-price columns and a source class.
3. **P-39:** "CNX Nifty" alias in the NSE tool and pipeline parsers (only affects 2015 files).
4. Relabel TATASTEEL 2018-01-31 and RELIANCE 2023-07-20 as MISSING_EVENT_MISMATCH. They stay excluded.
5. **You:** download the priority-B files. These cover ICICIBANK 2017-06-20, LT 2017-07-13, RELIANCE 2017-09-07,
   INFY 2018-09-04 and their previous sessions; adding 2024-10-30 is optional. Also download the NSE F&O
   adjustment circulars for RELIANCE 2020 and BHARTIARTL 2021 rights, and the NSE circular or press release
   with the RELIANCE 2023-07-20 discovered price.
6. After approval: regenerate a **new** build (raw files and existing builds untouched), rerun the tests, and
   report the new status counts.
7. Unchanged: R4 defects, R5 NIFTY gaps (P-35 pending), no hybrid records, all event days excluded until
   verified.

## 7. Approved and implemented (user approval 2026-12-19 11:28 IST → A-24–A-27)

**Status:** implemented in commit `baf4afb` (pipeline 1.1.0, tool 1.1.0); 120 tests pass, 2 skipped. The original
v1.0 report and all raw files are unchanged. Differences from the proposal in §4–§6:

* **RELIANCE 2023-07-20** stays `MISSING_UNVERIFIED_EVENT` (not mismatch) until the official discovered-price
  document is checked (A-27). Implemented as a general rule: a factor mismatch is a `MISSING_EVENT_MISMATCH` only
  if the official factor comes from an NSE source; with a press/broker factor it stays unverified with the flag
  `SUSPECTED_EVENT_MISMATCH`. New observation: the NSE bhavcopy on file shows an **opening price of 2,580.00** on
  2023-07-20, equal to the press discovered price. This corroborates the press figure but is not the official
  discovered-price document, so the classification is unchanged.
* **No event is VERIFIED** (A-25): no original NSE document is on file. The three splits/bonuses and three rights
  issues whose Yahoo factor equals the registry factor are flagged `FACTOR_MATCH_UNOFFICIAL`.
* §5's dry-run counts are confirmed by the real rebuild (cloud verification build
  `build-20261219T062147Z-df60cbe1`): stock returns **270 VERIFIED, 29,146 UNVERIFIED, 32 MISSING_DATA,
  11 MISSING_UNVERIFIED_EVENT, 1 MISSING_EVENT_MISMATCH**; NIFTY **13 VERIFIED, 2,921 UNVERIFIED, 12 MISSING_DATA**.
* One defect found and fixed while running on real data: index records have no previous-close field; in a frame
  that also contains bhavcopy rows this field is NaN, which the first implementation treated as a value. Regression
  test `test_index_rows_without_prev_field_in_a_mixed_frame`. The faulty attempt existed only in the cloud copy and
  was discarded before any output was kept.

**New validation report (tool 1.1.0, same 60 NSE files)**, copied to
`docs/nse_validation_20261219/implementation/validation_report_tool_v1.1/`: stocks 272 OK (incl. 2 dividend days
with `DIVIDEND_AMOUNT_UNCHECKED`), 7 EVENT_UNVERIFIED, 1 EVENT_MISMATCH, 10 YAHOO_INVALID, 10 SPECIAL_SESSION;
NIFTY 13 OK, 15 NO_RETURN_EVIDENCE, 1 YAHOO_INVALID, 1 SPECIAL_SESSION. The v1.0 result is kept per row
(`legacy_status`): 262 OK / 68 CHECK (the two former NSE_MISSING NIFTY rows now parse through the CNX Nifty alias).

**Does downloading 2024-10-30 resolve the previous-session warnings? Yes.** The 11 v1.0 `PREV_SESSION_DIFFERS`
warnings (10 stocks + NIFTY on 2024-10-31) arise because the nearest NSE file before 2024-10-31 is 2024-10-28,
while Yahoo's previous session is 2024-10-30. With the 2024-10-30 bhavcopy and `ind_close_all` on file:
(a) the v1.0-style flag disappears, because both previous sessions coincide; (b) the 10 stocks get a file-pair
check; today they already pass through NSE's previous-close field, whose 2024-10-31 values reproduce Yahoo's
2024-10-30 closes within the 10⁻³ tolerance; (c) NIFTY 2024-10-31 gets its first return check (today
`NO_RETURN_EVIDENCE`, because index files have no previous-close field). Optional (U-04).

**Outstanding user actions** (DECISION_LOG §5B; none has been obtained yet): U-01 priority-B files for ICICIBANK
2017-06-20 (+2017-06-19), LT 2017-07-13 (+2017-07-12), RELIANCE 2017-09-07 (+2017-09-06), INFY 2018-09-04
(+2018-09-03); U-02 official NSE documents for the RELIANCE 2020 and BHARTIARTL 2021 rights terms (and the cited
TATASTEEL/BHARTIARTL 2019 circulars as files); U-03 official RELIANCE 2023 discovered-price document; U-04
optional 2024-10-30 files; U-05 laptop rebuild with `scripts\phase1_nse_rebuild.ps1`.

## 8. Windows run and later decisions (2026-12-19 18:49–19:06 IST)

* The user re-ran the validation on Windows with tool 1.1.1 (commit `ecc8923`): report
  `artifacts/nse_validation/reports/20261219T132236Z`, the **NSE validation report of record**. Its statuses equal
  the cloud run in §7 (stocks 272 OK, 7 EVENT_UNVERIFIED, 1 EVENT_MISMATCH, 10 YAHOO_INVALID, 10 SPECIAL_SESSION;
  NIFTY 13 OK, 15 NO_RETURN_EVIDENCE, 1 YAHOO_INVALID, 1 SPECIAL_SESSION); file paths are '/'-separated (A-28).
* A-31: NSE's 2016-08-12 NIFTY close (8,672.15) stays evidence only; it is not substituted.
* A-32 adds two Muhurat sessions to the calendar; the NSE sample result is unchanged (330 of 330 rows identical
  when re-run with the new calendar in Claude's workspace), so no new NSE report is needed.
* Outstanding: U-01, U-02a, U-02b, U-02c, U-03, U-06 (DECISION_LOG §5B); optional U-04.

## Appendices

Appendices A–D (all 70 non-OK rows with Yahoo value, NSE value, relative difference, corporate action,
explanation and treatment; event factors; status totals; the per-record dry run) contain per-record market values.
They were moved unchanged to the local research record
`docs/nse_validation_20261219/NSE_VALIDATION_ANALYSIS_appendices_A-D.md` (2026-12-19), which is kept in the
author's local repository and backup and is not part of the public repository.
