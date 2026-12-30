# Forecasting Model Design (Phase 0, Workstream F: decisions D-10, D-11)

**Status:** Phase 0 design, since approved in its main parts: model families (spec §5.1), features (A-48), hyperparameter defaults and
training window (A-44), partitions (A-21), total returns (A-20), reference forecasts (A-45). Sections still marked
**[PROPOSED]** have no separate approval.
**Notation:** RESEARCH_FORMULATION.md §3.

---

## 1. Feature set [**APPROVED and frozen** as `core18_v1`, A-48, 2026-12-20]

Every feature for asset \(i\) at origin \(t\) uses only \(\mathcal{F}_t\) (sessions ≤ t) and obeys the
scale-invariance rule (RESEARCH_FORMULATION §3.3). All windows are backward-looking and **include** session t,
whose close is known at the origin.

| # | Name | Definition (on valid consecutive sessions) | Window | Available at origin t? |
|---|---|---|---|---|
| 1 | `r_lag1` | \(r_{i,t}\) | 1 | Yes (session-t close known) |
| 2 | `r_lag2` | \(r_{i,t-1}\) | 1 | Yes |
| 3 | `r_lag5` | \(r_{i,t-4}\) | 1 | Yes |
| 4 | `r_lag10` | \(r_{i,t-9}\) | 1 | Yes |
| 5–7 | `r_mean{5,10,20}` | mean of \(r_{i,t-w+1..t}\) | 5, 10, 20 | Yes |
| 8–10 | `r_std{5,10,20}` | sample sd of \(r_{i,t-w+1..t}\) | 5, 10, 20 | Yes |
| 11 | `ma20_gap` | \(\ln P_{i,t} - \frac{1}{20}\sum_{k=0}^{19}\ln P_{i,t-k}\) (log price vs 20-session mean of log price; ratio form) | 20 | Yes |
| 12 | `logvol_dev20` | \(\ln V_{i,t} - \text{mean}(\ln V_{i,t-19..t})\) | 20 | Yes |
| 13 | `dlogvol` | \(\ln V_{i,t} - \ln V_{i,t-1}\) | 2 | Yes |
| 14 | `hl_range` | \(\ln(H_{i,t}/L_{i,t})\) (same-session range) | 1 | Yes (session-t high/low known at close) |
| 15 | `mkt_r_lag1` | \(r_{m,t}\) (same-day NIFTY return) | 1 | **Yes, by the approved end-of-day assumption** |
| 16 | `mkt_r_lag2` | \(r_{m,t-1}\) | 1 | Yes |
| 17 | `mkt_std20` | sd of \(r_{m,t-19..t}\) | 20 | Yes |
| 18 | `beta_proxy20` | mean of \(r_{i,s}\,r_{m,s}\), s = t−19..t | 20 | Yes |

Rules:
* Return-based features use the **same return series as the target**: the explicit total return of §2A (D-04,
  approved). `ma20_gap` is computed from cumulative returns inside its 20-session window, not from a price level, so
  it stays scale-invariant.
* A feature is NaN if any input session in its window is missing for that asset (or for NIFTY). **Rows with any NaN
  feature or an undefined target are excluded** from training and from the forecast set. Exclusion is decided once,
  in the data layer, so **every policy and model sees the same forecast origins** (EXPERIMENTAL_PROTOCOL §3).
  **Clarified by A-51 (2026-12-20):** the *forecast* set is decided from the features alone: a forecast is made at
  every origin whose 18 features are available. An undefined target does not suppress the forecast; the label is
  released as `unavailable` and the origin is excluded from training, error windows and metrics for every policy.
* No calendar features (day of week, month). They are not in the spec's candidate list and would add multiple-testing
  risk. They can be added later only with approval.
* Volume uses Yahoo's split-adjusted volume, and only through differences of logs within the window, so later
  split adjustments cancel.
* The 18-feature design was used for the Phase 0 timing pilot (pilot_fit_time.py `make_design`, synthetic values).

## 2. Preprocessing and normalisation [PROPOSED]

* A scikit-learn `Pipeline([("scale", StandardScaler()), ("model", estimator)])` for **every** model family, so
  the scaler is refitted on exactly the training window at each (re)training. Scaling does not change tree models'
  predictions, but it keeps one code path and one timing definition (BUDGET_MANAGER_DESIGN §2).
