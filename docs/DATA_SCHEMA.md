# Data schema (Phase 1)

All dates are NSE (IST) calendar dates (`YYYY-MM-DD`). Floats are written at full precision. A build directory
is write-once: `<data_dir>/processed/build-<UTC>-<hash>/`.

## 1. Raw (as received; DATA_ACQUISITION.md §1)

| File | Columns |
|---|---|
| `bars.csv` (yfinance) | `Date` (tz-aware, +05:30), `Open, High, Low, Close, Adj Close, Volume, Dividends, Stock Splits` |
| `dividends.csv` / `splits.csv` (yfinance) | `Date`, `Dividends` / `Stock Splits` (ratio, e.g. 2.0 = 1:1 bonus) |
| `meta.json` (yfinance) | history metadata (symbol, currency, exchange, time zone, …) |
| `chart.json` (chart_api) | Yahoo's v8 chart JSON, unchanged |

**Parsed canonical view** (in memory, `sources/base.py::ParsedRaw`): bars `date, open, high, low, close, adjclose,
volume`; dividends `date, amount`; splits `date, ratio`. `close` = split/bonus-adjusted close (C^s);
`adjclose` = split- and dividend-adjusted close (AC). Rows are not reordered or de-duplicated at this point.

## 2. Build outputs

| File | One row per | Columns |
|---|---|---|
| `raw_quality_issues.csv` | issue | `symbol, date, check, severity (error/warning/info), action, detail` |
| `calendar.csv` | dated row in the union of series | `date, is_regular, reason (REGULAR, WEEKEND_ROW, SPECIAL_SESSION_LISTED, SPECIAL_SESSION_ON_HOLIDAY, HOLIDAY_OFFICIAL_LIST, HOLIDAY_FILLER), detail, suspected_special_session` |
| `clean_panel.csv` | (regular session, stock) | `date, symbol, open, high, low, close, adjclose, volume, valid, volume_valid, missing_reason` (raw values kept, never filled) |
| `exclusions.csv` | invalid (session, series) | `date, symbol, reason, detail` (NIFTY rows use symbol NIFTY50) |
| `aligned_sessions.csv` | regular session | `date, nifty_close, nifty_valid, nifty_missing_reason, stocks_valid` |
| `corporate_action_events.csv` | source event | `symbol, source (yahoo/registry/nse_ca), ex_date, session, action, value, mapped_to_next_session, ref` |
| `session_event_classes.csv` | (stock, session) with any event | `symbol, date, event_class, yahoo_dividend, yahoo_split_ratio, share_basis_actions, nse_ca_dividend, sources, mapped_to_next_session` |
| `corporate_action_crosscheck.csv` | share-basis event | `symbol, session, sources, actions, in_yahoo_split_events, in_registry, in_nse_ca, note` |
| `nse_evidence.csv` (pipeline ≥ 1.1.0) | (series, session) with an NSE record | `symbol, date, prev_session, nse_source_file, nse_source_sha256, nse_source_label, nse_close, nse_prev_field, nse_volume, yahoo_valid, yahoo_close, split_factor_after, yahoo_raw_equiv, price_rel_diff, price_level_ok, basis_ratio, volume_rel_diff, r_yahoo, r_nse_file_pair, r_nse_prev_field, removed_rows_between, r_nse, r_nse_method (nse_file_pair / nse_prev_close_field), implied_factor, yahoo_price_factor, return_ok, yahoo_split_ratio, diag_flags (PRICE_BASIS_DIFF, UNEXPLAINED_BASIS, NSE_LABEL_ALIAS, PREV_FIELD_BLOCKED_REMOVED_SESSION), basis_segment, basis_segment_ref` |
| `corporate_action_registry_checks.csv` (≥ 1.1.0) | registry event | `symbol, ex_date, session, action, factor_method, computed_factor, stated_factor, stated_vs_computed_ok, reference_price, nse_last_cum_close, reference_price_matches_nse, source_class, declared_evidence, effective_evidence, document_found, document_sha_ok, document_note, source_ref` |
| `returns.csv` | (regular session, stock) | `date, symbol, prev_date, close, prev_close, dividend, r_price, r_tr_raw, r_tr, event_class, status, status_detail, nse_outcome, adjclose_delta, adjclose_tol, adjclose_ok, flags` |
| `nifty.csv` | regular session | `date, close, valid, missing_reason, r_m, status, status_detail` |
| `features.csv` | (origin session, stock) | `date, symbol, partition` + 18 features + `target, target_date, target_status, origin_ok, exclusion_reason` |
| `feature_specs.json` | feature | name, calculation, window_sessions, source, availability, missing_treatment |
| `partitions.json` | — | config and first/last/count per partition |
| `build_manifest.json` | — | build/download ids, config + hash, environment (packages, git commit), per-stage summaries, SHA-256 of every output; `config_files`: `file`, `sha256` (exact bytes, provenance of record) and, from pipeline 1.2.0, `sha256_normalized` (CRLF → LF before hashing; used in the build-ID suffix, A-38) |
| `reports/` | — | `data_quality_report.{md,json}`, `corporate_action_audit.{md,json}` |
| `diagnostics/` | — | 6 PNG charts, `descriptive_stats.csv`, `diagnostics_summary.json`, README |

