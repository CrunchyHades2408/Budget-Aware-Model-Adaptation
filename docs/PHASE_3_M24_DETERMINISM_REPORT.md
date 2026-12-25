# Phase 3 M2.4 — Parquet determinism probe: report

**Status (2026-12-24):** M2.4a (probe), M2.4b (regression tests) and the M2.4b corrective follow-up (`compare`
evidence verification) are **accepted on Windows and Linux** (user, 2026-12-24 05:10 IST). M2.4c (this report and the
documentation) closes M2.4. **No Parquet variant is selected**: `SELECTED_PARQUET_VARIANT` remains `None`; selection
needs a separate recommendation, review and approval (A-57, A-72). Phase 3 is not complete.

Decisions: A-65 – A-72 (DECISION_LOG §2), applying A-47, A-49, A-57, A-58, A-59 – A-64 and the A-40 tolerance.
Commits on `phase-3-forecasting-baselines`: `4a70e89` (M2.4a), `8909b2e` (M2.4b), `1e0ab80` (M2.4b fix), then the
M2.4c documentation commit.

## 1. Purpose and scope

The probe establishes, with recorded evidence, whether each supported Parquet variant — Zstandard level 3 (`zstd3`)
and uncompressed (`none`), written by the unchanged M2.3 production writer (`persistence/tables.py`) — produces stable
output when the same input is written repeatedly under controlled changes of the process environment, and whether
the decoded content survives exactly. It provides the evidence that the A-57 selection rule needs; it does not apply
that rule.

Out of scope and not done: variant selection, CSV fallback, the general table comparator (M2.5), run directories
(M6), market data, Phase 2 simulation outputs, final-test data, the Phase 3 pilot.

## 2. Probe implementation (M2.4a, `4a70e89`; A-65 – A-68)

**Code.** `src/budget_adaptation/persistence/determinism.py` (logic) and `scripts/phase3_determinism_probe.py` (thin
command-line wrapper). The probe is a validation tool: it is not exported from `persistence`, production code never
imports it, and it reads the writer settings from `tables.py` without changing them.

**Commands.** `run --out DIR [--variant zstd3|none|both] [--require-exercised C06,C07]` writes `DIR/report.json`
(canonical JSON, schema `bama.m24_determinism_probe/1`) and `DIR/reference/<variant>/<table>_<rows>.parquet`
(16 files); it refuses an output folder that exists, has no parent, or lies inside a Git worktree or OneDrive.
`compare REPORT_A REPORT_B [--files-a DIR] [--files-b DIR] [--out FILE]` compares two reports (§5–6). Exit codes:
DATA_SCHEMA §9.8.

**Inputs (A-66).** Two tables at 0, 1, 1,230 and 200,000 rows, seed 20261224 (software-testing seed only):

| Table | Kind | Columns |
|---|---|---|
| `probe_deterministic` | deterministic | `i64`, `i64_n` (int64), `f64`, `f64_n` (float64), `flag`, `flag_n` (bool), `s_rep` (8 repeated reason-code strings), `s_hi` (high-cardinality UTF-8: Latin, Devanagari, CJK, emoji, controls, precomposed and decomposed accents, empty and 300-character strings), `s_n` (nullable string), `d`, `d_n` (date32, incl. 1969-12-31, 1970-01-01, 2007-09-17, 2026-12-17) |
| `probe_measurement` | measurement | 5 deterministic (`i64`, `f64_n`, `s_rep`, `d`, `flag_n`), 1 measured (`elapsed_s`), 2 provenance (`worker_pid`, `worker_tag`) |

Floats include −0.0, +0.0, the smallest and largest subnormals, the smallest normal, ±1.7976931348623157e308,
1.2290795231290237e-300, 9.974612446844242e+299 (the hexadecimal constants `0x1.a56e1fc2f8f36p-997` and
`0x1.7d4b57562e710p+996`; their source comments were corrected in `1e0ab80`), 0.1, 1/3, plus finite values built from
random bit patterns over all exponents and exact decimals. Nullable columns have about 10 % nulls and row 0 is always
null (so the one-row table has all-null nullable columns). At 200,000 rows the `s_hi` dictionary page reaches the
1 MiB limit (1,052,100 bytes uncompressed), so the writer falls back to plain pages. Inputs use only NumPy integer
draws and exact operations; their logical digests were identical on Windows and Linux and are pinned in the tests.

