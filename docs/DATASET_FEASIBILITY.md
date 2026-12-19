# Dataset Feasibility (Phase 0, Workstream D: decisions D-01, D-02, D-03, D-04)

**Status (updated 2026-12-18, final Phase 0 decisions):** D-01 universe **APPROVED** (A-10), D-02 source strategy
**APPROVED** (A-11), D-03 range **APPROVED: 2015-01-01 → latest complete and verified session** (A-12). D-04 adjustment
method **APPROVED** (A-20; FORECASTING_MODEL_DESIGN §2A). NSE validation **BLOCKED** until the user runs
`tools/nse_validation` (V-01).
**Note on windows:** sections 3–7 report Phase 0 *probe evidence* over 2007-09-17 → 2026-12-17, the full common
history checked at the time. The approved study window is **2015-01-01 onward**. Section 5A lists what applies
inside it.
**Evidence:** `phase0_feasibility/d01_d03_data/` (browser_probe.js, probe_results.json, quality_summary.csv,
NETWORK_LOG.md).
**Retrieval timestamp of all real-data evidence:** 2026-12-18T09:35:14Z (15:05 IST), via the Claude desktop app's
built-in browser on the user's laptop network.

Legend: **[VERIFIED]** = observed in this session's probe. **[UNVERIFIED]** = not checked, or could not be checked.
**[PROPOSED]** = recommendation awaiting approval.

---

## 1. Summary

| Question | Finding |
|---|---|
| Is any free source reachable? | **Yes.** Yahoo Finance chart endpoint (via the user's browser) returned daily OHLCV, adjusted close, dividends and splits for NIFTY 50 and all 20 candidate stocks. [VERIFIED] |
| Common history with NIFTY 50 | 2007-09-17 → 2026-12-17: **4,754 calendar rows**, identical date set across all 21 series, no duplicate dates. [VERIFIED] |
| Data quality | Usable, but **not clean**: weekend rows (empty, and special sessions with data), Diwali *Muhurat* special sessions, holiday filler rows, **one market-wide missing session (2025-03-18)**, isolated stock-specific stale rows, NIFTY gaps, **one unadjusted demerger (ITC, 2025-01-06)**. Cleaning and validation rules are needed (§6). [VERIFIED] |
| NSE official data (bhavcopy) | **Not verified.** Blocked from the shells; the browser could not fetch it (cross-origin). [UNVERIFIED] |
| Source strategy | **APPROVED (A-11):** Yahoo Finance primary; official NSE files for independent validation; no hybrid records; verified vs unverified records labelled (§4). |
| Study window | **APPROVED (A-12):** 2015-01-01 → latest complete and verified session (Phase 0 snapshot end 2026-12-17) (§9). |

## 2. Sources considered (D-02)

| Source | Access tested | Result | Adjusted prices | Volume | Licensing / terms (as found) | Assessment |
|---|---|---|---|---|---|---|
| **Yahoo Finance** chart endpoint (`query1.finance.yahoo.com/v8/finance/chart`; `yfinance` wraps the same service) | Browser: yes. Shells: blocked | **Works** in the browser (§3) | `adjclose` (split + dividend adjusted, backward) and `close` (split-adjusted). [VERIFIED by Tata Steel split check, §7] | Yes for stocks. NIFTY volume is zero on 1,333 of 4,754 rows, so **unusable**. [VERIFIED] | Unofficial, undocumented endpoint. The yfinance README states the Yahoo! finance API is *intended for personal use only* and points users to Yahoo's terms. **No redistribution** of downloaded data. | Feasible for reproducible *personal research* if raw data stay out of Git and are re-downloaded by script. Quality defects exist (§6). |
| **NSE bhavcopy / historical reports** (`nsearchives.nseindia.com`, `nseindia.com`) | Shells: blocked. Browser: page loaded, file fetch failed | **Not verified** | Raw (unadjusted) prices. Adjustment would have to be rebuilt from corporate-action files | Yes | Official source. NSE has a Data Usage and Sharing Policy, and its site disclaimer says research-oriented data access is restricted to individuals from accredited academic institutions and research bodies. Redistribution needs NSE Data permission. Automated download terms **not reviewed in full**. | Best authority for validation. Requires a user-run download or manual sample files. |
| **NIFTY Indices** (niftyindices.com) historical index data | Shells: blocked. Browser: not tried | Not verified | n/a (index) | n/a | Own terms of use; not reviewed in full | Candidate for validating the 31 NIFTY gaps (§6.4) |
| Stooq, Alpha Vantage, Tiingo, Kaggle, Zenodo datasets | Shells: blocked | Not verified | Varies | Varies | API keys or third-party redistribution terms | Not pursued: no access, and the spec prefers free sources without mandatory keys |

A note on the browser route: on 2026-12-18 the tab opened at `nseindia.com/all-reports` ended at
`nseindia.in/all-reports`. This was recorded and not investigated. Phase 1 should use the documented
`nseindia.com` / `nsearchives.nseindia.com` hosts only.

## 3. Verified coverage (D-03)

Rows returned by Yahoo for the full history (Step 1 of the probe):

| Series | Rows | First row | Last row | Note |
|---|---|---|---|---|
| ^NSEI (NIFTY 50) | 4,755 | 2007-09-17 | 2026-12-18 | First valid NIFTY row on Yahoo is 2007-09-17. **This sets the common window start.** |
| Stocks starting 1996-01-01 | 7,778 | 1996-01-01 | 2026-12-18 | HDFCBANK, SBIN, INFY, RELIANCE, ONGC, M&M, SUNPHARMA, DRREDDY, HINDUNILVR, ITC, TATASTEEL, HINDALCO, TITAN |
| Stocks starting 2002-07-01 | 6,083 | 2002-07-01 | 2026-12-18 | ICICIBANK, BHARTIARTL, LT, ASIANPAINT |
| TCS.NS | 6,053 | 2002-08-12 | 2026-12-18 | **Anomaly:** TCS listed on NSE in August 2004 (general knowledge, not verified here), yet Yahoo shows rows from 2002. Irrelevant inside the 2007+ window, but it shows Yahoo's early history should not be trusted blindly. |
| MARUTI.NS | 5,816 | 2003-07-09 | 2026-12-18 | |
| NTPC.NS | 5,469 | 2004-11-05 | 2026-12-18 | |

The last row (2026-12-18) was an **incomplete session**: retrieval was at 15:05 IST, before the 15:30 close. Phase 1
must drop any row whose session had not closed at retrieval time (§6.1).

Inside the common window 2007-09-17 → 2026-12-17, every series has exactly **4,754 rows on the same dates**, with
0 duplicates and 0 calendar mismatches against NIFTY. Yahoo evidently places all NSE series on one calendar. That
calendar includes non-session filler rows (§6).

## 4. Recommended source strategy (D-02) [PROPOSED]

1. **Primary retrieval:** Yahoo Finance daily bars with `events=div,split`, retrieved by a Phase 1 script that runs
   on the user's **native Windows Python** (the network allowlists of the cloud workspace and the laptop Linux VM
   block finance hosts). `yfinance` (latest 1.9.0 on PyPI as of 2026-12-18) or a direct chart-endpoint call; to be
   decided in Phase 1 after testing on the user's machine.
