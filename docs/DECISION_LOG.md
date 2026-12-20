# Decision Log

Each entry records the decision, its reason or evidence, its impact and its status (spec §0 rule 3).
**Last updated:** 2026-12-20 19:46 IST (A-40: cross-platform reproducibility policy, P-41 option a, approved; earlier: A-39 2026-12-20 18:20 IST)

## 0. Status model (kept separate, as instructed)

| Status | Meaning |
|---|---|
| **Phase completion** | A phase milestone is finished (§1). Says nothing about individual decisions. |
| **APPROVED** | Explicitly approved by the user (§2). |
| **DECIDED (delegated)** | The user asked Claude to settle it. Reversible (§3). |
| **PENDING** | Recommendation presented; awaiting the user's explicit approval (§4). |
| **BLOCKED (verification)** | A check that cannot be completed yet, with the reason and the unblocking action (§5). |
| **SUPERSEDED** | Replaced by a later decision; kept for traceability (§6). |

## 1. Phase completion status

| Phase | Status |
|---|---|
| 0 — Research design and feasibility | **COMPLETED** as a research-design and feasibility milestone (user, 2026-12-18). This does **not** imply approval of the pending decisions in §4 (A-19). |
| 1 — Financial data acquisition and preprocessing | **COMPLETED** — signed off by the user 2026-12-19 19:29 IST (A-33). Final build of record `build-20261219T135331Z-b39f2445` (Windows, pipeline 1.1.2, commit `08d5a3f`; 139 passed, 2 skipped, 0 failed); data-quality limitations accepted; evidence backlog continues (§5B). PHASE_1_DECISION_AND_ACCEPTANCE_REPORT.md |
| 2 — Synthetic drift simulation and delayed feedback | **IN PROGRESS** — authorized 2026-12-19 (A-34); A-36–A-40 approved; Linux tests pass; Windows tests (user, `ff9ad3b`) 225 passed / 2 skipped after the P-40 test-setup fix (`b7ba283`); synthetic generation byte-identical within each platform and equivalent across Windows and Linux under A-40. Open: Windows test run of the final commit, GitHub publication of `phase-2-simulation` and verification, final approval. Not COMPLETE |
| 3–7 | Not started. |

## 2. Approved decisions