**Identity rules (A-68).** Logical digests replace masked positions by the documented placeholders before hashing, so
values under masks never affect identity. Measurement-table identity uses the deterministic columns only
(`deterministic_digest`); measured and provenance values are hashed separately.

**Conditions (A-67).** Each variant reports 23 conditions as `pass`, `fail` or `not_exercised`:

| ID | Condition |
|---|---|
| G01 | inputs rebuilt identically in one process |
| P01 | two writes in one process, other tables written in between |
| P02 | input mapping in schema, reversed and shuffled order |
| P03 | round trip through the production reader reproduces the logical input |
| P04 | rewrite from decoded data gives identical bytes |
| P05 | arbitrary values under masks (NaN, NaT, other numbers and strings) do not change the bytes |
| P06 | Arrow CPU/IO pools at 1, default and 4; original sizes restored |
| P07 | production `write_table` to two output paths (one with spaces and non-ASCII characters) equals `table_bytes` |
| P08 | footer contract: four `bama.*` keys and values, `created_by`, one row group (also for zero rows), per-column compression, statistics on non-empty chunks, production reader accepts the file |
| P09 | production `ParquetWriter` writing directly to a file equals its `BufferOutputStream` output (four footer keys) |
| P10 | `pq.write_table` file output equals `BufferOutputStream` output (same options, no `bama.*` keys; supplemental) |
| P11 | measurement digest ignores measured and provenance values |
| P12 | no leaks: path and environment sentinels and host/user names (if at least 8 characters) absent from bytes, footer and decoded strings |
| C01 | separate process, baseline: `PYTHONHASHSEED=0`, `TZ=UTC0`, locale `C`, plain working directory and output path, default Arrow pools |
| C02 – C10 | one change each: hash seed 1; hash seed unset (randomised); `TZ=IST-5:30`; `TZ=EST5EDT`; locale `de-DE`; locale `tr-TR`; working directory with spaces and non-ASCII characters; nested output path with spaces and non-ASCII characters; Arrow pools at 1 |

Every child also carries its own sentinel (environment variable, working directory, output path) and reports its
effective time zone, locale, decimal point, hash-seed state and Arrow pools. A child condition is `not_exercised`
when its requested change did not take effect, and fails on any exit code other than 0, a different package, an
input-digest, decoded-content or identity mismatch, a leak, or unrestored Arrow pools.

## 3. Test design (M2.4b, `8909b2e`; fix `1e0ab80`)

`tests/integration/test_parquet_determinism.py`, 105 tests at `1e0ab80` (98 at `8909b2e`). To stay fast, the
battery runs at 0, 1 and 1,230 rows (`PROBE_SIZES` is patched in the tests only); the approved sizes including
200,000 rows are covered by the pinned input digests, generator checks and the dictionary-fallback check. One real
probe run with 10 child processes is shared by the tests that need it; child-failure handling uses 24 controlled
synthetic child results. Because pytest's temporary folders on the Windows acceptance laptop lie inside the working
tree of the home-folder repository `C:\Users\ASUS\.git`, tests that run the battery restrict the probe's Git guard to
pytest's own temporary tree through `monkeypatch` (undone after each use); the guard tests and
`test_production_guard_is_never_left_patched` use and check the unchanged production guard.

| Behaviour | Tests |
|---|---|
| Input identity (pinned digests at the approved sizes, types, special values, nulls, cardinality, dictionary fallback) | 4 |
| Masked values ignored by digests and writer; unmasked changes and −0.0 detected | 8 |
| Measurement identity | 7 |
| In-process conditions; nondeterministic and environment-dependent writers detected; footer violations; Arrow pool restore | 8 |
| Real child processes (full run, one change each, locales exercised exactly when available, crashing child) | 5 |
| Child-result evaluation (24 controlled cases) | 24 |
| Command-line exit codes (`run`, `compare`, child; `--require-exercised`; write-once output) | 9 |
| Output-folder guard and test-only guard scoping; production guard unpatched | 3 |
| Comparison: validity, A-58 criteria, A-40 boundaries, null masks, missing entries/variants, reference-evidence verification | 36 |
| No variant selected | 1 |

Five deliberate breaks of the probe (masked values hashed; locale counted as exercised without a decimal comma;
discrete differences ignored; a looser tolerance; process values counted in identity) were each caught by the tests;
removing the `compare` evidence verification makes 9 tests fail.

## 4. Results by platform

