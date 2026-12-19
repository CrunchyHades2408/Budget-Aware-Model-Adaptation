# Phase 0 Completion Report: Research Design, Feasibility and Architecture

**Project:** Budget-Aware Model Adaptation for (Financial) Time-Series Forecasting
**Phase:** 0, **COMPLETED as a research-design and feasibility milestone** (user, 2026-12-18). **Phase 1 has not
been started.**
**Date:** 2026-12-18 (revised the same day after the scope clarification and the final decisions; see §N)
**Specification:** PROJECT_SPECIFICATION.md v1.3 (v1.0–v1.2 archived)

> **Reading note.** Sections A–L are the original report. Later sections are authoritative where they differ:
> §N records the final Phase 0 decisions (16:42 IST) and §O the approvals of D-04, D-10, B-02b and P-31 (17:02 IST),
> the final decision register and the Phase 1 prerequisite check.

---

## A. Executive summary

Phase 0 turned the specification and the zeroth-review proposal into an evidence-backed, implementation-ready
design, and ran the three approved feasibility checks.

**Established:**
* A formal problem statement: information set, end-of-day forecast origin, delay model \(\text{reveal}(t)=t+1+D\),
  drift taxonomy, dual budget constraints. Six pre-registrable hypotheses.
* A transparent custom policy, **BAAP-v1**: volatility-normalised skill signal, Page–Hinkley alarm on standardised
  residuals, cost-aware evidence threshold, out-of-sample candidate acceptance test, 11 reason codes. Includes
  pseudocode, a flowchart, defaults, a tuning grid and 7 ablations.
* A budget manager design with a precise charged-time definition, normalised strict/moderate/relaxed profiles,
  admission control and a **process-level hard stop that worked on two Linux environments** (overshoot 5–13 ms).
* A full experimental protocol: matched policies (originally 6 rows; now the five-strategy core, §N), metrics, tiers, pre-registered tuning, statistics and a run
  schema.
* A software architecture with module boundaries, diagrams, environment choice (Python 3.12) and a repository
  layout.

**Discovered:**
1. **Free daily data is reachable but not clean.** Yahoo Finance returned 19 years of NIFTY 50 and all 20 candidate
   stocks through the user's browser. The probe also found a market-wide missing session (2025-03-18), stale rows,
   NIFTY gaps, special sessions disguised as ordinary rows, and an **unadjusted demerger (ITC)**. NSE official data
   could **not** be reached from any environment available to Claude.
2. **Close prior work exists.** Cost-aware retraining (Žliobaitė et al. 2015; CARA 2024; Regol et al., ICML 2025) and
   a 2026 preprint studying retraining policies under budgets (Dasari). The contribution must be stated narrowly.
3. **One proposal citation could not be found** ("Read et al. 2012"). A verified replacement is proposed.
4. **Daily return predictability is weak** (lag-1 autocorrelation −0.04 to +0.08 across candidates). Policy
   differences on real data may be small. Synthetic experiments must carry the mechanistic evidence (H6, P-15).
5. **Tree models dominate compute** (RF/GB ≈ 0.33–0.80 s per fit at W = 750 versus ≈ 1–2 ms for linear models), so
   time budgets are informative mainly for RF/GB.

## B. Research feasibility

| Aspect | Feasible? | Limitations |
|---|---|---|
| Real data | **Yes** (Yahoo, verified) | Unofficial source, personal-use terms; defects require validation against NSE, which is unverified |
| Synthetic data | Yes (design complete; build in Phase 2) | Stylised; signal strength intentionally above real markets |
| Delayed feedback | Yes (design complete) | Delays beyond D = 0 are a controlled manipulation for daily returns, not an inherent property |
| Hard budgets | Yes on Linux (measured) | **Windows untested**; for linear models the time cap effectively becomes a count cap |
| Compute for full experiments | Yes with sizing | T1 synthetic tree runs estimated at 45–90 single-core hours. Grid to be sized after Phase 3 (P-24) |
| Research contribution | Yes, narrowly stated | Close prior work; full texts of C2/C4 must be read before the paper |

## C. Dataset findings

**Proposed universe (D-01):** ICICIBANK (banking), INFY (IT), RELIANCE (energy), MARUTI (autos), SUNPHARMA
(pharma), HINDUNILVR (FMCG), BHARTIARTL (telecom), TATASTEEL (metals), LT (capital goods), TITAN (consumer
discretionary; alternative NTPC); benchmark ^NSEI. ITC excluded (unadjusted demerger).

