# Functional test cases — Phase 1

**FINAL — Windows (user's laptop), commit `08d5a3f`, 2026-12-19 19:17 IST: 141 collected, 139 passed, 2 skipped,
0 failed** (`docs/test_outputs/windows_20261219/pytest_20261219T134658Z.xml`), including
`test_calendar_file_change_changes_build_hash`. This is the test run of the final build of record (A-33).

*Earlier runs (historical):* Windows, commit `ecc8923`, 18:49 IST: 140 collected, 138 passed, 2 skipped, 0 failed
(`docs/test_outputs/windows_20261219/pytest_20261219T131852Z.xml`). Linux, commit `1d80ac8`: 141 collected,
139 passed, 2 skipped (`docs/test_outputs/phase1_a29_a32/pytest_full.txt`).

**Update 2026-12-19 18:40 IST (A-28): 140 collected, 138 passed, 0 failed, 2 skipped** in Claude's Linux workspace
(`docs/test_outputs/phase1_a28_paths/pytest_full.txt`). New: `tests/unit/test_provenance_paths.py` (18 tests,
Windows-style paths via `PureWindowsPath`) and the split provenance assertions in
`test_nse_evidence_labels_records_p37_p38`. The user's Windows run of `a1f7f34` gave 119 passed, 1 failed (this
path issue), 2 skipped; the fix later passed on Windows (`ecc8923`: 138 passed, 2 skipped).

**Earlier update 2026-12-19 (A-24–A-26, commit `baf4afb`): 122 collected, 120 passed, 0 failed, 2 skipped.** Full output:
`docs/test_outputs/phase1_p37_p38_p39/pytest_full.txt`; NSE tool self-test (13/13 checks):
`docs/test_outputs/phase1_p37_p38_p39/nse_tool_selftest.txt`. The approved-correction tests are listed in the
section "Approved corrections (A-24–A-26)" below; the table under it is the original Phase 1 inventory, in which
the B-09 tests (`test_share_basis_event_with_nse_evidence`, `test_nse_evidence_verifies_records`) were replaced.

**Original run:** 2026-12-19, Claude's workspace (Linux, Python 3.12.3, pytest 9.2.0), offline. **Result: 83 collected, 81 passed, 0 failed, 2 skipped** (live-network tests, disabled by design).
Full console output: `docs/test_outputs/phase1_pytest_2026-12-19.txt`. Reproduce: `python -m pytest -v`.
(Windows runs of the suite: see the FINAL line at the top.)

Test data are synthetic fixtures (`tests/fixtures/synth.py`) with injected anomalies; they are not market data.
A successful download alone is never counted as a data-quality test.

## Approved corrections (A-24–A-26) — `tests/unit/test_nse_p37_p38_p39.py` and integration tests

REAL = values copied from the user's NSE sample files and the tool's report; the rest is synthetic.

