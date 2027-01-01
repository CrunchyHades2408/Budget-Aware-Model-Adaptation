# Research Formulation (Phase 0, Workstream B)

**Status:** Phase 0 proposal. Items marked **[CONFIRMED]** come from PROJECT_SPECIFICATION.md v1.0 or from the user's
Phase 0 instructions. Items marked **[PROPOSED]** need user approval (see DECISION_LOG.md).
**Last updated:** 2026-12-18

---

## 1. Research questions

**Main research question.** Under explicit limits on the number of deployed model updates and on cumulative
measured retraining time, and with target values that arrive only after a delay, how should a forecasting system
decide *when* to retrain? And can a transparent, budget-aware decision rule keep next-trading-day return forecast
error competitive with conventional adaptation baselines, while using its retraining resources at least as
efficiently?

**Supporting research questions [CONFIRMED, spec §2.4]:**

| ID | Question |
|---|---|
| RQ1 | Under controlled drift and real NSE return streams, can a budget-aware adaptation policy keep forecasting error competitive while using fewer, or better-allocated, retraining resources than conventional baselines? |
| RQ2 | How do delayed target labels affect the timing and effectiveness of model adaptation? |
| RQ3 | How do update-count and cumulative-time budgets affect forecasting error, update frequency and budget compliance? |
| RQ4 | How consistently does the framework behave across stocks from different sectors and under different drift patterns? |
| RQ5 | Which policy inputs or decision components materially change the accuracy–cost trade-off? |

## 2. Hypotheses [PROPOSED]

These are stated so the analysis can be pre-registered before the test period is examined. A hypothesis that is
not supported is a valid finding (spec §16).

| ID | Hypothesis (alternative form) | Primary test setting | Linked RQ |
|---|---|---|---|
| H1 | On synthetic streams with *real concept drift* (change in E[y\|x]), every adaptive policy, the custom policy included, attains lower post-drift RMSE than no-retraining. | Synthetic, abrupt/gradual/recurring, paired seeds | RQ1 |
| H2 | Under the **strict** budget profile, the custom policy's RMSE is **not worse** than the best budget-matched baseline by more than a pre-set margin (non-inferiority, margin ε = 1% of baseline RMSE), while deploying no more updates. | Synthetic + real, paired | RQ1, RQ3 |
| H3 | Larger feedback delay D increases detection/adaptation delay after a known synthetic drift point for all error-driven policies (error-threshold, detector, custom); periodic retraining's delay is unaffected by D except through training-data staleness. | Synthetic, D ∈ {0,1,5,20} | RQ2 |
| H4 | Under *volatility-only* drift (Var(y\|x) changes, E[y\|x] unchanged), the raw-error threshold baseline triggers more retraining than the custom policy, which uses a volatility-normalised skill signal (see ADAPTATION_POLICY_DESIGN.md), with no RMSE benefit from those extra updates. | Synthetic volatility-drift scenario | RQ1, RQ5 |
| H5 | Removing the custom policy's candidate-acceptance gate increases the number of deployed updates. Removing its cost-aware threshold term increases how often the budget is exhausted before the end of the stream. | Ablations | RQ5 |
| H6 (descriptive) | On real NSE data, differences in RMSE between adaptation policies are small relative to cross-stock dispersion, because daily returns are only weakly predictable. | Real data | RQ4 |

H6 is stated **before** experiments because the literature gives a strong prior for it: out-of-sample return
predictability is weak (Welch & Goyal 2008), and daily returns show little linear autocorrelation (Cont 2001). The
Phase 0 probe found lag-1 return autocorrelations between −0.04 and +0.08 for the candidate stocks
(DATASET_FEASIBILITY.md §5). If H6 holds, the real-data experiments are mainly a realism and robustness check, and
the synthetic experiments carry the mechanistic evidence. This is a framing decision for the paper (see DECISION_LOG
P-15).

## 3. Formal setting

### 3.1 Index sets and calendar

* Assets: \(i \in \mathcal{A}=\{1,\dots,10\}\) (approved universe, D-01). Benchmark index \(m\) = NIFTY 50.
* Trading sessions: \(t \in \mathcal{T}=\{1,\dots,T\}\), the ordered set of NSE **regular** trading sessions in the
  study window. Calendar days that are not sessions (weekends, exchange holidays) do not exist in \(\mathcal{T}\).
  Special sessions (e.g. Saturday budget-day sessions, Muhurat sessions) are **excluded** from \(\mathcal{T}\)
  [PROPOSED; DATASET_FEASIBILITY §6.2]. A one-step horizon is one element of \(\mathcal{T}\), never one calendar day.
* For asset \(i\), \(\mathcal{T}_i \subseteq \mathcal{T}\) is the set of sessions with a valid observation. A
  session in \(\mathcal{T}\setminus\mathcal{T}_i\) is a **missing observation**, which is different from a holiday.

### 3.2 Prices and returns [CONFIRMED target, spec §4.5]

* \(P_{i,t}\): corporate-action-adjusted close of asset \(i\) at session \(t\). The adjustment method is decision D-04
  (DATASET_FEASIBILITY §7).