### Return fields (`returns.csv`)

* `r_price` = ln(C^s_t / C^s_{t−}); `r_tr_raw` = ln((C^s_t + D_t) / C^s_{t−}), computed whenever both sessions are
  valid; `r_tr` = `r_tr_raw` **only** if `status` ∈ {VERIFIED, UNVERIFIED}, otherwise empty. t− is the previous
  regular session of the common calendar.
* `status` ∈ VERIFIED, UNVERIFIED, MISSING_SOURCE_MISMATCH, MISSING_DIVIDEND_INCONSISTENT, MISSING_UNVERIFIED_EVENT,
  MISSING_EVENT_MISMATCH, MISSING_DATA (FORECASTING_MODEL_DESIGN §2A.7).
* `event_class` ∈ ordinary, cash_dividend, share_basis_event.
* `adjclose_delta` = ln(AC_t/AC_{t−}) − r_tr_raw; `adjclose_tol` = 1e-4 (no dividend) or 1.5·a·(|r|+a)+1e-4 with
  a = D/C^s_{t−}.
* `flags`: `EXTREME_RETURN` (|r| > 0.15, R7: kept, reviewed), `ADJCLOSE_INCONSISTENT[_POSSIBLE_MISSING_DIVIDEND]`.

### Feature table (`features.csv`)

* `date` is the forecast origin t (end of session t, A-05). The 18 features are listed with their windows in
  `feature_specs.json` (`features/core.py`).
* `target` = usable r_TR of the next regular session (`target_date`); `target_status` is that return's status.
* `partition` ∈ warmup, initial_pool, validation, test (A-21; by origin date).
* `origin_ok` = not warm-up, all 18 features defined and target defined. `exclusion_reason` ∈ WARMUP,
  TARGET_UNDEFINED:<status>, FEATURE_NAN, FEATURE_NAN:NIFTY_WINDOW. The same mask applies to every model, policy,
  delay and budget (EXPERIMENTAL_PROTOCOL §3).

## 3. Manifests (`<data_dir>/manifests/`, committed)

`raw_downloads.jsonl`, `downloads.jsonl`, `builds.jsonl`: DATA_ACQUISITION.md §5.

## 4. Configuration inputs (committed)

`configs/data.yaml` (validated by `data/config.py`), `configs/corporate_actions.csv`,
`configs/calendar/nse_special_sessions.csv`, `configs/calendar/nse_trading_holidays.csv`.


## Corporate-action registry `configs/corporate_actions.csv` — schema v2 (A-25, 2026-12-19)

| Column | Meaning |
|---|---|
| `symbol, ex_date, action` | stock, ex-date, type (split, bonus, rights, demerger, …) |
| `ratio_text` | terms as published (free text) |
| `entitlement_new, entitlement_held` | new shares per held shares; several rights components separated by `;` |
| `issue_price` | rights issue price(s), `;`-separated, matching the components |
| `factor_method` | `bonus_ratio` (held/(held+new)), `split_ratio` (held/new), `rights_nse_fo` ((P−E)/P with E = Σ(P−Sᵢ)Aᵢ/(ΣAᵢ+B)), `demerger_discovered_price` (discovered/reference), `stated`, `none` |
| `reference_price, reference_price_source` | P: NSE close on the last cum date (rights) or previous close (demerger); checked against the NSE file when on file |
| `discovered_price` | demerger special pre-open discovered price |
| `official_adjustment_factor` | factor as stated in the source (checked against the computed factor to its last decimal) |
| `source_class` | `nse_official`, `secondary_press`, `secondary_broker`, `yahoo_event` |
| `evidence_status` | `official_document_on_file` (only with `nse_official`, needs `document_path` + `document_sha256`), `official_cited_not_on_file`, `secondary_only`, `self_referential_only` |
| `source_ref, document_path, document_sha256, secondary_refs, notes` | provenance; `document_path` is relative to the data directory (`raw/nse/circulars/…`) |

