# Corporate-action audit (Phase 1)

**Final for Phase 1 (signed off 2026-12-19 19:29 IST, A-33):** final build of record
`build-20261219T135331Z-b39f2445` — event-day statuses as in §2: TATASTEEL 2018-01-31 MISSING_EVENT_MISMATCH, the
other 11 MISSING_UNVERIFIED_EVENT. **No corporate action is VERIFIED and all 12 event-day returns are excluded;**
the user accepted this as a disclosed limitation. The evidence backlog (U-01, U-02a, U-02b, U-02c, U-03) stays open;
an event may become VERIFIED only with the original official NSE document on file (A-25).

**Update 2026-12-19 19:06 IST (historical):** the classification below is confirmed by the Windows build of record
at that time, `build-20261219T132239Z-3b809033` (now SUPERSEDED by `…135331Z-b39f2445`, same event-day statuses), and is unchanged by A-29–A-32. **No corporate
action is VERIFIED; all 12 event-day returns are excluded.** Evidence backlog (continuing): U-01 (eight NSE files for the four
unsampled events), U-02a/U-02b (official RELIANCE 2020 and BHARTIARTL 2021 rights documents), U-02c (original
TATASTEEL 2018 and BHARTIARTL 2019 circular files), U-03 (official RELIANCE 2023 discovered price).

**Status (2026-12-19, after approvals A-24–A-27): 8 of 12 events compared with NSE files; none VERIFIED; one
established mismatch (TATASTEEL 2018-01-31); all 12 event-day returns excluded.** Each build writes its own
machine-generated audit (`<build>/reports/corporate_action_audit.{md,json}`, with the registry checks in §2a). This
document records the event list, its sources, the handling rule and the current classification. **No corporate
action is VERIFIED**: no original official NSE document is on file yet (A-25; user actions U-01–U-03 in
DECISION_LOG §5B).

## 1. Method (A-20; FORECASTING_MODEL_DESIGN §2A.7)

* Three event sources are kept distinguishable and never merged into one "truth":
  * **yahoo**: dividend and split events delivered with the price download.
  * **registry**: `configs/corporate_actions.csv`, curated. Every row cites its source and verification status.
  * **nse_ca**: NSE corporate-action CSV exports, if the user supplies them (`tools/nse_validation/README.md` §3.4).
* A (stock, session) is a `share_basis_event` if **any** source records a split, bonus, rights issue, demerger
  or other capital change with that ex-date. Otherwise it is a `cash_dividend` if Yahoo records a dividend.
  Otherwise it is `ordinary`.
* Share-basis event-day returns are **missing** (`MISSING_UNVERIFIED_EVENT`) unless NSE evidence confirms them
  (A-24/A-25, replacing B-09). Yahoo's applied factor is measured from NSE's raw closes,
  exp(r_NSE,raw − r_Yahoo), and compared with the **official** factor computed from the registry terms (ratio;
  NSE F&O rights factor (P−E)/P; demerger discovered price / previous close). `VERIFIED` requires a match within
  10⁻³ (log) **and** the original NSE document on file with a matching SHA-256. A mismatch against an NSE-sourced
  factor gives `MISSING_EVENT_MISMATCH`; a mismatch against a press/broker factor stays `MISSING_UNVERIFIED_EVENT`
  (flag `SUSPECTED_EVENT_MISMATCH`). Yahoo's own split ratio is never evidence.
* Dividend-day returns use the explicit dividend. They are `MISSING_DIVIDEND_INCONSISTENT` if the Adj Close
  cross-check fails, `VERIFIED` only if the price return is confirmed by NSE **and** the amount matches an NSE
  corporate-action record, and `UNVERIFIED` otherwise.
* Original Yahoo observations stay in the raw store (write-once, hash-checked). Event-day raw returns
  (`r_tr_raw`) stay in `returns.csv` as an audit trail even when the usable `r_tr` is missing.
* Nothing is invented: an event enters the registry only with a cited source.

## 2. Share-basis events in the study window (registry, 2026-12-19)

Registry schema v2 (A-25) now stores entitlements, issue prices, factor method, reference price, source class,
document path and evidence status (`docs/DATA_SCHEMA.md`). Current classification (pipeline 1.1.0, cloud
verification build `build-20261219T062147Z-df60cbe1`; the laptop rebuild U-05 is pending):