| Item | Finding |
|---|---|
| Common coverage | 2007-09-17 → 2026-12-17: 4,754 rows per series, identical dates, no duplicates |
| Regular sessions | 4,738 after removing 10 weekend rows and 6 holiday fillers; about 19 weekday Muhurat sessions still to be removed with the NSE holiday list |
| Defects per proposed stock | 1 (2025-03-18), MARUTI 5; NIFTY 31 nulls; NIFTY volume unusable |
| Adjustment | `close` split-adjusted (verified on the TATASTEEL 10:1 split); `adjclose` also dividend-adjusted; demergers inconsistent (ITC unadjusted; RELIANCE/JFS unverified) |
| Licensing | Yahoo data is for personal use and is not redistributed. NSE data has its own usage policy, and its site restricts research-data access to accredited academic institutions |
| Recommended window | Retrieve 2007-09-17 → last complete session; partitions 2008–14 / 2015–18 / 2019→ |
| Survivorship | Current large caps; historical NIFTY membership unverified; external-validity caveat |

**Unresolved restrictions:** NSE validation (blocked); Python access to Yahoo on the user's Windows machine
(untested); verification of the RELIANCE/JFS, BHARTIARTL and TATASTEEL rights-issue adjustments.

## D. Algorithm design (BAAP-v1, ADAPTATION_POLICY_DESIGN.md)

Ordered gates at each origin s:
1. feedback (\(n^{\text{new}}\ge 40\));
2. cooldown (20 sessions since the last attempt);
3. evidence: relative-MAE skill ratio \(\rho\) versus reference, deterioration \(\Delta=\rho/\rho^{\text{ref}}-1\);
   trigger if \(\Delta\ge\tau_s\), or if PH alarms and \(\Delta\ge0.5\,\tau_s\), with cost-aware
   \(\tau_s=\tau_0+\kappa\,\min(1,\max(1/U^{\text{rem}},\hat c/T^{\text{rem}}))\);
4. budget admission (count, then estimated time);
5. candidate fit under a hard deadline;
6. acceptance (candidate MAE ≤ (1 − δ_acc) × current MAE on the last 40 revealed labels, out-of-sample for both).

Outcomes: WAIT (no request), RETRAIN (deployed), REJECT (requested but blocked, failed, timed out or not better).
Known selection bias in trigger/acceptance overlap is documented, with mitigations and an ablation.

## E. Architecture