* No imputation (rows with NaN are excluded, §1). No target transformation, and no winsorisation of targets
  (DATASET_FEASIBILITY R7).
* Optional, **not proposed by default:** clipping *features* at training-window quantiles. Only if Phase 3
  diagnostics show instability, and only with approval.

## 2A. Price adjustment, return definition and timestamps (D-04) [**APPROVED** 2026-12-18 17:02 IST, A-20]

D-04 was approved as recommended: explicit total return from split/bonus-adjusted closes and explicit cash
dividends; event-by-event corporate-action validation; unverifiable event-day returns marked missing; Yahoo Adj
Close as a cross-check only. Close and Adj Close are **not** treated as equivalent anywhere in this project.
Unadjusted prices are **never** substituted into the research dataset; they appear only in validation reports.
The exact procedure is in §2A.7.

### 2A.1 Price return vs total return

| Concept | Definition (session t−1 → t) | What it measures |
|---|---|---|
| **Price return** | \(r^{P}_t=\ln\big(C^{s}_t/C^{s}_{t-1}\big)\) | change in share price only. Falls on every ex-dividend date by roughly the dividend yield, although the holder lost nothing |
| **Total return** | \(r^{TR}_t=\ln\big((C^{s}_t+d^{s}_t)/C^{s}_{t-1}\big)\) | price change **plus** the cash dividend going ex on day t: the holder's actual return |