| Stock | Ex-date | Official factor (method) | Yahoo factor (NSE files) | Source class / evidence | Status |
|---|---|---|---|---|---|
| INFY | 2015-06-15 | 0.5 (bonus ratio) | 0.500000 | yahoo_event / self-referential | MISSING_UNVERIFIED_EVENT |
| ICICIBANK | 2017-06-20 | 0.909091 (bonus ratio) | no NSE files | yahoo_event / self-referential | MISSING_UNVERIFIED_EVENT |
| LT | 2017-07-13 | 0.666667 (bonus ratio) | no NSE files | yahoo_event / self-referential | MISSING_UNVERIFIED_EVENT |
| RELIANCE | 2017-09-07 | 0.5 (bonus ratio) | no NSE files | yahoo_event / self-referential | MISSING_UNVERIFIED_EVENT |
| TATASTEEL | 2018-01-31 | **0.942411** (rights, NSE F&O; E = 44.680645) | **0.952737** | nse_official / cited, not on file | **MISSING_EVENT_MISMATCH** (A-27) |
| INFY | 2018-09-04 | 0.5 (bonus ratio) | no NSE files | yahoo_event / self-referential | MISSING_UNVERIFIED_EVENT |
| BHARTIARTL | 2019-04-23 | 0.918179 (rights, NSE F&O) | 0.918178 | nse_official / cited, not on file | MISSING_UNVERIFIED_EVENT |
| RELIANCE | 2020-05-13 | 0.990610 (rights, NSE F&O) | 0.990610 | secondary_broker | MISSING_UNVERIFIED_EVENT |
| BHARTIARTL | 2021-09-27 | 0.981571 (rights, NSE F&O) | 0.981571 | secondary_press | MISSING_UNVERIFIED_EVENT |
| TATASTEEL | 2022-07-28 | 0.1 (split ratio) | 0.100000 | yahoo_event / self-referential | MISSING_UNVERIFIED_EVENT |
| RELIANCE | 2023-07-20 | **0.907859** (2,580.00 / 2,841.85) | **0.923000** | secondary_press | MISSING_UNVERIFIED_EVENT, `SUSPECTED_EVENT_MISMATCH` (A-27) |
| RELIANCE | 2024-10-28 | 0.5 (bonus ratio) | 0.500000 | yahoo_event / self-referential | MISSING_UNVERIFIED_EVENT |

All reference prices P match the NSE closes on file. RELIANCE 2023-07-20: the NSE bhavcopy on file shows an
opening price of 2,580.00 on the ex-date, which corroborates the press discovered price; it is not the official
discovered-price document, so the event stays unverified until U-03 (A-27).

Original source table (registry v1, kept for traceability):

| Stock | Ex-date | Action | Terms | Source (class) | Status |
|---|---|---|---|---|---|
| INFY | 2015-06-15 | bonus | 1:1 | Yahoo split event 2:1 (Phase 0 probe) | unverified |
| ICICIBANK | 2017-06-20 | bonus | 1:10 | Yahoo split event 11:10 (Phase 0) | unverified |
| LT | 2017-07-13 | bonus | 1:2 | Yahoo split event 3:2 (Phase 0) | unverified |
| RELIANCE | 2017-09-07 | bonus | 1:1 | Yahoo split event 2:1 (Phase 0) | unverified |
| TATASTEEL | 2018-01-31 | **rights** | 4:25 fully paid @ ₹510 + 2:25 partly paid @ ₹615 | NSE F&O circulars FAOP36811 / FAOP36862 (search snippets; F&O adjustment factor 0.942411) | unverified |
| INFY | 2018-09-04 | bonus | 1:1 | Yahoo split event 2:1 (Phase 0) | unverified |
| BHARTIARTL | 2019-04-23 | **rights** | 19:67 @ ₹220 | NSE F&O circular FAOP40799 (search snippet) | unverified; **new in Phase 1** |
| RELIANCE | 2020-05-13 | **rights** | 1:15 partly paid @ ₹1,257 | NSE F&O adjustment notice as reproduced by a broker bulletin (search snippet) | unverified; **new in Phase 1** |
| BHARTIARTL | 2021-09-27 | **rights** | 1:14 partly paid @ ₹535 | public reports (ICICIdirect, Business Standard, Zerodha) | unverified |
| TATASTEEL | 2022-07-28 | split | 10:1 | Yahoo split event 10:1; close continuity checked in Phase 0 | unverified |
| RELIANCE | 2023-07-20 | **demerger** | 1:1 Jio Financial Services; special pre-open session | press reports: previous close ₹2,841.85, discovered price ₹2,580.00 | unverified |
| RELIANCE | 2024-10-28 | bonus | 1:1 | Yahoo split event 2:1 (Phase 0) | unverified |

