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
| `model_version`, `features_ref`, `config_ref` | references supplied at record time; the Phase 3 `LabelGate` writes the logical `features_ref` `core18_v1@<origin_idx>` (A-83) |
| `y_hat` | forecast |
| `label_status` | pending / revealed / unavailable |
| `y_true`, `error` | actual and y_true − y_hat; empty unless revealed |
| `revealed_at_idx`, `release_seq` | session of release (= reveal_idx) and global release order; empty while pending |

## 9. Phase 3 table format, canonical JSON and run tables (M2.3–M3b, M3d–M3f; A-47, A-57, A-58, A-59–A-63, A-65–A-84, A-88, A-92, A-98, A-99)

Code: `src/budget_adaptation/persistence/tables.py` (typed Parquet tables) and `persistence/jsonio.py` (canonical
JSON); the M2.4 determinism probe is `persistence/determinism.py` (§9.8) and the general table comparator is
`persistence/compare.py` (§9.9). The run-table schemas are in `persistence/schemas.py`: `predictions` (§9.10) and
`decisions` (version 1 §9.11, version 2 §9.12); run directories and the other run
schemas are specified in §9.13 (A-99) and implemented in M3h, the metrics in M3i. The approved Parquet variant is `zstd3` (§9.5, A-98).

### 9.1 Canonical JSON (`jsonio`)

`canonical_json_bytes(obj)`: keys sorted at every level, indentation of one space, ASCII escaping, UTF-8, LF line
endings, exactly one trailing newline. Accepted values are exactly `dict` (with `str` keys), `list`, `str`, `int`,
finite `float`, `bool` and `None`; anything else (tuples, sets, bytes, dates, NumPy scalars or arrays, NaN, ±∞,
subclasses) raises `JsonValueError` naming the path (for example `$.metrics.mae`). Unlimited budget values are
written as `null` plus a flag. `write_json_once(path, obj)` writes through `utils.io.write_once_bytes`;
`read_json(path)` rejects duplicate keys and the tokens `NaN`, `Infinity`, `-Infinity`. The Phase 1 writer
`utils.io.write_once_json` is unchanged and not canonical.

**P3 policy descriptor (M3f, `experiments/descriptor.py`; A-94 and its clarification).** The descriptor is serialized with
`canonical_json_bytes`, and the `config_ref` of P3 is the SHA-256 of exactly those bytes, including the indentation and the
trailing newline. The output is not stripped, normalized or reserialized. The compact serialization of the configuration hash
(`experiments/config.py`) is not used for it. The order in which the keys were set does not matter; the JSON type of a value
does (`50` and `50.0` give different bytes). At the preliminary settings and River 0.27.0 the SHA-256 is
`d0625ca83bde82e51190a009473c9425606734fb9333af81e587d4a1b738bd69` for `adwin` and
`e0978ca9f1b333f5c5b6e4c2217bf716196b22aafc09c0e586edaa993576cef7` for `page_hinkley`.

### 9.2 Types and input (A-61)

| `ColumnType` | Parquet / Arrow | Input array (non-nullable: plain `ndarray`; nullable: `numpy.ma.MaskedArray`) |
|---|---|---|
| `int64` | INT64 / int64 | dtype `int64` exactly |
| `float64` | DOUBLE / float64 | dtype `float64`; unmasked NaN and ±∞ rejected |
| `bool` | BOOLEAN / bool | dtype `bool` |
| `string` | BYTE_ARRAY UTF-8 / string | dtype `object` holding `str`; invalid UTF-8 (lone surrogates) rejected |
| `date32` | INT32 DATE / date32 | dtype `datetime64[D]`; unmasked NaT rejected |

No implicit casting (int32, float32, `<U` strings, `datetime64[ns]` and the like are rejected). Timestamps, decimals
and nested types cannot be expressed. Columns must match the schema's names exactly, be one-dimensional and have
equal lengths; zero-row tables are allowed.

### 9.3 Nullable columns (A-57, A-63)

* A nullable column is written and read as `numpy.ma.MaskedArray`; a non-nullable column as a plain `ndarray`.
* On write, values at masked positions are ignored and stored as Parquet nulls (a masked NaN or NaT is fine).
* On read, the mask is always a full boolean array (never `nomask`), and masked positions of the underlying buffer
  hold fixed placeholders: `0`, `0.0`, `False`, `""`, `1970-01-01`. **The mask is authoritative. The placeholders
  remain reachable through `.data`; consumers must never interpret masked underlying values as observations.**
* Nulls are never turned into 0 or NaN in an unmasked position, integer columns stay `int64`, and floats are
  bit-exact (including −0.0, subnormals and extremes). Arrow's own `to_numpy()` would turn a nullable int64 column
  into float64 with NaN; the reader therefore fills nulls with the placeholder and reads the mask separately.

### 9.4 Table kinds and column classes (A-57)

| Kind | Columns | Byte identity |
|---|---|---|
| `deterministic` | deterministic only | the whole file |
| `measurement` | at least one deterministic and at least one measured or provenance column | only the deterministic columns, through `deterministic_digest` (SHA-256 of the deterministic projection) |

Measured columns hold elapsed times and overheads; provenance columns hold host, process or path facts, and content
hashes such as `features_sha256` (A-83). Neither takes part in identity or equivalence, but their names, types and
nullability are part of the schema. Timestamps, run IDs and environment values never go into deterministic columns. The
digest depends on the compression variant.

### 9.5 Writer, footer and variants (A-59, A-62)

* Written with `pyarrow.parquet.ParquetWriter` (pandas is not used), `store_schema=False`, and exactly four footer
  key-value entries added with `add_key_value_metadata`: `bama.schema_name`, `bama.schema_version` (decimal string),
  `bama.table_kind`, `bama.column_classes` (compact sorted JSON `{column: class}`). Column order, types and
  nullability are checked from the Parquet schema itself (REQUIRED for non-nullable, OPTIONAL for nullable).
* Every pyarrow 26.0.1 writer option is set explicitly (`PARQUET_WRITER_OPTIONS`): `version "2.6"`,
  `data_page_version "1.0"`, `data_page_size 1_048_576`, `max_rows_per_page 20_000`, `write_batch_size 1_024`,
  `use_dictionary True`, `dictionary_pagesize_limit 1_048_576`, `write_statistics True`, `use_byte_stream_split
  False`, `column_encoding None`, `store_schema False`, `write_page_index False`, `write_page_checksum False`,
  `bloom_filter_options None`, `sorting_columns None`, `use_content_defined_chunking False`,
  `use_compliant_nested_type True`, `store_decimal_as_integer False`, `write_time_adjusted_to_utc False`,
  `coerce_timestamps None`, `use_deprecated_int96_timestamps None`, `allow_truncated_timestamps False`, `flavor None`,
  `filesystem None`, `encryption_properties None`, `writer_engine_version None`; `row_group_size 1_048_576`. A test
  requires these to cover every parameter of both `pq.write_table` and `pq.ParquetWriter`.
* Row groups: one for a non-empty table; a zero-row table is written by pyarrow 26.0.1 as one row group with zero
  rows, and the reader accepts zero or one row group when there are no rows.
* Variants: `zstd3` (`compression "zstd"`, level 3) and `none` (uncompressed), both fully supported and tested.
  **Approved for run tables: `zstd3`** (A-98, 2026-12-28), by the A-57 rule: zstd3 if it passes on both platforms, else
  uncompressed, CSV only if neither passes. It passed on both, so no CSV fallback exists. *State of the code
  (since M3h, `31f1177`):* `SELECTED_PARQUET_VARIANT` is `zstd3`, and a call without an explicit `variant` uses it. Without a
  selection such a call would raise `VariantSelectionPending`. The approval covers PyArrow 26.0.1 with the options above. Another version or option needs a new probe run
  and approval.
* Footer facts for audits: `footer_summary()` (`created_by`, key-value metadata, rows, row groups, per-column
  compression, encodings, statistics).

### 9.6 Reading (A-60)

