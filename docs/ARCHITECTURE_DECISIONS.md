# Architecture Decision Records

Format: Context → Decision → Consequences. Status ∈ {Accepted (user-approved), Decided (delegated to Claude by
the user, reversible), Proposed (awaiting approval), Superseded}.

---

## ADR-001: Active Git repository outside OneDrive
* **Status:** Accepted (user, 2026-12-18)
* **Context:** OneDrive sync conflicts with Git's lock and object files. In this environment, deletion inside the
  OneDrive folder is also blocked by default, which leaves stale `.git/*.lock` files.
* **Decision:** working tree outside OneDrive, at `%USERPROFILE%\projects\budget-aware-model-adaptation\` (verified 2026-12-18; the plan was `C:\projects\…`). OneDrive `Desktop\Major` keeps the
  original specification and optional backup snapshots only.
* **Consequences:** the folder must be created with the user's folder-access approval. Backups go to OneDrive as
  `git bundle` files.

## ADR-002: Phase 0 feasibility code isolated
* **Status:** Accepted (user, 2026-12-18)
* **Decision:** all Phase 0 scripts, logs and measurements live in `phase0_feasibility/`. Nothing under `src/`
  imports them. Their results are labelled *pilot*.
* **Consequences:** Phase 1+ code re-implements what it needs under tests. Pilot numbers are never cited as results.

## ADR-003: End-of-day forecast origin
* **Status:** Accepted (user, 2026-12-18)
* **Decision:** forecasts are issued after the official session-t close of all stocks and NIFTY 50.
  Same-session close, high, low and volume (stocks) and the same-session NIFTY close are usable features.
* **Consequences:** information set \(\mathcal{F}_t\) as in RESEARCH_FORMULATION §3.3. Leakage tests assert that no
  session-(t+1) value is used.

## ADR-004: Budget-manager interface in Phase 3, enforcement in Phase 4
* **Status:** Accepted (user, 2026-12-18)
* **Context:** baselines (Phase 3) must "respect the budget-manager interface", but full enforcement is Phase 4.
* **Decision:** Phase 3 introduces the `BudgetManager` protocol (BUDGET_MANAGER_DESIGN §10) and a
  `PermissiveBudgetManager` (unlimited caps, same timing and logging). Phase 4 implements `EnforcingBudgetManager`
  (caps, admission, worker hard stop). Baselines are written against the protocol from the start. The interface is
  **not** postponed to Phase 4.
* **Consequences:** Phase 3 baseline results under the permissive manager are explicitly "uncapped". Capped
  comparisons start after Phase 4. Policy code does not change between phases.
* **Note (2026-12-25, M3d; the decision above is unchanged):** the protocol and `PermissiveBudgetManager` are implemented
  (`012c0fc`). The interface has the approved additions of A-87 (BUDGET_MANAGER_DESIGN §10). The runner, not the policy,
  calls the manager (A-88).
* **Note (2026-12-27, M3e; the decision above is unchanged):** P1 and P2 go through the interface for every candidate fit
  (`e41a6b3`, A-90). `est_cost_s` may be `None` (A-91). The permissive manager is still the only one: nothing is capped.

## ADR-005: Python 3.12, venv + pip, committed lock file
* **Status:** **Accepted** (user): Python 3.12 (A-13); venv + pip + `pyproject.toml` + fully pinned Windows lock
  file committed in Phase 1 (A-22).
* **Evidence:** Windows wheels exist for all core dependencies on 3.11–3.13 (dependency_checks).
* **Decision:** CPython 3.12 x64; `pyproject.toml` with lower bounds; exact lock generated in Phase 1 on the user's
  Windows machine.
* **Consequences:** the user may need to install Python 3.12 (not yet checked on the native Windows side).

## ADR-006: Repository root and layout
* **Status:** Decided (delegated). Reversible.
* **Decision:** repository root is `budget-aware-model-adaptation/`, with the layout in SOFTWARE_ARCHITECTURE §8
  (refines spec §10.3; adds `phase0_feasibility/` and `docs/proposal`, `docs/archive`).

## ADR-007: Calendar and alignment conventions
* **Status:** Decided (delegated) for the conventions. The specific cleaning rules R1–R7 are Proposed.
* **Decision:** one regular-session calendar \(\mathcal{T}\) for all assets (special sessions excluded). A
  per-asset validity set \(\mathcal{T}_i\). Returns only across consecutive sessions in \(\mathcal{T}\). No
  forward-fill. NIFTY aligned by session date (same exchange, same close time). Missing-NIFTY origins excluded for
  all policies.

## ADR-008: Per-stream budgets with normalised time caps
* **Status:** Per-stream budgets **Accepted** (user, 2026-12-20; D-05, A-43). The time caps and their values stay Proposed (D-06, Phase 4).
* **Note 2027-01-01:** the time caps are **Accepted** (D-06, A-106), with exact stream lengths and optional custom budgets.
* **Decision:** each run has its own K and B. \(B = m \cdot K \cdot \tau_{\text{ref}}\). τ_ref is calibrated once
  per (stream, family, environment) and shared by all policies.
* **Consequences:** portable experimental meaning across machines. Absolute seconds still recorded.

## ADR-009: Hard stop via persistent spawn worker
* **Status:** Proposed (D-07). Linux-verified; **Windows verification required in Phase 4.**
* **Note 2027-01-01:** **Accepted** (D-07, A-107, A-108, A-111), under the condition that the Windows gate M4b passes. Changed against the
  decision below: a stopped fit is charged its observed time, not the remaining budget; the worker is restarted only for another
  admitted candidate. No Windows Job Object is used.
  The gate passed on 2027-01-01 (A-114).
* **Decision:** admission control (λ = 1.25 × max of last 5 charged times) plus a deadline on a persistent worker
  process; terminate on overrun, charge the remaining budget, restart the worker (overhead not charged).
* **Alternatives:** admission-only (unbounded overshoot); staged `warm_start` (changes the training procedure);
  one process per fit (≈ 0.7 s start-up per attempt).

## ADR-010: Charged-time definition
* **Status:** Proposed
* **Note 2027-01-01:** superseded in one point by A-87 and A-108: candidate evaluation is measured and **not** charged. Charged time is
  `Pipeline.fit` of a candidate only. In this form **Accepted**.
* **Decision:** charged = `Pipeline.fit` + candidate-evaluation time, measured inside the worker with
  `perf_counter`. Feature computation, IPC, restarts and monitoring are recorded but not charged.

## ADR-011: Data source strategy
* **Status:** **Accepted** (user, A-11)
* **Decision:** Yahoo Finance daily bars are primary, retrieved by a script on the user's Windows machine. Official
  NSE files are used for independent validation of samples and flagged dates. Records from the two sources are never
  silently merged: NSE values *label* Yahoo records as verified or unverified and never replace them. Raw data are
  never committed.

## ADR-012: Output formats and write-once runs
* **Status:** **Accepted** (user; formats A-47, 2026-12-20; variant `zstd3` A-98 and run storage A-99, 2026-12-28; not implemented)
* **Note 2027-01-01:** implemented in M3h (`31f1177`) and M3i (`05bfcd8`), accepted in Phase 3.
* **Decision:** Parquet for per-step tables, JSON for manifests and metrics, CSV/JSON exports for every report
  table. `results/<run_id>/` is write-once.
* **Details (2026-12-28):** files and schemas in DATA_SCHEMA §9.13. Measured times are kept apart in `timings.parquet`. No CSV fallback.

## ADR-014: Research engine first; dashboard as a supporting, read-only viewer
* **Status:** Accepted (user, 2026-12-18; A-07)
* **Context:** the main contribution is the BAAP-v1 algorithm and its evaluation. The dashboard exists to make
  results understandable in the university evaluation.
* **Decision:** Phases 1–6 build and validate a research engine that runs, tests and reports with no dashboard
  installed. Phase 7 adds a local Streamlit dashboard that reads engine outputs (spec §10.4) and computes nothing
  research-relevant.
* **Refinement (A-16):** the dashboard's loader reuses the engine's tested data structures and output schemas but
  exposes no mutable access to persisted results (copies or read-only views only).
* **Consequences:** the engine owns aggregate tables, event logs and static figures (`reporting` module). Streamlit
  is an optional extra. Phase 6 verifies the engine in an environment without Streamlit. Phase 7 includes a
  dashboard-vs-engine consistency test.

## ADR-015: No API, database, authentication or cloud
* **Status:** Accepted (user, 2026-12-18; A-07)
* **Decision:** no REST/HTTP API, no database server, no authentication, no cloud deployment, no commercial-product
  features. Results are files: Parquet and JSON per run, CSV aggregates, and `results/index.csv` as the run
  registry. The CLI and config files are the experiment-management layer.
* **Consequences:** simpler reproducibility and handover. Concurrent writers are avoided by write-once run
  directories and an index updated by the runner at the end of each run.

## ADR-016: Dashboard does not configure or launch experiments
* **Status:** **Accepted** (user, A-15): launch via command line only; the dashboard never launches, retrains or
  executes configurations
* **Context:** spec v1.1 Phase 7 listed "experiment selection/configuration". The v1.2 clarification says the
  dashboard reads outputs.
* **Decision (proposed):** the dashboard selects and filters existing runs only. Experiments are configured and
  launched with the engine CLI.
* **Consequences:** no long-running compute inside Streamlit; demonstration uses pre-computed runs.

## ADR-017: Lightweight dashboard stack
* **Status:** **Accepted** (user, A-17)
* **Decision (proposed):** Streamlit with its built-in charts, plus Matplotlib figures produced by the engine.
  Plotly only if a required view cannot be built otherwise.
* **Consequences:** fewer dependencies; `pyproject.toml` `dashboard` extra lists `streamlit` only.

## ADR-018: Standalone NSE validation tool
* **Status:** **Accepted** (user, A-14)
* **Decision:** `tools/nse_validation/nse_validate.py` uses the Python standard library only, so it runs on Windows
  with no setup. It never modifies raw files (write-once), logs every download attempt (URL, status, SHA-256) and
  writes reports per run. It is independent of the research engine and not imported by it.
* **Consequences:** the Phase 1 pipeline consumes its *reports* (verified/unverified labels), not its code.

## ADR-019: Drift-detector baseline instantiation
* **Status:** **Accepted** (user, A-23)
* **Decision:** strategy 4 is one baseline whose detector (ADWIN or Page–Hinkley, raw absolute residuals)
  is chosen on validation from a combined 18-configuration grid; ADWIN wins ties. This keeps the approved
  five-strategy core (A-18).
* **Note (2026-12-27, M3f design; the decision above is unchanged):** M3f implements one policy that supports both detector
  configurations and selects neither (A-23, A-50, A-96). An alarm stays pending until a new model version is deployed (A-93).
  ADWIN is used as an empirical heuristic on raw absolute errors, without a claim to its formal guarantees (A-95).
  Implemented and accepted in M3f (`8fe8b73`, 2026-12-27); no detector is selected.

## ADR-013: Canonical documentation names
* **Status:** Proposed (I-7)
* **Decision:** `ADAPTATION_POLICY_DESIGN.md` and `EXPERIMENTAL_PROTOCOL.md` are canonical. `ALGORITHM.md` and
  `EXPERIMENT_PROTOCOL.md` (named in spec §14) are kept as pointer files until the spec is amended.