2. **Validation source:** NSE bhavcopy for (a) every flagged date in §6 and (b) a random sample of at least 20
   ordinary sessions per stock, comparing **unadjusted** close and volume. This needs either a user-run download
   script or manually downloaded files (§10).
3. **Raw data stay local:** raw downloads go to `data/raw/` (git-ignored), with a manifest recording URL, query
   parameters, retrieval timestamp, row counts and SHA-256 hashes. Nothing is redistributed.

Rationale: Yahoo gives a ready split- and dividend-adjusted series and corporate-action events in one call. The
probe shows it has defects that only an independent official source can resolve. Using NSE alone would require
building the corporate-action adjustment from scratch, which is a bigger and riskier task.

## 5. Return characteristics (descriptive; cleaned rows only)

Daily log returns from `adjclose`, 2007-09-17 → 2026-12-17, excluding null and zero-volume rows. Source:
probe_results.json step5. **These are descriptive statistics from a feasibility probe, not research results.**

| Series | n | mean | sd | excess kurtosis | ACF(1) r | ACF(1) \|r\| |
|---|---|---|---|---|---|---|
| ^NSEI | 4,722 | 0.00037 | 0.0129 | 15.14 | 0.036 | 0.278 |
| ICICIBANK | 4,739 | 0.00054 | 0.0235 | 8.24 | 0.057 | 0.293 |
| INFY | 4,739 | 0.00043 | 0.0188 | 12.68 | 0.000 | 0.178 |
| RELIANCE | 4,739 | 0.00038 | 0.0197 | 8.53 | 0.038 | 0.242 |
| MARUTI | 4,735 | 0.00061 | 0.0191 | 6.04 | 0.046 | 0.212 |
| SUNPHARMA | 4,739 | 0.00067 | 0.0187 | 8.09 | −0.013 | 0.217 |
| HINDUNILVR | 4,739 | 0.00057 | 0.0157 | 6.65 | −0.034 | 0.254 |
| BHARTIARTL | 4,739 | 0.00038 | 0.0208 | 5.62 | −0.024 | 0.207 |
| TATASTEEL | 4,739 | 0.00034 | 0.0260 | 4.35 | 0.034 | 0.233 |
| LT | 4,739 | 0.00047 | 0.0204 | 7.46 | 0.084 | 0.246 |
| TITAN | 4,739 | 0.00089 | 0.0220 | 7.01 | −0.032 | 0.191 |