`read_table` / `read_table_bytes` read the whole file into memory and use only
`ParquetFile.read(use_threads=False)`. They reject: footer keys other than the four, any footer value differing from
the expected schema (name, version, kind, column classes), column name/order/type/nullability differences, nulls in a
non-nullable column, unexpected row-group counts and files that are not readable Parquet.

**Observed behaviour (Linux, pyarrow 26.0.1, this environment; not a confirmed general defect):**
`pq.read_table(..., use_threads=True)` (the dataset reader) intermittently aborted the Python interpreter at exit
(about 15–30 % of short runs, exit code 134, after the work had finished); `ParquetFile.read` (threaded or not) and
unthreaded `read_table` did not abort in 20 runs each. The module therefore never uses `pq.read_table`, and a
20-process write-read-exit test (both variants) plus a syntax-tree guard keep it that way.

### 9.7 Writing once

`write_table(path, …)` and `write_json_once(path, …)` build the bytes fully in memory and then call
`utils.io.write_once_bytes` (exclusive create, fsync, parent folders created; `WriteOnceError` if the file exists).
An I/O error during the write itself could leave a partial file; atomic temporary-file-plus-rename belongs to the
run directories (formerly "M6"; implemented in M3h, §9.13).

### 9.8 Parquet determinism probe (M2.4; A-65–A-72)

Code: `persistence/determinism.py` with the wrapper `scripts/phase3_determinism_probe.py`; a validation tool, not part
of the production write path (not exported, never imported by production code, never changes `tables.py`/`jsonio.py`,
never sets `SELECTED_PARQUET_VARIANT`). Full results: `docs/PHASE_3_M24_DETERMINISM_REPORT.md`; compact evidence:
`docs/evidence/phase3_m24/`.

* **Inputs (A-66).** `probe_deterministic` (11 deterministic columns: int64, float64, bool, repeated and
  high-cardinality UTF-8 strings, date32; nullable and non-nullable) and `probe_measurement` (5 deterministic,
  1 measured, 2 provenance columns), each at 0, 1, 1,230 and 200,000 rows; software-test seed 20261224. Built from
  NumPy integer draws and exact operations only, so Windows and Linux build identical inputs.
* **Identity (A-68).** Logical digests (SHA-256 per column of the mask bytes and the values, with masked positions
  replaced by the §9.3 placeholders; strings length-prefixed UTF-8; dates as days since 1970-01-01) define input and
  decoded identity. Measurement tables: deterministic columns only; measured and provenance values are hashed
  separately and never enter identity.
* **Conditions (A-67).** Per variant: G01, P01–P12 (in-process; P09 production `ParquetWriter` file vs buffer, P10
  `pq.write_table` file vs buffer) and C01–C10 (separate processes, one change each from the C01 baseline: hash seed,
  time zone, locale, working directory, output path, Arrow pools). Outcomes `pass`, `fail` or `not_exercised` (a
  requested change that did not take effect, never `pass`).
* **`run`** `--out DIR [--variant zstd3|none|both] [--require-exercised IDS]`: writes `DIR/report.json` (canonical
  JSON, `bama.m24_determinism_probe/1`) and `DIR/reference/<variant>/<table>_<rows>.parquet`. Exit 0: no failed
  condition and every required condition exercised; 1: a failed or required-but-not-exercised condition (report still
  written); 2: usage or environment error (wrong pyarrow version; output folder that exists, has no parent, or lies
  inside a Git worktree or OneDrive; unknown condition id).
* **`compare`** `REPORT_A REPORT_B [--files-a DIR] [--files-b DIR] [--out FILE]` (A-70, A-71): reports must share probe
  version, writer settings, pyarrow version, input definitions and input digests; with `--files-*`, every referenced
  file is verified against its report (path `reference/<variant>/<key>.parquet`, existence, size, SHA-256, recorded
  decoded digests, footer summary and schema). Criteria: A-58 (byte identity reported, not required; schemas, footer
  metadata, row and row-group counts identical; discrete columns and null masks equal) with the A-40 `floats_agree`
  tolerance; measured and provenance columns excluded. Exit 0: equivalent; 1: not equivalent or undetermined (float
  digests differ and no files given); 2: not comparable or invalid evidence (each affected file named). Limited to the
  probe's own tables; not the M2.5 comparator (§9.9). `--out` is write-once canonical JSON
  (`bama.m24_determinism_comparison/1`).
* **Result (2026-12-24).** Both variants passed every condition on Windows (23/23) and every exercisable condition on
  Linux (21/21; C06/C07 not exercised there). Across platforms the eight deterministic files were byte-identical and
  both variants were logically equivalent; whole measurement files differ only in their process values, as designed.

### 9.9 General table comparator (M2.5; A-73–A-78)

Code: `persistence/compare.py`. It compares two tables of any `TableSchema`; the caller always supplies the schema both
sides must have.

* `compare_tables(schema, a, b)`: two mappings of in-memory columns (§9.2, §9.3).
* `compare_table_files(schema, path_a, path_b)`: two Parquet files. Both are always read with the production reader
  (§9.6) and validated, also when their bytes are identical; files are only read.

Neither function takes a tolerance or a compression variant. A `schema` argument that is not a `TableSchema` raises
`TableError`; every problem with the data itself is returned in the result.

**Outcomes (A-74).** `outcome` is decided by the deterministic columns only:

| Outcome | Meaning |
|---|---|
| `equivalent` | both sides are valid and meet every A-58 criterion |
| `not_equivalent` | both sides are valid, but row counts, null masks, discrete values or floats differ |
| `invalid` | at least one side cannot be compared; `problems` names side A or B and the reason |

**Validation.** `invalid` covers a missing or unreadable file; a file that is not Parquet or is truncated; a footer
(name, version, kind, column classes, extra or missing keys), column set, order, type or nullability that differs from
the expected schema; missing or extra in-memory columns, a wrong dtype, unequal column lengths, or an unmasked NaN, ±∞
or NaT. Damage inside the column data makes PyArrow raise its own errors rather than `TableError`; `compare_table_files`
catches these too and returns `invalid`. Page checksums are not written (§9.5), so damage that still decodes to valid
values cannot be recognised as damage: it is compared by content, and `byte_identical` and the SHA-256 values show that
the files differ. Two files with the same damage are `invalid`, never `equivalent`.

**Comparison rules (A-75).** Rows are compared by position; there is no key matching or sorting. Different row counts
are `not_equivalent` and no column is compared.

* *Null masks:* must be equal. The mask is authoritative (A-57): values under masks are never compared.
* *int64, bool, string, date32:* must be equal; strings by code point, without Unicode normalisation.
* *float64:* bit-identical values pass; all others must satisfy the existing A-40 `floats_agree`
  (`|x − y| ≤ max(1e-15, 1e-12·max(|x|, |y|))`). −0.0 and +0.0 differ in bits but agree.

**Self-comparison (A-74).** A valid table compared with itself, including the same path twice, is `equivalent`. There is
no path check; validity comes from the content.

**Identity versus equivalence (A-76).** Two facts are reported beside the outcome and never decide it:

* `deterministic_content_identical`: every deterministic column has equal masks and bit-identical values. It needs no
  compression variant and is stricter than `equivalent`, which also accepts float differences within A-40.
* `byte_identical` (with `sha256_a`, `sha256_b`): the whole files are identical. Files of the same content written with
  different variants are equivalent but not byte-identical. `None` for in-memory tables.

`deterministic_digest` (§9.4) stays the approved stored identity. The stricter same-platform rule of A-49 is applied by
the caller, because the comparator does not know where a file came from.

**Measurement tables (A-77).** Measured and provenance columns are validated against the schema and compared, but only as
diagnostics: their differences appear in `diagnostics` and `measurement_values_differ`, have no tolerance, and never
affect `outcome`, `problems` or `deterministic_content_identical`. Two runs with equal predictions and different timings
are therefore `equivalent` with `measurement_values_differ = True`.

**Result structure.** `TableComparison` (frozen dataclass; `to_dict()` is accepted by `canonical_json_bytes`):