| Platform | Run | Result |
|---|---|---|
| Windows 11 (AMD Ryzen 5 4600H, 12 logical cores; Python 3.12.10; pyarrow 26.0.1 MSVC 19.44 wheel) | probe at `4a70e89` (`windows_validation_m24a_4a70e89_v2.log`) | both variants **23/23 pass**; C04 +0530, C05 −0500; C06 `de-DE` and C07 `tr-TR` applied with decimal comma; total 106.5 s (in-process 17.3 s zstd3, 15.2 s none; 10 children 71.8 s, 7.0–7.3 s each); peak memory parent 383 MB, children 308–309 MB; reference files 31.6 MB; largest scratch folder 34.7 MB |
| Windows 11 | acceptance of `1e0ab80` (`windows_validation_m24b_fix_1e0ab80.log`) | focused 183 passed (66 s); read-exit 20/20; **full suite 584 collected: 581 passed, 3 skipped, 0 expected failures, 0 failed** (377 s); evidence folders intact before and after |
| Linux (Intel Xeon 2.10 GHz, 2 vCPUs; Python 3.12.3; pyarrow 26.0.1 GNU 14.2.1 manylinux wheel) | probe at `4a70e89` | both variants 21 pass, 2 `not_exercised` (C06, C07: locales not installed), 0 fail; total 61.1 s; peak memory parent 442 MB, children 361–363 MB |
| Linux | full suite at `1e0ab80` | **584 collected: 582 passed, 2 skipped, 0 expected failures, 0 failed** (211 s) |

Earlier intermediate results: M2.4a early Windows check (v1) stopped before the probe because its evidence folder was
inside the home-folder repository's working tree (the guard worked as designed; revision 2 moved the evidence to
`C:\bama-m24-evidence`). At `8909b2e` the Linux suite was 574 passed, 2 skipped, 1 expected failure (the finding of
§6); that Windows script was superseded and not run.

## 5. Cross-platform comparison (Windows = A, reference; Linux = B)

Both reports have the same probe version, seed, sizes, table definitions, writer settings (incl.
`selected_variant: null`), pyarrow 26.0.1, input digests and clean commit `4a70e89`; the PyArrow builds differ
(MSVC on Windows, GNU on Linux). `compare` exit 0, outcome **equivalent** for both variants.

**Byte identity versus logical equivalence.** Byte identity means identical file bytes. Logical equivalence (A-58)
means identical schemas and footer metadata, exactly equal discrete values and null masks, floats within the A-40
tolerance, and measured/provenance columns excluded.

| Check | zstd3 | none |
|---|---|---|
| Deterministic tables byte-identical | **4/4** | **4/4** |
| Schemas, footer metadata, row and row-group counts identical | 8/8 | 8/8 |
| Discrete columns and null masks identical | yes | yes |
| Float columns | bit-identical | bit-identical |
| Measurement tables: deterministic identity (projection digest) equal | 4/4 | 4/4 |
| Measurement tables: whole file byte-identical (not required) | 1/4 | 1/4 |
| Undetermined comparisons | none | none |

The **eight deterministic files were byte-identical across platforms**. The measurement files with rows differ only in
column data (never the footer), and only in `elapsed_s` (measured) and `worker_pid` (provenance) — process values that
the approved identity projection excludes; their deterministic columns are identical, and the zero-row measurement
file is byte-identical. Because every float was bit-identical, the A-40 tolerance had nothing to absorb on real data;
its boundaries are covered by tests (§3). An independent decode of all 32 files with the production reader agreed.
A read-only re-run with the corrected `compare` (`1e0ab80`) verified all 16 files of each report against it and again
found both variants equivalent.