All candidates (including alternates; see quality_summary.csv) show the stylised facts in Cont (2001): heavy tails
(excess kurtosis 4–15), near-zero linear autocorrelation of returns, and clearly positive autocorrelation of
absolute returns (volatility clustering). **Implication:** next-day *return* predictability is weak, so forecast
errors will be dominated by volatility. This motivates the volatility-normalised error signal in the policy design
and hypothesis H6.

Caveat: the probe skipped invalid rows, so a few returns span two sessions. Phase 1 must recompute these under the
cleaning rules in §6.

## 5A. What the Phase 0 findings mean inside the approved 2015+ window

| Issue | Dates inside 2015-01-01 → 2026-12-17 | Rule |
|---|---|---|
| Weekend rows without data | 2015-02-28 | R2 |
| Weekend special sessions with data | 2019-10-27, 2020-11-14, 2025-02-01 | R2 |
| Weekday Muhurat sessions (examples found) | 2021-11-04, 2022-10-24, 2024-11-01, 2025-10-21 (+ earlier years, from the NSE holiday list) | R2 (needs V-04) |
| Holiday filler row | 2026-01-15 | R3 |
| Market-wide Yahoo defect | 2025-03-18 (19 of 20 candidates) | R4 + NSE validation sample |
| Stock-specific stale rows (universe) | MARUTI 2015-08-12 | R4 |
| NIFTY nulls on trading days | 2015-01-01, 2015-04-15, 2016-01-01, 2016-08-12, 2018-01-01, 2019-01-01 | R5 |
| Splits / bonuses (universe) | INFY 2015-06-15, 2018-09-04; ICICIBANK 2017-06-20; LT 2017-07-13; RELIANCE 2017-09-07, 2024-10-28; TATASTEEL 2022-07-28 | D-04 §2A, validate each |
| Rights issues (universe) | BHARTIARTL (2021), TATASTEEL (2018); ex-dates to be taken from NSE | D-04 §2A point 4 |
| Demerger (universe) | RELIANCE / Jio Financial, 2023-07-20 | D-04 §2A point 5 |

Approximate size: 2015-01-01 → 2026-12-17 ≈ 2,950 regular sessions per series (exact count in Phase 1).

## 6. Data-quality findings and cleaning rules

All counts are for 2007-09-17 → 2026-12-17 (4,754 rows per series). [VERIFIED]

### 6.1 Incomplete current session
* Finding: the 2026-12-18 row was returned while the market was open.
* **Rule R1 [PROPOSED]:** drop any row dated on or after the retrieval date unless retrieval happened after
  16:00 IST. Record the end date actually used in the manifest.

### 6.2 Weekend rows and special sessions
* Finding (RELIANCE checked, pattern shared by the other series): **10 weekend-dated rows** in the window.
  * **7 with null OHLCV** in every stock: 2010-02-06, 2012-01-07, 2012-03-03, 2012-09-08, 2012-11-11,
    2014-03-22, 2015-02-28.
  * **3 with real data:** 2019-10-27 (Sun) and 2020-11-14 (Sat), which match Diwali *Muhurat* sessions (NIFTY null
    on both), and 2025-02-01 (Sat), presumably a Union Budget-day special session. These attributions are general
    knowledge, **not verified against NSE circulars**.