| Field | Content |
|---|---|
| `table`, `version`, `kind` | from the expected schema |
| `outcome`, `problems` | outcome and the reasons for a negative one |
| `rows_a`, `rows_b` | row counts; `None` for a side that is not valid, and for both if either file is invalid |
| `deterministic_content_identical` | see above; `None` if invalid |
| `measurement_values_differ` | `None` if invalid, if row counts differ, or if the table has no such columns |
| `columns`, `diagnostics` | one `ColumnComparison` per deterministic column, and per measured or provenance column |
| `byte_identical`, `sha256_a`, `sha256_b` | whole files; a hash is `None` if that file could not be read |

| `ColumnComparison` field | Content |
|---|---|
| `name`, `type`, `column_class` | from the schema |
| `status` | `identical`; `within_tolerance` (deterministic floats only: bits differ, all accepted by A-40); `different` |
| `n_mask_differences` | rows that are null on one side only |
| `n_values_differing` | rows non-null on both sides whose values are not (bit-)identical |
| `n_outside_tolerance` | deterministic float columns only, else `None` |
| `max_abs_diff`, `max_rel_diff` | float columns only, else `None`; a difference too large for a float64 is infinite, and null in `to_dict()` |
| `first_row` | first row that breaks a rule; if none does, the first that differs; else `None` |

**Not the M2.4 probe comparator (A-78).**

| | `determinism.compare_reports` (§9.8) | `compare` (§9.9) |
|---|---|---|
| Compares | two probe reports, for the probe's two fixed tables | any two typed tables |
| Input | report JSON, optionally with reference folders | columns in memory, or two files and a schema |
| Schema difference | `not_equivalent` | `invalid`: the file is not the table the caller asked for |
| Undetermined outcome | yes, without the files | no: the content is always available |
| Process values | excluded | reported as diagnostics |
| Intended use | validation command line only | run outputs of the research engine (no caller yet) |

Both apply A-58 with the same `floats_agree`. The probe and its accepted results are unchanged, production code does not
import it (A-65), and a parity test keeps the shared behaviour equal.

### 9.10 Prediction table `predictions` (M3b; A-80, A-81, A-83, A-84)

Code: the schema is `persistence/schemas.py` (`PREDICTIONS`, version 1, kind `measurement`); the columns are built by
`streams/predictions.py` (`prediction_table_columns(gate)`). One table covers one finished `LabelGate`, that is one
stream and one delay, with one row per forecast in origin order. A stream without any forecastable origin gives a valid
table with zero rows.

| Column | Type | Nullable | Class | Content |
|---|---|---|---|---|
| `prediction_id` | string | no | deterministic | `<stream_id>:<origin_idx>`; unique within a run |
| `stream_id` | string | no | deterministic | `real_<SYMBOL>` or the synthetic stream id |
| `origin_idx` | int64 | no | deterministic | session index of the forecast origin t |
| `origin_date` | date32 | yes | deterministic | its date; null for synthetic streams |
| `target_idx` | int64 | no | deterministic | `origin_idx` + 1 |
| `target_date` | date32 | yes | deterministic | its date; null for synthetic streams and for the withheld target |
| `partition` | string | no | deterministic | partition of the origin (`validation` in Phase 3) |
| `delay` | int64 | no | deterministic | D (A-37) |
| `reveal_idx` | int64 | no | deterministic | `target_idx` + D |
| `model_version` | string | no | deterministic | version of the model that made the forecast (format: A-86) |
| `features_ref` | string | no | deterministic | logical reference `core18_v1@<origin_idx>` (A-83) |
| `config_ref` | string | yes | deterministic | configuration reference; null if none was given |
| `y_hat` | float64 | no | deterministic | forecast |
| `label_status` | string | no | deterministic | `revealed` or `unavailable` |
| `unavailable_reason` | string | yes | deterministic | `MISSING_LABEL` or `WITHHELD_FINAL_TEST`; null if revealed |
| `y_true` | float64 | yes | deterministic | actual return; null if unavailable |
| `error` | float64 | yes | deterministic | `y_true` − `y_hat`; null if unavailable |
| `revealed_at_idx` | int64 | no | deterministic | session of release (= `reveal_idx`) |
| `features_sha256` | string | no | provenance | SHA-256 of the row's 18 exact float64 values (little-endian, `FEATURES` order) |

**Label outcomes**

| `label_status` | `unavailable_reason` | `y_true`, `error` | `target_date` (real streams) |
|---|---|---|---|
| `revealed` | null | present | present |
| `unavailable` | `MISSING_LABEL` (the validation return is undefined) | null | present |
| `unavailable` | `WITHHELD_FINAL_TEST` (the target session belongs to the final test) | null | null |

The reason is decided by position (`target_idx` ≥ `stage_end`), never by looking at the withheld label.

* **Source.** Rows come from the tracker's complete release history, unavailable forecasts included, never from the
  return value of `finish()`. Every forecast and its release are checked against the stream and the timing rule, and
  the set of origins against the forecastable origins. Private labels are not reread and the tracker is not changed.
* **Rules between columns** are checked when the table is built. A reader checks types and nulls only (§9.6).
* **Writing** uses the approved variant (A-98) since M3h. A stored run holds version 2 (§9.13.1).
* **Not in version 1:** the reference forecasts of A-45 (version 2, implemented in M3g, §9.13.1; a run returns version 2) and model-training metadata (A-86; `models`,
  §9.13.3).

**Input to these tables (M3a, A-81).** `streams.load_real_streams(build_dir, symbols)` hashes `features.csv` and
`partitions.json` against the build manifest and then requests exactly sessions × stocks data lines; `symbols` must be
the full stock universe of the build. It parses date, symbol, partition, the 18 features, `target` and `origin_ok`; in
the last validation session only the first 21 fields. `target_date`, `target_status` and `exclusion_reason` are never
parsed. On the build of record all four delays give 7,120 forecasts: 7,107 revealed, 3 `MISSING_LABEL` (RELIANCE
2020-05-12; BHARTIARTL 2019-04-22 and 2021-09-24) and 10 `WITHHELD_FINAL_TEST` (origin 2021-12-31).

### 9.11 Decision table `decisions` (M3d; A-52, A-88)

Code: the schema is `persistence/schemas.py` (`DECISIONS`, version 1, kind `measurement`); the columns are built by
`experiments/decision_log.py` (`decision_table_columns`). One table covers one finished run, with one row per session of
the stage in session order, also for sessions without a forecast. `PREDICTIONS` version 1 is unchanged.

| Column | Type | Nullable | Class | Content |
|---|---|---|---|---|
| `stream_id` | string | no | deterministic | as in `predictions` |
| `origin_idx` | int64 | no | deterministic | the session |
| `origin_date` | date32 | yes | deterministic | its date; null for synthetic streams |
| `delay` | int64 | no | deterministic | D (A-37) |
| `policy` | string | no | deterministic | policy name, for example `p0_no_retraining` |
| `config_ref` | string | yes | deterministic | configuration reference; null if none was given |
| `forecast_made` | bool | no | deterministic | whether this session has a row in `predictions` |
| `model_version_before` | string | no | deterministic | model in use at this session |
| `n_revealed` | int64 | no | deterministic | labels newly released at this session as `revealed` |
| `n_unavailable` | int64 | no | deterministic | labels newly released at this session as `unavailable` |
| `decision` | string | no | deterministic | `WAIT`, `RETRAIN` or `REJECT` |
| `reason_code` | string | no | deterministic | one of the approved baseline codes (A-52) |
| `fit_attempted` | bool | no | deterministic | whether a candidate fit was attempted; the initial fit never counts |
| `model_version_after` | string | no | deterministic | model for the next forecast |
| `policy_us` | float64 | no | measured | time of the policy call in microseconds |

