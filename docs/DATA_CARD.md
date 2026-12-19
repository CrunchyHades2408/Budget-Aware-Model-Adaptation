# Data Card (Phase 1 draft; final figures below)

**Final Phase 1 figures (A-33, 2026-12-19):** build of record `build-20261219T135331Z-b39f2445` — 2,944 regular
sessions (2015-01-01 → 2026-12-18); 29,440 stock returns (270 VERIFIED on sampled NSE dates, 29,126 UNVERIFIED,
32 MISSING_DATA, 12 corporate-action days excluded); 2,944 NIFTY returns (13 VERIFIED, 2,919 UNVERIFIED,
12 MISSING_DATA); 27,587 usable forecast origins. Accepted limitations: `docs/PHASE_1_DECISION_AND_ACCEPTANCE_REPORT.md` §7.

**Historical draft status:** the table below was drafted before the real build; coverage and defect values in it
come from the Phase 0 probe and are superseded by the figures above and by `docs/DATA_QUALITY_REPORT.md` §4.

| Field | Draft content |
|---|---|
| Purpose | Next-trading-day log-return forecasting under budgeted adaptation (research only; not investment advice) |
| Universe (APPROVED, A-10) | ICICIBANK, INFY, RELIANCE, MARUTI, SUNPHARMA, HINDUNILVR, BHARTIARTL, TATASTEEL, LT, TITAN; benchmark NIFTY 50 (^NSEI) |
| Source (APPROVED, A-11) | Yahoo Finance daily bars (unofficial endpoint; personal-use terms; not redistributed) as primary; official NSE files for sample validation; no hybrid records; verified vs unverified labels |
| Study window (APPROVED, A-12) | 2015-01-01 → latest complete and verified session (snapshot end 2026-12-17); ≈ 2,950 regular sessions |
| Frequency | Daily, NSE regular sessions |
| Fields | Date, open, high, low, close (split-adjusted), adjusted close (split + dividend), volume (stocks); dividend and split events |
| Coverage (probe) | 2007-09-17 → 2026-12-17; 4,754 rows per series; 4,738 after removing 10 weekend rows (7 empty, 3 special sessions with data) and 6 holiday fillers; ≈ 19 weekday Muhurat sessions still to be removed with the NSE holiday list (≈ 4,719 regular sessions) |
| Known defects (probe) | 2025-03-18 missing for 19/20 stocks; isolated stale rows (MARUTI ×4, M&M ×1); 31 NIFTY nulls; NIFTY volume unusable; ITC demerger unadjusted (ITC excluded) |
| Target | \(y_{i,t}=\ln((C^{s}_{i,t+1}+D_{i,t+1})/C^{s}_{i,t})\), explicit total return (D-04 **approved**, A-20). Per-return status VERIFIED / UNVERIFIED / MISSING_*; unverifiable share-basis event days missing (FORECASTING_MODEL_DESIGN §2A.7) |
| Partitions | warm-up (first 30 sessions of 2015) / 2015–2018 initial training / 2019–2021 validation / 2022 → latest verified final test (D-10 **approved**, A-21) |
| Transformations | Cleaning rules R1–R7; scale-invariant features only |
| Licensing | Raw data not committed; reproducible download script and manifest (URLs, timestamps, hashes) instead |
| Biases | Survivorship and selection bias (current large caps); historical index membership unverified |
| Synthetic data | Generated (SYNTHETIC_DRIFT_DESIGN.md); seeds and configs recorded; no licensing restriction |
| Pipeline (Phase 1) | `bama-data build` → `<data_dir>/processed/<build>/` (DATA_SCHEMA.md); one status per return (VERIFIED / UNVERIFIED / MISSING_*); evaluation mask `origin_ok` shared by all strategies |
| Corporate actions | 12 known share-basis events in 2015+ (CORPORATE_ACTION_AUDIT.md §2), all unverified until NSE files are supplied |
