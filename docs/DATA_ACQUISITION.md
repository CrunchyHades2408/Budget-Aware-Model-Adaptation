# Data acquisition — technical documentation (Phase 1)

**Status (2026-12-19):** implemented and tested offline on synthetic fixtures (83 tests: 81 passed, 2 network tests
skipped by design). **No real Yahoo download has been run yet.** Claude's workspace cannot reach Yahoo or NSE
(proxy refusal for `query1/query2.finance.yahoo.com`, `fc.yahoo.com` and `nsearchives.nseindia.com`, observed on
2026-12-19). The first real run happens on the user's Windows machine (§7).

Approved inputs: universe A-10, sources A-11, range A-12, return method A-20, partitions A-21, environment A-13/A-22.

## 1. Sources and methods

| Method (`acquisition.method`) | What is requested | What is stored verbatim | When to use |
|---|---|---|---|
| `yfinance` (default; brief §4) | `Ticker(t).history(start, end, interval="1d", auto_adjust=False, actions=True, back_adjust=False, repair=False, keepna=True, rounding=False, raise_errors=True)` | `bars.csv`: the DataFrame yfinance returned, with full float precision and the time-zone-aware `Date` index. `dividends.csv` and `splits.csv`: the event series yfinance parsed **from the same response**. `meta.json`: yfinance's history metadata | normal runs |
| `chart_api` (fallback) | `https://query2.finance.yahoo.com/v8/finance/chart/<ticker>?period1&period2&interval=1d&events=div,splits&includeAdjustedClose=true`, Python standard library only | `chart.json`: Yahoo's response bytes, unchanged | if yfinance is broken or blocked |

Both methods use the same Yahoo service and give the same fields: open, high, low, close (split/bonus-adjusted),
adjusted close (also dividend-adjusted), volume, dividend events and split events. The yfinance options above keep
Yahoo's values as delivered: no price repair, no automatic adjustment, NaN rows kept, no rounding. Only one
request is made per symbol. `Ticker.get_dividends()` is **not** called because it would trigger a second,
`period="max"` request. The events used for the dataset are the union of the events merged into `bars.csv` and the
event series of the same response; any disagreement is written to the parse notes.

Tickers: the 10 stocks use `<SYMBOL>.NS` and the benchmark uses `^NSEI` (`configs/data.yaml`). Any symbol outside
the approved universe is refused before a request is made.

**Terms.** The yfinance README describes the Yahoo API as intended for personal use. Raw data are never committed
or redistributed (`data/raw/` is git-ignored). Provenance (URLs or parameters, timestamps, hashes) is committed
through the manifests.

## 2. Requested range

* Start: `period.start` = 2015-01-01 (A-12). No backward extension.
* End: `period.end` = `latest`. The request runs to tomorrow (IST), so a completed same-day session is included.
  Rule R1 (calendar) later removes any session that had not closed at retrieval time (complete after 16:00 IST).
  A fixed `YYYY-MM-DD` end can be configured to reproduce a snapshot.

## 3. Acceptance checks (a download is never assumed to be correct)

`budget_adaptation/data/checks.py`. Each response is checked **before** it is accepted:

| Check | Blocking? | Rule |
|---|---|---|
| empty response | yes | `EMPTY_RESPONSE` (an empty result is a failure, never an empty dataset) |
| required columns | yes | `MISSING_COLUMNS` |
| date parsing | yes | `UNPARSEABLE_DATES` |
| start coverage | yes | first row ≤ start + 7 days (`START_GAP`) |
| end coverage | yes | last row ≥ expected end − 7 days (`END_GAP`: incomplete history) |
| density | yes | ≥ 230 valid closes per year (`LOW_COVERAGE`) |
| symbol | yes | metadata symbol = requested ticker (`SYMBOL_MISMATCH`) |
| adjusted close present (stocks) | yes | `NO_ADJCLOSE` |
| rows outside the requested range | warning | `ROWS_OUTSIDE_RANGE` (incorrect date ranges) |
| duplicate dates / unsorted | warning | resolved in cleaning (identical duplicates kept once; conflicting duplicates invalid) |
| currency ≠ INR | warning | `UNEXPECTED_CURRENCY` |