* **Measured time.** `policy_us` is always recorded and is excluded from byte identity and equivalence (A-49, A-57).
* **Labels released by `finish()`** are in neither count. They appear only in `predictions`.
* **No outcomes.** Actual returns and errors are only in `predictions`.
* **Checks.** The builder runs after `finish()`. It refuses rows that miss, repeat or reorder a session, that contradict
  the stream or the finished prediction table, that use an unknown code or a code with the wrong decision, or that change
  the model version without a `RETRAIN` decision. A reader checks types and nulls only (§9.6).
* **Writing** uses the approved variant (A-98) since M3h. The runner returns the columns in memory and writes nothing;
  `experiments/storage.py` stores them (§9.13).
* **Not in version 1:** the supporting values of a decision (ADAPTATION_POLICY_DESIGN §4). P0 has none; P1 and P2 use
  version 2 (§9.12).

Under P0 every row has `WAIT`, `W_NO_RETRAINING_POLICY`, `fit_attempted` false and `<family>-v1` before and after. On the
build of record an INFY run gives 739 rows: 718 sessions with a forecast and 21 without.

### 9.12 Decision table `decisions`, version 2 (M3e; A-92 and its amendment of 2026-12-27)

Code: `DECISIONS_V2` in `persistence/schemas.py`; columns from `decision_table_columns_v2` in `experiments/decision_log.py`.
P1, P2 and P3 use version 2. **P0 keeps version 1, which is unchanged** (§9.11): same columns, same content. The version is part
of the file, so a file of one version is refused when it is read as the other. `RunResult.decisions_schema` names the
version of a run.

Version 2 has the 15 columns of version 1, identical and in the same order, followed by:

| Column | Type | Nullable | Class | Content |
|---|---|---|---|---|
| `elapsed_sessions` | int64 | yes | deterministic | P1: sessions since the deployment session of the current model (stage start for the initial model) |
| `n_errors` | int64 | yes | deterministic | P2, P3: revealed errors of the current model so far |
| `mae_reference` | float64 | yes | deterministic | P2: mean absolute error of its first n_e revealed errors |
| `mae_recent` | float64 | yes | deterministic | P2: mean absolute error of its latest n_e revealed errors |

* **Nulls.** P1 fills only `elapsed_sessions`. P2 always fills `n_errors`, and both averages only when they are compared, that
  is from 2 n_e errors on. With `W_INSUFFICIENT_FEEDBACK` both averages are null.
* **P3 (M3f; A-92 amendment).** P3 uses version 2 without any change of columns, types or order. It
  fills `n_errors` in every row with the number of revealed errors belonging to the current model so far, the meaning the
  column has for P2, and leaves the other three null. The count is not the detector's internal one, which River restarts after
  an alarm. P0 stays on version 1; the records of P1 and P2 do not change.
* **The values stay** when the request ends as WAIT `W_NO_NEW_LABELS` or as REJECT.
* **Meaning.** The two averages are the inputs of P2's own rule over short windows. They are not evaluation metrics of a
  model or policy.
* **No outcomes.** Actual returns and single errors are only in `predictions`.
* **Checks.** All checks of version 1 apply. In addition `elapsed_sessions` and `n_errors` are recomputed from the decisions
  and the finished prediction table, and a value in a column that does not apply is refused.
* **Reproducibility.** The four columns are deterministic: byte-identical in an equivalent environment, the averages within
  A-40 between different ones, the two counts exact (A-49).
* **Writing** as in version 1 (§9.11).

### 9.13 Files of one run [APPROVED A-99, 2026-12-28; **implemented in M3h** (2026-12-30, `31f1177`), the columns of §9.13.1 in M3g; §9.13.10 and §9.13.13 in M3i (`05bfcd8`)]

One finished run is one write-once folder `results/<run_id>/`, outside Git. Run ID: EXPERIMENTAL_PROTOCOL §8.

*Implemented in M3h (2026-12-30, `31f1177`):* folder, lock, manifest, reader and index in `persistence/runs.py`; schemas in
`persistence/schemas.py`; `run_and_store`, `config.json`, the tables and the checks between them in `experiments/storage.py`. Report:
PHASE_3_M3H_ACCEPTANCE_REPORT.

| File | Purpose | Kind |
|---|---|---|
| `manifest.json` | what was run, with what, where and when; hashes of all other files | provenance |
| `config.json` | the resolved configuration of this run | deterministic |
| `predictions.parquet` | every forecast with its outcome and both reference forecasts | measurement (§9.4) |
| `decisions.parquet` | every decision with its reason | measurement |
| `models.parquet` | every deployed model and its training window | measurement |
| `budget_events.parquet` | the accounting record of the budget manager | measurement |
| `timings.parquet` | measured compute times | measurement |
| `events.parquet` | derived timeline of drift alarms, requests, fits and deployments | deterministic |
| `metrics.json` | metrics of EXPERIMENTAL_PROTOCOL §3.1 | mixed, separated by block |
| `ground_truth_ref.json` | synthetic runs only: which ground truth belongs to the stream | deterministic |

**Common rules**
* **Kinds and classes** are those of §9.4. "det", "meas" and "prov" below mean deterministic, measured and provenance. Only
  deterministic columns take part in identity and equivalence (A-49, A-57). A table is of kind *measurement* as soon as it has one measured or
  provenance column.
* **Linking.** The tables hold no run ID, because it contains the time and would break byte identity (A-49). The folder and the
  manifest identify the run. Within a run the tables join on `stream_id` and `origin_idx`, and on `model_version`.
* **Dates** are null for synthetic streams. JSON files are canonical JSON (§9.1); an unlimited value is `null`, never infinity.
* **Writing.** All files are written into a temporary folder on the same drive, the manifest last. The folder is then renamed to
  its final name. An existing folder is never changed or replaced.
* **Failed runs.** A run that stops with an error keeps no tables and no metrics (A-88). Its folder holds only `config.json` and a
  manifest with `status = failed` and the error. A leftover temporary folder is never a run.
* **Order of writing (A-99 clarification, 2026-12-30).** (1) `config.json`; (2) the run itself; (3) all tables, and `ground_truth_ref.json`
  for a synthetic run; (4) every file is read back and compared with its hash, and the tables are checked against each other; (5) the
  extension point; (6) every file is read back again; (7) `manifest.json`; (8) the rename to the final name.
* **Extension point (A-99 clarification).** Step 5 is the only way to add a file after the tables. It is called once, for completed runs
  only. It receives a read-only view of the stored tables and of `config.json`, no path and no ground truth, and returns JSON objects by
  file name. Only `metrics.json` is permitted. The storage code writes it, never over an existing file. If step 5 or 6 fails, there is no
  final folder. M3h leaves the point unused; M3i uses it for §9.13.10. A finished folder is never changed.

#### 9.13.1 `predictions.parquet`, schema version 2

The 19 columns of version 1 (§9.10), unchanged and in the same order, followed by:

| Column | Type | Nullable | Class | Content |
|---|---|---|---|---|
| `y_hat_zero` | float64 | no | det | zero forecast: 0.0 at every forecast origin |
| `y_hat_train_mean` | float64 | no | det | mean target of the training rows of the model named in `model_version`: `math.fsum(y) / n`, fixed at its fit |

Both exist for exactly the origins with a model forecast, also where the label is unavailable. The mean changes only when a new model
makes its first forecast. It uses the released training rows of that model and nothing else. No policy sees either column
(A-45). Their errors follow from `y_true` and are not stored.

*Implemented in M3g (2026-12-29, `e52a206`):* schema `persistence/schemas.py` `PREDICTIONS_V2`; columns built by
`streams/predictions.py` `prediction_table_columns_v2(gate, references)`, which applies the checks of version 1 and refuses references
that do not match the model forecasts in origin and version, a zero forecast other than 0.0, and a mean that is not finite or changes
within one model version. The table is built in memory; it is written by M3h.

#### 9.13.2 `decisions.parquet`

Version 1 for P0 (§9.11), version 2 for P1, P2 and P3 (§9.12). Unchanged.

#### 9.13.3 `models.parquet`, schema version 1

One row per deployed model, the initial one first.