| ID | Requirement | Expected | Test(s) | Actual |
|---|---|---|---|---|
| T1 | Basis-shifted ordinary day (REAL RELIANCE 2015-06-12/15, level −8.57 %) | CONFIRMS on return; no false missing return | test_T1_basis_shifted_ordinary_day_confirms_on_return, test_T1_no_false_missing_return_in_status, test_ordinary_day_with_nse_evidence (5 cases) | passed |
| T2 | Stale Yahoo row with an NSE price move (REAL BHARTIARTL 2025-03-18) | CONTRADICTS; status MISSING_DATA by R4; no NSE substitution | test_T2_stale_rows_contradict_and_stay_missing | passed |
| T3 | Stale row with unchanged NSE price (REAL RELIANCE 2025-03-18) | return check passes, R4 still excludes | test_T3_stale_row_with_unchanged_nse_price_is_still_excluded_by_r4 | passed |
| T4 | Bonus vs official factor (REAL INFY 2015-06-15) | Yahoo-only terms → unverified; official on file → CONFIRMS | test_T4_bonus_verified_only_against_official_on_file_factor, test_self_referential_yahoo_split_is_not_evidence | passed |
| T5 | Rights matching the official factor (REAL BHARTIARTL 2019-04-23) | cited/press → unverified; on file → CONFIRMS | test_T5_rights_matching_official_factor | passed |
| T6 | Genuine mismatches (REAL TATASTEEL 2018, RELIANCE 2023) | TATASTEEL → MISSING_EVENT_MISMATCH; RELIANCE (press) → MISSING_UNVERIFIED_EVENT, official → mismatch | test_T6_genuine_event_mismatches_remain_excluded | passed |
| T7 | Event without official factor / evidence | MISSING_UNVERIFIED_EVENT; Yahoo split ratio alone never verifies | test_T7_event_without_official_factor_or_evidence | passed |
| T8 | Dividend day | UNVERIFIED without NSE amount; VERIFIED with equal amount; MISSING_DIVIDEND_INCONSISTENT if different | test_T8_dividend_day_needs_independent_amount (3 cases) | passed |
| T9 | Previous-close fallback across a removed special session | blocked (NONE); allowed without removed row; file pair used when present | test_T9_prev_close_field_not_used_across_removed_special_session, test_prev_session_file_pair_must_be_the_previous_regular_session | passed |
| T10 | Separation margin | ordinary ≤ 10⁻⁶, stale > 7×10⁻³ vs tolerance 10⁻³ | asserted in T1, T2 | passed |
| — | Previous-close field unadjusted on ex-dates (REAL, 6 events) | raw return; factor 0.5 on a bonus | test_nse_previous_close_field_is_unadjusted_on_event_days | passed |
| — | Rights factor (4 REAL events, E = 44.680645 for TATASTEEL) and tool/pipeline parity | factors 0.942411, 0.918179, 0.990610, 0.981571 | test_rights_factor_formula (4), test_rights_factor_tool_and_pipeline_agree, test_registry_factor_methods_and_consistency | passed |
| — | Source provenance (P-38) | vocabulary rules; old schema rejected; hash-checked documents; NSE file + SHA-256 + label on evidence rows; repo registry classes | test_repo_registry_provenance, test_registry_source_rules (6), test_registry_rejects_old_schema, test_document_on_file_requires_matching_hash, test_evidence_rows_carry_nse_provenance, test_event_verified_only_with_official_document_on_file (integration) | passed |
| — | Basis diagnostics | unexplained change flagged; documented unadjusted event explains a non-unit basis; stale rows skipped | test_unexplained_basis_change_is_flagged, test_basis_diagnostics_skip_invalid_yahoo_rows | passed |
| — | CNX Nifty alias (P-39), REAL 2015 layout, both parsers | 'CNX Nifty' → NIFTY50, label kept; 'CNX Nifty Junior/Dividend' ignored | test_cnx_nifty_alias_both_parsers (4), test_cnx_nifty_alias_flag_and_index_return | passed |
| — | Index rows in a mixed frame (regression found on the real build) | NaN previous-close field = no evidence | test_index_rows_without_prev_field_in_a_mixed_frame | passed |
| — | Stock vs NIFTY counts separate | separate tables | test_nifty_status_counts_are_separate_from_stocks | passed |
| — | End-to-end with synthetic bhavcopies | ordinary VERIFIED on file pair; split with Yahoo-only terms excluded; provenance columns | test_nse_evidence_labels_records_p37_p38 | passed |