* Log return: \(r_{i,t} = \ln(P_{i,t}/P_{i,t-1})\), **defined only if** \(t\in\mathcal{T}_i\) and \(t-1\in\mathcal{T}_i\)
  are consecutive elements of \(\mathcal{T}\). Otherwise \(r_{i,t}\) is undefined (NaN). It is never forward-filled
  and never computed across a missing session.
* Benchmark return \(r_{m,t}\) is defined the same way from the NIFTY 50 close.
* **Target** at origin \(t\): \(y_{i,t} := r_{i,t+1}\).

### 3.3 Forecast timestamp and information set [CONFIRMED assumption, user instruction 6]

* NSE's regular equity session closes at 15:30 IST. The official closing prices of the stocks and the NIFTY 50
  closing value for session \(t\) are published after the close.
* **Forecast origin** \(\tau_t\) is the end-of-day point after the official session-\(t\) closing data for **all**
  ten stocks and NIFTY 50 are available. Nominally this is 16:00 IST. The exact clock time does not matter in a
  historical simulation, because the binding rule is informational:
  \[
  \mathcal{F}_t = \sigma\big(\{O,H,L,C,P,V\}_{j,s}: j\in\mathcal{A}\cup\{m\},\ s\le t,\ s\in\mathcal{T}\big)
  \]
  is the information set at origin \(t\). It includes same-session (session \(t\)) close, high, low and volume for
  every stock and for NIFTY 50.
* **Features** \(x_{i,t} = \phi(\mathcal{F}_t)\) must be \(\mathcal{F}_t\)-measurable. No element of session
  \(t+1\) or later may enter \(x_{i,t}\).
* **Prediction**: \(\hat y_{i,t} = f_{\theta^{(k)}}(x_{i,t})\), where \(k\) is the model version deployed at origin \(t\).
* Model replacement takes effect from the **next** origin after a deployment decision, so a decision taken at origin
  \(s\) never changes the forecast already issued at \(s\). [PROPOSED]

Adjusted prices and information timing. A backward-adjusted series rescales all prices *before* a later corporate
action by a constant factor. Ratios of adjusted prices that all lie before (or all after) such an event are
unaffected by the factor, so the rule below keeps features free of look-ahead from later adjustments:

> **Scale-invariance rule [PROPOSED]:** every feature must be a function of *ratios* of adjusted prices within its
> backward window (returns, rolling return statistics, price/moving-average ratios, high/low range), or of
> differences of log-volume within its window. No feature may use an adjusted price **level** or a raw volume
> **level**.

The only remaining effect of a later adjustment is through windows that *contain* a corporate-action date, where
the adjusted ratio correctly reflects economic return. This is intended behaviour and is documented in the data card.

### 3.4 Delayed feedback [CONFIRMED mechanism; settings PROPOSED as D-08]

* The realised target \(y_{i,t}=r_{i,t+1}\) physically exists at the end of session \(t+1\).
* **Feedback delay** \(D\in\mathbb{Z}_{\ge 0}\) (trading sessions) is the number of sessions *after the target
  session* before the label is released to the adaptation system:
  \[
  \text{reveal}(t) = t + 1 + D.
  \]
  \(D=0\) is the earliest physically possible release and is the control condition (spec §6.1).
* Labelled set available to policy and training at origin \(s\):
  \[
  \mathcal{L}_s = \{(x_{i,t}, y_{i,t}) : t + 1 + D \le s,\ y_{i,t}\ \text{defined}\}.
  \]
* Residual of the deployed model, revealed at \(s\): \(e_{i,t} = y_{i,t} - \hat y_{i,t}\) for \(t\le s-1-D\).
* **Evaluation is not delayed.** MAE/RMSE are computed after the run over all forecast origins. \(D\) affects only
  what the policy and the trainer may see.
* Interpretation (important for external validity): for daily equity returns the *natural* latency is one session
  (\(D=0\)). Larger \(D\) is a **controlled manipulation** that represents operational latency, such as delayed data
  validation, corporate-action reconciliation or batch evaluation cycles. It does **not** claim that NSE returns are
  inherently delayed. This must be stated in the paper.

### 3.5 Concept-drift assumptions

Let \(p_t(x,y)=p_t(x)\,p_t(y\mid x)\) be the joint distribution at session \(t\). Following Gama et al. (2014) and
Webb et al. (2016), the project distinguishes:

| Type | Definition | Can retraining help? |
|---|---|---|
| Covariate (virtual) drift | \(p_t(x)\) changes, \(p_t(y\mid x)\) fixed | Possibly, for misspecified models (e.g. linear fit to a non-linear truth) |
| Real concept drift | \(\mathbb{E}_t[y\mid x]\) changes | Yes, in principle |
| Volatility (scale) drift | \(\operatorname{Var}_t(y\mid x)\) changes, \(\mathbb{E}_t[y\mid x]\) fixed | No reduction of irreducible error; raw error rises anyway |

Real NSE data have **no ground-truth drift labels**. Known market events (e.g. 2008 crisis, March 2020, 4 June
2024) may be used only as descriptive context, never as certain drift points (spec §4.8).