| Variant | File | Bytes | SHA-256 (Windows) | Linux | Deterministic identity |
|---|---|---|---|---|---|
| zstd3 | `probe_deterministic_0` | 1,262 | `1d84d2caf514b61487da4e05e0345efe1e585196afa4239351e8079a5b2483f2` | same | equal |
| zstd3 | `probe_deterministic_1` | 2,198 | `e9bf871caf2b66e09f5fc66ce236246b75bf9c4b375531d253341c5774063165` | same | equal |
| zstd3 | `probe_deterministic_1230` | 74,156 | `6823a4cdc1c61656252a75012c8fc35b959790c59a33648365dfaf8283c01c67` | same | equal |
| zstd3 | `probe_deterministic_200000` | 10,666,343 | `8f4595001841aaf04609b9d0c85ae1996a3634421bb83068e02ee650a9a4bcbc` | same | equal |
| zstd3 | `probe_measurement_0` | 1,026 | `479583494ffcba2ada3698a069e5f01600ba2425968e3cebe8652f1705e750ac` | same | equal |
| zstd3 | `probe_measurement_1` | 1,890 | `7cdfd174806be59f60e95bb4f1281375799d9fdc0c3f75d94e84068f06b3687d` | `3e2a3aa7420ede93…` | equal |
| zstd3 | `probe_measurement_1230` | 29,769 | `26126136fc6bbb7470a43ba246bc2ffe51a74bf772b7d1802017849706de663f` | `6693c879e59f2a04…` | equal |
| zstd3 | `probe_measurement_200000` | 4,222,612 | `8687b9b50016f4ec69fccd40b7d45d2ecb640d700ee85d0f6b4661ef9bfde353` | `4f23771fab0da5fe…` | equal |
| none | `probe_deterministic_0` | 1,179 | `7d17ca9da0d0f18430feef549ad7055e0f827cfe700250625ed3b3fd05af374d` | same | equal |
| none | `probe_deterministic_1` | 2,017 | `aed2a0ba979c00d5dd7bb135ec981d83c7bd4a93542aa654e49fdb871e4e482e` | same | equal |
| none | `probe_deterministic_1230` | 96,816 | `95bb2791bf2fc89c18384fc393c65f2d553036de33484668154a26f758da07ef` | same | equal |
| none | `probe_deterministic_200000` | 13,623,153 | `64c7ee14efd93f360a5035a79a3bf5a8a9fa8755438e72170f6a339a893029b0` | same | equal |
| none | `probe_measurement_0` | 961 | `2409d36ff82bd7c805922c723e88071747512df8e540d42d03e8dfddde585188` | same | equal |
| none | `probe_measurement_1` | 1,755 | `7ada654235a54f1b9ef155a25c342419452591663077097bfaace8ec7788cc7c` | `346faf3f152b3d7f…` | equal |
| none | `probe_measurement_1230` | 31,571 | `5066da328e1f5476d110e117f6dd42ac8c82e1bb0fe5cb8d4d7a8cb3d2376bdc` | `cad1d2229d154e8e…` | equal |
| none | `probe_measurement_200000` | 4,421,766 | `67bf18ae627c23bb4b0680dbf8cb9cfbcef549b20b1445b907fa12798d7cb47c` | `e1e9b1c469cca96c…` | equal |

## 6. The `compare` defect, its correction and its regression tests (A-71)

**Finding (M2.4b).** When reference folders were given, `compare` did not check the files in them against the
reports. A wrong or altered folder could therefore yield a false "equivalent": a report recording a float-column
difference was compared against a folder that actually held the other run's files, and the A-40 check compared those
files with themselves. Pinned at `8909b2e` by the strict expected-failure test
`test_reference_files_must_match_their_report`.

**Effect on the accepted evidence: none.** In the M2.4a comparison every digest was equal, so the files were never read
for equivalence, and all 32 files had been verified against their reports separately.

**Correction (`1e0ab80`, approved 2026-12-24 04:38 IST).** With `--files-a`/`--files-b`, every referenced file is
verified before any equivalence check: recorded path `reference/<variant>/<key>.parquet`, existence, size, SHA-256,
and the recorded decoded digests, footer summary and schema fields. Any problem makes the comparison invalid
(exit 2) and names each affected file. The second group of checks is needed because the pinned case kept file hashes
that matched the wrong folder; only the recorded decoded digests disagreed. A-58 criteria and A-40 tolerance unchanged.

**Tests.** The expected-failure marker was removed (the test passes); six evidence cases (missing file; altered bytes
at the same size; wrong size; report referring to another file; path outside its folder; recorded footer not matching
the file), one-sided and empty-folder verification, and an unchanged-guard check were added. Windows and Linux full
suites at `1e0ab80`: 0 expected failures, 0 failures.

## 7. A-40 and A-58

A-58 (B-14) states the cross-platform criteria: byte identity is not required and is reported; schemas must be
identical; discrete columns exactly equal; floats within the A-40 tolerances. A-40 defines the tolerance,
`|x − y| ≤ max(1e-15, 1e-12·max(|x|, |y|))`. The probe's `compare` applies A-58 and calls the existing A-40
`floats_agree` with its defaults (relative 1e-12, absolute 1e-15). Null masks must match exactly and masked positions
are not compared as values (A-57: the mask is authoritative); a bit-identical float column is reported as identical,
which is stricter than A-40 requires. Neither decision was changed and no new tolerance policy was introduced (A-70).