Here \(C^{s}_t\) is the close **adjusted for splits and bonus issues only** (Yahoo `close`; verified in Phase 0 on
TATASTEEL's 10:1 split, where 95.94 → 100.35 shows no ~90% jump). \(d^{s}_t\) is the cash dividend per share with
ex-date t, on the same split-adjusted share basis. On days without a dividend, \(r^{TR}_t=r^{P}_t\).

### 2A.2 Yahoo `close` vs `adjclose`

* `close` = split/bonus-adjusted close. Used for \(C^{s}\).
* `adjclose` = additionally dividend-adjusted, backward, by a multiplicative factor. Phase 0 saw adjclose < close
  before ex-dates (e.g. HDFCBANK 2023-07-13: 820.55 vs 785.70). Under the usual multiplicative method its
  day-to-day ratio is \(C^{s}_t/(C^{s}_{t-1}-d^{s}_t)\). That is close to, but **not identical** to, the total
  return above. With \(a=d^{s}_t/C^{s}_{t-1}\), the gap is about \(a\,|r^{P}_t|+a^{2}\). For a 1% dividend on a
  ±3% day that is roughly 4×10⁻⁴.
* Adj Close *levels* also change every time a new dividend is paid after retrieval. Two downloads on different
  dates therefore disagree on old levels, which harms reproducibility.

### 2A.3 Recommended methodology ("explicit total return")

1. **Target:** \(y_{i,t}=r^{TR}_{i,t+1}=\ln\big((C^{s}_{i,t+1}+d^{s}_{i,t+1})/C^{s}_{i,t}\big)\), computed by the
   pipeline from Yahoo `close` and Yahoo's dividend events. Yahoo `adjclose` is retrieved and stored, and used
   **only** as a cross-check: the pipeline reports \(\ln(AC_t/AC_{t-1})-r^{TR}_t\) on every date, which should be
   ≈ 0 except for that second-order dividend term.
2. **Splits and bonuses** (in 2015+: INFY 2015-06-15 and 2018-09-04, ICICIBANK 2017-06-20, LT 2017-07-13,
   RELIANCE 2017-09-07 and 2024-10-28, TATASTEEL 2022-07-28): rely on Yahoo's split adjustment of `close`, but
   **verify each one**. The implied factor exp(Yahoo return − NSE raw return) must equal the official ratio
   (`tools/nse_validation`, column `implied_event_factor`). Each verified event is marked *verified*; each
   unverified event is marked *unverified* (D-02, rule 5).
3. **Cash dividends** (regular and special): included through \(d^{s}_t\). A sample of Yahoo dividend amounts is
   cross-checked against NSE corporate-action records.
4. **Rights issues** (BHARTIARTL 2021; TATASTEEL 2018, both with partly-paid shares): the economic return on the
   ex-rights date depends on the value of the rights entitlement. If the ex-date return implied by Yahoo can be
   verified against the official adjustment (the factor computed from the official NSE terms, with the
   original document on file; A-25. NSE's previous-close field is *not* adjusted on ex-dates), it is kept and
   marked *verified*. **Otherwise that single ex-date return is set to missing** for the
   target and every feature that uses it. The exclusion applies to all policies identically, with a logged reason.
   Partly-paid series are never used; only the fully paid `EQ` series.
5. **Demergers** (RELIANCE → Jio Financial, ex-date 2023-07-20, with a special pre-open price-discovery session):
   same rule. Phase 0 saw no jump in Yahoo's RELIANCE series around 2023-07-20, which suggests an adjustment, but
   the factor is **unverified**. ITC (excluded from the universe) shows the failure mode: its 2025-01-06 ITC Hotels
   demerger appears as an unadjusted −4.6% price drop. If the RELIANCE factor cannot be verified, the 2023-07-20
   return is missing.
6. **No hybrid records:** an unverifiable Yahoo value is marked missing or unverified. It is **never** replaced by
   an NSE value inside the research dataset (D-02, rule 3). NSE data serve only to *label* Yahoo records.
7. **NIFTY 50 feature:** price index (Yahoo `close`; the index has no dividends in this series). Its returns are
   price returns. This asymmetry (stock targets are total returns, the market feature is a price return) is
   documented. It is acceptable because NIFTY is an input, not a target.

### 2A.4 Comparing Yahoo and NSE fairly

| Compare | How | Why |
|---|---|---|
| Price levels | Yahoo `close` × product of Yahoo split ratios **after** the date ("raw-equivalent") vs NSE official close (`ClsPric` / `CLOSE`); NSE last-traded price reported too | Yahoo backward-adjusts history; NSE files show the price on the share basis traded that day. NSE's official close and last traded price can differ, so the report shows which one Yahoo matches |
| Returns | close-to-close log returns on identical previous sessions | Invariant to backward scaling. On event days the ratio of the two returns reveals the adjustment factor |
| Volumes | Yahoo volume ÷ split factor vs NSE total traded quantity, 2% tolerance | Yahoo volumes are split-adjusted |
| Dates | regular sessions only; weekends and special sessions flagged | Yahoo includes special sessions (Phase 0 §6.2) |
| Never compare | Adj Close levels | They depend on the retrieval date |

### 2A.5 Leakage and timestamps

* Backward adjustment multiplies every price before a later event by the same constant. **Ratios** of prices that
  lie on the same side of the event are unchanged. Every feature is ratio-based (§1, scale-invariance rule), so
  later splits and dividends cannot leak into features at origin t.
* **Point-in-time test (Phase 1, mandatory):** for random origins s, recompute all features using only prices and
  corporate actions known up to s (as-of adjustment). Assert they equal the features computed from the full
  adjusted history.
* Dividends enter only through the **realised** return of the ex-date session. A dividend announced before t but
  going ex after t never appears in \(x_{i,t}\). The target's dividend term \(d^{s}_{t+1}\) belongs to the target
  itself, not to the features.
* Volume features use log-volume differences within the window, so later split adjustments of volume cancel.
* The forecast origin stays end-of-day (A-05). An ex-date's opening adjustment happens before session t+1 trades and
  is not visible at origin t; it only affects \(y_{i,t}\).

### 2A.6 Effect on the target

* Total and price returns differ **only on ex-dividend dates**, by about the dividend yield of that payment. For
  these large caps that is typically a fraction of a percent, larger for special dividends. Exact counts are
  computed in Phase 1 from the event list.
* Total returns remove artificial negative spikes on ex-dates that no feature could predict. This reduces target
  noise slightly and matches the economic meaning of a return.
* Missing event-day returns (§2A.7 step 5) remove a handful of observations. **Correction (Phase 1,
  2026-12-19):** Phase 0 said at most 10 share-basis event dates (7 splits/bonuses, 2 rights issues, 1 demerger).
  Phase 1 found two more rights issues (BHARTIARTL 2019-04-23, RELIANCE 2020-05-13), so **12** events are known
  (CORPORATE_ACTION_AUDIT.md §2). The list may still grow when NSE corporate-action exports are supplied. If none
  can be verified, about 12 stock-days (plus the origins whose windows contain them) are excluded, identically for
  every policy. The rule itself is unchanged.
* Advantages: transparent, reproducible (no dependence on adjclose levels), identical formula for any source,
  economically meaningful. Limitations: depends on the completeness of Yahoo's dividend events (sample-validated
  only); rights and demerger dates may be lost.

### 2A.7 Exact formula and adjustment procedure (approved methodology, implemented in Phase 1)

**Symbols** (stock i, regular session t from the B-03 calendar, \(t^-\) = the previous regular session):
\(C^{s}_{i,t}\) = Yahoo `close` (split/bonus-adjusted), \(D_{i,t}\) = sum of Yahoo cash-dividend amounts with ex-date
t (0 if none), \(AC_{i,t}\) = Yahoo `adjclose`.

**Return (target and features use the same series):**
\[
r^{TR}_{i,t}=\ln\!\left(\frac{C^{s}_{i,t}+D_{i,t}}{C^{s}_{i,t^-}}\right),\qquad
y_{i,t}=r^{TR}_{i,t+1}\ \text{(target at origin }t\text{)} .
\]
\(r^{TR}_{i,t}\) is defined only if both t and \(t^-\) are valid sessions for i (rules R1–R5) and the return status
below is not MISSING.

**Steps (per stock, in calendar order):**

| Step | Action | Output |
|---|---|---|
| 1 | Load raw Yahoo bars and split/dividend events exactly as downloaded (never edited) | raw store + manifest |
| 2 | Apply calendar and cleaning rules R1–R5 (DATASET_FEASIBILITY §6) | valid-session mask |
| 3 | Classify each session t: `ordinary`; `cash_dividend` (D>0, no share-basis change); `share_basis_event` (split, bonus, rights, demerger, other capital change: from Yahoo split events **and** the NSE corporate-action list obtained in Phase 1) | event class |
| 4 | Dividend basis check: confirm on sample dates that Yahoo dividend amounts are on the same split-adjusted basis as \(C^{s}\) (a dividend paid before a later split, checked against NSE corporate actions). If not confirmed, scale is corrected only by the documented Yahoo split factors and the result is labelled `unverified` | basis note |
| 5 | Compute \(r^{TR}_{i,t}\) and assign **one** status per (i, t) | status column |
| 6 | Cross-check against Adj Close: \(\delta_{i,t}=\ln(AC_{i,t}/AC_{i,t^-})-r^{TR}_{i,t}\). Expected ≈ 0 on non-dividend days (up to price rounding) and of order \(a(|r|+a)\), with \(a=D/C^{s}_{t^-}\), on dividend days. Violations are logged as `ADJCLOSE_INCONSISTENT` and investigated. **Adj Close never replaces** \(r^{TR}\) | cross-check log |
| 7 | Propagate missingness: a MISSING return makes the target of the previous origin and every feature whose window contains it NaN. Those origins are excluded for **every** policy, model, delay and budget (EXPERIMENTAL_PROTOCOL §3) | evaluation mask |
| 8 | Record counts by status and reason in the data card and manifest | DATA_CARD |

**Status rules (step 5):**

| Session class | Status if NSE evidence confirms it | Status without NSE evidence | Status if evidence contradicts it |
|---|---|---|---|
| `ordinary` | `VERIFIED` (close and return match) | `UNVERIFIED` (usable, labelled) | `MISSING_SOURCE_MISMATCH` |
| `cash_dividend` | `VERIFIED` (amount and return match) | `UNVERIFIED` if the step-6 cross-check passes; otherwise `MISSING_DIVIDEND_INCONSISTENT` | `MISSING_SOURCE_MISMATCH` |
| `share_basis_event` | `VERIFIED` (implied factor equals the official ratio within tolerance) | **`MISSING_UNVERIFIED_EVENT`** (unverifiable event-day returns are missing, per D-04) | `MISSING_EVENT_MISMATCH` |
| defect sessions (R4/R5) | — | `MISSING_DATA` | — |

Consequence: every share-basis event return used in the study is NSE-verified. All other returns carry an explicit
`VERIFIED` / `UNVERIFIED` label, so no record is silently assumed verified (D-02, rule 5). For the seven split/bonus
dates in 2015+ to be usable, the NSE validation must run with priorities **A and B** (the default), and the rights
ex-dates must be added to `sample_dates.csv`.

**Tolerances** (fixed in the Phase 1 config before any test-period use): price match 0.05% relative; factor match
\(|\ln(\text{implied}/\text{official})|\le 10^{-3}\); Adj Close cross-check \(|\delta|\le 10^{-4}\) on non-dividend
days (Yahoo prices are rounded to about 2 decimals, which alone gives gaps up to ≈ 5×10⁻⁵ for low-priced stocks) and
\(\le 1.5\,a\,(|r^{TR}_t|+a)+10^{-4}\) with \(a=D/C^{s}_{t^-}\) on dividend days. These values are provisional:
Phase 1 checks them on the validation sample before freezing them, and reports any change.

**Implementation (Phase 1, `src/budget_adaptation/data/`):** the steps map to `load.py` (1), `calendar.py` and
`clean.py` (2), `corporate_actions.py` (3), `returns.py` (4–6) and `features/core.py` (7); `pipeline.py` records
the counts (8). How NSE evidence confirms a record is set out in DECISION_LOG A-24/A-25 (B-09 superseded, 2026-12-19): on
ordinary days the daily return decides (implied factor exp(r_Yahoo − r_NSE,raw) within 10⁻³ of 1; NSE raw return
from the files for t and the previous research session, else NSE's previous-close field, which is the raw,
**unadjusted** previous close, never across a removed calendar row); price-level and volume differences are
diagnostics. On event days Yahoo's applied factor exp(r_NSE,raw − r_Yahoo) must equal the official factor from
`configs/corporate_actions.csv`, and VERIFIED additionally needs the original NSE document on file. Dividend days
are VERIFIED only if the dividend amount matches an NSE corporate-action record (tolerance 0.005 INR); otherwise
they stay UNVERIFIED. The step-4 dividend-basis check is done through the step-6 cross-check plus, when supplied,
NSE corporate-action amounts.

**Alternatives considered:** (B) price return from `close`: simplest and consistent with the NIFTY price index, but
produces ex-dividend drops that are artefacts of the payout. (C) Yahoo `adjclose` ratios: convenient, but the
construction is undocumented, levels depend on retrieval date, and the formula cannot be applied to NSE data in the
same way. Either could be reported as a robustness check if approved.

## 3. Model configurations (D-11) [**APPROVED** as the Phase 3 configuration, A-44, 2026-12-20; tuning-grid runner and frozen selection in Phase 5 (A-44 amendment, 2026-12-28); one random seed per run reused for every refit]

| Family | Estimator (scikit-learn) | Initial defaults | Notes |
|---|---|---|---|
| Linear Regression | `LinearRegression()` | fit_intercept=True | No randomness |
| Ridge | `Ridge(alpha=1.0)` | alpha tuned on validation from {0.1, 1, 10, 100} | No randomness |
| Random Forest | `RandomForestRegressor` | n_estimators=300, max_depth=None, min_samples_leaf=20, max_features=0.33, bootstrap=True, n_jobs=1, random_state=seed | Large leaves for noisy targets; single thread for reproducible timing |
| Gradient Boosting | `GradientBoostingRegressor` | n_estimators=200, learning_rate=0.05, max_depth=3, subsample=0.8, min_samples_leaf=20, random_state=seed | Shallow trees; stochastic subsampling seeded |

* Each family is **one fixed configuration per experiment run**. Hyperparameters are frozen before the test stream
  and are **not** re-tuned at retraining (re-tuning would mix model selection into adaptation cost, and would need
  validation data from the test period).
* Tuning budget (validation only): Ridge alpha grid (4 values); RF `min_samples_leaf` ∈ {10, 20, 50}; GB
  `n_estimators` ∈ {100, 200} × `max_depth` ∈ {2, 3}. These grids are kept small on purpose (spec §7.3).
* `n_jobs=1` and thread pools pinned to 1 (`OMP_NUM_THREADS` etc.), so wall-clock fit times are comparable across
  runs (BUDGET_MANAGER_DESIGN §2).

Measured pilot fit times for these defaults (synthetic design matrix, 18 features) are in
`phase0_feasibility/d06_fit_time/fit_time_table.md`. At W=750: linear/ridge ≈ 1–2 ms; RF ≈ 334 ms (cloud) /
729 ms (laptop VM); GB ≈ 363 ms / 795 ms. These are **pilot measurements**, not results.

## 4. Same model across strategies (fairness) [PROPOSED, consistent with spec §5.2]

* An *adaptation-policy comparison* holds fixed: model family and hyperparameters, features, data stream, initial
  training window, forecast origins, feedback delay D, seed, budget profile, and training-window rule. **Only the
  policy differs.**
* A *model-family comparison* is reported separately (e.g. all four families under no-retraining, and under one
  fixed policy).
* Consequence: the full design is policy × model family × asset/stream × D × budget profile. Tables always condition
  on model family.

## 5. Chronological partitions (D-10) [**APPROVED** 2026-12-18 17:02 IST, A-21]

The approved historical range is 2015-01-01 → latest complete and verified session (A-12; Phase 0 snapshot end
2026-12-17). The Phase 0 partitions (2008–2014 / 2015–2018 / 2019→) are **superseded**. Session counts are
approximate (≈ 247 per year) and become exact in Phase 1. The final test period is reserved from all
hyperparameter and policy selection.

| Partition | Dates (inclusive) | ≈ Sessions | Use |
|---|---|---|---|
| Feature warm-up | first 30 regular sessions of 2015 (→ about mid-Feb 2015) | 30 | Rolling windows fill up. No forecasts, no training rows. No data before 2015-01-01 is used (A-12) |
| Initial-training pool | end of warm-up → 2018-12-31 | ≈ 960 | Source of the initial model for the validation stage (last W = 750 labelled origins) |
| **Validation stream** | 2019-01-01 → 2021-12-31 | ≈ 745 | Model hyperparameters, policy and baseline parameters, detector choice (P-31). Contains the 2020 COVID shock |
| **Final holdout test stream** | 2022-01-01 → last complete verified session | ≈ 1,230 (to 2026-12-17) | Final evaluation only. Touched once per frozen configuration |

**Walk-forward (prequential) methodology.** Within each stage, every policy starts from the **same** initial
model. At each origin it forecasts first, then sees only labels revealed by then (\(t+1+D\le s\)), then decides,
and retrains only on revealed labels (last W labelled origins). There is no shuffling and no random split.
Retrained models take effect from the next origin.

**Two stages (tuning separated from evaluation):**
1. **Validation stage.** Initial model = fit on the last 750 labelled origins before 2019-01-01. Stream through
   2019–2021 for every candidate setting. Choose hyperparameters (under no retraining) and then policy and baseline
   parameters (moderate budget, D = 0), using the pre-registered criterion (EXPERIMENTAL_PROTOCOL §6). Write the
   frozen config.
2. **Test stage.** Initial model = fit on the last 750 labelled origins before 2022-01-01 (validation-period
   labels, allowed because they precede the test stream). Stream once through 2022→end with the frozen
   configuration.

**Same periods for every stock and strategy.** One session calendar (B-03) and one set of boundary dates for all
10 stocks and NIFTY. The evaluation set is the per-stock list of origins with all features and the target defined,
computed once in the data layer. All policies, model families, delays and budgets for that stock use exactly that
set (EXPERIMENTAL_PROTOCOL §3). Cross-stock tables use the same calendar period. A stock-specific missing
origin (e.g. a rights ex-date) is excluded for that stock only, identically for every strategy.

**Delay at the boundaries.** At the first origin of each stage, only labels with \(t+1+D\le s\) are in the initial
training set. For D = 20 the initial window therefore ends 21 sessions before the stage start. This is the same for
every policy.

**Validation-stage clarifications (2026-12-24).**
* *Initial fit (A-79):* s is the first session of the stage (real 984 = 2019-01-01; synthetic 990), also when the first
  forecast comes later (real: session 1005 = 2019-01-30, because of a missing NIFTY session). Only `initial_pool`
  origins enter. The last initial-pool origin is included for D = 0 only.
* *Withheld label (A-80):* the last validation origin (real: 2021-12-31) is forecast, but its target lies in the
  final-test period. Its label is never loaded, trained on or scored in the validation stage, so the validation
  evaluation set has one origin fewer per stream than the set of origins with a defined target.

**Why these boundaries (trade-offs):**
* The test stream needs enough length for budgets to bind and for 2–5 regime episodes. About 5 years (≈ 1,230
  origins) gives K ≈ 10 / 20 / 59 under the budget-anchoring rule (BUDGET_MANAGER_DESIGN §4.1).
* The validation stream includes a real large shock (2020), so thresholds are tuned on data containing
  drift-like behaviour. Risk: thresholds tuned on an extreme episode may be conservative in calmer test years. This
  is reported, not corrected on test data.
* The initial pool (≈ 960) must hold W = 750 plus room for D = 20 at the stage boundary. It does, which is why the
  validation stream cannot start earlier than 2019.
* Alternative considered: validation 2019–2020 and test 2021→ (≈ 1,480 test origins, shorter validation). Not
  recommended: a 2-year validation window gives too few policy decisions to tune 18 configurations reliably.

Synthetic streams mirror these lengths by index (warm-up 30, initial pool 960, validation 745, test 1,230;
SYNTHETIC_DRIFT_DESIGN §4). Validation seeds and test seeds are disjoint.

## 6. Training-window rule for every fit [**APPROVED** W = 750 labelled origins, A-44; sensitivities stay Phase 5 items]

* **Default:** sliding window of the **most recent W = 750 labelled origins** in \(\mathcal{L}_s\) (≈ 3 years).
  This applies to the initial fit and to every retrain, for every policy.
* Sensitivity (Phase 5): W ∈ {500, expanding}. **W = 1,000 is no longer feasible:** the 2015 start leaves only
  ≈ 960 labelled origins before the validation stream. Expanding windows make fit time grow over the stream, which
  interacts with the time budget. That interaction is useful to report, but it is not the default. (D-11, pending.)
* Rationale: a fixed W gives roughly constant fit cost (budget calibration stays valid) and follows the bias–variance
  trade-off of estimation windows under breaks (Pesaran & Timmermann 2007).

## 7. Walk-forward / prequential evaluation

Test-then-train at each origin (spec §6.2): forecast → log → reveal labels whose time has come → update monitors →
policy decision → possible fit (only on \(\mathcal{L}_s\)) → deploy from the next origin. No shuffling. No k-fold
cross-validation anywhere (Bergmeir & Benítez 2012; Cerqueira et al. 2020 discuss time-series estimation).

## 8. Reference forecasts (evaluation only) [**APPROVED**, A-45, 2026-12-20; never used by any policy]

Two trivial forecasts are recorded on the same origins as reference points. They **do not** change the confirmed
model set:
* **Zero forecast** \(\hat y = 0\) (random-walk log price).
* **Training-window mean**, frozen at each deployment.

Reason: with weak daily return predictability, readers need to see whether any model beats a zero forecast.
Without that reference, the RMSE values cannot be interpreted.

*Timing (2026-12-24, A-85):* both stay required and unchanged. They are added in M3g (formerly "M4", A-97) with prediction schema version 2;
version 1 (DATA_SCHEMA §9.10) does not contain them.

*Exact definition (2026-12-28, A-99, A-100):* the mean is `math.fsum(y) / n` over the training rows of the deployed model, fixed at its
fit; it is first used with that model's first forecast. Columns: DATA_SCHEMA §9.13.1. Evaluation: EXPERIMENTAL_PROTOCOL §3.1.

*Implemented and accepted (M3g, 2026-12-29, `e52a206`):* `models/forecaster.py` `FittedModel.train_mean`; noted by `experiments/runner.py`
right after each model forecast. The mean belongs to the deployed model of its own run, so it differs between policies after their first
update and between delays. Report: PHASE_3_M3G_ACCEPTANCE_REPORT.

## 9. Model-selection safeguards

* No choice may use test-period data, including feature choices, W and thresholds (spec §6.2–6.3).
* Any change after the first test run is logged as a protocol deviation, and the earlier run is kept (immutable
  results).