### 3.6 Adaptation decision process

At each origin \(s\), after issuing the forecast, the policy \(\pi\) observes the state
\[
S_s = \big(\{e_{t}\}_{t\le s-1-D},\ \text{detector states},\ n^{\text{new}}_s,\ s - s_{\text{last}},\ U^{\text{rem}}_s,\ B^{\text{rem}}_s,\ \hat c_s\big)
\]
(revealed residuals of the deployed model, drift-detector state built **only** from revealed residuals, number of
newly revealed labels since the last deployment, time since the last attempt, remaining update allowance,
remaining time budget, estimated candidate cost). It outputs \(a_s\in\{\texttt{WAIT},\texttt{RETRAIN},\texttt{REJECT}\}\)
with a machine-readable reason code. RETRAIN starts a candidate fit on \(\mathcal{L}_s\). That fit may end deployed,
rejected by the acceptance test, failed, or stopped at the time limit (ADAPTATION_POLICY_DESIGN.md §4).

### 3.7 Computational budget constraints [CONFIRMED, spec §8]

Let \(N_s\) be the number of **deployed** model replacements up to \(s\), and \(C_s\) the cumulative **charged**
retraining time: the sum over **all** candidate fits attempted, whether deployed, rejected, failed or timed out
(definition in BUDGET_MANAGER_DESIGN.md §2). With caps \(K\) (count) and \(B\) (seconds):
\[
N_s \le K \quad\text{and}\quad C_s \le B + \epsilon_{\text{kill}} \quad \forall s,
\]
where \(\epsilon_{\text{kill}}\) is the measured hard-stop overshoot. It was 5–13 ms in the Phase 0 probe
(BUDGET_MANAGER_DESIGN §6) and must be reported per run. **No candidate is deployed if \(C_s > B\).**

*Dated note, 2027-01-01 (A-108):* compliance is judged as \(C_s\le B\), without the allowance \(\epsilon_{\text{kill}}\). Only a fit that is
stopped at its deadline can exceed B, and then the overrun is reported. Charged time is the candidate fit only.

*Correction, 2027-01-02:* a fit that ends by itself just after its allowance can exceed B as well. It happened once in Phase 4 (0.043 ms; the candidate
was rejected, charged and reported).

### 3.8 Objective and evaluation

The *ideal* problem is a constrained sequential decision problem:
\[
\min_{\pi}\ \frac{1}{|\mathcal{T}_{\text{test}}|}\sum_{t\in\mathcal{T}_{\text{test}}} (y_{i,t}-\hat y^{\pi}_{i,t})^2
\quad\text{s.t.}\quad N_T\le K,\ C_T\le B.
\]
This project **does not claim to solve it optimally**. The custom policy is a transparent heuristic. Evaluation
is prequential (test-then-train, Gama, Sebastião & Rodrigues 2013), on identical forecast origins for every policy,
with accuracy (MAE, RMSE) and cost (updates, attempts, charged time) reported separately (EXPERIMENTAL_PROTOCOL.md).

## 4. Expected contribution [PROPOSED wording, conservative; emphasis CONFIRMED by A-08]

**Emphasis (A-08):** the main research contribution is the development and experimental evaluation of the
budget-aware adaptation algorithm BAAP-v1. The framework below is the vehicle for that evaluation. The Phase 7
dashboard is a presentation aid, not a research contribution.

A reproducible, open framework and empirical study that combines, in one forecasting setting:
1. chronological one-step-ahead forecasting of daily returns for a sector-diversified NSE universe, plus
   controlled synthetic streams;
2. configurable **delayed numeric feedback**;
3. adaptation decisions with three explicit outcomes (retrain / wait / reject) and reason codes;
4. **hard** limits on deployed-update count **and** measured cumulative wall-clock retraining time, enforced
   *before* deployment (admission control plus a process-level hard stop), with failed and rejected fits charged;
5. separate reporting of predictive error and computational cost, with ablations.

The literature review (LITERATURE_REVIEW.md §4) found close prior work on cost-aware retraining (Žliobaitė et al.
2015; Mahadevan & Mathioudakis 2024; Regol et al. 2025) and a 2026 preprint comparing retraining policies under budget
and latency constraints (Dasari 2026). The defensible claim is therefore **the specific combination and its
empirical study in daily equity-return forecasting with hard wall-clock enforcement**, not a new problem class. No
novelty claim beyond that is made.

## 5. Scope and limitations [CONFIRMED scope, spec §3; limitations PROPOSED]

* Point forecasts of next-session log returns. No trading, portfolio or profitability claims.
* The fixed 10-stock universe is selected from *current* large caps, which introduces survivorship and selection
  bias (DATASET_FEASIBILITY §8). Results do not represent the Indian market as a whole.
* Wall-clock budgets are hardware-dependent. Results are reported with the environment and normalised budget units
  (BUDGET_MANAGER_DESIGN.md §4).
* Real-data drift has no ground truth. Synthetic findings may not transfer to markets.
* Weak predictability of daily returns may make policy differences on real data statistically indistinguishable
  (H6).
