# Phase 0 network accessibility log (D-01)

All checks on 2026-12-18 between about 09:20 and 09:45 UTC (14:50–15:15 IST).

## 1. Cloud workspace (Claude session container, Linux, 2 vCPU Xeon @ 2.30 GHz)

`curl -s -o /dev/null -w "%{http_code}" -m 15 <url>`. The agent proxy reported
`connect_rejected, HTTP 403 (this session's network settings don't allow this host)` for blocked hosts.

| URL | Result |
|---|---|
| https://query1.finance.yahoo.com/v8/finance/chart/RELIANCE.NS | blocked (000, proxy 403) |
| https://www.nseindia.com | blocked |
| https://archives.nseindia.com | blocked |
| https://nsearchives.nseindia.com | blocked |
| https://www.niftyindices.com | blocked |
| https://www.bseindia.com, https://api.bseindia.com | blocked |
| https://stooq.com | blocked |
| https://www.alphavantage.co, https://api.tiingo.com | blocked |
| https://www.kaggle.com, https://zenodo.org | blocked |
| https://pypi.org/simple/yfinance/ | 200 (package index reachable) |

## 2. Laptop Linux VM (device shell on user's machine; AMD Ryzen 5 4600H, 4 vCPU visible)

| URL | Result |
|---|---|
| Yahoo chart endpoint, nseindia.com, nsearchives.nseindia.com, stooq.com | blocked (000) |
| pypi.org/simple/yfinance/ | 200 |

## 3. Built-in browser of the Claude desktop app (user's own laptop network)

| Check | Result |
|---|---|
| Yahoo chart endpoint `^NSEI`, full history, `events=div,split` | **200, JSON returned (423,874 chars)** |
| Yahoo chart endpoint for 20 candidate stocks (same-origin `fetch`, 0.4 s spacing) | **all 20 returned data** (see probe_results.json) |
| `https://www.nseindia.com/all-reports` | page loaded, but the tab ended on `https://www.nseindia.in/all-reports` (the browser reported a redirect from nseindia.com to nseindia.in). Not investigated further; this is recorded, not interpreted. |
| `fetch` from that page to `nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20250318_F_0000.csv.zip` | `TypeError: Failed to fetch` (cross-origin; **not verified**) |
| `fetch` to `www.nseindia.com/api/historical/cm/equity?...` | `TypeError: Failed to fetch` |
| `fetch` to same-origin `/api/historical/cm/equity?...` on nseindia.in | HTTP 503 |

## Conclusions

* **Yahoo Finance: accessible and verified** from the user's laptop network through a browser.
  Programmatic access from Python (`yfinance`) on the user's Windows machine was **not tested**
  in this session. It must be verified at the start of Phase 1.
* **NSE official bhavcopy / historical API: not verified.** Neither shell can reach it, and the browser
  could not fetch it. Verification needs either a user-run script on the native Windows Python, or a
  manually downloaded sample file (see the sample-file request in DATASET_FEASIBILITY.md §9).
* **NIFTY Indices (niftyindices.com): not verified** (blocked in shells; not attempted in the browser).