Only `official_document_on_file` with a file whose SHA-256 matches can give `VERIFIED`; a missing file or a different
hash is treated as `official_cited_not_on_file`. A factor mismatch gives `MISSING_EVENT_MISMATCH` only for
`nse_official` sources; otherwise the event stays `MISSING_UNVERIFIED_EVENT`.


## Path convention for provenance (A-28, pipeline ≥ 1.1.1, NSE tool ≥ 1.1.1)

Every file path written into a manifest, CSV or report is **relative** to the data directory (pipeline) or to the
repository root (NSE tool) and uses **'/'** on every operating system, e.g. `raw/nse/manual/BhavCopy_…zip`
(`nse_evidence.csv`, `build_manifest.json` → `adjust.nse_files`, `adjust.nse_corporate_action_files`) and
`data/raw/nse/bhavcopy/…` (`data/raw/MANIFEST_validation.jsonl`, `validation_summary.json`). Such paths resolve on
Windows too, because pathlib accepts '/'. Absolute or machine-specific paths are never written. Registry
`document_path` values must follow the same rule (checked when the registry is loaded).
Legacy records: NSE tool 1.0.0 on Windows wrote backslash paths (`data\raw\…`) into `MANIFEST_validation.jsonl`
and the report `20261219T054135Z`; they are preserved unchanged. Before 1.1.1 the pipeline wrote the absolute path
of NSE corporate-action exports (none had been supplied, so no real manifest contains one).

## 6. Synthetic streams (Phase 2; `synthetic/io.py`)

Location `<output.dir>/<stream_id>/` (default `data/synthetic/`, git-ignored, write-once). `stream_id` =
`syn_<mechanism>_<pattern>_<severity>_r2-<level>_seed<seed>_<config sha256[:8]>`.

| File | Deterministic | Columns / keys |
|---|---|---|
| `stream.csv` | yes | `session` (0…N−1), `segment` (warmup / initial_pool / validation / test), `open`, `high`, `low`, `close`, `volume` (int ≥ 1), `return` (log, = ln close_n/close_{n−1}), `market_close`, `market_return` (m_n) |
| `ground_truth.csv` | yes | `session`, `segment`, `regime` (A / B / transition), `w`, θ(n) = `c, a, b, kappa, mu_m, rho_m, s_m, omega`, `long_run_var`, `cond_var` (h_n), `cond_var_next` (h_{n+1}; empty on the last row), `innovation` (u_n), `shock_flag`, `shock_size`, `oracle_mean` (E[r_{n+1} | F_n]) |
| `ground_truth.json` | yes | `stream_id`, `data_kind`, `generator_version`, `seed`, `config`, `config_sha256`, `config_file_sha256_normalized`, `mechanism`, `pattern`, `severity`, `severity_values`, `change_points`, `events`, `transitions`, `placement_window`, `segments`, `n_sessions`, `regime_parameters`, `calibration`, `shocks`, `rng`, `timing`, `assumptions`, column lists |
| `provenance.json` | no | `stream_id`, `generator_version`, `files_sha256` of the three files, `environment` (incl. creation time, git state), `numerical_environment` (A-40: OS, Python, NumPy/SciPy/pandas/pydantic/PyYAML versions, BLAS) |

Floats: Python shortest round-trip repr; NaN = empty field. JSON: sorted keys, indent 1. UTF-8, LF. The oracle mean
and all ground truth are for evaluation only and never model inputs.

## 7. Feedback table (Phase 2; `feedback/tracker.py`)

`FeedbackTracker.write_csv(path)` (write-once), one row per forecast: released rows in release order, then pending
rows in their future release order.

| Column | Meaning |
|---|---|
| `prediction_id`, `stream_id` | unique forecast id; asset or synthetic stream |
| `origin_idx`, `target_idx` | trading-session indices (target = origin + 1 by default) |
| `delay`, `reveal_idx` | D; reveal_idx = target_idx + D (A-37) |
| `origin_label`, `target_label` | optional labels (e.g. dates for real data; empty for synthetic) |
| `model_version`, `features_ref`, `config_ref` | references supplied at record time |
| `y_hat` | forecast |
| `label_status` | pending / revealed / unavailable |
| `y_true`, `error` | actual and y_true − y_hat; empty unless revealed |
| `revealed_at_idx`, `release_seq` | session of release (= reveal_idx) and global release order; empty while pending |