| Column | Type | Nullable | Class | Content |
|---|---|---|---|---|
| `stream_id` | string | no | det | as in `predictions` |
| `model_version` | string | no | det | `<family>-v<number>` (A-86) |
| `version` | int64 | no | det | the number |
| `family` | string | no | det | model family |
| `seed` | int64 | no | det | model seed of the run |
| `fit_kind` | string | no | det | `initial` or `candidate` |
| `deployed_at_idx` | int64 | no | det | session of the deployment; stage start for the initial model. Used from the next session on, the initial model from this one on |
| `deployed_at_date` | date32 | yes | det | its date |
| `n_rows` | int64 | no | det | number of training rows |
| `first_origin_idx`, `last_origin_idx` | int64 | no | det | first and last training origin |
| `y_train_mean` | float64 | no | det | mean training target, equal to `y_hat_train_mean` of its forecasts |
| `training_sha256` | string | no | prov | training fingerprint (A-86). Provenance for the reason of A-83: synthetic features may differ in their last bits across platforms |

The fitted model itself is not stored. It can be refitted from the data, `config.json` and this table, and checked by the fingerprint.

#### 9.13.4 `budget_events.parquet`, schema version 1

One row per event of the budget manager, in the order of the log (`BudgetEvent`, BUDGET_MANAGER_DESIGN §10).

| Column | Type | Nullable | Class | Content |
|---|---|---|---|---|
| `event_idx` | int64 | no | det | 0, 1, 2, … |
| `stream_id` | string | no | det | |
| `origin_idx` | int64 | no | det | session |
| `event` | string | no | det | event name of the budget manager |
| `fit_kind` | string | yes | det | `initial` or `candidate`, for fits |
| `version` | int64 | yes | det | model number being fitted or deployed |
| `n_deployed_after` | int64 | no | det | deployments after the event |
| `est_cost_s` | float64 | yes | meas | cost estimate; null if none exists (A-91) |
| `deadline_s` | float64 | yes | meas | deadline; null if there is none or it is unlimited |
| `deadline_unlimited` | bool | yes | det | true if the deadline is unlimited; null if the event has no deadline |
| `pipeline_fit_s`, `wall_s`, `charged_s` | float64 | yes | meas | times of a finished or failed fit |
| `charged_after_s` | float64 | no | meas | charged time in total after the event |
| `since_first_event_s` | float64 | no | meas | `at_s` minus `at_s` of the first event; only differences of that clock have a meaning |

Columns that only enforcement needs (BUDGET_MANAGER_DESIGN §8) come with a later version in Phase 4.

#### 9.13.5 `timings.parquet`, schema version 1

The separate record of measured compute times (A-49, A-99).

| Column | Type | Nullable | Class | Content |
|---|---|---|---|---|
| `timing_idx` | int64 | no | det | 0, 1, 2, … |
| `stream_id` | string | no | det | |
| `item` | string | no | det | `initial_fit`, `candidate_fit` or `run_stream` |
| `origin_idx` | int64 | yes | det | session of the fit; null for `run_stream` |
| `model_version` | string | yes | det | version that was fitted, also if the fit failed |
| `status` | string | no | det | `completed` or `failed` |
| `pipeline_fit_s` | float64 | yes | meas | time inside `Pipeline.fit` |
| `charged_s` | float64 | yes | meas | charged time; 0 for the initial fit (A-87) |
| `wall_s` | float64 | no | meas | time of the whole call |

One row per fit, attempted or initial, and one last row for the whole `run_stream` call. The fit times must equal those of
`budget_events`, which is checked when the folder is written. The policy time per session is `policy_us` in `decisions`. Time for
loading data and writing files is not part of the run and is not recorded here.

#### 9.13.6 `events.parquet`, schema version 1

A timeline derived from `decisions` and `budget_events`. It adds no information of its own and can be regenerated from them.

| Column | Type | Nullable | Class | Content |
|---|---|---|---|---|
| `event_idx` | int64 | no | det | 0, 1, 2, … |
| `stream_id` | string | no | det | |
| `origin_idx` | int64 | no | det | session |
| `origin_date` | date32 | yes | det | its date |
| `kind` | string | no | det | `detected`, `request` or `budget` |
| `event` | string | no | det | `DRIFT_ALARM`, `UPDATE_REQUEST`, or the event name from `budget_events` |
| `reason_code` | string | yes | det | reason code of the decision, for `UPDATE_REQUEST` |
| `model_version` | string | yes | det | model in use, or the version being fitted or deployed |
| `fit_kind` | string | yes | det | as in `budget_events` |
| `source` | string | no | det | `decisions` or `budget_events` |

* `DRIFT_ALARM` (P3 only) marks the first session at which a request of the current model is pending, which is the session of its
  alarm (A-93). On real data it is a detector event, never a ground truth.
* `UPDATE_REQUEST` marks every session at which a policy asked for an update, whatever came of it.
* Within a session the order is alarm, request, budget events.

#### 9.13.7 `config.json`

`schema_version`; `experiment_id`; `stage`; `stream` (id, kind, for real data build ID and symbol, for synthetic data scenario,
generation seed and generator configuration hash); `feature_set`; `model` (family, all parameters, seed); `window`; `delay`; `policy`
(name and all parameters; for P3 the descriptor of A-94 and its hash); `budget` (profile and limits, `null` = unlimited). The SHA-256 of
the exact bytes of this file is the configuration hash; its first 8 characters end the run ID.

#### 9.13.8 `manifest.json`

| Block | Content |
|---|---|
| `schema_version`, `run_id`, `experiment_id`, `status` | `completed` or `failed` |
| `started_at`, `finished_at` | UTC |
| `code` | commit, state of the working tree (`dirty`), package version |
| `config_sha256`, `config_ref` | hash of `config.json`; the reference used in the tables |
| `data` | real: build ID, SHA-256 of `features.csv` and `partitions.json`; synthetic: generator configuration hash; both: `source_sha256` of the stream and the covered period |
| `key` | stream, data kind, family, policy, detector (P3 only), delay, profile, model seed: the entry in the run matrix |
| `environment` | `experiment_environment()`: numerical environment (A-40), package versions, threads, CPU |
| `load` | number of concurrent experiment processes, at start and end, and how it is known. M3h: 1 and 1, `method = exclusive_lock`, because an operating-system lock admits one process per results folder (A-99 clarification) |
| `files` | for every other file: name, bytes, SHA-256, and for tables schema name, version, rows, Parquet variant and deterministic digest |
| `error` | failed runs only: session, step and message |

#### 9.13.9 Where every event is kept

| Event | Stored in | If not stored directly |
|---|---|---|
| **Experiment:** start, end, failure | `manifest.json` | |
| **Feedback:** release of each label, its session, status and reason | `predictions` (`revealed_at_idx`, `label_status`, `unavailable_reason`); counts per session in `decisions` | |
| **Drift:** alarm that starts a request | `events` (`DRIFT_ALARM`); request and result per session in `decisions` | |
| **Drift:** a further alarm while a request is pending | not stored: it changes no decision (A-93) | reproducible: the stored errors of the model, in release order, given to the detector described in `config.json` |
| **Drift:** true change points (synthetic only) | `ground_truth_ref.json` | |
| **Policy:** every decision, also WAIT | `decisions` | |
| **Budget:** admission, refusal, fit start and end, deployment | `budget_events`; also in `events` | |
| **Model:** deployment and first use | `models`; `predictions` (`model_version`) | |

#### 9.13.10 `metrics.json`

Definitions: EXPERIMENTAL_PROTOCOL §3.1. Blocks:

| Block | Class | Content |
|---|---|---|
| `schema_version` | det | |
| `observations` | det | `n_sessions`, `n_forecasts`, `n_sessions_without_forecast`, `n_scored`, `n_missing_label`, `n_withheld` |
| `errors` | det | `mae` and `rmse` for `model`, `zero` and `train_mean` |
| `relative` | det | `mae_vs_zero`, `rmse_vs_zero`, `mae_vs_train_mean`, `rmse_vs_train_mean` |
| `updates` | det | `n_requests`, `n_attempts`, `n_completed`, `n_failed`, `n_deployed`, `n_blocked` by reason code |
| `null_reasons` | det | for every `null` value above its reason |
| `compute` | meas | `charged_s`, `initial_pipeline_fit_s`, `initial_wall_s`, `candidate_pipeline_fit_s`, `candidate_wall_s`, `run_wall_s`, `policy_us_median`, `policy_us_p99` |