| # | Requirement (brief §10) | Expected behaviour | Tests | Actual |
|---|---|---|---|---|
| 1 | Date parsing | Exchange-local (IST) calendar dates from yfinance, chart JSON and NSE formats | test_chart_api_parse_and_events<br>test_nse_date_formats<br>test_yfinance_dates_are_exchange_local_calendar_dates<br>test_yfinance_utc_index_converted_to_ist | 4 passed |
| 2 | Duplicate-date detection | Identical duplicates → info (kept once); conflicting → error; reported at download | test_duplicate_dates_reported_as_warning<br>test_duplicate_detection_identical_vs_conflicting | 2 passed |
| 3 | Missing-session detection | R1–R5 classify every non-regular row and every missing observation | test_calendar_rules_r2_r3<br>test_cleaning_r4_r5_and_no_forward_fill<br>test_official_holiday_list_applied<br>test_r1_incomplete_session_rule<br>test_unlisted_low_volume_session_is_only_flagged | 5 passed |
| 4 | Invalid financial values / OHLC consistency | Negative prices, H<L, close outside range, negative volume → invalid; open outside range, zero volume → warning | test_invalid_financial_values<br>test_weekend_and_nonfinite_detected | 2 passed |
| 5 | NIFTY alignment | NIFTY on the common session index; gaps never imputed; origins excluded for all stocks | test_missing_market_return_affects_all_stocks<br>test_nifty_gap_excludes_origins_for_every_stock<br>test_nifty_price_returns_and_missing | 3 passed |
| 6 | Missing-data handling | No forward fill; no two-session returns; NaN propagates through every window | test_cleaning_r4_r5_and_no_forward_fill<br>test_missing_input_propagates_to_every_window_containing_it<br>test_no_return_across_a_missing_session | 3 passed |
| 7 | Return calculations | Hand-computed explicit total and price returns; Adj Close cross-check tolerance | test_adjclose_tolerance_formula<br>test_hand_computed_total_and_price_returns<br>test_target_is_next_regular_session_usable_return<br>test_target_is_next_session_return | 4 passed |
| 8 | Corporate-action adjustments | Classification precedence, registry validation, NSE purpose parser, status rules, NSE verification | test_classification_precedence_and_mapping<br>test_dividend_with_inconsistent_adjclose_is_missing<br>test_injected_anomalies_get_the_expected_status<br>test_nse_corporate_action_export_parsed<br>test_nse_evidence_verifies_records<br>test_nse_purpose_classification<br>test_ordinary_day_with_nse_evidence<br>test_registry_only_event_is_share_basis<br>test_registry_rejects_bad_rows<br>test_repo_registry_loads_and_covers_known_events<br>test_share_basis_event_with_nse_evidence<br>test_share_basis_event_without_nse_is_missing<br>test_split_factor_after | 24 passed |
| 9 | Feature calculations | 18 features equal naive reference implementations; every feature documented | test_feature_specs_document_every_feature<br>test_features_equal_reference_implementation | 2 passed |
| 10 | Leakage prevention | Point-in-time (as-of) adjustment; future perturbation; target alignment; no fitted preprocessing | test_data_layer_fits_nothing<br>test_future_perturbation_does_not_change_the_past<br>test_point_in_time_adjustment<br>test_target_is_next_regular_session_usable_return | 8 passed |
| 11 | Chronological partitions | A-21 boundaries; ordered, disjoint, complete; one partition per session | test_partition_boundaries_must_be_ordered<br>test_partition_gap_is_an_error<br>test_partitions_and_evaluation_mask<br>test_partitions_are_chronological_disjoint_and_complete | 4 passed |
| 12 | Download failure handling | Retries, rate-limit wait, FAILED ≠ empty dataset, incomplete/wrong responses REJECTED | test_empty_response_is_failure<br>test_incomplete_history_rejected_but_preserved<br>test_persistent_failure_is_FAILED_not_empty_dataset<br>test_rate_limit_waits_the_configured_time<br>test_transient_errors_are_retried<br>test_unknown_symbol_rejected_before_any_request<br>test_wrong_symbol_rejected<br>test_yfinance_fetch_makes_one_request_and_maps_errors | 8 passed |
| 13 | Data manifest generation | Required provenance fields; SHA-256; write-once; checksums verified on load | test_all_outputs_written<br>test_full_download_accepted_with_manifest<br>test_raw_files_are_write_once_and_checksummed<br>test_repeated_downloads_get_new_ids | 4 passed |
| 14 | Integration (end-to-end) | Full pipeline on controlled synthetic raw files; reproducible rebuild; CLI; diagnostics | test_all_outputs_written<br>test_build_refuses_incomplete_download<br>test_cli_build_and_diagnostics<br>test_injected_anomalies_get_the_expected_status<br>test_nifty_gap_excludes_origins_for_every_stock<br>test_nse_evidence_verifies_records<br>test_partial_stage_builds<br>test_partitions_and_evaluation_mask<br>test_raw_data_untouched_and_rebuild_reproducible | 9 passed |
| 15 | Configuration / environment | Approved universe, range, partitions; OneDrive guard; parser parity with the NSE tool | test_nse_parser_agrees_with_standalone_tool<br>test_onedrive_guard<br>test_partition_boundaries_must_be_ordered<br>test_repo_config_matches_approved_decisions | 4 passed |
| 16 | Network (optional) | Live Yahoo reachability; skipped unless BAMA_NETWORK_TESTS=1 (not a data-quality test) | test_yahoo_small_window | 2 skipped |

Tests can appear under more than one requirement.

## Test inventory

