# Phase 1 — review of the first real-data build

**Build:** `build-20261219T050900Z-798cf288`, from download `yahoo-yfinance-20261219T050833Z` (Windows,
Python 3.12.10, code commit `6bc558f`). **Reviewed:** 2026-12-19, read-only. Every file was copied from the
user's repository and re-checked independently. Nothing in the raw data or the methodology was changed.
**Phase 1 status at the time of this review: IN PROGRESS** (DECISION_LOG §8). *Later: Phase 1 COMPLETED on
2026-12-19 19:29 IST (A-33); this build is superseded by `build-20261219T135331Z-b39f2445`.*

## 1. Integrity (all correct)

| Check | Result |
|---|---|
| Windows install and tests (V-10) | 83 tests, 0 failures, 0 errors, 2 skipped (`data/logs/pytest_20261219T050317Z.xml`); lock-file versions installed (numpy 2.5.5, pandas 3.1.2, yfinance 1.9.0, …) |
| Yahoo download on Windows (V-05) | 11 of 11 series ACCEPTED on the first attempt, 10:38–10:39 IST; stocks 2,955 rows (2015-01-01 → 2026-12-18), NIFTY 2,954 rows (2015-01-02 → 2026-12-18) |
| Raw files vs manifest | 44 of 44 SHA-256 hashes match `raw_downloads.jsonl` |
| Build outputs vs `build_manifest.json` | 14 of 14 hashes match; `builds.jsonl` hash of the manifest matches |
| Code state | branch `phase-1-data-pipeline` at `6bc558f`. The manifest's `dirty: true` comes only from the three new, untracked `data/manifests/*.jsonl` files; no tracked file was modified |
| Real data, not fixtures | Yahoo metadata (`exchangeName` NSI, INR, Asia/Kolkata). No fixture signature: no 2015-03-25 special session, no fixture registry rows, no duplicate TITAN row. Closes equal the values the Phase 0 browser probe retrieved independently on 2026-12-18 (TATASTEEL 95.94 → 100.35 on 2022-07-27/28; RELIANCE 1311.51 → 1309.93 on 2023-07-19/20). Tests write only to temporary folders |

## 2. Dataset

* **Calendar:** 2,946 regular sessions, 2015-01-01 → 2026-12-18. 9 rows removed [corrected 2026-12-19 19:06 IST; this line first said 11; the list below has 9]: 4 weekend rows
  (2015-02-28 empty; 2019-10-27, 2020-11-14, 2025-02-01 with data), 4 listed Muhurat sessions (2021-11-04,
  2022-10-24, 2024-11-01, 2025-10-21) and 1 holiday filler (2026-01-15). 3 sessions are flagged (§5).
* **Returns:** 29,460 = 2,946 × 10 stock-sessions.

| Status | Count | Meaning |
|---|---|---|
| UNVERIFIED | 29,416 | usable; no NSE file supplied yet (29,264 ordinary days + 152 cash-dividend days) |
| MISSING_DATA | 32 | 10 first-session rows (2015-01-01 has no previous session) + 11 Yahoo defects + the 11 sessions after them |
| MISSING_UNVERIFIED_EVENT | 12 | the 12 share-basis event days in the registry |
| VERIFIED / other MISSING_* | 0 | nothing can be VERIFIED without NSE files; no dividend or Adj Close inconsistency was found |

* **Why 29,416 UNVERIFIED is expected:** "UNVERIFIED" is a label, not a defect. These returns passed every
  automated check, and they are usable. They stay unverified because no official NSE file has been compared
  yet (every `nse_outcome` = NONE). NSE files will upgrade only the sampled records to VERIFIED (A-11 rule 6).
* **Dividends:** 155 Yahoo dividend events. 152 fall on ordinary sessions (all UNVERIFIED, all passing the
  Adj Close cross-check at ≤ 0.50 of the tolerance). 3 fall on bonus ex-dates (ICICIBANK 2017-06-20, INFY
  2015-06-15, LT 2017-07-13), so those days are share-basis events and missing. Yahoo dividends are on the
  adjusted share basis (e.g. ICICIBANK 4.545455 = 5/1.1 after the 1:10 bonus).
* **Adj Close cross-check on ordinary days:** largest |δ| = 6.2×10⁻⁷ (median 5.4×10⁻⁸), far below the 10⁻⁴
  tolerance. There is no sign of a dividend that Yahoo omitted but adjusted for.
* **Extreme returns (|r| > 0.15, kept, R7):** 7. Three are COVID 2020-03-23 (ICICIBANK, MARUTI, LT); the others
  are INFY 2019-10-22, SUNPHARMA 2015-07-21, TITAN 2017-06-05 and 2017-11-06. All are unverified magnitudes.

## 3. Missing records (items 4–5)

* **Yahoo defects (R4), 11:** 2025-03-18 for all 10 stocks (O=H=L=C = previous close, volume 0, while NIFTY
  traded), plus MARUTI 2015-08-12. Each removes that session's return and the next one. Both dates were
  predicted by Phase 0, and both are on the NSE sample list.