* Finding: **weekday Muhurat sessions look like ordinary rows**: 2021-11-04, 2022-10-24, 2024-11-01 and 2025-10-21
  have stock and NIFTY data (NIFTY volume 38,800–48,500 on those dates), but these were Diwali holidays with only a
  one-hour special session (general knowledge; unverified). About one such row per year is expected. They can only
  be identified from NSE's official holiday list.
* **Rule R2 [PROPOSED]:** remove from the regular calendar \(\mathcal{T}\) (RESEARCH_FORMULATION §3.1) (a) every
  Saturday/Sunday row, with or without data, and (b) every row dated on an official NSE trading holiday on which
  only a special session took place. Returns are then computed between adjacent regular sessions; the price change
  during a special session is absorbed into the next regular-session return. Log every removed row with its reason.

### 6.3 Holiday filler rows (frozen prices, zero volume)
* Finding: 6 dates where **all 20 stocks** carry the previous close with O=H=L=C and volume 0, and NIFTY is null:
  2008-11-27, 2009-04-30, 2009-10-13, 2014-04-24, 2014-10-15, 2026-01-15. These match exchange closures (e.g.
  27 Nov 2008 after the Mumbai attacks, and election-day holidays), **but the NSE holiday list was not checked**.
* **Rule R3 [PROPOSED]:** a date is an *exchange holiday* (removed from \(\mathcal{T}\)) if, across the universe and
  NIFTY, no series has non-zero volume and NIFTY's close is null. Cross-check against NSE's official holiday list in
  Phase 1.

### 6.4 Market-wide missing session: 2025-03-18 (data defect)
* Finding: **19 of 20 stocks** show close equal to the previous close and volume 0, but NIFTY moved
  22,508.75 → 22,834.30 (+325.55 points, about +1.4%), and ITC has volume 13,861,897 with a changed close. This was a
  **genuine trading session with missing stock data in Yahoo**.
* **Rule R4 [PROPOSED]:** a stock row with O=H=L=C, volume 0 and a valid NIFTY move is a **data defect**, not a
  holiday. Mark the stock observation missing (\(t\notin\mathcal{T}_i\)). Then **recover** it from NSE bhavcopy if
  possible; otherwise leave it missing, so the returns for 2025-03-18 and 2025-03-19 are undefined for that stock
  (no forward-fill, no two-session return).

### 6.5 Stock-specific stale rows (data defects)
* Finding: same pattern as §6.4 on single stocks: MARUTI on 2007-12-18, 2008-01-30, 2008-11-20 and 2015-08-12;
  M&M on 2025-09-08. NIFTY moved on each of these dates.
* Rule: R4 applies.

### 6.6 NIFTY 50 gaps
* Finding: NIFTY close is null on 31 dates. Some are the holidays and weekend rows above. Others are weekdays
  that were ordinary trading sessions for the stocks (e.g. 2011-05-31, 2011-07-14, 2012-05-21, 2016-08-12, and
  several 1 January dates).
* **Rule R5 [PROPOSED]:** where stocks traded and NIFTY is null, recover NIFTY from NIFTY Indices or NSE in Phase 1.
  **Superseded by A-31 (2026-12-19):** no recovery; NIFTY nulls stay missing (strict no-hybrid policy, A-11) and
  the affected origins are excluded.
  If it cannot be recovered, the market-context features for that origin are missing, and that forecast origin is
  **excluded for all policies identically** (no imputation of NIFTY returns).

### 6.7 NIFTY volume
* Finding: volume is 0 on 1,333 NIFTY rows. **Rule R6:** never use NIFTY volume.

### 6.8 Extreme returns
* Finding: largest |log return| per stock is 0.13–0.27. The extremes inspected match well-known market events
  (2009-05-18 election-result rally, 2008 crisis days, 2020-03-23 COVID crash, 2024-06-04 election-result fall) or
  company events (INFY 2013-04-12, SBIN 2017-10-25). These are plausible real moves, not errors. [VERIFIED as
  dates only; magnitudes are not cross-checked]
* **Rule R7 [PROPOSED]:** keep extreme returns (no winsorisation of targets). Flag |r| > 0.15 for a manual check
  against bhavcopy in Phase 1.

## 7. Corporate actions and adjustment (D-04)

