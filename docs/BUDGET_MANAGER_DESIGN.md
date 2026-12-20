# Budget Manager Design (Phase 0, Workstream H: decisions D-05, D-06, D-07)

**Status:** Phase 0 design. Both constraints and the strict/moderate/relaxed profiles are **[CONFIRMED]**
requirements (spec §8). Definitions, numbers and mechanisms are **[PROPOSED]**. The interface is introduced in
Phase 3 and enforcement in Phase 4 (**[CONFIRMED]** sequencing, ADR-004).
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

## 9. Compliance report (per run; spec §8.5)

Configured K and B (and m, τ_ref); deployed updates; attempted / completed / failed / timed-out / rejected-candidate
counts; blocked requests by constraint; cumulative charged seconds; remaining-budget time series; whether each
constraint was respected (`N ≤ K`, `C ≤ B + ε_kill`); every overshoot with its cause; end-to-end and monitoring
overhead.

## 10. Interface introduced in Phase 3 (ADR-004)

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