Source URLs (checked by web search on 2026-12-19; read as snippets only, not as full documents):
* NSE circulars: `nsearchives.nseindia.com/content/circulars/FAOP36811.pdf`, `FAOP36862.pdf` (TATASTEEL),
  `FAOP40799.pdf` (BHARTIARTL 2019).
* RELIANCE 2020: `zerodha.com/marketintel/bulletin/254966/adjustment-of-futures-and-options-contracts-of-reliance`
  (states ex-date 13 May 2020); record date 14 May 2020 in RIL's exchange filing
  (`nsearchives.nseindia.com/corporate/RELIANCE_11052020085237_RIRD.pdf`).
* BHARTIARTL 2021: ex-date 27 Sep 2021 and record date 28 Sep 2021 (ICICIdirect, Business Standard, Zerodha
  support).
* RELIANCE 2023: Business Standard and BusinessToday reports of the special pre-open session.

## 3. Findings so far (before any real-data build)

1. **The Phase 0 event list was incomplete.** It named 7 splits/bonuses, 2 rights issues (BHARTIARTL 2021,
   TATASTEEL 2018) and 1 demerger. Phase 1 found two more rights issues: **BHARTIARTL 2019-04-23** and
   **RELIANCE 2020-05-13**. The known share-basis event days are now **12**, not "≤ 10"
   (FORECASTING_MODEL_DESIGN §2A.6 is corrected accordingly). The list may still be incomplete. The NSE
   corporate-action exports (§3.4 of the NSE procedure) are the way to complete it, and each build's audit shows
   every Yahoo split event that is missing from the registry.
2. **Rights issues and the demerger are not Yahoo split events** (Phase 0 found no Yahoo split event for them).
   Whether Yahoo's `close` is adjusted on these days is unknown. Under A-20 these returns are missing unless NSE
   confirms them, so a wrong Yahoo adjustment cannot enter the targets.
3. **Partly-paid shares** (TATASTEEL 2018, RELIANCE 2020, BHARTIARTL 2021) trade under separate symbols and series
   (e.g. `RELIANCEPP`, series E1). The pipeline uses only the fully paid `EQ` series (A-20 point 4).
4. TATASTEEL 2018 combined two rights components (fully and partly paid). The circular's F&O factor 0.942411 is
   reproduced exactly from the terms and NSE's last cum close (E = 44.680645). Under A-24/A-25 it is the
   **reference factor for checking** Yahoo's adjustment; it is never written into the dataset. Yahoo applied
   0.952737 (the fully-paid component only), so the ex-date return is MISSING_EVENT_MISMATCH (A-27).

## 4. What is needed to verify the events (user actions)

* Run `tools/nse_validation` with priorities A and B. The 15 priority-A dates now include all four rights
  issues. Or place the bhavcopy files for each ex-date **and its previous session** in `data\raw\nse\manual\`.
* Optionally, add NSE corporate-action exports for the 10 symbols (2015 → today) in
  `data\raw\nse\corporate_actions\`.
* Then rebuild. Each confirmed event day becomes `VERIFIED`. Unconfirmed days stay missing.

**Former assumption — tested and FALSE (2026-12-19):** NSE's `PrvsClsgPric` / `PREVCLOSE` on an ex-date is the
**raw, unadjusted** previous close (all 8 sampled ex-dates, legacy and UDiFF formats). The B-09 criterion built on
it is superseded by A-24/A-25: event days are checked against the official factor from the registry, and
VERIFIED needs the original NSE document on file. Splits/bonuses can no longer be verified through Yahoo's own
split ratio (self-referential).
