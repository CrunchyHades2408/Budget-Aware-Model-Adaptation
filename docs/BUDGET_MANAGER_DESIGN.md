# Budget Manager Design (Phase 0, Workstream H: decisions D-05, D-06, D-07)

**Status:** Phase 0 design. Both constraints and the strict/moderate/relaxed profiles are **[CONFIRMED]**
requirements (spec §8). Definitions, numbers and mechanisms are **[PROPOSED]**. The interface is introduced in
Phase 3 and enforcement in Phase 4 (**[CONFIRMED]** sequencing, ADR-004). **Update 2026-12-25:** the interface of §10 is
amended and implemented with the permissive manager (M3d, A-87); enforcement and the open parts of D-06 and D-07 are not.
**Update 2026-12-27:** P1 and P2 use the interface (M3e, A-90); an unknown cost estimate is passed as `None` (A-91). There
is still no cost estimate, no limit and no enforcement; D-06 and D-07 stay **PENDING**.
**Update 2027-01-01:** D-06 and D-07 are **APPROVED** (A-106–A-108, A-111). **§11 is the authoritative rule for Phase 4.** Where §2–§10
say something else, §11 applies; their text is kept as the record.
**Evidence:** `phase0_feasibility/d06_fit_time/` and `phase0_feasibility/runtime_enforcement/`.

---

## 1. Responsibilities

1. Hold each stream's budget configuration and state.
2. **Admission control:** decide, before any candidate fit, whether it may start.
3. **Execute** candidate fits under a hard wall-clock deadline (process-level stop).
4. **Charge** measured time for every attempt (deployed, rejected, failed, timed out).
5. **Register deployments.** Refuse a deployment if the count cap is reached or the time budget is exceeded.
6. Write an append-only **audit log** and produce the **compliance report** (spec §8.5).

The budget manager makes **no** adaptation decisions. Policies ask it for things; it answers yes or no and
executes.

## 2. What counts as retraining time (definition) [PROPOSED]

> **Dated note, 2027-01-01 (text below unchanged):** only `Pipeline.fit` of a candidate is charged (A-87, A-108). Holdout
> evaluation and slicing are measured and **not** charged. See §11.1.