| ID | Decision | Source | Recorded in |
|---|---|---|---|
| A-01 | Limited, temporary Phase 0 feasibility experiments (D-01, D-03, D-06), isolated in `phase0_feasibility/`; pilot results are not research results | User clarifications, 2026-12-18 | ADR-002; spec §1.5, §13 |
| A-02 | Genuine data checks only; report blocks; never invent coverage | same | DATASET_FEASIBILITY |
| A-03 | Active Git repository outside OneDrive (now `%USERPROFILE%\projects\budget-aware-model-adaptation\`, verified; originally planned as `C:\projects\…`); OneDrive for backups and snapshots only. **Satisfied** (V-07, C-01 resolved) | same | ADR-001; spec §10.3 |
| A-04 | Phase 3: minimal budget-manager interface (permissive implementation allowed); Phase 4: full enforcement | same | ADR-004; spec §13 |
| A-05 | End-of-day next-trading-day return forecasting; same-day NSE and NIFTY closing data usable once available | same | ADR-003; spec §4.5 |
| A-06 | Preserve the original proposal; PROJECT_SPECIFICATION.md is the SSOT | same | docs/proposal/, docs/archive/ |
| A-07 | Research engine first (Phases 1–6), independently executable through Python commands; local read-only Streamlit dashboard only in Phase 7; no commercial product, authentication, production backend, REST API, cloud deployment, complex database, network-based dashboard communication or unnecessary frontend | User scope messages, 16:37 and 16:42 IST | spec §1.2, §1.3, §3.2, §10.2, §10.4; ADR-014, ADR-015 |
| A-08 | Main research contribution = development and experimental evaluation of BAAP-v1; BAAP-v1 design and research objectives retained | same | spec §1.3, §2.5 |
| A-09 | Eight-phase roadmap with the user's phase titles (order and content unchanged) | same | spec §13 |
| A-10 | **D-01 stock universe:** ICICIBANK (Banking), INFY (IT), RELIANCE (Energy / diversified), MARUTI (Automobiles), SUNPHARMA (Pharmaceuticals), HINDUNILVR (FMCG), BHARTIARTL (Telecommunications), TATASTEEL (Metals), LT (Capital goods), TITAN (Consumer discretionary). **TITAN is final; NTPC is not used.** NIFTY 50 (^NSEI) is the benchmark, separate from the 10-stock universe. Sector rationale preserved; stock-specific data-quality limitations documented | User decision document §1, 16:42 IST | spec §1.4, §4.1; DATASET_FEASIBILITY §8 |
| A-11 | **D-02 data sources:** Yahoo Finance is the primary source for the historical dataset and the initial pipeline. Official NSE files are used for independent validation wherever accessible. No silent hybrid of the two sources. Source-specific differences (prices, adjustments, timestamps, missing records) documented. Verified records are distinguished from unverified Yahoo records. No claim that the full Yahoo dataset is validated because samples match | same | spec §4.3; DATASET_FEASIBILITY §4 |
| A-12 | **D-03 historical range:** 1 January 2015 to the latest complete **and verified** NSE trading session at acquisition time (Phase 0 snapshot end: 17 December 2026). One common evaluation period for all 10 stocks and NIFTY 50 after cleaning and validation. No backward extension to 2007 | same | spec §4.4; DATASET_FEASIBILITY §9 |
| A-13 | **Python 3.12** (B-02a) | User message 16:42 IST, item 5 | ADR-005; spec §1.5 |
| A-14 | **P-23 NSE validation:** Claude prepares a Windows-compatible, official-source download-and-validation procedure (raw files preserved, actions explained, reproducible reports); the user runs it and supplies the results. No download success is assumed until then | same, items 5 and 1 §P-23 | `tools/nse_validation/`; DATASET_FEASIBILITY §10 |
| A-15 | **P-27 dashboard execution boundary:** experiments are launched exclusively through command-line scripts and commands. The dashboard must not launch experiments, retrain models or execute experiment configurations. It may select, filter, sort and compare already executed, persisted experiments | User message 16:42 IST, item 1 | ADR-016; spec §10.2, §13 Phase 7 |
| A-16 | **P-29 dashboard data access:** a read-only Python loader over locally persisted outputs. No network requests, REST API or separate backend. The loader reuses the engine's tested data structures and output schemas without exposing mutable access | item 2 | ADR-014; spec §10.2, §10.4 |
| A-17 | **P-28 visualisation stack:** Streamlit built-in charts and reusable engine-generated visualisations. Plotly only where an interactive view genuinely requires it. No unnecessary visualisation dependencies | item 3 | ADR-017 |
| A-18 | **Five-strategy core comparison:** no retraining, periodic, error threshold, drift detector, BAAP-v1 form the mandatory core. Any sixth strategy needs a defensible purpose and explicit approval | User decision document §3 | EXPERIMENTAL_PROTOCOL §1 |
| A-20 | **D-04 price adjustment:** explicit total return \(r^{TR}_{i,t}=\ln((C^{s}_{i,t}+D_{i,t})/C^{s}_{i,t^-})\) from split/bonus-adjusted closes and explicit cash dividends; event-by-event corporate-action validation; unverifiable share-basis event-day returns are **missing**; Yahoo Adj Close is a cross-check only; no silent substitution of unadjusted prices; no assumption that corporate actions are verified | User message 17:02 IST, item 1 | FORECASTING_MODEL_DESIGN §2A (exact procedure §2A.7); spec §4.5 |
| A-21 | **D-10 partitions:** first 30 trading sessions of 2015 = feature warm-up; rest of 2015–2018 = initial training pool; 2019–2021 = validation; 2022 → latest verified session = final test; prequential walk-forward; final test reserved from hyperparameter (and policy) selection | item 2 | FORECASTING_MODEL_DESIGN §5; spec §6.2 |
| A-22 | **B-02b environment tooling:** Python 3.12, venv + pip, dependencies in `pyproject.toml`, fully pinned Windows Python 3.12 lock file generated and committed in Phase 1 | item 3 | ADR-005; SOFTWARE_ARCHITECTURE §2 |
| A-23 | **P-31 detector baseline:** five-strategy core; one drift-detector baseline; ADWIN and Page–Hinkley configurations compared on validation; selection by the documented procedure (EXPERIMENTAL_PROTOCOL §6); ADWIN breaks ties; no artificial sixth strategy | item 4 | EXPERIMENTAL_PROTOCOL §1; ADR-019 |
| A-24 | **P-37 return-level NSE validation:** ordinary days are judged on the daily return (NSE raw return from the files for t and the previous research session; otherwise NSE's previous-close field, never across a removed calendar row); price-level and volume differences are kept as diagnostics; unexplained historical basis changes are flagged (`UNEXPLAINED_BASIS`); R4 stale/zero-volume safeguards stay independent; dividend days stay UNVERIFIED unless the dividend amount is independently checked; event days are checked against independent official factors; Yahoo split factors are never the sole evidence; no hybrid records. All tests T1–T9 plus previous-close-field, rights-factor and provenance tests required | User 2026-12-19 11:28 IST, §1 | `data/nse.py`, `data/returns.py`, `tools/nse_validation` 1.1.0; NSE_VALIDATION_ANALYSIS §7; spec §4.5 |
| A-25 | **P-38 official corporate-action evidence:** an event can be VERIFIED only when its adjustment terms are supported by the original official NSE document on file. Registry records type, ex-date, entitlement/ratio, issue price, official factor, source classification, document path and evidence status. Press/broker reports are secondary corroboration only. Without official evidence: MISSING_UNVERIFIED_EVENT | §2 | `configs/corporate_actions.csv` (schema v2); `data/corporate_actions.py` |
| A-26 | **P-39 CNX Nifty alias:** "Nifty 50" and "CNX Nifty" map to the canonical NIFTY 50 key in both parsers; the original label is kept in the provenance; tests on the 2015 file layout | §4 | `data/nse.py`, `tools/nse_validation/nse_validate.py` |
| A-27 | **Event classifications:** TATASTEEL 2018-01-31 = MISSING_EVENT_MISMATCH (NSE F&O circulars: factor 0.942411; Yahoo 0.952737). RELIANCE 2023-07-20 = MISSING_UNVERIFIED_EVENT until the official NSE discovered-price document is obtained and checked; then MISSING_EVENT_MISMATCH if the official factor is 0.907859 and Yahoo stays 0.923000. All event-day returns stay excluded until their evidence requirements are met | §3 | registry rows; `corporate_actions.event_outcome` |
| A-28 | **Canonical serialized paths:** every file path written into provenance (raw/NSE manifests, `nse_evidence.csv`, `build_manifest.json`, NSE tool manifest and reports) is relative to the data or repository root and '/'-separated on every OS (`raw/nse/manual/x.zip`), never absolute; SHA-256 provenance unchanged; registry `document_path` must be relative with '/'. Tests separate the path and the 64-hex-character hash checks and cover Windows-style paths. Records written earlier are preserved unchanged: the user's v1.0 NSE tool run on Windows wrote backslash paths into `data/raw/MANIFEST_validation.jsonl` (511 lines) and `artifacts/nse_validation/reports/20261219T054135Z/` (legacy format; convert with `PureWindowsPath(p).as_posix()` when reading) | User 2026-12-19 18:40 IST | `utils/paths.posix_relpath`, `check_relative_posix`; pipeline 1.1.1; tool 1.1.1 |
| A-29 | **P-33 return tolerances frozen at their current values** (no change; not loosened): Adj Close cross-check on ordinary days \|δ\| ≤ 1×10⁻⁴; on dividend days \|δ\| ≤ 1.5·a·(\|r\|+a) + 1×10⁻⁴ with a = D/C_{t−} (range 1.08×10⁻⁴ … 5.13×10⁻³ on the real data). Evidence (Windows build `build-20261219T132239Z-3b809033`): ordinary days max \|δ\| = 6.2038×10⁻⁷ over 29,264 days; dividend days max δ/tolerance = 0.4965 over 152 days; no record fails either check. The user's message quoted these observed values; read literally (ordinary tolerance 6.2038×10⁻⁷, dividend tolerance half of it) all 152 dividend-day returns would fail. Clarified by question to the user, who chose "freeze current values" (19:06 IST). **Separate checks, also frozen:** NSE return / event-factor tolerance \|ln factor\| ≤ 1×10⁻³ (A-24); NSE price-level diagnostics 5×10⁻⁴ (stocks), 1×10⁻⁴ (index); dividend amount vs NSE record 0.005 INR; extreme-return flag 0.15 (flag only) | User 2026-12-19 19:06 IST + clarification | `configs/data.yaml` (unchanged) |
| A-30 | **P-34 trading calendar accepted as provisional.** The official NSE holiday-list cross-check (V-04) is outstanding; no claim of complete official calendar verification. Provenance kept per row in `configs/calendar/nse_special_sessions.csv` (source, verification = unverified) and in each build's `calendar.csv` (reason, detail, low-volume flag). Known limitations: weekday Muhurat sessions are removed only when listed; holiday fillers rely on rule R3; `nse_trading_holidays.csv` is empty. Must appear as a limitation in the Phase 1 report and the research paper | User 2026-12-19 19:06 IST | DATA_QUALITY_REPORT §3.5; PHASE_1_DECISION_AND_ACCEPTANCE_REPORT |
| A-31 | **P-35 strict no-hybrid policy for NIFTY gaps.** NSE index closes are not substituted into the Yahoo-based dataset; the six missing NIFTY observations (2015-01-01, 2015-04-15, 2016-01-01, 2016-08-12, 2018-01-01, 2019-01-01) stay excluded, with the 1,049 affected forecast origins (`FEATURE_NAN:NIFTY_WINDOW`); no forward-fill or interpolation; the missing-data information stays in the reports. Supersedes the Phase 0 proposal R5 "recover NIFTY from NIFTY Indices or NSE" (DATASET_FEASIBILITY §6) | User 2026-12-19 19:06 IST | unchanged code (R5 = mark missing) |
| A-32 | **P-36 special sessions:** 2017-10-19 (Diwali Muhurat; NSE circular CMTR35993 seen as a search snippet) and 2018-11-07 (Muhurat; broker bulletin and press) listed in `configs/calendar/nse_special_sessions.csv` and removed from the regular calendar (they were not listed before; no duplicate). 2017-07-10 stays a regular, shortened session (NSE outage; trading resumed about 12:30). Calendar change → new build: pipeline 1.1.2 also hashes the referenced config files into the build ID. Effect (cloud verification build `build-20261219T134146Z-a2638320` vs `…132239Z-3b809033`): regular sessions 2,946 → 2,944; stock-return rows 29,460 → 29,440; 20 returns recomputed across the removed sessions (2017-10-23, 2018-11-09, all UNVERIFIED); usable origins 27,607 → 27,587 (420 usable origins have changed feature windows/targets); verification counts unchanged. Windows build of record `build-20261219T135331Z-b39f2445` (U-07 closed) has the same data | User 2026-12-19 19:06 IST | commit `1d80ac8`; `docs/phase1_decisions_20261219/p36_build_comparison.json` |
| A-33 | **Phase 1 sign-off (COMPLETE), 2026-12-19 19:29 IST.** Final build of record `build-20261219T135331Z-b39f2445` (pipeline 1.1.2, commit `08d5a3f`, Windows 11, Python 3.12.10; pytest 141 collected, 139 passed, 2 skipped, 0 failed); NSE report of record `20261219T132236Z`; 2,944 regular sessions; 29,440 stock-return records; 2,944 NIFTY return records; 27,587 usable forecast origins. **The user explicitly accepts these research limitations** (to be disclosed, not concealed or silently resolved): Yahoo Finance is the primary unofficial source; 29,126 stock returns UNVERIFIED against NSE; six NIFTY observations missing → 1,049 origins excluded; all 12 corporate-action event-day returns excluded; all 152 dividend days UNVERIFIED (amounts not checked against NSE); provisional calendar pending the official holiday list; price-basis differences of RELIANCE, BHARTIARTL, TATASTEEL kept as diagnostics; survivorship/selection bias of the fixed 10-stock universe. Evidence tasks U-01–U-06 stay in the backlog; no event becomes VERIFIED without the original official documents | User 2026-12-19 19:29 IST | PHASE_1_DECISION_AND_ACCEPTANCE_REPORT; PHASE_1_COMPLETION_REPORT |
| A-34 | **Phase 2 authorized; implementation not started.** Recorded from the user's repository-publication instructions (2026-12-19 19:42 IST): "Phase 2: Authorized by the user, but implementation has not started." No Phase 2 code exists. Entry decisions P-40 (OS-independent build-ID hash) and P-26 (synthetic signal strength) remain pending | User 2026-12-19 19:42 IST | PHASE_STATUS; README |
| A-35 | **Public GitHub repository (`CrunchyHades2408/Budget-Aware-Model-Adaptation`, public):** publish a clean snapshot commit of the signed-off Phase 1 state (approved files only) instead of the full development history, because that history contains per-record market-value excerpts and local test logs with machine paths and a host name. The full history stays in the local repository and the backup bundle and is not rewritten. Not published: market data, manifests, `artifacts/`, builds, logs, per-row evidence tables (`docs/nse_validation_*`), raw test logs (`docs/test_outputs/`), the P-36 per-row comparison, archived spec versions, synthetic demo figures; published instead: `docs/PHASE_1_PROVENANCE.json` (hashes and IDs only). Push after the user links GitHub to Claude | User 2026-12-19 19:42 IST (choices: clean snapshot, link GitHub first, public) | `.gitignore`; README §13 |
| A-36 | **P-26 synthetic signal strength (APPROVED).** Default population R² = 0.05 for the regime-A conditional mean g_θA; sensitivity levels R² = 0.02 and 0.10. These are intentionally stylised, learnable signals; they are **not** claims about the predictability of actual NSE returns. The level is configurable and documented. Population R² = Var(g(x))/Var(y) under the stationary regime-A process (not the realized R² of a fitted model) | User 2026-12-19 20:09 IST (Phase 2 instructions §2) | `configs/synthetic_drift.yaml`; SYNTHETIC_DRIFT_DESIGN §4 |
| A-37 | **D-08 delayed-feedback settings (APPROVED).** Trading-session delays D ∈ {0, 1, 5, 20}; primary comparisons D ∈ {0, 5}. Timing: a forecast at origin t targets session t+1; with D = 0 the target is revealed when session t+1 has completed and its value is observable; with D the reveal is at the completion of session t+1+D (D = 1 → t+2, D = 5 → t+6, D = 20 → t+21). A model never sees a target before the target session has occurred | User 2026-12-19 20:09 IST | EXPERIMENTAL_PROTOCOL §2; `feedback/tracker.py` |
| A-38 | **P-40 cross-platform configuration hashing (APPROVED).** `.gitattributes` rules for consistent text line endings; text configuration files hashed after normalising CRLF to LF, so identical logical content gives identical hashes on Windows and Linux; tests for LF, CRLF and content changes; SHA-256 and provenance integrity kept. The historical Phase 1 build of record `build-20261219T135331Z-b39f2445`, its manifest and evidence are **not** rewritten; only new builds receive normalized, OS-independent IDs | User 2026-12-19 20:09 IST | `utils/hashing.py`; `data/pipeline.py`; `.gitattributes` |
| A-39 | **Synthetic drift placement by seed role (APPROVED; resolves the open question in PHASE_2_IMPLEMENTATION_REPORT §11).** Each synthetic stream has exactly **one** drift episode, placed in its designated evaluation segment: validation-seed streams (seeds 1000–1019) in the **validation** segment; test-seed streams (seeds 2000–2029) in the **test** segment. Drift episodes are not added to both segments. Within the segment the design rule holds (middle 60 %, recurring switches ≥ 250 sessions apart). Implemented by the existing setting `drift.placement.segment` (`validation` / `test`); the Phase 5 runner sets it from the seed role. No generator change | User 2026-12-20 18:20 IST | SYNTHETIC_DRIFT_DESIGN §9; `configs/synthetic_drift.yaml` |
| A-40 | **Cross-platform reproducibility policy for synthetic streams (APPROVED; P-41 option a).** (1) Same platform: byte-identical deterministic files for the same configuration, seed and generator version. (2) Across platforms: all discrete content identical; floats within 1e-12 relative or 1e-15 absolute (`|x − y| ≤ max(1e-15, 1e-12·max(|x|,|y|))`); checked with `bama-synth compare`. (3) Full-precision output values are kept (no rounding to force byte identity). (4) OS, Python and numerical-library versions are recorded with every generated stream (`provenance.json` → `numerical_environment`) and must be recorded in Phase 5 experiment metadata | User 2026-12-20 19:46 IST | `synthetic/reproducibility.py`; PHASE_2_IMPLEMENTATION_REPORT §16; EXPERIMENTAL_PROTOCOL §8 |
| A-19 | **P-30 status separation:** Phase 0 completion ≠ approval of individual decisions. Separate statuses are kept for phase completion, confirmed decisions, pending decisions and blocked verification tasks | item 4 | this document §0 |

## 3. Decided under delegation (reversible)

| ID | Decision | Evidence | Note |
|---|---|---|---|
| B-01 | Repository root `budget-aware-model-adaptation/`, located at `%USERPROFILE%\projects\budget-aware-model-adaptation` (user's choice) | Verified 2026-12-18 17:19 IST | Exists and verified (V-07) |
| B-02 | **Python environment.** Split into **B-02a** Python 3.12 → **APPROVED** (A-13), and **B-02b** environment tooling → **APPROVED** (A-22). Both parts are now user-approved; the delegated status is superseded | dependency_checks/windows_wheel_check.md | B-02 is **not** a budget decision; see PHASE_0_COMPLETION_REPORT §M |
| B-03 | Alignment conventions (ADR-007): single regular-session calendar; per-asset validity; no forward-fill; no returns across missing sessions; NIFTY aligned by session date; origins with missing NIFTY excluded for all policies | DATASET_FEASIBILITY §6 | |
| B-04 | Data directory default `data/` inside the repository (git-ignored except `data/manifests/`); override `BAMA_DATA_DIR`; OneDrive paths refused | A-03; brief §9 | DATA_ACQUISITION §5 |
| B-05 | yfinance request options `auto_adjust=False, repair=False, keepna=True, rounding=False, back_adjust=False`; one request per symbol; events = union of merged columns and same-response event series; `chart_api` stdlib fallback | brief §4 ("check the actual response"); raw preservation | DATA_ACQUISITION §1 |
| B-06 | Acceptance thresholds: start/end gap ≤ 7 days; ≥ 230 valid closes/year; 5 attempts; 90 s rate-limit wait | conservative defaults | `configs/data.yaml` |
| B-07 | Write-once raw store and builds; ids `yahoo-<method>-<UTC>` and `build-<UTC>-<hash>`; JSONL manifests; outputs as CSV/JSON (Parquet decision P-20 stays pending for Phase 3) | spec §4.7, §11 | DATA_SCHEMA |
| B-08 | Rule details: R4 requires a frozen zero-volume row **and** another series trading (positive volume elsewhere or NIFTY moved); duplicates: identical → keep once, conflicting → invalid; low-volume weekday sessions are only *flagged* (removed only when listed); an event ex-date on a non-session maps to the next regular session | DATASET_FEASIBILITY §6 rules made precise | DATA_QUALITY_REPORT §1 |
| B-09 | **SUPERSEDED by A-24/A-25 (2026-12-19).** Former criteria: close match + implied factor 1 (ordinary/dividend); Yahoo return vs NSE adjusted-previous-close return, or implied factor = Yahoo split ratio (events). The assumption that `PrvsClsgPric` is adjusted on ex-dates was tested and is FALSE (8 event days, legacy and UDiFF formats) | FORECASTING_MODEL_DESIGN §2A.7 | §6 |
| B-10 | Conservative fallbacks: a dividend day without Adj Close → `MISSING_DIVIDEND_INCONSISTENT`; zero or missing volume → volume features NaN | A-20 spirit (no unverified value enters targets) | `returns.py`, `features/core.py` |
| B-11 | Windows lock file generated by cross-platform resolution (`uv pip compile … --python-platform x86_64-pc-windows-msvc --generate-hashes`), all 52 Windows cp312 wheels downloaded and hash-verified on 2026-12-19; pending confirmation by a clean install on the user's machine (A-22 said "generated after a clean install"; this is flagged, not silently changed) | A-22 | `requirements/lock-py312-win_amd64.txt` |

## 4. Pending decisions (recommendations presented; not approved). All belong to later phases and stay pending until those phases

| ID | Decision | Recommendation (where) | Needed before | Status |
|---|---|---|---|---|
| D-05 | Budget scope | Per-stream budgets; aggregate reporting (BUDGET_MANAGER_DESIGN §3) | Phase 3/4 | PENDING |
| D-06 | Budget profiles | Rule \(K=\text{round}(L_{\text{test}}/P)\), P = 126 / 63 / 21 → ≈ 10 / 20 / 59 on the ≈ 1,230-session test stream (exact in Phase 1); \(B=mK\tau_{\text{ref}}\), m = 0.8 / 1.0 / 1.25 (BUDGET_MANAGER_DESIGN §4) | Phase 4 (interface in 3) | PENDING |
| D-07 | Runtime hard stop | Admission (λ = 1.25, q = 5) + persistent spawn-worker deadline; Windows verification in Phase 4 | Phase 4 | PENDING |
| D-08 | Feedback delays | D ∈ {0, 1, 5, 20}; main D = 0 and 5 | Phase 2 | **APPROVED → A-37** |
| D-09 | BAAP-v1 parameters and acceptance rule | Defaults n_min = n_r = h = 40, c = 20, τ0 = 0.05, κ = 0.10, γ = 0.5, δ_acc = 0.01; 18-config validation grid (ADAPTATION_POLICY_DESIGN §8) | Phase 4 | PENDING |
| D-11 | Model hyperparameters and training window | FORECASTING_MODEL_DESIGN §3, §6. W = 750 default; sensitivity W ∈ {500, expanding} (W = 1,000 is infeasible with the 2015 start) | Phase 3 | PENDING |
| D-12 | Final title | Keep the proposal title officially until the supervisor approves | Phase 7 | PENDING |
| P-13 | Pre-registered hypotheses H1–H6 | RESEARCH_FORMULATION §2 | Phase 5 (before test runs) | PENDING |
| P-14 | Zero-forecast and train-mean reference forecasts (evaluation only) | FORECASTING_MODEL_DESIGN §8 | Phase 3 | PENDING |
| P-15 | Paper framing: synthetic = mechanism evidence, real = realism check | RESEARCH_FORMULATION §2 | Phase 7 | PENDING |
| P-16 | NIFTY 50 also as a separately reported 11th target stream | EXPERIMENTAL_PROTOCOL §9 | Phase 3 | PENDING |
| P-17 | Replace mis-cited "Read et al. 2012" with Gama, Sebastião & Rodrigues 2013 | LITERATURE_REVIEW Z9 | Phase 7 | PENDING |
| P-32 | Freeze the core feature set `core18_v1` (the 18 features of FORECASTING_MODEL_DESIGN §1, implemented in Phase 1 as proposed) | FORECASTING_MODEL_DESIGN §1; `features/core.py` | Phase 3 | PENDING |
| P-33 | Freeze the return tolerances after checking them on the first real build and NSE sample (A-20 §2A.7 says they are provisional). In particular the Adj Close cross-check on ordinary days (1e-4), which Yahoo's price rounding may exceed for low-priced stocks | first real build's `adjclose_delta` quantiles | Phase 1 sign-off | **APPROVED → A-29** (2026-12-19 19:06 IST) |
| P-34 | Accept the calendar as provisional (Phase 0 Muhurat list + low-volume flags) until the official NSE holiday list (V-04) is supplied, or require V-04 before Phase 1 sign-off | DATA_QUALITY_REPORT §1 | Phase 1 sign-off | **APPROVED → A-30** (2026-12-19 19:06 IST) |
| P-35 | NIFTY gaps (6 Yahoo nulls) remove 1,049 origins. Keep excluding them (current; strict A-11) **or** allow official NSE index closes for those dates as an explicitly labelled exception for the benchmark feature only. Phase 0 rule R5 ("recover from NSE") conflicts with A-11 ("no hybrid records"); flagged, not resolved | PHASE_1_REAL_DATA_REVIEW §3 | Phase 1 sign-off | **APPROVED → A-31** (2026-12-19 19:06 IST) |
| P-36 | Add 2017-10-19 and 2018-11-07 (Diwali Muhurat; NSE circular CMTR35993 / broker bulletin) to `nse_special_sessions.csv`; keep 2017-07-10 (NSE outage, shortened regular session) as regular | PHASE_1_REAL_DATA_REVIEW §5 | Phase 1 sign-off | **APPROVED → A-32** (2026-12-19 19:06 IST) |
| P-37 | **Revised (NSE_VALIDATION_ANALYSIS §4):** ordinary/dividend days verified by return (implied factor ≈ 1; fallback NSE previous-close field, skipped across removed special sessions); price/volume basis as diagnostics (`UNEXPLAINED_BASIS` flag); dividend days at most UNVERIFIED without amount check; event days verified only against the **official** factor (ratio, rights F&O factor from official terms, demerger discovered price). Dry run: 41 false mismatches removed, both wrong Yahoo event factors still detected | NSE_VALIDATION_ANALYSIS §4–5, tests T1–T10 | before NSE evidence is applied | **APPROVED → A-24** (2026-12-19 11:28 IST) |
| P-38 | Event VERIFIED status requires official NSE documents for the terms (circulars stored under `data/raw/nse/circulars/`); registry gains rights-terms columns and a source class | NSE_VALIDATION_ANALYSIS §6 | with P-37 | **APPROVED → A-25** (2026-12-19 11:28 IST) |
| P-39 | Accept "CNX Nifty" (pre-rename index name in 2015 NSE files) as NIFTY 50 in the NSE tool and pipeline parsers | NSE_VALIDATION_ANALYSIS §2 | with P-37 | **APPROVED → A-26** (2026-12-19 11:28 IST) |
| P-40 | **Build-ID reproducibility across OSes.** Git on Windows checks out the config CSVs with CRLF line endings, so their SHA-256 (in the build ID since pipeline 1.1.2) differs from Linux: the Windows build `…135331Z-b39f2445` and the Linux verification build `…134146Z-a2638320` have different suffixes although all data outputs are identical (max difference 3.6×10⁻¹⁵). Proposal: `.gitattributes` with `eol=lf` for `configs/**` and/or hash config files after normalising line endings; then the suffix depends on content only. Does not affect any Phase 1 data | Claude, 2026-12-19 19:29 | future work: Phase 2 entry decision (not a Phase 1 blocker) | **APPROVED → A-38** |
| P-41 | **Cross-platform reproducibility criterion for synthetic streams (raised 2026-12-20 19:38 IST).** Windows and Linux give byte-identical files within each platform, and identical random draws, regimes, parameters and change points across platforms, but derived floats differ in the last bits (≤ 6.9e-18 absolute in returns, ≤ 3.5e-18 in the oracle mean, ≤ 5.35e-16 relative in prices; corrected figures, PHASE_2_IMPLEMENTATION_REPORT §14). Options: (a) **recommended:** byte identity required per platform; across platforms equality of all discrete ground truth and numeric agreement within 1e-12 relative / 1e-15 absolute, checked by a comparison tool; record the platform with every experiment run; (b) round written floats (e.g. 12 significant digits) to obtain byte identity across platforms: a new generator output version that changes stored values; (c) accept per-platform identity only, without a cross-platform check | PHASE_2_IMPLEMENTATION_REPORT §14 | Phase 2 sign-off (criterion) / Phase 5 (runs) | **APPROVED → A-40 (option a)** |
| P-18 | No calendar/time-based features in the core | ZEROTH_REVIEW_RECONCILIATION I-4 | Phase 1, **non-blocking**: Phase 1 implements the confirmed spec §4.6 feature list, which has no calendar features. P-18 decides only whether to *add* them | PENDING |
| P-19 | Canonical doc names (ADR-013) | — | any time | PENDING |
| P-20 | Parquet + JSON outputs (ADR-012) | — | Phase 3 | PENDING |
| P-21 | Contribution statement re-centred on BAAP-v1 | LITERATURE_REVIEW §4 | Phase 7 | PENDING |
| P-22 | Proposal-to-spec phase mapping for supervisor reporting | ZEROTH_REVIEW_RECONCILIATION I-2 | any time | PENDING |
| P-24 | Size the synthetic grid after Phase 3 measures per-run cost (now ≈ 18–46 single-core hours for T1 synthetic tree runs) | EXPERIMENTAL_PROTOCOL §4 | Phase 5 | PENDING |
| P-26 | Synthetic signal strength R² = 0.05 (sensitivity 0.02 / 0.10) | SYNTHETIC_DRIFT_DESIGN §4 | Phase 2 | **APPROVED → A-36** |

## 5. Blocked or open verification tasks

| ID | Task | Status | Reason | Unblocking action |
|---|---|---|---|---|
| V-01 | Official NSE validation of the sampled Yahoo records | **DONE for Phase 1 (priority-A); extension in the evidence backlog** | priority-A run (330 pairs) analysed and applied on Windows (report `20261219T132236Z`, tool 1.1.1); final build `build-20261219T135331Z-b39f2445`: 270 stock + 13 NIFTY returns VERIFIED on sampled dates | priority-B files (U-01), continuing backlog |
| V-02 | Recovery or confirmation of NIFTY gaps | **CLOSED by A-31** (no recovery; strict no-hybrid) | NSE confirms 2016-08-12 = 8,672.15 (Yahoo null); kept excluded by decision | — |
| V-03 | Corporate-action checks for all share-basis events | **PARTLY DONE — remainder accepted as a disclosed limitation (A-33); evidence backlog** | 8 of 12 sampled; factors: 3 splits/bonuses and 3 rights equal the registry factors (not VERIFIED: no official document on file, A-25); TATASTEEL 2018-01-31 MISSING_EVENT_MISMATCH; RELIANCE 2023-07-20 suspected mismatch (NSE bhavcopy open 2580.00 corroborates the press discovered price; official document still required); 4 not sampled | U-01, U-02a–c, U-03 (backlog) |
| V-04 | Official NSE trading-holiday list | **OPEN (U-06)**; calendar accepted as provisional (A-30) | 9 listed special sessions (7 earlier + 2 by A-32), all marked unverified | user supplies the official list |
| V-05 | Python access to Yahoo from the user's Windows machine | **RESOLVED** (2026-12-19) | download `yahoo-yfinance-20261219T050833Z`: 11/11 ACCEPTED, first attempt | — |
| V-10 | Windows clean install from the lock file and test run | **RESOLVED** (2026-12-19) | `scripts\phase1_run.ps1`: lock installed; 83 tests, 0 failures, 2 skipped | — |
| V-06 | Hard-stop behaviour on Windows | OPEN (scheduled) | Linux-only evidence | Phase 4 |
| V-07 | Repository folder | **RESOLVED** (17:19 IST) | Repository at `%USERPROFILE%\projects\budget-aware-model-adaptation`; verified 2026-12-18 17:19 IST by the user and re-checked read-only by Claude: branch `phase-0-design`, HEAD `611a2f6`, clean working tree, up to date with `origin/phase-0-design`, `git fsck --full` passed (190 objects). `origin` = the backup bundle in OneDrive `Desktop\Major\backups` (backups only); `main` is kept as `origin/main`. History of earlier checks: 17:05 IST, `C:\projects` was not present; 17:10 IST, a clone was found under `OneDrive\Desktop` (raised C-01) and then moved out by the user | — |
| V-08 | Full-text review of CARA (2024) and Dasari (2026) for the gap claim | OPEN | assessed from abstracts | before Phase 7 paper |
| V-09 | Historical NIFTY 50 membership of the 10 stocks | OPEN (documented limitation) | not verified | optional |

## 5B. User actions — continuing evidence backlog (restated 2026-12-19 19:06 IST). After the Phase 1 sign-off (A-33) the open items are research backlog, **not** Phase 1 sign-off conditions; nothing below has been obtained unless marked CLOSED; their absence is disclosed as a limitation

| ID | Action | Why | Status |
|---|---|---|---|
| U-01 | **Eight NSE files:** bhavcopy (and index file) for ICICIBANK 2017-06-20 + 2017-06-19, LT 2017-07-13 + 2017-07-12, RELIANCE 2017-09-07 + 2017-09-06, INFY 2018-09-04 + 2018-09-03 | the 4 unsampled share-basis events have no NSE return evidence | OPEN |
| U-02a | **Official RELIANCE 2020 rights-issue documentation** (NSE F&O adjustment circular) | A-25: VERIFIED needs the original NSE document on file | OPEN |
| U-02b | **Official BHARTIARTL 2021 rights-issue documentation** (NSE F&O adjustment circular) | A-25 | OPEN |
| U-02c | **Original NSE circular files for TATASTEEL 2018 (FAOP36811/FAOP36862) and BHARTIARTL 2019 (FAOP40799)** | cited from search snippets only; A-25 | OPEN |
| U-03 | **Official RELIANCE 2023 demerger discovered-price documentation** | A-27: stays MISSING_UNVERIFIED_EVENT until checked | OPEN |
| U-06 | **Official NSE holiday list** (2015–2026) | V-04; A-30 calendar provisional | OPEN |
| U-04 | Optional: NSE bhavcopy + `ind_close_all` for 2024-10-30 | removes the 11 legacy previous-session warnings; first NIFTY return check for 2024-10-31 | OPEN (optional) |
| U-05 | Laptop rebuild with the A-24–A-28 code | build of record | **CLOSED** 18:49–18:55 IST (build `…132239Z-3b809033`, since superseded by the U-07 build): commit `ecc8923`, Windows 11, Python 3.12.10, pytest 140 collected / 138 passed / 2 skipped / 0 failed; NSE report `20261219T132236Z`; build `build-20261219T132239Z-3b809033`; 587 earlier files unchanged |
| U-07 | Laptop rebuild with the A-32 calendar (commit `1d80ac8` or later): `scripts\phase1_nse_rebuild.ps1 -SkipValidate` | the P-36 calendar change requires a new build of record | **CLOSED** 19:17–19:27 IST: commit `08d5a3f`, pytest 141/139 passed/2 skipped/0 failed, build `build-20261219T135331Z-b39f2445`, 619 earlier files unchanged |

Earlier numbering (11:28 IST): U-02 covered U-02a–U-02c; U-01, U-03, U-04 unchanged.

## 5A. Conflicts (flagged to the user; resolved only by the user)

| ID | Conflict | Options | Status |
|---|---|---|---|
| C-01 | The repository was briefly under `OneDrive\Desktop`, contrary to A-03 | Option (a) chosen: moved outside OneDrive to `%USERPROFILE%\projects\budget-aware-model-adaptation`. The old OneDrive copy no longer exists (Desktop listing, 17:20 IST) | **RESOLVED** (17:19 IST). **A-03 retained and satisfied** |

## 6. Superseded

| ID | Superseded content | Replaced by |
|---|---|---|
| D-01 (Phase 0 proposal) | Candidate list with alternates; TITAN-or-NTPC choice (P-25) | A-10 (TITAN final) |
| D-02 (Phase 0 proposal) | Yahoo primary + NSE validation (proposal) | A-11 (approved, with no-hybrid rules) |
| D-03 (Phase 0 proposal) | Retrieve 2007-09-17; use 2008 onward | A-12 (2015-01-01 onward) |
| D-04 (Phase 0 proposal) | Use Yahoo `adjclose` directly | A-20 (explicit total return) |
| D-10 (Phase 0 proposal) | 2008–2014 / 2015–2018 / 2019→ | A-21 (2015 warm-up / 2015–2018 / 2019–2021 / 2022→) |
| B-02 (delegated) | Claude's delegated environment choice | A-13 + A-22 (user-approved) |
| D-06 numbers | K = 15 / 31 / 94 (2019→ test stream) | rule-based K ≈ 10 / 20 / 59 (pending) |
| B-09 (delegated) | NSE verdict on price level + NSE 'adjusted' previous close; Yahoo split ratio accepted as event evidence | A-24, A-25 |
| Registry schema v1 | `official_price_factor`, `verification` columns | Registry schema v2 (A-25) |
| EXPERIMENTAL_PROTOCOL v0 | Six policies (P3a ADWIN and P3b PH as separate baselines) | five core policies (A-18) + P-31 |

## 7. Prerequisites for starting Phase 1 (historical: all met; Phase 1 started 2026-12-19)

| # | Prerequisite | Status |
|---|---|---|
| 1 | D-04 adjustment methodology approved | ✅ A-20 |
| 2 | D-10 partitions approved | ✅ A-21 |
| 3 | B-02 environment approved (Python 3.12 + tooling) | ✅ A-13, A-22 |
| 4 | D-01 universe, D-02 sources, D-03 range approved | ✅ A-10–A-12 |
| 5 | Repository folder exists outside OneDrive with full history on `phase-0-design` | ✅ `%USERPROFILE%\projects\budget-aware-model-adaptation`, verified (V-07, C-01 resolved) |
| 6 | Separate Phase 1 instructions from the user | ✅ received 2026-12-19 09:26 IST |

All **decision** prerequisites are satisfied (P-18 is pending but non-blocking; see §4). Prerequisites 1–5 are satisfied. Only prerequisite 6 (separate Phase 1 instructions) remains. V-01 (NSE
validation run) is **not** a start prerequisite. It gates the sign-off of Phase 1's data-quality checks, including
the use of any share-basis event-day return (A-20).

## 8. Phase 1 sign-off conditions — **SIGNED OFF 2026-12-19 19:29 IST (A-33)**

The open evidence items are accepted as disclosed limitations; they stay in the backlog (§5B).


| # | Condition | Status |
|---|---|---|
| 1 | Windows clean install and test run (V-10) | ✅ 2026-12-19 |
| 2 | Real Yahoo download of 10 stocks + NIFTY ACCEPTED (V-05) | ✅ 2026-12-19 |
| 3 | Real build, reports and diagnostics reviewed | ✅ PHASE_1_REAL_DATA_REVIEW.md (findings → P-35–P-37) |
| 4 | NSE sample validation supplied and applied (V-01–V-03); share-basis events verified or kept missing | ✅ priority-A applied on Windows (report `20261219T132236Z`); all 12 events kept missing; missing official documents and priority-B files accepted as disclosed limitations (A-33), backlog U-01–U-03 |
| 4a | Official NSE holiday list (V-04) | accepted as a disclosed limitation (A-30, A-33); U-06 open in the backlog |
| 5 | Tolerances frozen (P-33), calendar (P-34, P-36), NIFTY gaps (P-35) | ✅ A-29–A-32; A-32 build of record ✅ `build-20261219T135331Z-b39f2445` |
| 6 | User approval of Phase 1 | ✅ A-33, 2026-12-19 19:29 IST |