## 8. Limitations and platform-specific skips

* **Linux locales (approved limitation).** Only C, C.UTF-8 and POSIX are installed; C06/C07 are `not_exercised` on
  Linux. They were exercised and passed on Windows (`de-DE`, `tr-TR`, decimal comma).
* **Skipped tests.** Windows: 3 (2 live-network tests disabled; the GNU OpenMP check, because Windows wheels use
  vcomp and the OpenMP limit is covered by `test_any_openmp_pool_limited`). Linux: 2 (live-network tests).
* **Evidence of absence, not proof.** No nondeterminism was observed in the writes and conditions above; this does not
  prove that none can occur in other environments.
* **Scope of the evidence.** Two machines, one PyArrow version (26.0.1) and the probe tables only. The A-40 path has
  been exercised by tests, not by real cross-platform float differences (there were none).
* **Home-folder repository on the laptop.** `C:\Users\ASUS` is itself the working tree of `C:\Users\ASUS\.git`; this is
  why the evidence lives in `C:\bama-m24-evidence` and why the tests scope the guard. The repository was not changed.

## 9. Evidence

**In the repository** (`docs/evidence/phase3_m24/`, byte-exact copies, verified before and after copying;
`SHA256SUMS.txt` beside them):

| File | Bytes | SHA-256 |
|---|---|---|
| `windows_probe_report_4a70e89_20261224T035529.json` | 127,334 | `8c9132b46d91051610ac1d72ae7e89d3a4bf528b084634863ffb179fdd369859` |
| `linux_probe_report_4a70e89.json` | 128,091 | `ad69afa9ece0d95bc2289586323c9ae471d822feb2ab55ec475e39e7f8303fe7` |
| `comparison_windows_vs_linux_4a70e89.json` | 9,227 | `930a1648788bfbe1ce5481b186b6c0c6c298ad286080f38a2d7bf2b25faf4812` |

The comparison file was produced by `compare` at `4a70e89`, before the evidence-verification fix, and is kept
unchanged; the re-run in §5 is a check, not a new evidence file.

**Outside the repository** (32 reference Parquet files; not committed; never overwritten or deleted):

| Folder (Windows laptop) | Files | Bytes | Report SHA-256 |
|---|---|---|---|
| `C:\bama-m24-evidence\windows_m24a_4a70e89_20261224T035529` | 17 | 33,305,808 | `8c9132b4…` |
| `C:\bama-m24-evidence\linux_m24a_4a70e89` | 17 | 33,306,565 | `ad69afa9…` |

**Validation logs and handover files** (`C:\Users\ASUS\OneDrive\Desktop\Major\`, outside the repository):

| File | SHA-256 |
|---|---|
| `phase3_validation\windows_validation_m24a_4a70e89_v2.log` | `34ccbc68f48ca898df43c153c711860518bc5c783caf56f6a3251c39520162c6` |
| `phase3_validation\windows_validation_m24b_fix_1e0ab80.log` | `4a67f34a5e244a4e8f4e210f1fdc00c12b175e17c71d42a5cbe785ac1afc0414` |
| `phase3_validation\phase3_m24a_windows_check_v2.ps1` | `5861e441cc949e51699a82cbdabfcea3ef49a7f8b22624d1f78e89cf90f4f52b` |
| `phase3_validation\phase3_m24b_fix_windows_validate.ps1` | `792e3b5847c579a0a02e8935474b38a1da6b350a53c7209cd616e88c976a7a27` |
| `backups\budget-aware-model-adaptation_phase3_M2.4a_4a70e89.bundle` | `cd765667b780e294b68eb11a74a0539e010b2895810a13f23f2d9416ab23232a` |
| `backups\budget-aware-model-adaptation_phase3_M2.4b-fix_1e0ab80.bundle` | `d192b76c41c3f3929a5d85af101f16881f472722547d95d05a27ea49e4324239` |

## 10. Acceptance status

| Item | Status |
|---|---|
| M2.4a probe (`4a70e89`) | accepted on Windows and Linux |
| M2.4b regression tests (`8909b2e`) and corrective follow-up (`1e0ab80`) | accepted on Windows and Linux |
| M2.4c documentation and decisions (A-65 – A-72) | this commit; awaiting review |
| Parquet variant selection | **not done**; separate recommendation, review and approval required (A-57, A-72) |
| M2.5 comparator, M2.6 and later milestones, Phase 4 | not started |