Repository `%USERPROFILE%\projects\budget-aware-model-adaptation\` (outside OneDrive; path final per §O.6). Python 3.12 + venv + pip. Package
`budget_adaptation` with modules data, features, synthetic, streams, feedback, models, drift, policies, budget,
evaluation, experiments, persistence, utils; Streamlit dashboard reads outputs only. Diagrams and structure:
SOFTWARE_ARCHITECTURE.md §4–5, §8. ADR-001…013.

**Repository creation status:** see §K.

## F. Experiments: feasibility results (**pilot measurements, not research results**)

**D-01/D-03:** see C. Evidence: `phase0_feasibility/d01_d03_data/`.

**D-06: fit time,** median (p90) ms, `Pipeline(StandardScaler, model).fit`, 18 features, single thread. Synthetic
design matrix with the real shape. Linear/ridge: 30 repetitions per cell; RF: 12; GB: 15; 2 warm-up fits each.

| Model | W=250 cloud / laptop | W=750 cloud / laptop | W=2500 cloud / laptop |
|---|---|---|---|
| Linear | 0.9 (1.0) / 1.2 (1.5) | 1.0 (1.1) / 1.6 (2.0) | 1.8 (1.9) / 3.0 (3.3) |
| Ridge | 0.9 (1.0) / 1.2 (1.4) | 0.9 (1.0) / 1.5 (2.1) | 1.6 (1.8) / 2.7 (3.1) |
| Random Forest (300 trees) | 146 (153) / 310 (335) | 334 (346) / 729 (738) | 1,668 (2,014) / 3,179 (3,279) |
| Gradient Boosting (200) | 126 (129) / 271 (299) | 363 (376) / 795 (1,091) | 1,309 (1,346) / 2,613 (2,643) |

Environments: cloud = Xeon 2.3 GHz, Python 3.13.18, sklearn 1.9.1. Laptop = Linux VM on the user's Ryzen 5 4600H,
Python 3.10.12, sklearn 1.7.2. Variability: max/median ≤ 1.30 for trees except laptop GB (≤ 1.60); linear/ridge up
to 1.83 (sub-millisecond absolute).

**D-07: hard stop:** 3/3 over-long fits stopped at 0.25/0.5/1.0 s deadlines; overshoot 5.3–6.6 ms (cloud) and
10.5–13.0 ms (laptop VM); worker restart 0.66–0.78 s; IPC 0.18–0.61 ms per job.

**Measurement limitations:** synthetic values (not real NSE data); neither environment is the final native Windows
setup; the laptop run was split into four foreground calls (same script, verified by checksum); no other load
control beyond single-threading.

## G. Research contribution

**Proposed statement:** an open, reproducible framework and empirical study of budget-constrained model adaptation
under delayed feedback for daily equity-return forecasting. It compares a transparent cost-aware
retrain/wait/reject policy with standard baselines under hard update-count and wall-clock retraining budgets, on a
sector-diversified NSE universe and on controlled synthetic drift.

**Unproven:** any accuracy or efficiency advantage of BAAP-v1; whether results transfer beyond the 10 stocks; whether
the gap holds after full-text review of the closest work.

## H. Pending decisions (full detail in DECISION_LOG.md)

*(Superseded by §N.)* Original list, before the final decisions: D-01, D-02, D-03, D-04, D-10, P-23 and B-02. Of
these, D-01, D-02, D-03, P-23 and the Python-version part of B-02 are now approved. D-04, D-10 and B-02b remain.

**Needed before Phase 2–4 (can be approved now):** D-05 budget scope, D-06 profiles, D-07 hard stop, D-08 delays,
D-09 BAAP-v1 parameters, D-11 hyperparameters, P-13 hypotheses, P-14 reference forecasts, P-16 NIFTY as 11th
stream, P-18 no calendar features, P-26 synthetic signal strength.

**Documentation and reporting:** D-12 title, P-17 citation replacement, P-19 doc names, P-20 Parquet, P-21
contribution wording, P-22 phase mapping, P-15 paper framing, P-24 experiment sizing.

## I. Acceptance checklist (Phase 0 brief §6)

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Proposal reviewed and reconciled | ✅ Complete | ZEROTH_REVIEW_RECONCILIATION.md |
| 2 | Research questions and contribution documented | ✅ Complete | RESEARCH_FORMULATION §1–2, §4 |
| 3 | Research gap investigated | ✅ Complete (with stated limits: C2/C4 assessed from abstracts) | LITERATURE_REVIEW §4–5 |
| 4 | Stock universe proposed with sector diversity and evidence | ✅ Complete; **approved (A-10)** | DATASET_FEASIBILITY §8 |
| 5 | Data-source availability and limitations investigated | ⚠️ **Yahoo: verified. NSE: BLOCKED** (network). Validation procedure prepared and self-tested on synthetic files (A-14); real validation awaits the user's run (V-01) | NETWORK_LOG.md; DATASET_FEASIBILITY §2, §10; tools/nse_validation |
| 6 | Return target and feature-availability rules formalised | ✅ Complete | RESEARCH_FORMULATION §3.2–3.3; FORECASTING_MODEL_DESIGN §1 |
| 7 | Synthetic drift scenarios specified | ✅ Complete | SYNTHETIC_DRIFT_DESIGN |
| 8 | Forecasting model architecture established | ✅ Complete (proposed) | FORECASTING_MODEL_DESIGN |
| 9 | All five adaptation strategies formally specified | ✅ Complete; the six-row discrepancy is resolved to five core strategies (A-18, P-31 pending) | EXPERIMENTAL_PROTOCOL §1 |
| 10 | Custom policy: mathematical formulation and pseudocode | ✅ Complete | ADAPTATION_POLICY_DESIGN §3–6 |
| 11 | Budget enforcement requirements specified | ✅ Complete (Windows verification scheduled for Phase 4) | BUDGET_MANAGER_DESIGN |
| 12 | Delayed-feedback mechanics formalised | ✅ Complete | RESEARCH_FORMULATION §3.4; EXPERIMENTAL_PROTOCOL §2 |
| 13 | Experimental evaluation protocol established | ✅ Complete (grid sizing deferred, P-24) | EXPERIMENTAL_PROTOCOL |
| 14 | D-01, D-03, D-06 attempted, evidence documented | ✅ Complete (NSE part of D-01 blocked, documented) | phase0_feasibility/ |
| 15 | Repository architecture and module boundaries designed | ✅ Complete | SOFTWARE_ARCHITECTURE |
| 16 | Phase sequencing decisions documented | ✅ Complete | ADR-004; spec v1.1 §13 |
| 17 | Documentation checked for consistency | ✅ Complete: automated cross-reference check plus manual review; one issue found and fixed (special sessions → rule R2 and counts revised) | §J below |
| 18 | Outstanding decisions and blockers presented | ✅ Complete | §H; DECISION_LOG; PHASE_STATUS |

**Tests:** no research-engine code exists, so there are no unit tests yet. That is correct for Phase 0. The test
strategy is in TESTING.md. Feasibility verifications are listed in TESTING §3.

## J. Consistency check performed

* Every referenced `*.md` document exists. Shared parameters agree across documents: W = 750; D ∈ {0,1,5,20};
  K = 15/31/94; m = 0.8/1.0/1.25; partitions; BAAP defaults; stock list.
* Spec v1.1 diff against v1.0 contains only the approved and delegated items plus cross-references.
* An issue found during the check and fixed: weekend and weekday special sessions with real data (Muhurat, budget
  day) had been counted as regular sessions. Rule R2 and all coverage counts were revised, and the evidence was
  added as probe step 6.

## K. Repository status and generated artefacts

* All deliverables were written in Claude's workspace, then delivered to your computer as described in the chat
  message accompanying this report.
* Generated artefacts: docs/*.md (19 files), docs/proposal/ZEROTH_REVIEW_PROPOSAL.pdf,
  docs/archive/PROJECT_SPECIFICATION_v1.0.md, PROJECT_SPECIFICATION.md (v1.1), README.md, .gitignore,
  pyproject.toml, phase0_feasibility/** (scripts, JSON/CSV results, logs, checks).

## L. Recommendation

*(Superseded by §N.6.)* **Phase 0 is ready for your review.** I recommend approving Phase 1 **conditionally**, once
you have approved D-01, D-02, D-03, D-04, D-10 and B-02, and chosen a path for P-23 (NSE validation). Reason: the real-data pipeline can be
built and tested against Yahoo now, but its quality rules R3–R5 and the corporate-action checks cannot be signed
off without an official reference. That validation should be a gated task inside Phase 1, not something assumed.

**STOP.** Waiting for your explicit approval and separate Phase 1 instructions.

---

## Addendum: scope clarification (2026-12-18, after this report)

You clarified the scope (DECISION_LOG A-07–A-09), and PROJECT_SPECIFICATION.md was updated to **v1.2**:
* The research engine (Phases 1–6) is the primary deliverable. It must run, be tested and be validated without the
  dashboard.
* The Streamlit dashboard is a lightweight, local, read-only viewer of engine outputs, built in Phase 7 only.
* There is no API, database, authentication, cloud deployment or commercial-product work.
* The main contribution is BAAP-v1 and its experimental evaluation.

All Phase 0 findings and the BAAP-v1 design above are unchanged. New items (since **approved** as A-15–A-17 and A-19; see §N): P-27 (the dashboard does not
launch experiments), P-28 (lightweight chart stack), P-29 (engine-side output contract) and P-30 (confirmation that
the register decisions remain pending although Phase 0 is completed).

---

## M. What B-02 is (clarification)

The final-decisions document described B-02 as "budget-related". **It is not.** DECISION_LOG.md §B (Phase 0
version) defines it exactly as:

> **B-02 | Python 3.12 (x64), venv + pip, lock file committed in Phase 1 | dependency_checks/windows_wheel_check.md | Reversible**

It is the **Python environment** decision, which you delegated to me ("settle the repository root, Python version
and data alignment conventions"). That is why it has a **B-** (delegated) prefix rather than **D-**. The budget
decisions are **D-05** (scope), **D-06** (profiles) and **D-07** (hard stop). They are needed for Phase 3/4, not for
Phase 1.

| Part | Content | Options | Impact | Status |
|---|---|---|---|---|
| B-02a | Python version | 3.11 / **3.12** / 3.13. All core packages have Windows wheels for each (Phase 0 check) | Language features; wheel availability; reproducibility of timing | **APPROVED** (A-13, your message item 5) |
| B-02b | Environment tooling | (i) **venv + pip + `pyproject.toml` + committed fully pinned lock file** (recommended); (ii) conda environment file; (iii) `uv` with its lock file | Reproducibility: the lock file pins every transitive version, so a second machine gets identical packages and comparable fit times. Option (i) needs no extra tool on Windows | **PENDING** your confirmation |

Recommendation: confirm option (i). The lock file `requirements/lock-py312-win_amd64.txt` is generated with
`pip freeze` after a clean install in Phase 1 and committed, and every run records package versions in its manifest.

## N. Final decisions and revised status (2026-12-18, 16:42 IST)

### N.1 Approved (DECISION_LOG §2)
A-10 universe (TITAN final; NIFTY 50 separate benchmark) · A-11 Yahoo primary + official NSE validation, no hybrid
records · A-12 2015-01-01 → latest complete and verified session · A-13 Python 3.12 · A-14 NSE validation
procedure (prepared; user runs it) · A-15 dashboard never launches, retrains or executes · A-16 read-only Python
loader, no network · A-17 Streamlit built-ins plus engine figures, Plotly only if needed · A-18 five-strategy core
· A-19 separate statuses.

### N.2 New recommendations (pending)
* **D-04:** explicit total return \(\ln((C^s_{t+1}+d^s_{t+1})/C^s_t)\) from Yahoo split-adjusted close plus explicit
  dividends. Every split, bonus, rights and demerger event is validated against NSE. An unverifiable event-day
  return is marked missing (never replaced by NSE values). Adj Close is used only as a cross-check
  (FORECASTING_MODEL_DESIGN §2A).
* **D-10:** warm-up = first 30 sessions of 2015; initial pool → 2018-12-31 (≈ 960); validation 2019–2021 (≈ 745);
  final holdout test 2022-01-01 → end (≈ 1,230); prequential walk-forward; tuning on validation only
  (FORECASTING_MODEL_DESIGN §5).
* **P-31 (the "sixth policy"):** the sixth row was a second drift-detector variant (Page–Hinkley next to ADWIN), not
  a separate strategy. Recommendation: one detector baseline with the detector selected on validation
  (EXPERIMENTAL_PROTOCOL §1).
* Knock-on effects (all pending with their parent decisions): K ≈ 10 / 20 / 59; W = 1,000 sensitivity dropped;
  synthetic segment lengths mirror the new partitions; run counts and compute estimate reduced.

### N.3 Blocked or open verification (DECISION_LOG §5)
V-01 NSE validation (user run) · V-02 NIFTY gap confirmation · V-03 corporate-action checks · V-04 NSE holiday list ·
V-05 Yahoo from Windows Python · V-06 Windows hard stop (Phase 4) · V-07 repository folder · V-08 full-text
literature check · V-09 historical index membership.

### N.4 Revised acceptance status
Acceptance criteria 1–18 are unchanged in substance. Criterion 5 remains partly blocked (NSE), now with a ready
procedure. Criteria 4 and 9 are updated as in §I. Phase 0 is **complete as a milestone**. Pending decisions are
tracked separately (A-19).

### N.5 New artefacts
`tools/nse_validation/` (README, sample_dates.csv, nse_validate.py; self-test 9/9 on synthetic files);
FORECASTING_MODEL_DESIGN §2A and revised §5; DATASET_FEASIBILITY §5A, §9, §10; DECISION_LOG restructure;
spec v1.3; ADR-018, ADR-019.

### N.6 Readiness for Phase 1
**Not yet.** Phase 1 can start once (1) D-04 and D-10 are approved, (2) B-02b is confirmed, (3) the repository folder
exists (approve folder access, or clone the bundle), and (4) you send separate Phase 1 instructions. The NSE
validation run can happen in parallel. It gates the *sign-off* of Phase 1's data-quality checks, not its start.

## O. Approvals of D-04, D-10, B-02b, P-31 and final Phase 0 register (2026-12-18, 17:02 IST)

### O.1 Newly approved
* **A-20 (D-04):** explicit total return \(y_{i,t}=\ln((C^{s}_{i,t+1}+D_{i,t+1})/C^{s}_{i,t})\). Each return carries a
  status (VERIFIED / UNVERIFIED / MISSING_*). Share-basis event days are usable only when the NSE validation confirms
  them, otherwise missing. Adj Close is a cross-check only. Unadjusted prices are never substituted. Exact procedure:
  FORECASTING_MODEL_DESIGN §2A.7, which also corrects the cross-check tolerance: the Adj Close vs total-return gap
  is ≈ a|r| + a² with a = dividend/price, and Yahoo price rounding needs a 1e-4 floor.
* **A-21 (D-10):** first 30 sessions of 2015 warm-up / 2015–2018 initial training / 2019–2021 validation / 2022 →
  latest verified final test. Prequential walk-forward. Final test reserved from all selection.
* **A-22 (B-02b):** Python 3.12, venv + pip, `pyproject.toml`, fully pinned Windows Python 3.12 lock file committed
  in Phase 1.
* **A-23 (P-31):** five-strategy core; one drift-detector baseline (ADWIN vs Page–Hinkley selected on validation;
  ADWIN breaks ties); no sixth strategy.

### O.2 Final Phase 0 decision register (summary; full text in DECISION_LOG.md)

| Category | Items |
|---|---|
| Phase completion | Phase 0 **COMPLETED** (milestone). Phases 1–7 not started |
| Approved (A-01 … A-23) | process and scope (A-01–A-09); universe, sources, range (A-10–A-12); Python 3.12 + tooling (A-13, A-22); NSE procedure (A-14); dashboard boundaries (A-15–A-17); five-strategy core (A-18); status separation (A-19); total-return method (A-20); partitions (A-21); single detector baseline (A-23) |
| Delegated (reversible) | B-01 repository root; B-03 alignment conventions (B-02 is now fully user-approved) |
| Pending, later phases | D-05, D-06, D-07 (budgets, Phase 3/4); D-08 (delays, Phase 2); D-09 (BAAP-v1 parameters, Phase 4); D-11 (hyperparameters, Phase 3); D-12 (title, Phase 7); P-13–P-17, P-19–P-22, P-24, P-26; P-18 (pending, **non-blocking** for Phase 1) |
| Blocked or open verification | V-01 NSE validation (user run); V-02 NIFTY gaps; V-03 corporate actions; V-04 holiday list; V-05 Yahoo from Windows Python; V-06 Windows hard stop (Phase 4); **V-07 repository (user-reported, not verified)**; V-08 literature full texts; V-09 index membership |

### O.3 Phase 1 prerequisite check

| Prerequisite | Status |
|---|---|
| D-01–D-04, D-10 approved | ✅ |
| Python 3.12 + venv/pip/lock-file tooling approved | ✅ |
| Repository at `C:\projects\budget-aware-model-adaptation` on `phase-0-design` with clean tree | ⚠️ **Reported by the user; not verified.** At 17:05 IST the linked computer's `C:\projects` listing showed only `valentines-site`, and access to the path was refused as non-existent |
| Separate Phase 1 instructions | ⏳ awaiting |

To close V-07, run in PowerShell and share the output (or connect the folder in the Claude desktop app with
"+" → Add folder):

```powershell
git -C C:\projects\budget-aware-model-adaptation branch --show-current     # expect: phase-0-design
git -C C:\projects\budget-aware-model-adaptation status --porcelain        # expect: no output (clean tree)
git -C C:\projects\budget-aware-model-adaptation log --oneline -6          # expect the commit IDs listed in the chat
```

The clone you made from the earlier bundle predates this update. To bring it up to date (fast-forward only;
history preserved):

```powershell
cd C:\projects\budget-aware-model-adaptation
git pull --ff-only "%USERPROFILE%\OneDrive\Desktop\Major\backups\budget-aware-model-adaptation_phase0.bundle" phase-0-design
```

### O.4 Readiness
All **decision** prerequisites for Phase 1 are satisfied. The remaining start condition is factual: confirm the
repository (V-07), then send separate Phase 1 instructions. V-01 (the NSE validation run) is not a start condition.
It gates the Phase 1 data-quality sign-off and the use of any share-basis event-day return.

**STOP.** Phase 1 has not been started.

### O.5 Repository verification (17:10 IST)
Found at `%USERPROFILE%\OneDrive\Desktop\budget-aware-model-adaptation` and checked read-only:
* branch `phase-0-design`, clean working tree, intact history;
* 2 commits behind (fixed with `git pull --ff-only`).

V-07 is **verified**. The location conflicts with A-03 (repository outside OneDrive) and is logged as C-01 for
your decision. A-03 is unchanged.

### O.6 Repository relocated, V-07 and C-01 resolved (17:19 IST)
The repository was moved outside OneDrive to `%USERPROFILE%\projects\budget-aware-model-adaptation`. Verification: verified 2026-12-18 17:19 IST by the user and re-checked read-only by Claude: branch `phase-0-design`, HEAD `611a2f6`, clean working tree, up to date with `origin/phase-0-design`, `git fsck --full` passed (190 objects). `origin` = the backup bundle in OneDrive `Desktop\Major\backups` (backups only); `main` is kept as `origin/main`.
**V-07 RESOLVED; C-01 RESOLVED; A-03 retained and satisfied.** (The commands in §O.3 used the original
planned path and are now historical.)

All Phase 1 prerequisites are satisfied except the separate Phase 1 instructions. **STOP**: Phase 1 not started.