*Exact schema (A-100 clarification, 2026-12-30; implemented in M3i).* The blocks above are unchanged. Definitions:
EXPERIMENTAL_PROTOCOL §3.2.

Canonical JSON (§9.1). All fields always exist; no others are allowed.

| Path | Type | Null | Class |
|---|---|---|---|
| `schema_version` | integer, 1 | no | det |
| `observations.n_sessions`, `.n_forecasts`, `.n_sessions_without_forecast`, `.n_scored`, `.n_missing_label`, `.n_withheld` | integer >= 0 | no | det |
| `errors.mae.model`, `.zero`, `.train_mean` | number >= 0 | yes | det |
| `errors.rmse.model`, `.zero`, `.train_mean` | number >= 0 | yes | det |
| `relative.mae_vs_zero`, `.rmse_vs_zero`, `.mae_vs_train_mean`, `.rmse_vs_train_mean` | number >= 0 | yes | det |
| `updates.n_requests`, `.n_attempts`, `.n_completed`, `.n_failed`, `.n_deployed` | integer >= 0 | no | det |
| `updates.n_blocked.W_NO_NEW_LABELS`, `.R_BUDGET_COUNT_EXHAUSTED`, `.R_BUDGET_TIME_INSUFFICIENT` | integer >= 0 | no | det |
| `null_reasons` | object: path of each `null` field, for example `relative.mae_vs_zero`, to its reason; `{}` if there is none | no | det |
| `compute.charged_s`, `.initial_pipeline_fit_s`, `.initial_wall_s`, `.candidate_pipeline_fit_s`, `.candidate_wall_s`, `.run_wall_s`, `.policy_us_median`, `.policy_us_p99` | number >= 0 | no | measured |

`verify_metrics(stored_run)` recalculates the object from the finished folder and requires identical bytes, including `compute`,
because its sources are stored too.

#### 9.13.11 `ground_truth_ref.json` (synthetic runs only)

`schema_version`; `stream_id`; `scenario`; `generation_seed`; `generator_config_sha256`; `ground_truth_sha256` (SHA-256 of the canonical
JSON of the drift metadata); `change_points` (session indices, an empty list without drift). It is written after the run has
finished. *Clarified 2026-12-30 (A-99 clarification):* the hash covers the exact `ground_truth.json` bytes that `synthetic/io.py`
`serialise` produces. It is provenance; the other fields are deterministic. Neither the runner nor a policy reads ground truth. Real runs do not have this file.

#### 9.13.12 `results/index.csv`

One row per run folder, sorted by `run_id`: `run_id, experiment_id, stream_id, data_kind, scenario, generation_seed, family, policy,
detector, delay, profile, model_seed, status, started_at, config_sha256, manifest_sha256, path`. Fields that do not apply are empty; `path` is relative
with `/` (A-28). The index is regenerated from the manifests and replaced as a whole. It is a convenience: the run folders are the
record.

#### 9.13.13 Comparison tables, `results/aggregates/<experiment_id>/`

*Clarified 2026-12-30: location, third table, exact columns and one renamed column are given below the original text, which is unchanged.*

Calculated only from stored runs, by the rules of EXPERIMENTAL_PROTOCOL §3.1. In Phase 3 both are descriptive, for validation data and
untuned settings.

| File | One row per | Columns |
|---|---|---|
| `model_comparison.csv` | data kind, stream or scenario, family, delay; P0 only | keys; observation counts; `errors` and `relative` values |
| `policy_comparison.csv` | data kind, scenario, family, policy, detector, delay | keys; `n_runs_expected`, `n_runs_used`, `n_failed`; mean, standard deviation and number of values for every `errors` and `relative` value; sum and mean of the `updates` and `compute` values |

`statistical_tests.csv` and confidence intervals belong to Phase 5.

*Clarification (A-99 clarification on comparison tables, 2026-12-30; implemented in M3i).* It differs from the text above in these points:

| Above | Now |
|---|---|
| two files directly in `aggregates/<experiment_id>/` | one immutable folder per build, named by its generation ID, with a manifest (§9.13.14) |
| `model_comparison.csv` and `policy_comparison.csv` | also `run_metrics.csv`, one row per expected run |
| `n_failed` for failed runs | `n_runs_failed`; `n_failed` always means failed fits |
| one row per "stream or scenario" in `model_comparison.csv` | one row per stream; synthetic streams have scenario and generation seed as columns |
| sum and mean of all `compute` values | the two policy times: only `mean_of_run_policy_us_median` and `mean_of_run_policy_us_p99` |
| training-mean values like the other metrics | in `policy_comparison.csv` with the prefix `policy_dependent_` (EXPERIMENTAL_PROTOCOL §3.2.8) |

UTF-8, LF, comma, no quoting; the shortest exact text for floats, empty for no value, 1 or 0 for booleans. Fixed column and row order
(keys in the order shown; numbers sorted as numbers). `generation_id`: §9.13.14.

**`run_metrics.csv`**: 52 columns, one row per expected run

| Columns | Type | Failed run |
|---|---|---|
| `generation_id`, `run_id`, `manifest_sha256`, `config_sha256` | text | filled |
| `data_kind`, `stream_id`, `scenario`, `generation_seed`, `family`, `policy`, `detector`, `delay`, `profile`, `model_seed`, `window` | text or integer; scenario, generation seed and detector may be empty | filled |
| `status` | `completed` or `failed`, as in the run manifest | `failed` |
| `cohort` | `used`, `excluded` or `failed` (EXPERIMENTAL_PROTOCOL §3.2.7) | `failed` |
| `error_session`, `error_step` | integer; text; empty for completed runs | filled, session if known |
| `n_sessions`, `n_forecasts`, `n_sessions_without_forecast`, `n_scored`, `n_missing_label`, `n_withheld` | integer | empty |
| `mae_model`, `mae_zero`, `mae_train_mean`, `rmse_model`, `rmse_zero`, `rmse_train_mean` | float, may be empty | empty |
| `mae_vs_zero`, `rmse_vs_zero`, `mae_vs_train_mean`, `rmse_vs_train_mean` | float, may be empty | empty |
| `n_requests`, `n_attempts`, `n_completed`, `n_failed`, `n_deployed`, `n_blocked_W_NO_NEW_LABELS`, `n_blocked_R_BUDGET_COUNT_EXHAUSTED`, `n_blocked_R_BUDGET_TIME_INSUFFICIENT` | integer | empty |
| `charged_s`, `initial_pipeline_fit_s`, `initial_wall_s`, `candidate_pipeline_fit_s`, `candidate_wall_s`, `run_wall_s`, `policy_us_median`, `policy_us_p99` | float | empty |
| `null_reasons` | text `path=reason`, separated by `;` | empty |

Empty is never 0. There is no status "missing": a missing run refuses the whole set (EXPERIMENTAL_PROTOCOL §3.2.4). The error text
stays in the run manifest, because it may contain commas.

**`model_comparison.csv`**: 32 columns, P0 only

| Columns | Note |
|---|---|
| `generation_id`, `run_id` | |
| `data_kind`, `stream_id`, `scenario`, `generation_seed`, `family`, `delay`, `profile`, `model_seed`, `window` | keys |
| `status`, `n_families_expected`, `n_families_completed`, `families_matched` | EXPERIMENTAL_PROTOCOL §3.2.7 |
| the 6 observation, 6 error and 4 relative columns of `run_metrics.csv` | same names; empty for a failed run |
| `null_reasons` | |

**`policy_comparison.csv`**: 74 columns