* **NIFTY gaps (R5), 6:** 2015-01-01, 2015-04-15, 2016-01-01, 2016-08-12, 2018-01-01, 2019-01-01, the exact
  Phase 0 list. The stocks traded on every one, so these are Yahoo gaps. Each gap removes two NIFTY returns,
  and through the 20-session NIFTY windows about 21 origins **for every stock**. In total this is **1,049
  excluded origins** (`FEATURE_NAN:NIFTY_WINDOW`). Decision P-35.

## 4. Features, leakage and origins (items 7, 9)

* All 18 features were recomputed independently, for 4,000 random origins, with a reference that only reads
  sessions ≤ t. The largest difference is 7×10⁻¹⁵, with identical NaN patterns.
* For all 29,460 rows, the target equals the usable return of the next regular session, and `target_date` is
  that session.
* Partition labels match an independent assignment (warm-up 30; pool 956; validation 739; test 1,221
  sessions). The test period starts 2022-01-03, the first session of 2022.
* **Usable origins: 27,607, confirmed.** An independent mask (not warm-up, all 18 features, target defined)
  equals `origin_ok` row for row. The arithmetic is 29,460 − 300 warm-up − 1,049 NIFTY window − 460 other
  feature windows − 22 targets missing data − 12 targets on events − 10 last session = 27,607. By partition:
  8,573 / 7,117 / 11,917. By stock: 2,704 (RELIANCE, 3 events) to 2,788.
* Leakage: the independent recomputation, the target check, and the offline point-in-time and
  future-perturbation tests (which also passed on Windows) show no use of future data. The data layer fits
  nothing.

## 5. Suspected special sessions (item 6)

| Date | Relative volume | Evidence found (web search 2026-12-19, snippets) | Proposed handling |
|---|---|---|---|
| 2017-10-19 | 0.152 | NSE circular CMTR35993: Diwali Muhurat session, 18:30–19:30 | list as special session (remove) |
| 2018-11-07 | 0.097 | broker bulletin and press quoting NSE: Muhurat session on 7 Nov 2018 | list as special session (remove) |
| 2017-07-10 | 0.215 | press: NSE technical outage; trading resumed about 12:30 after about three hours | **keep** as a regular (shortened) session |

Applying this changes the calendar config, so it is decision P-36.

## 6. Corporate actions (item 8)

All 12 events are `MISSING_UNVERIFIED_EVENT`. All need NSE bhavcopy for the ex-date **and** the previous session:

* Yahoo split events agree with the registry (7): INFY 2015-06-15 and 2018-09-04, ICICIBANK 2017-06-20,
  LT 2017-07-13, RELIANCE 2017-09-07 and 2024-10-28, TATASTEEL 2022-07-28.
* No Yahoo split event (5), the highest priority: TATASTEEL 2018-01-31 (rights), BHARTIARTL 2019-04-23 and
  2021-09-27 (rights), RELIANCE 2020-05-13 (rights) and 2023-07-20 (demerger).
* No Yahoo split event appeared that is missing from the registry.

**Data-quality finding (needs a fix before NSE files are applied, decision P-37).** Yahoo has also adjusted the
RELIANCE, BHARTIARTL and TATASTEEL histories for rights issues or the demerger, without recording a split event.
Evidence:
* fractional historical dividends (RELIANCE 2.476525, BHARTIARTL 2.000791, TATASTEEL 0.762189);
* RELIANCE's 2023-07-19 close × 2 = 2,623.03, against the press-reported NSE close of 2,841.85.

Ratio-based returns are unaffected, and the dividend basis is consistent (cross-check passed). But the
pipeline's NSE **price-level** check multiplies Yahoo closes by split factors only. It would therefore flag
ordinary days before those events as `MISSING_SOURCE_MISMATCH` once NSE files are supplied. Proposed fix: base
the verdict on the return-level checks, and keep the price-level difference as a reported diagnostic.
Not changed without approval (B-09).

## 7. Decisions and actions needed

* **P-33 (tolerances):** the evidence supports freezing them as they are (ordinary-day δ ≤ 6.2×10⁻⁷; dividend
  days ≤ 0.50 of the tolerance).
* **P-35 (NIFTY gaps):** keep excluding the 1,049 origins (current; strict no-hybrid A-11), or allow official
  NSE index closes for the 6 dates as an explicitly labelled exception for the benchmark feature only.
* **P-36 (calendar):** list 2017-10-19 and 2018-11-07 as special sessions; keep 2017-07-10.
* **P-37 (NSE check):** approve the proposed fix before NSE evidence is applied.
* **User:** NSE sample files (15 priority-A dates, including the 5 events without a Yahoo split event).
  Optionally: corporate-action exports and the holiday list.
* Minor: the diagnostics chart title says "split/bonus-adjusted"; for three stocks Yahoo's basis also includes
  rights/demerger adjustments (wording fix only).