| Check | Evidence | Finding |
|---|---|---|
| Split handling in `close` | TATASTEEL 10:1 split, 2022-07-28: close 95.94 → 100.35 → 107.60 (no ~90% jump) | Yahoo `close` is **split-adjusted**. [VERIFIED] |
| Dividend handling | `adjclose` < `close` before ex-dates (e.g. HDFCBANK 2023-07-13: 820.55 vs 785.70) | `adjclose` is also **dividend-adjusted** (backward), so `adjclose` returns are total returns. [VERIFIED qualitatively] |
| Bonus issues | RELIANCE "2:1" on 2024-10-28 and HDFCBANK "2:1" on 2025-08-26 appear as *splits* in Yahoo's events | Bonus issues are encoded as splits. Consistent with price adjustment. [VERIFIED as events only] |
| Demerger: ITC Hotels (2025-01-06) | ITC close 463.74 → 442.65 (−4.6%) on the record/ex date | **Appears unadjusted**: the spin-off value shows up as a price drop. **ITC is excluded** from the proposed universe for this reason. |
| Demerger: Jio Financial from RELIANCE (July 2023) | RELIANCE close 1311.51 (07-19) → 1309.93 (07-20) → 1269.38 (07-21) | No obvious jump on 07-20, which suggests Yahoo adjusted it, **but this cannot be confirmed without official data**. [UNVERIFIED] Must be checked against NSE bhavcopy in Phase 1. |
| Merger: HDFC Ltd into HDFC Bank (July 2023) | HDFCBANK prices continuous across 2023-07-13 | No price artifact. The business changed materially, which is a plausible *real* structural change. |
| Rights issues with partly-paid shares (BHARTIARTL 2021, TATASTEEL 2018) | Not inspected | [UNVERIFIED]. Phase 1 must check the ex-rights dates. |

**Phase 0 proposal for D-04 — SUPERSEDED by A-20 (explicit total return, FORECASTING_MODEL_DESIGN §2A):** use Yahoo `adjclose` as \(P_{i,t}\) (total-return adjusted) for every stock,
and Yahoo `close` for NIFTY (a price index, no dividends). Document that stock targets are *total* log returns and
the NIFTY feature is a *price* return. In Phase 1, validate every split, bonus, demerger and rights event in the
window by comparing the adjusted return on the event date with the return implied by NSE's unadjusted prices and
the corporate-action ratio. Any event that fails must be repaired from the official data, or the affected return
must be marked missing, with the reason logged.

## 8. Stock selection (D-01)

### 8.1 Selection criteria (applied in this order)
1. **Sector coverage** across the spec's sector guide (§1.4), one stock per sector unless justified.
2. **Data availability:** valid history for the whole common window 2007-09-17 → present, with daily volume.
3. **Data quality:** fewest stale/missing rows; no unresolved corporate-action artifact in the probe.
4. **Liquidity:** large, heavily traded NSE stocks (mean log volume in quality_summary.csv; all candidates are
   large caps).
5. **Corporate-action tractability:** prefer stocks without demergers or partly-paid structures in the window. Where
   one is unavoidable, it is flagged for Phase 1 validation.
6. **Not** chosen for past performance. Mean returns were **not** used to rank candidates.

### 8.2 Candidate table (Phase 0) — **decision: APPROVED universe = the 10 'Proposed' rows, TITAN final (A-10)**

Alternates are kept below for traceability only; they are **not** used. NTPC is not used.

"Verified coverage" = rows in 2007-09-17 → 2026-12-17 on Yahoo, minus the 10 weekend rows and 6 holiday rows
(4,738), minus stock-specific defects. Weekday Muhurat rows (≈ 19) are not yet removed. Status: **Proposed** = recommended primary. **Alternate** = fallback.
**Excluded** = not recommended.