| Columns | Number |
|---|---|
| `generation_id`, `data_kind`, `scenario`, `family`, `policy`, `detector`, `delay`, `profile`, `model_seed`, `window` | 10 |
| `n_runs_expected`, `n_runs_used`, `n_runs_failed`, `n_runs_excluded` | 4 |
| common-reference metrics `mae_model`, `rmse_model`, `mae_zero`, `rmse_zero`, `mae_vs_zero`, `rmse_vs_zero`: `<name>_mean`, `<name>_sd`, `<name>_n` | 18 |
| diagnostics `policy_dependent_mae_train_mean`, `policy_dependent_rmse_train_mean`, `policy_dependent_mae_vs_train_mean`, `policy_dependent_rmse_vs_train_mean`: `<name>_mean`, `<name>_sd`, `<name>_n` | 12 |
| for each of the 8 update counts: `<name>_sum`, `<name>_mean_per_run` | 16 |
| for `charged_s`, `initial_pipeline_fit_s`, `initial_wall_s`, `candidate_pipeline_fit_s`, `candidate_wall_s`, `run_wall_s`: `<name>_sum`, `<name>_mean_per_run` | 12 |
| `mean_of_run_policy_us_median`, `mean_of_run_policy_us_p99` | 2 |

The last two say that they are means of per-run values. They have no sum, and no pooled median or percentile over sessions is
calculated. `n_failed_sum` means failed fits; `n_runs_failed` means failed runs. Sums cover the runs used, not excluded or failed ones.

#### 9.13.14 Generations of comparison tables [APPROVED, A-99 clarification on comparison tables, 2026-12-30; implemented (M3i, `05bfcd8`)]

**Layout**

    results/aggregates/<experiment_id>/
        CURRENT.json                      the active generation; the only file that is ever replaced
        planned_runs.json                 pilot only (M3j): the expected matrix, written once before the first run
        records/                          write-once experiment records (§9.13.15)
        <complete generation ID, 64 characters>/       one immutable folder per generation
            expected_matrix.json   environment.json
            run_metrics.csv   model_comparison.csv   policy_comparison.csv
            manifest.json

`planned_runs.json` has the form of `expected_matrix.json`. A pilot can only be continued with exactly the same plan, commit included.

`environment.json` is the ordered list of the experiment records used. The run index already ignores `aggregates/`.

**Path length.** With the complete ID, the longest path of a table file has 116 characters below the results folder for the pilot's
name. A run file of the pilot can have about 158. The Windows limit is therefore still set by the runs. It is checked before anything
is written.

**Generation identity**

`generation_id` = SHA-256 of the canonical JSON of exactly these parts:

| Part | Content |
|---|---|
| `identity_version`, `experiment_id` | |
| `expected_matrix_sha256`, `environment_sha256` | SHA-256 of the two input files |
| `source_runs` | sorted list of run ID and `manifest_sha256` of all runs |
| `metrics_version`, `tables_version` | versions of the definitions in EXPERIMENTAL_PROTOCOL §3.2.1 to §3.2.3, and §3.2.4 to §3.2.8 with §9.13.13; raised by hand with every change of meaning |
| `code_fingerprint` | SHA-256 over the names and hashes of every source file that takes part in the calculation |
| **`builder_environment_sha256`** | SHA-256 of the canonical JSON of the builder environment (below) |

**Files in the code fingerprint:** all of `evaluation/` and `reporting/`, and the project modules they use: `persistence/runs.py`,
`tables.py`, `schemas.py`, `jsonio.py`; `utils/hashing.py`, `io.py`, `paths.py`, `serialize.py`, `environment.py`; and the package
files `__init__.py`. Line endings are normalised. A test compares this list with the project modules that are really loaded when tables
are built. Even a changed comment gives a new identity; the harm is only an additional generation with equal numbers.

The code that calculated each `metrics.json` during its run is covered separately: its commit is in the run manifest, whose hash is
part of `source_runs`.

**Folder name and collision check.** The folder is named by all 64 characters. If it exists, the parts in its manifest are compared one
by one with the new parts. Equal ID with different parts would be a hash collision or a changed manifest: an error, and nothing is
replaced. The complete ID is also the first column of every CSV row.

**Builder environment**

It describes the process that calculates and writes the tables. It is read by that process, not taken from the runs.

| Included | Why |
|---|---|
| Python version, implementation, compiler | sums, square roots, conversion of numbers to text |
| Operating system, release, full version with build and revision; `ucrtbase.dll` hash; machine type; byte order | system libraries, number format |
| CPU model | A-49 clarification: other hardware is another environment |
| Versions of all ten recorded packages | PyArrow, NumPy and pandas take part in reading; the others are included so that no choice has to be defended |
| Floating-point properties of Python (`sys.float_info`, `float_repr_style`) | calculation and text of numbers |
| Python's optimisation level | it can switch off assertions |

| Not included, but recorded in the manifest or tested | Why |
|---|---|
| Thread settings, number of cores | the calculation runs in one thread of plain Python |
| Language and region settings, time zone, hash seed | the files are written as fixed UTF-8 bytes with sorted keys and UTC. Tests build under different settings and require identical bytes |
| Power, load, folder paths, time | no influence on content |

**Same data and code, another environment**

| Situation | Result |
|---|---|
| Any included item differs, for example Python 3.12.10 and 3.12.11, or another Windows revision | another `builder_environment_sha256`, so another `generation_id` and **another folder**, also if all numbers are equal. The first generation stays unchanged |
| Only an item that is not included differs | same identity; the existing generation is verified and reused |

A new identity does not say that the numbers differ. `compare_generations(a, b)` answers that: it compares the tables without the
column `generation_id` and lists which parts of the identity differ. So a monthly Windows update leads to a new generation if tables
are built again afterwards, and one can prove that their content is the same.

**The lock and the order of publishing**

**The lock of M3h is used unchanged; there is no second one.** It is `ResultsFolder(root)`: opening it takes an exclusive, non-waiting
operating-system lock on the first byte of `results/.lock` (`msvcrt.locking` with `LK_NBLCK` on Windows). It is released when the
`with` block ends or when the process ends for any reason.

`build_aggregates(results, ...)` receives the **open** `ResultsFolder`. It never opens, releases or takes the lock again, and it calls
its public `require_lock()` at the start and again before the last two steps.

    with ResultsFolder(root) as results:        # lock taken
        build_aggregates(results, ...)          # everything below
                                                # lock released

| Step | Under the same lock |
|---|---|
| 0. Validate the expected matrix; read the experiment records | yes |
| 1. Read and verify all source runs | yes |
| 2. Calculate the three tables in memory | yes |
| 3. Write matrix, environment and tables into `.tmp-<ID>`; read them back and compare hashes | yes |
| 4. Write the manifest last; read it back | yes |
| 5. Rename the folder to its final name: the generation is **complete**, not active | yes |
| 6. Open and verify it with the normal reader | yes |
| 7. Write `.CURRENT.new`; replace `CURRENT.json` in one step: the generation is **active** | yes |

**Why no experiment can write in between.** `start`, `finish` and `rebuild_index` need the same lock. A second process gets the error
"another process writes to ..." at once; it does not wait. An experiment script may build the tables in the same `with` block after its
last run. `activate_generation` and the writing of experiment records need the lock too. The package uses one thread for all this.

**What the lock does not do.** It binds only programs that use `ResultsFolder`. Explorer, Excel or a virus scanner are not stopped;
changes by them are found by the hash checks. Reading needs no lock, because generations are immutable and `CURRENT.json` is read once.

**No change to M3h:** only existing public functions are used, and `runs.py` stays byte-identical.

| Stopped or failed | What readers see |
|---|---|
| in steps 0 to 4 | the previous active generation; a `.tmp-` folder that no function accepts |
| in step 5, for example because the folder is in use | the same; a short repeat, then an error |
| after step 5, before the end of step 7 | the previous active generation; the new one is complete and can be read only by its ID |
| first generation, before the end of step 7 | "no active generation"; nothing is guessed |

**Repeated builds and `created_at`**

The manifest has two parts:

| Part | Content | Compared in a repeated build |
|---|---|---|
| `content` | schema version, generation ID with **all its parts**, builder environment, numbers of runs by status, `timing_conditions_changed`, `comparison_unit`, role of every column, and name, bytes, SHA-256, rows and columns of every file | yes, byte for byte |
| `provenance` | `created_at`, commit and working-tree state of the building code, builder items that are not included | no |

`provenance` is not part of the identity. The commit is there and not in `content`, because a commit that changes only documentation
leaves the calculation code, and so the fingerprint, unchanged.

**If the folder of this ID already exists**
1. Verify it completely: list of files, hashes, ID calculated from its parts, ID in every row.
2. Compare its five other files and the `content` part byte for byte with the newly calculated ones.
3. Equal: write nothing. The folder, its manifest and the original `created_at` stay as they are. The call reports `reused`.
4. Not equal, or verification fails: error. Nothing is written, replaced or activated, and the message names the file.
5. Only after step 3: activate it, if it is not active yet. If it is already active, `CURRENT.json` is not rewritten either.

So any number of identical calls leaves every byte below `aggregates/` unchanged after the first one. A call that was interrupted
between steps 5 and 7 is completed by simply repeating it.

A leftover `.tmp-<ID>` folder of an interrupted build is never continued, changed or removed; the next build uses `.tmp-<ID>-2` and so
on, and reports the leftover.

**Selecting a generation**

| Call | Behaviour |
|---|---|
| `read_aggregates(results, experiment_id, generation_id=<complete ID>)` | exactly this generation, or an error; a shortened ID is refused |
| `read_aggregates(results, experiment_id)` | the one named in `CURRENT.json`, or an error if there is none |
| `list_generations(results, experiment_id)` | all complete generations, with creation time and which one is active |
| `activate_generation(results, experiment_id, generation_id=<complete ID>)` | verifies the generation first, then step 7 above. Also used to go back to an older one |

* `CURRENT.json` holds `schema_version`, `experiment_id`, `generation_id`, `manifest_sha256`, `previous_generation_id` and `activated_at`.
* There is no "newest folder" rule and no fallback: a missing or damaged `CURRENT.json`, or one whose `manifest_sha256` does not fit,
  is an error.
* The reader takes the ID from `CURRENT.json` once and then reads only that immutable folder.
* Reports (M3k and later) must name the complete `generation_id` they used.

**Verification and preservation**

Every read makes the checks of step 1 of a repeated build. `verify_aggregates` also calculates the tables again from the runs and
compares them, with the stored ID in the ID column. It reports two things separately: whether the content is reproduced, and whether
this was done with the same code and builder environment or with others, naming the difference.

No function deletes, changes or renames a finished generation.

#### 9.13.15 Experiment records [APPROVED, A-99 clarification on comparison tables, 2026-12-30; implemented (M3i, `05bfcd8`)]

One record at the beginning and one at the end of every session of an experiment, write-once, canonical JSON:
`aggregates/<experiment_id>/records/<number>_<start or end>.json`. They are added next to the run manifests, which do not change. Which differences are material:
EXPERIMENTAL_PROTOCOL §3.2.5.

| Item of an experiment record | How it is read on Windows |
|---|---|
| Full Windows version with **revision (UBR)**, for example `10.0.26300.x`; edition; display version | registry |
| SHA-256 of `ucrtbase.dll`, the Windows library behind many mathematical functions | file |
| **Active power plan** (its GUID); power mode of Windows 11, if Windows gives it | Windows power functions |
| **AC or battery,** charge in percent, battery saver on or off | `GetSystemPowerStatus` |
| Items of `environment` in the run manifest | the function that also fills the run manifest |
| Time (UTC); kind (`start` or `end`); IDs of the runs of this experiment that exist at this moment | |

Off Windows the Windows items are recorded as `not_applicable`. An item that cannot be read is recorded as such.

### 9.14 Runs with limits (Phase 4; A-112, A-116)

Manifest version 2. Code: `persistence/schemas_phase4.py`, `persistence/runs_phase4.py`, `experiments/phase4_storage.py`. Runs of Phase 3
(manifest version 1) keep their files, rules and reader. Nothing is converted; each reader refuses the other version, an unknown version,
reason code or event.

| File | Version | Content |
|---|---|---|
| `config.json` | 2 | as version 1; `budget` is the resolved budget with `tau_ref_s` and the hash of its calibration; BAAP-v1 with all parameters |
| `predictions.parquet`, `models.parquet` | 2, 1 | unchanged |
| `decisions.parquet` | 3 | one row per session; version 2 and: `trigger`, `attempt_idx`, `remaining_deployments`, `remaining_s`, `next_cost_s`, `sessions_since_attempt`, `skill_recent`, `skill_reference`, `deterioration`, `cost_fraction`, `threshold`, `alarm`, `no_evidence_cause` |
| `budget_events.parquet` | 2 | version 1 and: `reason`, `attempt_idx`, `supplied_cost_s`, `charge_basis`, `overrun_s`, `uncertainty_s`. First event: `WORKER_STARTED` |
| `timings.parquet` | 2 | also `worker_start`, `warm_up_fit` and `evaluation`; only `candidate_fit` is charged |
| `events.parquet` | 2 | derived from `decisions` and `budget_events` alone; also `CANDIDATE_REJECTED` |
| `attempts.parquet` | 1 | one row per started candidate fit: `attempt_id`, `attempt_idx`, `stream_id`, `symbol`, `family`, `policy`, `profile`, `delay`, `origin_idx`, `origin_date`, `trigger`, `current_version`, `candidate_version`, `training_sha256`, `admitted`, `est_cost_s`, `remaining_deployments_before`, `remaining_s_before`, `worker_started`, `outcome`, `timeout_kind`, `error`, `charged_s`, `charge_basis`, `uncertainty_s`, `overrun_s`, `before_fit_s`, `after_fit_s`, `detected_after_deadline_s`, `stop_latency_s`, `holdout_first_origin_idx`, `holdout_last_origin_idx`, `holdout_n`, `holdout_mae_candidate`, `holdout_mae_current`, `holdout_skill_candidate`, `evaluation_s`, `accepted`, `deployed`, `result`, `remaining_deployments_after`, `remaining_s_after` |
| `timing_trace.json` | `bama.timing_trace/1` | every measured time that can influence a decision, in full precision: calibration, worker starts, initial fit, attempts, order of events, and a hash over the content |
| `metrics.json` | 2 | blocks as version 1; `updates` with every Phase 4 outcome |
| `compliance.json` | 1 | see below |
| `ground_truth_ref.json` | 1 | synthetic streams only, unchanged |

A failed run holds `config.json` and, if the initial fit was made, a trace with `complete: false`. The key field `profile` is `strict`,
`moderate`, `relaxed` or `custom<label>`. An `attempt_id` is `<stream_id>:a<number>`.

**`compliance.json`**: `allocated`, `used`, `remaining` (deployments, charged seconds), `share_of_time_used`, `counts` (attempts, timeouts,
failed fits, worker crashes, invalid answers, rejected candidates, sessions blocked by each limit, worker starts), `overrun_s`, `max_overrun_s`,
`max_termination_overshoot_s` (deadline to confirmed end), `charge_uncertainty_s`, `uncharged_s` by kind, `within` (each limit), `compliant`.
The time limit counts as respected only if **no** attempt has an overrun; there is no allowance.

**Replay digest** (manifest field `replay_digest`): one hash over all tables, metrics, compliance and the trace. Left out, because a replay
measures them again: `policy_us`, `since_first_event_s`, `evaluation_s`, `wall_s` of `evaluation` and `run_stream`, and the values derived
from these. Everything else must be identical in a replay (`experiments/timing_trace.py`). Like the deterministic digests, it depends on the
PyArrow version.

**Aggregates** (`reporting/budget_tables.py`): `runs.csv` has one row per planned run, `groups.csv` one per comparison block and policy
configuration, in `aggregates/<experiment>/budget_tables/<hash of the content>/`. Expected, completed, failed and missing runs are counted;
a group adds up the budgets that its runs were given. Calibrations are in `aggregates/phase4_calibration/`.