Statuses: **ACCEPTED** (usable), **REJECTED** (response stored as evidence but never used), **FAILED** (no usable
response after all attempts; nothing is stored except the manifest line).

## 4. Failures, retries and rate limits

`budget_adaptation/data/acquire.py`: up to `max_attempts` = 5 per symbol.

| Error class | Examples | Handling |
|---|---|---|
| `RateLimitError` | yfinance `YFRateLimitError`, HTTP 429 | wait `rate_limit_sleep_s` = 90 s, then retry |
| `TransientSourceError` | network failure, timeout, HTTP 5xx, Yahoo outage page | exponential backoff 2, 4, 8 … s (max 60) with jitter |
| `SymbolNotFoundError`, `EmptyResponseError` | missing symbol, no rows | retried (Yahoo glitches happen); then `FAILED` |

Every failed attempt is recorded in the manifest (`attempt_errors`). There is a 1.5 s pause between symbols.

## 5. Raw store and manifests (write-once)

```
<data_dir>/raw/yahoo/<download_id>/<SYMBOL>/<files>     write-once (open mode 'x'); never overwritten
<data_dir>/manifests/raw_downloads.jsonl                 one line per (download, symbol)
<data_dir>/manifests/downloads.jsonl                     one line per download run (status, environment, git)
<data_dir>/manifests/builds.jsonl                        one line per build
```

`download_id` = `yahoo-<method>-<UTC timestamp>` (a suffix is added on collision; ids are never reused). Each
`raw_downloads.jsonl` record contains: source, method, symbol, ticker, `requested_start`, `requested_end`,
`retrieved_utc`/`retrieved_ist`, request parameters, `actual_start`, `actual_end`, `n_rows`, `columns`,
`missing_values` per column, `files` (path, bytes, SHA-256), `status`, `attempts`, `attempt_errors` and the check
results. Builds re-hash every raw file against the manifest before reading it, so a changed raw file stops the
build.

`<data_dir>` defaults to `data/` inside the repository. That folder is outside OneDrive (A-03) and git-ignored,
except `data/manifests/`, which holds hashes and metadata only. It can be moved with `BAMA_DATA_DIR` or
`paths.data_dir`. A OneDrive path is refused.

## 6. Command line

```
bama-data doctor                         # environment, config, data directory
bama-data download [--symbols INFY NIFTY50] [--method chart_api]
bama-data list-downloads
bama-data validate-raw | calendar | clean | align | adjust | returns | features  [--download-id ID]
bama-data build [--download-id ID]       # all stages + reports (newest complete download by default)
bama-data diagnostics --build-id ID
bama-data show --build-id ID
```

`python -m budget_adaptation.data.cli <command>` is equivalent. Each stage command creates a **new** build
directory containing the outputs up to that stage (DATA_SCHEMA.md).

## 7. Running on Windows (reproduction instructions)

Prerequisite: Python 3.12 for Windows (python.org installer, which includes the `py` launcher).

```powershell
cd %USERPROFILE%\projects\budget-aware-model-adaptation
git fetch origin
git checkout phase-1-data-pipeline
powershell -ExecutionPolicy Bypass -File scripts\phase1_run.ps1
```

The script creates `.venv` from `requirements\lock-py312-win_amd64.txt` (fully pinned, hash-checked; A-22), runs
the test suite, downloads the universe, builds the dataset, writes diagnostics and keeps a transcript in
`data\logs\`. Use `-SkipInstall`, `-SkipTests`, `-SkipDownload` or `-DownloadId <id>` to repeat parts of it.
`scripts/phase1_run.sh` is the Linux/macOS equivalent.

**Status of these instructions:** written and checked for syntax, but not yet executed on Windows (V-05 open).