| Stock | Ticker (Yahoo) | Sector | Reason for selection | Data source | Verified coverage (Yahoo probe) | Status |
|---|---|---|---|---|---|---|
| ICICI Bank | ICICIBANK.NS | Banking / financial services | Large private bank; full window; no demerger | Yahoo (validate vs NSE) | 2007-09-17→2026-12-17; 4,737 valid rows; 1 defect (2025-03-18) | **Proposed** |
| Infosys | INFY.NS | Information technology | Long-listed IT bellwether; full window | Yahoo | 4,737 valid; 1 defect | **Proposed** |
| Reliance Industries | RELIANCE.NS | Energy / oil & gas (conglomerate) | Largest energy constituent; full window | Yahoo | 4,737 valid; 1 defect; **JFS demerger 2023 to validate** | **Proposed (flagged)** |
| Maruti Suzuki | MARUTI.NS | Automobiles | Pure-play auto; no splits | Yahoo | 4,733 valid; 5 defects (4 of them 2007–2015) | **Proposed (flagged)** |
| Sun Pharmaceutical | SUNPHARMA.NS | Pharma / healthcare | Largest pharma; full window | Yahoo | 4,737 valid; 1 defect | **Proposed** |
| Hindustan Unilever | HINDUNILVR.NS | FMCG / consumer staples | Staples bellwether; no demerger | Yahoo | 4,737 valid; 1 defect | **Proposed** |
| Bharti Airtel | BHARTIARTL.NS | Telecommunications | Only long-history telecom large cap | Yahoo | 4,737 valid; 1 defect; **2021 rights to validate** | **Proposed (flagged)** |
| Tata Steel | TATASTEEL.NS | Metals / mining | Large metals stock; split verified | Yahoo | 4,737 valid; 1 defect; **2018 rights to validate** | **Proposed (flagged)** |
| Larsen & Toubro | LT.NS | Industrials / capital goods / infrastructure | Engineering and construction bellwether | Yahoo | 4,737 valid; 1 defect | **Proposed** |
| Titan Company | TITAN.NS | Consumer discretionary | Distinct consumer-discretionary exposure | Yahoo | 4,737 valid; 1 defect | **Proposed** |
| NIFTY 50 | ^NSEI | Market benchmark (feature only) | Spec requirement | Yahoo (validate vs NIFTY Indices) | 4,754 rows; 31 null; volume unusable | **Proposed (benchmark)** |
| HDFC Bank | HDFCBANK.NS | Banking | 2023 merger makes it a structurally different firm mid-sample | Yahoo | 4,737 valid; 1 defect | Alternate |
| State Bank of India | SBIN.NS | Banking (public sector) | Would add PSU ownership diversity | Yahoo | 4,737 valid; 1 defect | Alternate |
| TCS | TCS.NS | IT | Pre-listing rows on Yahoo (anomaly) | Yahoo | 4,737 valid; 1 defect | Alternate |
| ONGC | ONGC.NS | Energy (PSU) | 7 returns with \|r\|>0.15 to check | Yahoo | 4,737 valid; 1 defect | Alternate |
| Mahindra & Mahindra | M&M.NS | Automobiles (diversified) | Conglomerate structure | Yahoo | 4,736 valid; 2 defects | Alternate |
| Dr. Reddy's | DRREDDY.NS | Pharma | | Yahoo | 4,737 valid; 1 defect | Alternate |
| Hindalco | HINDALCO.NS | Metals | | Yahoo | 4,737 valid; 1 defect | Alternate |
| NTPC | NTPC.NS | Power / utilities (PSU) | Distinct sector; could replace TITAN if a utility is preferred | Yahoo | 4,737 valid; 1 defect | Alternate |
| Asian Paints | ASIANPAINT.NS | Consumer / materials | | Yahoo | 4,737 valid; 1 defect | Alternate |
| ITC | ITC.NS | FMCG / conglomerate | **Unadjusted ITC Hotels demerger (2025-01-06)** | Yahoo | 4,738 valid; 0 defects, but corporate-action artifact | **Excluded** |

Coverage arithmetic (common window): 4,754 rows − 10 weekend rows (§6.2) − 6 holiday fillers (§6.3) = **4,738
rows**, of which roughly 19 are weekday Muhurat sessions still to be removed using the NSE holiday list (§6.2),
leaving about 4,719 regular sessions. "Valid rows" in the table are counted against the 4,738 figure. The
missing-data rate per proposed stock is therefore about 0.02% (≈ 0.11% for MARUTI) before any NSE recovery.

**Choice for the user:** TITAN (consumer discretionary, named in the spec's sector guide) or NTPC (utilities, adds a
public-sector company). The default recommendation is TITAN.

### 8.3 Survivorship and selection bias
* All proposed stocks are large, liquid companies that **survived and are prominent at the end of 2026**. They were
  chosen with that knowledge. This is survivorship and look-ahead selection bias. It can affect return-level
  statistics (e.g. means) and, less directly, volatility regimes.
* Historical NIFTY 50 membership of each stock over 2007–2026 was **not verified** in Phase 0. The sample must
  **not** be described as representative of the Indian market or of the NIFTY 50.