| Interval | Included in charged time \(C\)? | Recorded? |
|---|---|---|
| `Pipeline.fit` (scaler fit + estimator fit) on the training window | **Yes**: core charged interval | yes, per attempt |
| Candidate evaluation on the acceptance holdout (BAAP's `predict` on h rows, plus MAE) | **Yes**: part of producing the candidate decision | yes, separately as well |
| Slicing the training window from the stored feature matrix (inside the worker) | **Yes** (negligible) | inside the job timer |
| Feature computation for the stream | No: shared by every policy, computed once | yes (pipeline profiling) |
| IPC transfer to and from the worker | No: system overhead | yes, as end-to-end update overhead |
| Worker (re)start after a timeout | No: overhead | yes |
| Policy evaluation and drift-detector updates per origin | No: **monitoring overhead**, reported separately (spec §9.2) | yes, per origin |
| Initial model fit before the stream starts | No: common to every policy | yes (also gives the first cost estimate) |

Timer: `time.perf_counter()` inside the worker around the job body (fit + evaluation). The parent also records the
wall time from submission to result, which gives **end-to-end update overhead** = parent wall − charged time.

Execution environment for reproducible timing: one worker process per run, `n_jobs=1`, and
`OMP_NUM_THREADS = MKL_NUM_THREADS = OPENBLAS_NUM_THREADS = 1`. Every run records CPU model, OS, Python and package
versions (EXPERIMENTAL_PROTOCOL §8).

## 3. Budget scope (D-05) [**APPROVED** per-stream, A-43, 2026-12-20]

**Default: per-stream budgets.** One run = one (asset or synthetic stream) × model family × policy × D × profile ×
seed, with its **own** \(K\) and \(B\). Reasons: simple and unambiguous; runs can be executed independently and in
parallel; the comparison between policies on a given stream is paired exactly.

**Aggregate reporting:** for each (policy, family, D, profile), report across the 10 stocks: the sum and the mean ±
sd of deployed updates, attempts and charged seconds; the number of streams that exhausted each constraint; and
total blocked requests.

**Not default (optional extension):** one shared budget across all 10 stocks. This changes the research question
(allocating compute *across* assets) and is listed as a stretch goal.

## 4. Budget profiles (D-06) [PROPOSED; calibrated from Phase 0 pilot]

### 4.1 Count caps K: anchored to periodic schedules on the test stream

> **Dated note, 2027-01-01 (text below unchanged):** K uses the actual length of the stream that is run (A-106). The exact values are in
> §11.2; the numbers below are approximations of Phase 0.
Rule: \(K=\text{round}(L_{\text{test}}/P)\), i.e. the number of updates a periodic schedule with period P would
make on the test stream. With the approved 2015+ window and the approved D-10 partitions (A-21), the real test stream
(2022-01-01 → 2026-12-17) has ≈ 1,230 sessions (exact count in Phase 1):

| Profile | Reference schedule P | K (test stream, ≈) | K (validation stream ≈ 745, ≈) |
|---|---|---|---|
| strict | 126 sessions (≈ half-year) | **10** | 6 |
| moderate | 63 sessions (≈ quarter) | **20** | 12 |
| relaxed | 21 sessions (≈ month) | **59** | 35 |

(The Phase 0 values 15 / 31 / 94 assumed a 2019→ test stream and are superseded.)

### 4.2 Time caps B: normalised to the measured reference fit time
\[
B = m_{\text{profile}} \times K \times \tau_{\text{ref}}(\text{family}, W, \text{environment}),
\]
where \(\tau_{\text{ref}}\) is the **median of 7 calibration fits** of the model family at window W on that stream,
measured in the run environment **once per (stream, family, environment)** and stored. Every policy run on that
stream uses the **same** \(B\) (paired comparison).

| Profile | \(m\) | Meaning |
|---|---|---|
| strict | **0.8** | time binds *before* the count: only ≈ 8 fits' worth of time for 10 allowed deployments |
| moderate | **1.0** | time and count bind at about the same point |
| relaxed | **1.25** | count binds first; 25% time slack covers rejected candidates |

Why normalise instead of using absolute seconds: absolute fit times differ about 2× between the two machines
measured in Phase 0 (below), and will differ again on the user's native Windows Python. A budget stated as "m × K
reference fits" keeps the **same experimental meaning** across machines. Each run still records the absolute \(B\)
in seconds and \(\tau_{\text{ref}}\), and custom absolute values are allowed (spec §8.4).

> **Dated note, 2027-01-01:** the next formula is superseded. A validation run uses \(K=\text{round}(L_{\text{val}}/P)\) (A-106).

Validation-stream budgets scale with stream length: \(K_{\text{val}} = \text{round}(K \cdot L_{\text{val}}/L_{\text{test}})\)
(≈ 0.5 ×), with the same \(m\).

### 4.3 What the pilot implies (illustration only; **pilot measurements, not results**)
Median fit time at W = 750, 18 features, single thread (fit_time_table.md):

| Family | τ_ref cloud container (Xeon 2.3 GHz) | τ_ref laptop VM (Ryzen 5 4600H) | B strict / moderate / relaxed (laptop VM) |
|---|---|---|---|
| Linear | 1.0 ms | 1.6 ms | 0.013 s / 0.031 s / 0.12 s |
| Ridge | 0.9 ms | 1.5 ms | 0.012 s / 0.030 s / 0.11 s |
| Random Forest | 334 ms | 729 ms | 5.8 s / 14.6 s / 53.8 s |
| Gradient Boosting | 363 ms | 795 ms | 6.4 s / 15.9 s / 58.6 s |

Observations from the pilot:
* Fit time grows roughly linearly with W for the tree models (RF: 146 → 1,668 ms from W = 250 → 2,500 on the
  cloud container). This is why a fixed W keeps budgets meaningful.
* Spread: max/median ≤ 1.30 for tree models on both machines, except GB on the laptop VM (up to 1.60). Linear and
  ridge show max/median up to 1.83, but in absolute terms that is under 1 ms.
* **For linear and ridge models, the time constraint is effectively a count constraint.** At about 1–2 ms per fit,
  timer jitter and OS noise are a large share of each fit. Results on time-budget behaviour should be interpreted
  mainly for RF and GB. This limitation will be stated in the paper.
* The laptop VM measurements come from a Linux VM on the user's laptop (Python 3.10, sklearn 1.7.2). The cloud
  measurements used Python 3.13 and sklearn 1.9.1. Neither is the final Windows environment, so the final calibration
  happens in Phase 4/5 in the chosen environment.

## 5. Admission control and cost estimation (D-07, part 1) [PROPOSED]

Estimated charged cost of the next candidate on stream \(j\):
\[
\hat c = \lambda \cdot \max\big(\text{last } q \text{ charged attempt times on } j\big),\qquad \lambda = 1.25,\ q = 5,
\]
and before any attempt, \(\hat c = \lambda \cdot \max(\text{initial fit time}, \tau_{\text{ref}})\).

**Admission rule:** admit only if \(U^{\text{rem}} \ge 1\) and \(T^{\text{rem}} \ge \hat c\). Otherwise return a
*blocked* result with the binding constraint, which the policy logs as `R_BUDGET_COUNT_EXHAUSTED` or
`R_BUDGET_TIME_INSUFFICIENT`. All policies, including baselines, go through the same admission rule.

Rationale for using the max of recent fits times a safety factor: the pilot showed p90/median ≤ 1.37 and
max/median ≤ 1.60 for the tree models. A max-based estimate with a 25% margin should make deadline hits rare. Their
frequency is a reported metric, and \(\lambda\) is a sensitivity parameter.

## 6. Hard stop (D-07, part 2) [PROPOSED; mechanism tested in Phase 0]

> **Dated note, 2027-01-01 (text below unchanged):** superseded in three points by A-108 (§11.5): the deadline starts at the start
> of `Pipeline.fit`; a stopped fit is charged its observed time, so C can exceed B by a reported overrun; a worker is restarted only
> when another candidate has been admitted.

* Each run owns **one persistent worker process** (`multiprocessing`, start method **spawn**, the only one on
  Windows). It is started before the stream begins, so start-up cost is not charged.
* A fit job (training slice, holdout slice, pipeline spec, seed) is sent over a pipe. The parent waits with
  `conn.poll(deadline)`, where **deadline = \(T^{\text{rem}}\) at submission**.
* If the deadline passes, the parent **terminates** the worker. The attempt's charged time is set to exactly
  \(T^{\text{rem}}\), so the budget is exhausted. The measured kill overshoot (deadline → worker confirmed dead) is
  recorded separately as \(\epsilon_{\text{kill}}\). A new worker is started (overhead, not charged). The candidate is
  discarded and can never be deployed.
* If the job finishes, charged time = the worker-measured job time, which is ≤ the parent-measured time ≤ deadline.
  So **completed attempts can never push \(C\) above \(B\)**.
* Deployment registration re-checks \(N < K\) and \(C \le B\) and refuses otherwise. This should be unreachable and
  is kept as a defensive invariant with a unit test.

**Phase 0 evidence** (`runtime_enforcement/watchdog_probe.py`, RF with 3,000 trees against deadlines of 0.25, 0.5
and 1.0 s):

| Environment | Kill overshoot \(\epsilon_{\text{kill}}\) | Worker restart | IPC overhead per job (median) |
|---|---|---|---|
| Cloud container (Linux, Py 3.13) | 5.3 – 6.6 ms | 0.77 s | 0.18 ms |
| Laptop Linux VM (Py 3.10) | 10.5 – 13.0 ms | 0.66 – 0.67 s | 0.61 ms |

Interpretation: the cumulative time limit can be enforced as a **hard limit up to a measured overshoot of about
0.01 s** on these Linux systems. **Windows behaviour is untested**: `terminate()` uses TerminateProcess there, and
spawn start-up is typically slower. Phase 4 must repeat the probe on the user's Windows Python before the limit is
described as hard-enforced. Until then the honest description is "admission-controlled, with a process-level hard
stop verified on Linux".

Alternatives considered: (a) admission control only, which has no upper bound on overshoot (rejected as the only
mechanism); (b) staged fitting with `warm_start` checks between tree batches, which bounds overshoot by one batch
but changes the training procedure and does not apply to linear models (kept as a fallback if Windows kills prove
unreliable); (c) a new subprocess per fit, which puts roughly 0.7 s of start-up into every attempt (rejected).

## 7. State, exhaustion and failed attempts

> **Dated note, 2027-01-01 (text below unchanged):** every blocked request is logged, once per session (A-109). No duplicate is
> suppressed.

Per-stream state: `K, B, N_deployed, n_attempts, n_completed, n_failed, n_timeout, n_rejected_candidates,
n_blocked_count, n_blocked_time, C_charged, last_q_times[], exhausted_count_at, exhausted_time_at`.

* **Count exhausted** (N = K): every later trigger is blocked (`R_BUDGET_COUNT_EXHAUSTED`). Forecasting continues
  with the last deployed model.
* **Time exhausted** (\(T^{\text{rem}} < \hat c\), or C = B after a timeout): every later trigger is blocked
  (`R_BUDGET_TIME_INSUFFICIENT`).
* **Failed fits** (exception in the worker): elapsed time is charged, a traceback digest is logged, the model is
  unchanged, and the policy logs `R_FIT_FAILED`.
* Blocked requests are logged at most once per cooldown period per policy (prevents log flooding). The count of
  suppressed duplicates is recorded.

## 8. Audit log (append-only, one row per event) [PROPOSED schema]

`run_id, stream_id, origin_idx, origin_date, event` ∈ {`ADMISSION_GRANTED`, `ADMISSION_BLOCKED_COUNT`,
`ADMISSION_BLOCKED_TIME`, `FIT_STARTED`, `FIT_COMPLETED`, `FIT_FAILED`, `FIT_TIMEOUT`, `WORKER_RESTARTED`,
`DEPLOYMENT_REGISTERED`, `DEPLOYMENT_REFUSED`}, plus `est_cost_s, deadline_s, charged_s, parent_wall_s,
kill_overshoot_s, N_after, C_after, U_rem_after, T_rem_after, model_version_before, model_version_after`.

*Phase 3 (2026-12-28, A-99):* the persisted table of the permissive manager is `budget_events` version 1, DATA_SCHEMA §9.13.4. It holds
no `run_id` (A-49) and only the columns that exist without enforcement. The rest of this proposal stays open for Phase 4.

## 9. Compliance report (per run; spec §8.5)

> **Dated note, 2027-01-01 (text below unchanged):** the time limit counts as respected only if no attempt has an overrun. The
> allowance ε_kill is no longer used; the overrun is reported next to the result (§11.1).

Configured K and B (and m, τ_ref); deployed updates; attempted / completed / failed / timed-out / rejected-candidate
counts; blocked requests by constraint; cumulative charged seconds; remaining-budget time series; whether each
constraint was respected (`N ≤ K`, `C ≤ B + ε_kill`); every overshoot with its cause; end-to-end and monitoring
overhead.

## 10. Interface introduced in Phase 3 (ADR-004; amended 2026-12-25, A-87, and 2026-12-27, A-91)

**Status:** implemented in M3d (`012c0fc`), accepted on Windows 2026-12-25; nullable estimate added in M3e (`e41a6b3`),
accepted 2026-12-27. Code: `budget/protocol.py` (protocol and records), `budget/permissive.py`
(`PermissiveBudgetManager`).

```python
class BudgetManager(Protocol):
    def run_initial_fit(self, stream_id: str, origin_idx: int, job: FitJob) -> FitResult: ...   # recorded, not charged
    def admit(self, stream_id: str, origin_idx: int, est_cost_s: float | None) -> Admission: ...  # granted | blocked(reason)
    def run_fit(self, stream_id: str, origin_idx: int, job: FitJob, deadline_s: float) -> FitResult: ...  # charges time
    def register_deployment(self, stream_id: str, origin_idx: int, new_version: int) -> None: ...  # raises if refused
    def state(self, stream_id: str) -> BudgetState: ...
    def events(self, stream_id: str) -> Sequence[BudgetEvent]: ...
```

### 10.1 What the amendment changes

| Change to the Phase 0 interface | Reason |
|---|---|
| `run_initial_fit` added | the initial fit must be recorded by the budget manager (§2) without looking like an adaptation |
| `origin_idx` on every call that writes an event | the audit log (§8) needs the session |
| `fit_kind` (`initial` or `candidate`) on the `FIT_*` events | keeps the two kinds of fit apart in one log |
| `BudgetState.initial_fit`, separate from all counters | the counters describe candidates only |
| `est_cost_s` may be `None` (M3e, A-91) | no estimate exists while D-07 is open; "unknown" must not look like a cost of 0 |

There is no `estimate_cost` operation. The Phase 3 entry package proposed one, but cost estimation belongs to D-07 (§5),
which is still open. `admit` takes the estimate as an argument.

**Unknown estimate (A-91).** In Phase 3 the runner always passes `est_cost_s = None`. The permissive manager admits the
request and records `None` in the `ADMISSION_GRANTED` event, never 0. A value that is given is checked as before: finite
and not negative. This settles only what M3e passes. How a cost is estimated, and how an estimate decides an admission
under a limit, remain D-07 and D-06.

### 10.2 Contract of `run_initial_fit`

* It runs once per stream and run, before any candidate. A second call is refused, also after a failed first one.
* The model has version 1 (A-86).
* It returns a `FitResult`. A failed fit has `status = "failed"`, `model = None` and the `ModelError`; the runner then
  stops the run.
* It writes `FIT_STARTED` and then `FIT_COMPLETED` or `FIT_FAILED`, with `fit_kind = "initial"` and `charged_s = 0`.
* `BudgetState.initial_fit` holds its status, session, model version, `pipeline_fit_s` and `wall_s`.
* It needs no admission, is not an attempt and is not a deployment. No candidate counter changes.

### 10.3 Accounting

Two times are measured for every fit, with `time.perf_counter()`:

| Time | Interval | Use |
|---|---|---|
| `pipeline_fit_s` | `Pipeline.fit` only (scaler and estimator) | the charged interval of a candidate (`configs/budgets.yaml`) |
| `wall_s` | the whole `fit_model` call: input checks, training fingerprint, thread limits and the fit | recorded, never charged |

The budget manager measures `wall_s` around the call. It gets `pipeline_fit_s` through the optional `fit_timer` argument
of `fit_model` (`d33c82a`): a context manager entered immediately around `Pipeline.fit`, inside `single_thread()`. It is
left when the fit ends, also when the fit fails. It is never entered if the input is refused. Without a timer nothing
changes; with one, models, training fingerprints and forecasts stay the same.

| | Initial fit | Candidate, fit completed | Candidate, fit failed | Input refused before the fit |
|---|---|---|---|---|
| Operation | `run_initial_fit` | `run_fit` | `run_fit` | either |
| `fit_kind` | `initial` | `candidate` | `candidate` | no event |
| Both times recorded | yes, also if it fails | yes | yes | no |
| `charged_s` | 0 | `pipeline_fit_s` | `pipeline_fit_s` until the failure | 0 |
| Counts as an attempt | no | yes (`n_attempts`, `n_completed`) | yes (`n_attempts`, `n_failed`) | no; an error is raised |
| Counts as a deployment | never | only through `register_deployment` | never; deployment is refused | no |

A completed candidate is not a deployment. `n_deployed` increases only when `register_deployment` is called for it, and
a candidate that is fitted but not deployed stays charged.

This is the Phase 3 definition. No candidate evaluation exists yet; whether its time is charged, as §2 proposes, stays a
Phase 4 question.

### 10.4 `PermissiveBudgetManager`

* K = ∞ and B = ∞, written as `None`. It admits every request; `est_cost_s` and `deadline_s` are recorded, not enforced.
  Fits run **in-process**, with one thread.
* One manager holds the budget of one stream in one run (A-43). Calls for another stream are refused.
* It checks the order of calls: a completed initial fit, then per candidate `admit`, `run_fit` and
  `register_deployment`. A candidate needs an admission at its own session and has the deployed version + 1. Only a
  completed candidate that is still waiting can be deployed. Sessions never go backwards.
* Events carry `at_s`, a `perf_counter` reading, for the start and end times that spec §8.2 asks for. Only differences
  between readings have a meaning.
* Events stay in memory. The persisted event table is specified (A-99, DATA_SCHEMA §9.13.4) and not implemented; the remaining
  columns of §8 belong to Phase 4.

### 10.5 Who calls the manager

The runner owns every budget-manager call. A policy returns a decision and never fits a model or calls the manager
(A-88). Phase 0 texts and diagrams that show a policy calling the manager are read this way.

| Caller | Calls |
|---|---|
| `experiments/runner.py` | `run_initial_fit` once; `state` and `events` at the end |
| `experiments/updates.py` (`update_model`, M3e), on a request of P1 or P2 | `admit`, `state`, `run_fit`, `register_deployment` |

P0 never reaches the second row. Admission, fit and deployment are separate steps with separate events. The deadline
passed to `run_fit` is the remaining time of the budget, infinite under the permissive manager; it is recorded, not
enforced. The candidate lifecycle is described in SOFTWARE_ARCHITECTURE §5.

At the end of a run `check_accounting` compares the decision log with the counters and the events: attempts, admissions,
completed and failed fits, deployments, blocked requests and charged seconds must agree exactly, or the run stops with
an error.

### 10.6 Phase 0 version of the interface (kept for the record)

```python
class BudgetManager(Protocol):
    def admit(self, stream_id: str, est_cost_s: float) -> Admission: ...          # granted | blocked(reason)
    def run_fit(self, stream_id: str, job: FitJob, deadline_s: float) -> FitResult: ...  # charges time
    def register_deployment(self, stream_id: str, new_version: int) -> None: ...   # raises if invariant broken
    def state(self, stream_id: str) -> BudgetState: ...
    def events(self, stream_id: str) -> Sequence[BudgetEvent]: ...
```

Phase 3 ships `PermissiveBudgetManager`: K = ∞, B = ∞, admits everything, runs fits **in-process** but times and
logs them with the same definitions. Baselines integrate against the protocol from day one. Phase 4 adds
`EnforcingBudgetManager` (worker process, deadlines, caps), with no change to policy code.

## 11. Phase 4 rules (authoritative; approved 2027-01-01, A-106–A-108, A-110, A-111)

**Implementation status:** see PHASE_STATUS. This section is the specification; it is no statement that a part exists.

### 11.1 Charged time and overrun

| Case | Charge | Recorded basis |
|---|---|---|
| Candidate fit completed or failed with an exception | end − start of `Pipeline.fit`, worker clock | exact |
| Candidate stopped during the fit | confirmed end of the process − start of the fit | upper bound |
| Worker crashed during the fit | detected end of the process − start of the fit | upper bound |
| Warm-up, calibration, initial fit, start, restart, transfer, holdout evaluation, monitoring | 0 | measured separately |

* An attempt has three adjoining parts: before the fit, the fit (charged) and after the fit. They add up to its whole time, so no
  period is charged as a fit and counted as overhead.
* \(C\) is the sum of the charges. The **overrun** of an attempt is max(0, charge − allowance). It is part of the charge.
* A run respects its time limit only if no attempt has an overrun. The remaining time is reported as max(0, B − C).
* The exact moment at which a terminated process stops cannot be observed. The upper bound can be slightly too high, never too low.

### 11.2 Profiles

| Profile | P | m | L = 739 | L = 745 | L = 1,221 | L = 1,230 |
|---|---:|---:|---:|---:|---:|---:|
| strict | 126 | 0.8 | 6 | 6 | 10 | 10 |
| moderate (default) | 63 | 1.0 | 12 | 12 | 19 | 20 |
| relaxed | 21 | 1.25 | 35 | 35 | 58 | 59 |

The lengths are those of the real validation, synthetic validation, real test and synthetic test streams. The caps are checks of the
rule, not stored constants. K = 0 is refused before the run.

### 11.3 Custom budgets

```yaml
budget: {profile: strict}
budget: {custom: {label: tight, max_deployments: 8, max_charged_seconds: 4.5}}
```

Without an entry the profile is moderate. Refused before the run: both forms together, an unknown profile, a missing half, K that is
no integer ≥ 1, B that is not finite and > 0, and a label that is not 1–12 lowercase letters. Reports keep a custom budget under its own
label. The calibration is still needed, for the first cost estimate.

### 11.4 Admission

| State | Estimate |
|---|---|
| no candidate fit completed yet | 1.25 × max(initial model fit time, \(\tau_{\text{ref}}\)) |
| afterwards | 1.25 × the largest of the last five charged candidate fits (fewer if fewer exist) |

Admitted only if remaining deployments ≥ 1 **and** remaining time ≥ estimate. The allowance of an admitted fit is the whole remaining
time, not the estimate. After a timeout no time is left, so no further candidate can be admitted in that run.

### 11.5 Worker: times and failures

One persistent process per run, start method `spawn`. The worker writes the start and the end of the fit into a small shared memory
area, so that the parent can read them after the worker has been terminated.

| Mark | Meaning | Taken by |
|---|---|---|
| `t_submit` | job sent | parent |
| `t_start` | immediately before `Pipeline.fit` | worker |
| `t_deadline` | `t_start` + allowance | calculated |
| `t_detected` | the parent notices the deadline | parent |
| `t_request` | termination requested | parent |
| `t_end` | immediately after the fit or its exception, if reached | worker |
| `t_stopped` | the end of the process is confirmed | parent |
| `t_recorded` | outcome recorded | parent |

* At the deadline the parent reads `t_end` first. A fit that has already ended is not terminated; its own time decides.
* A fit whose own time is longer than the allowance is a timeout, also if its result arrived.
* After a termination or a crash the worker and its channel are discarded together. A late answer therefore cannot reach the parent.

| Event | Handling |
|---|---|
| exception in the fit | failed candidate; exact charge; the worker stays |
| crash in the fit | failed candidate, marked as a crash; upper-bound charge |
| timeout | discarded candidate; charge as in §11.1 |
| crash or hang before a fit starts | no attempt, nothing charged; the run stops with its own error. The guard is process management, not fitting time |
| crash or hang after the fit ended, before its answer | failed candidate; exact charge of the fit; the waiting is overhead |
| damaged, wrong or late answer | never accepted; the worker is discarded; the fit that did run keeps its exact charge |
| failed restart | own error; the run stops |

**Code (M4b):** `budget/worker.py`, class `FitWorker`; its messages are a JSON header with raw bytes, and the model bytes are loaded only after
hash, job, training rows and code have been compared. Guards: 60 s for start, transfer and process end; 900 s for a fit without an
allowance (initial, warm-up, calibration). Gate: `scripts/phase4_worker_gate.py`, passed on Windows (A-114).

**Code (M4c):** `budget/profiles.py` (profiles, custom budgets), `budget/calibration.py`, `budget/records.py` (records that extend those of the
unchanged `protocol.py`) and `budget/enforcing.py` (`EnforcingBudgetManager`). Configuration: `configs/budgets_phase4.yaml`; the loader accepts
only the approved values.

Reason codes of a fit without a model: `R_FIT_FAILED` (exception in the fit), `R_FIT_TIMEOUT`, `R_WORKER_CRASH` (crash in the fit, or a crash or
hang before the answer) and `R_INVALID_ANSWER`. The deadline that a caller passes must be the remaining time; an estimate that a caller passes
is recorded and decides nothing.

### 11.6 What the worker may do

It receives training rows, the model family, checked parameters and a job number. It receives no holdout row, no later value, no
results path and no budget state. It answers through one channel. The parent checks the job number, family, structure, integrity,
training fingerprint and code fingerprint of every answer. The worker runs under the same user account and could technically write
files; this is separation in the code, not a sandbox (A-111).

### 11.7 Replay

The timing trace holds the calibration, the initial fit time and, for every attempt, the session, allowance, estimate, charge, charging
basis and outcome, with full precision and a hash. A replay manager with the same six methods takes these values from the trace. It has
no clock and no worker (A-110).

**Records (M4e):** DATA_SCHEMA §9.14. Compliance per run is calculated from the stored tables by `evaluation/compliance.py`, not taken from
the manager. Replay: `experiments/timing_trace.py` uses this same manager and replaces only the worker.