* `tests/integration/test_network_yahoo.py::test_yahoo_small_window[yfinance]` — SKIPPED
* `tests/integration/test_network_yahoo.py::test_yahoo_small_window[chart_api]` — SKIPPED
* `tests/integration/test_pipeline.py::test_all_outputs_written` — PASSED
* `tests/integration/test_pipeline.py::test_injected_anomalies_get_the_expected_status` — PASSED
* `tests/integration/test_pipeline.py::test_nifty_gap_excludes_origins_for_every_stock` — PASSED
* `tests/integration/test_pipeline.py::test_partitions_and_evaluation_mask` — PASSED
* `tests/integration/test_pipeline.py::test_raw_data_untouched_and_rebuild_reproducible` — PASSED
* `tests/integration/test_pipeline.py::test_partial_stage_builds` — PASSED
* `tests/integration/test_pipeline.py::test_nse_evidence_verifies_records` — PASSED
* `tests/integration/test_pipeline.py::test_cli_build_and_diagnostics` — PASSED
* `tests/integration/test_pipeline.py::test_build_refuses_incomplete_download` — PASSED
* `tests/leakage/test_point_in_time.py::test_point_in_time_adjustment[s0]` — PASSED
* `tests/leakage/test_point_in_time.py::test_point_in_time_adjustment[s1]` — PASSED
* `tests/leakage/test_point_in_time.py::test_point_in_time_adjustment[s2]` — PASSED
* `tests/leakage/test_point_in_time.py::test_future_perturbation_does_not_change_the_past[s0]` — PASSED
* `tests/leakage/test_point_in_time.py::test_future_perturbation_does_not_change_the_past[s1]` — PASSED
* `tests/leakage/test_point_in_time.py::test_future_perturbation_does_not_change_the_past[s2]` — PASSED
* `tests/leakage/test_point_in_time.py::test_target_is_next_regular_session_usable_return` — PASSED
* `tests/leakage/test_point_in_time.py::test_data_layer_fits_nothing` — PASSED
* `tests/unit/test_acquisition.py::test_full_download_accepted_with_manifest` — PASSED
* `tests/unit/test_acquisition.py::test_single_symbol_download` — PASSED
* `tests/unit/test_acquisition.py::test_unknown_symbol_rejected_before_any_request` — PASSED
* `tests/unit/test_acquisition.py::test_transient_errors_are_retried` — PASSED
* `tests/unit/test_acquisition.py::test_rate_limit_waits_the_configured_time` — PASSED
* `tests/unit/test_acquisition.py::test_persistent_failure_is_FAILED_not_empty_dataset` — PASSED
* `tests/unit/test_acquisition.py::test_empty_response_is_failure` — PASSED
* `tests/unit/test_acquisition.py::test_incomplete_history_rejected_but_preserved` — PASSED
* `tests/unit/test_acquisition.py::test_wrong_symbol_rejected` — PASSED
* `tests/unit/test_acquisition.py::test_duplicate_dates_reported_as_warning` — PASSED
* `tests/unit/test_acquisition.py::test_raw_files_are_write_once_and_checksummed` — PASSED
* `tests/unit/test_acquisition.py::test_repeated_downloads_get_new_ids` — PASSED
* `tests/unit/test_config_and_paths.py::test_repo_config_matches_approved_decisions` — PASSED
* `tests/unit/test_config_and_paths.py::test_partition_boundaries_must_be_ordered` — PASSED
* `tests/unit/test_config_and_paths.py::test_onedrive_guard` — PASSED
* `tests/unit/test_corporate_actions.py::test_repo_registry_loads_and_covers_known_events` — PASSED
* `tests/unit/test_corporate_actions.py::test_classification_precedence_and_mapping` — PASSED
* `tests/unit/test_corporate_actions.py::test_registry_only_event_is_share_basis` — PASSED
* `tests/unit/test_corporate_actions.py::test_registry_rejects_bad_rows` — PASSED
* `tests/unit/test_corporate_actions.py::test_nse_purpose_classification[Dividend - Rs 8 Per Share-dividend-8.0]` — PASSED
* `tests/unit/test_corporate_actions.py::test_nse_purpose_classification[Final Dividend - Rs 8 Per Share/Special Dividend - Rs 2.50 Per Share-dividend-10.5]` — PASSED
* `tests/unit/test_corporate_actions.py::test_nse_purpose_classification[Bonus 1:1-bonus-None]` — PASSED
* `tests/unit/test_corporate_actions.py::test_nse_purpose_classification[Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 1/- Per Share-split-None]` — PASSED
* `tests/unit/test_corporate_actions.py::test_nse_purpose_classification[Rights 1:15 @ Premium Rs 1247/--rights-None]` — PASSED
* `tests/unit/test_corporate_actions.py::test_nse_purpose_classification[Demerger-demerger-None]` — PASSED
* `tests/unit/test_corporate_actions.py::test_nse_purpose_classification[Annual General Meeting-non_price_event-None]` — PASSED
* `tests/unit/test_corporate_actions.py::test_nse_corporate_action_export_parsed` — PASSED
* `tests/unit/test_corporate_actions.py::test_split_factor_after` — PASSED
* `tests/unit/test_features_partitions.py::test_features_equal_reference_implementation` — PASSED
* `tests/unit/test_features_partitions.py::test_missing_input_propagates_to_every_window_containing_it` — PASSED
* `tests/unit/test_features_partitions.py::test_missing_market_return_affects_all_stocks` — PASSED
* `tests/unit/test_features_partitions.py::test_target_is_next_session_return` — PASSED
* `tests/unit/test_features_partitions.py::test_feature_specs_document_every_feature` — PASSED
* `tests/unit/test_features_partitions.py::test_partitions_are_chronological_disjoint_and_complete` — PASSED
* `tests/unit/test_features_partitions.py::test_partition_gap_is_an_error` — PASSED
* `tests/unit/test_parsing.py::test_yfinance_dates_are_exchange_local_calendar_dates` — PASSED
* `tests/unit/test_parsing.py::test_yfinance_utc_index_converted_to_ist` — PASSED
* `tests/unit/test_parsing.py::test_chart_api_parse_and_events` — PASSED
* `tests/unit/test_parsing.py::test_nse_date_formats` — PASSED
* `tests/unit/test_parsing.py::test_nse_formats` — PASSED
* `tests/unit/test_parsing.py::test_nse_parser_agrees_with_standalone_tool` — PASSED
* `tests/unit/test_parsing.py::test_yfinance_events_union_and_notes` — PASSED
* `tests/unit/test_parsing.py::test_yfinance_fetch_makes_one_request_and_maps_errors` — PASSED
* `tests/unit/test_quality_calendar_clean.py::test_duplicate_detection_identical_vs_conflicting` — PASSED
* `tests/unit/test_quality_calendar_clean.py::test_invalid_financial_values` — PASSED
* `tests/unit/test_quality_calendar_clean.py::test_weekend_and_nonfinite_detected` — PASSED
* `tests/unit/test_quality_calendar_clean.py::test_r1_incomplete_session_rule` — PASSED
* `tests/unit/test_quality_calendar_clean.py::test_calendar_rules_r2_r3` — PASSED
* `tests/unit/test_quality_calendar_clean.py::test_unlisted_low_volume_session_is_only_flagged` — PASSED
* `tests/unit/test_quality_calendar_clean.py::test_official_holiday_list_applied` — PASSED
* `tests/unit/test_quality_calendar_clean.py::test_cleaning_r4_r5_and_no_forward_fill` — PASSED
* `tests/unit/test_returns_and_status.py::test_hand_computed_total_and_price_returns` — PASSED
* `tests/unit/test_returns_and_status.py::test_no_return_across_a_missing_session` — PASSED
* `tests/unit/test_returns_and_status.py::test_dividend_with_inconsistent_adjclose_is_missing` — PASSED
* `tests/unit/test_returns_and_status.py::test_share_basis_event_without_nse_is_missing` — PASSED
* `tests/unit/test_returns_and_status.py::test_share_basis_event_with_nse_evidence[kw0-VERIFIED]` — PASSED
* `tests/unit/test_returns_and_status.py::test_share_basis_event_with_nse_evidence[kw1-VERIFIED]` — PASSED
* `tests/unit/test_returns_and_status.py::test_share_basis_event_with_nse_evidence[kw2-MISSING_EVENT_MISMATCH]` — PASSED
* `tests/unit/test_returns_and_status.py::test_share_basis_event_with_nse_evidence[kw3-MISSING_EVENT_MISMATCH]` — PASSED
* `tests/unit/test_returns_and_status.py::test_ordinary_day_with_nse_evidence[kw0-VERIFIED]` — PASSED
* `tests/unit/test_returns_and_status.py::test_ordinary_day_with_nse_evidence[kw1-MISSING_SOURCE_MISMATCH]` — PASSED
* `tests/unit/test_returns_and_status.py::test_ordinary_day_with_nse_evidence[kw2-UNVERIFIED]` — PASSED
* `tests/unit/test_returns_and_status.py::test_adjclose_tolerance_formula` — PASSED
* `tests/unit/test_returns_and_status.py::test_nifty_price_returns_and_missing` — PASSED