* For this project's question (comparing adaptation policies on *the same* streams), the bias affects **external
  validity** rather than the internal policy comparison. It must still be stated in the paper's threats to validity.
* Optional mitigation (not proposed for the core): add a robustness universe from point-in-time constituents if an
  official constituent history can be obtained.

## 9. Historical date range (D-03) — APPROVED (A-12)

* **Study window:** 2015-01-01 → the latest complete **and verified** NSE trading session at acquisition time. For
  reproducing the Phase 0 snapshot, coverage ends on 2026-12-17.
* **No backward extension:** no data before 2015-01-01 are used, not even for feature warm-up. The first 30 regular
  sessions of 2015 are the warm-up (FORECASTING_MODEL_DESIGN §5).
* **Common period:** all 10 stocks and NIFTY 50 use one calendar and the same partition boundaries after cleaning
  and validation. Stock-specific missing origins are excluded for that stock only, identically for all strategies.
* **Length:** ≈ 2,950 regular sessions (≈ 247 per year). Approved partitions (D-10, A-21): warm-up 30 /
  initial pool ≈ 960 / validation ≈ 745 / test ≈ 1,230.
* **"Verified" end session:** the end date is the last session that (a) had closed at retrieval time (R1) and (b) is
  covered by the Phase 1 validation evidence or explicitly labelled unverified.

## 10. NSE validation procedure (P-23) — APPROVED; user action required

Prepared in `tools/nse_validation/`. The user runs it on Windows. It contains: official sources and navigation, file
formats, sample dates (priority A = 11 dates, B = 18 more), the 10 symbols and NIFTY 50, a standard-library Python
script (`selftest`, `fetch-yahoo`, `plan`, `download-nse`, `validate`), the folder layout, Windows commands and the
expected output (README §1–5). The script was self-tested on synthetic files only. **No real NSE file has been
downloaded or validated by Claude.**

Additional user inputs requested: rights ex-dates for BHARTIARTL (2021) and TATASTEEL (2018), and confirmation of
whether the university provides NSE academic data access.

## 11. Open risks

| Risk | Impact | Mitigation |
|---|---|---|
| Yahoo endpoint changes, or blocks automated access | Phase 1 retrieval fails | Script with retries and polite pacing; cache raw files locally. NSE is a *validation* source, not a silent substitute (A-11) |
| Yahoo adjustments wrong for some events | Corrupted targets on event days | R4–R7 plus event-by-event validation (§7) |
| Terms restrict use (personal use only) | Cannot redistribute data | Keep raw data out of Git; share only scripts, manifests and hashes |
| NSE bhavcopy unreachable | Defects cannot be recovered | Mark missing (R4/R5); report the counts |

## 12. Phase 1 update (2026-12-19)

* **Implementation:** the cleaning rules R1–R7 and the source strategy are implemented in
  `src/budget_adaptation/data/` (DATA_ACQUISITION.md, DATA_SCHEMA.md, DATA_QUALITY_REPORT.md). Rule details made
  precise in Phase 1 are listed in DECISION_LOG B-08.
* **Retrieval method (§4 point 1):** `yfinance` is the default (brief §4); a standard-library `chart_api` method
  is the documented fallback. Both run on the user's Windows machine. Claude's workspace was refused by the proxy
  for Yahoo and NSE hosts on 2026-12-19, so **no new real data were retrieved in Phase 1 so far**.
* **Corporate actions (§5A, §7):** the Phase 0 event list was incomplete. Two further rights issues fall inside the
  window: BHARTIARTL 2019-04-23 (19:67) and RELIANCE 2020-05-13 (1:15, partly paid). The ex-dates of the TATASTEEL
  2018 (2018-01-31) and BHARTIARTL 2021 (2021-09-27) rights issues were found in NSE F&O circulars and public
  reports. All are recorded with sources in `configs/corporate_actions.csv` and CORPORATE_ACTION_AUDIT.md, and
  all are **unverified** until the NSE check.
* **NSE procedure (§10):** `sample_dates.csv` now has 15 priority-A dates (the four rights issues added) and 26
  priority-B dates (the remaining NIFTY-null dates and more special sessions). The README adds NSE
  corporate-action exports (§3.4), the official holiday list (§3.5) and how the pipeline uses NSE files (§6).
* §5A's "Rights issues (universe): BHARTIARTL (2021), TATASTEEL (2018)" is superseded by the list in
  CORPORATE_ACTION_AUDIT.md §2.
