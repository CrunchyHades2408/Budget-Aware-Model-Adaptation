# Literature Review and Research Gap (Phase 0, Workstream C)

**Status:** Phase 0 review. Focused, not exhaustive. Bibliographic details were checked against publisher,
DBLP, PMLR, arXiv, RePEc or institutional-repository records during this session (2026-12-18) unless the
*Verification* column says otherwise. Summaries are in my own words. No claim below depends on a source marked
"not re-verified".

Verification legend: **V** = verified this session (title, authors, year, venue, DOI or stable ID). **V-arXiv** =
verified as an arXiv record only. **P** = partially verified (see note). **NR** = standard reference, not re-verified
this session.

---

## 1. References from the zeroth-review proposal

| # | Reference | Venue / ID | Verification | Main contribution | Limitations for this project | Relevance |
|---|---|---|---|---|---|---|
| Z1 | Gama, J., Žliobaitė, I., Bifet, A., Pechenizkiy, M., Bouchachia, A. (2014). *A survey on concept drift adaptation* | ACM Computing Surveys 46(4), Art. 44. DOI 10.1145/2523813 | V | Taxonomy of adaptive learning: memory, change detection, learning and loss estimation; evaluation methodology for adaptive algorithms; applications | Treats compute cost and delayed labels only in passing. No hard resource budgets | Drift vocabulary; framing of detectors vs adaptation strategies |
| Z2 | Bifet, A., Gavaldà, R. (2007). *Learning from time-changing data with adaptive windowing* (ADWIN) | Proc. SIAM Int. Conf. on Data Mining, pp. 443–448 | V (pages via Crossref reference list in Gama et al. 2013) | Adaptive window with statistical guarantees: grows while stable, shrinks after change | A detector, not a decision rule. Alarms carry no notion of cost | Candidate detector for baseline P3 (River `ADWIN`; P-31) |
| Z3 | Joulani, P., György, A., Szepesvári, C. (2013). *Online learning under delayed feedback* | ICML 2013, PMLR 28(3):1453–1461 | V | Systematic analysis of delay in online learning: delay increases regret multiplicatively in adversarial settings and additively in stochastic ones; black-box reductions | Regret theory for online learners, not batch retraining with wall-clock budgets | Theoretical grounding for RQ2 (delay degrades adaptation) |
| Z4 | Lu, J., Liu, A., Dong, F., Gu, F., Gama, J., Zhang, G. (2019). *Learning under concept drift: A review* | IEEE TKDE 31(12):2346–2363. DOI 10.1109/TKDE.2018.2876857 | V | Framework of drift detection, understanding and adaptation; reviews 130+ publications and benchmark datasets | Broad; no cost-constrained adaptation | Background; benchmark context |
| Z5 | Webb, G.I., Hyde, R., Cao, H., Nguyen, H.L., Petitjean, F. (2016). *Characterizing concept drift* | Data Mining and Knowledge Discovery 30(4):964–994. DOI 10.1007/s10618-015-0448-4 | V | Formal, quantitative definitions and a taxonomy of drift types (abrupt, gradual/incremental, recurring, etc.) | Descriptive. Does not prescribe actions | Formal basis of the synthetic scenarios (SYNTHETIC_DRIFT_DESIGN §3) |
| Z6 | Gama, J., Medas, P., Castillo, G., Rodrigues, P. (2004). *Learning with drift detection* (DDM) | SBIA 2004, LNCS/LNAI 3171, pp. 286–295. DOI 10.1007/978-3-540-28645-5_29 | V | Monitors the online error rate, with warning and drift levels | Built for classification error rates (Bernoulli). Not directly valid for real-valued regression errors | Justifies **not** using DDM on regression residuals (spec §5.3); PH/ADWIN are used instead |
| Z7 | Hulten, G., Spencer, L., Domingos, P. (2001). *Mining time-changing data streams* | KDD '01, pp. 97–106. ACM id 502512.502529 (DOI presumed 10.1145/502512.502529) | P (venue and pages verified; DOI inferred from the ACM id, not resolved) | CVFDT: decision trees maintained over a sliding window for changing streams | Classification. No resource budget | Historical background |
| Z8 | Bifet, A., Holmes, G., Kirkby, R., Pfahringer, B. (2010). *MOA: Massive Online Analysis* | JMLR 11:1601–1604 | P (volume and first page via Crossref reference list; author list from general knowledge) | Java framework for stream learning, generators and evaluation | Toolkit. Java, not Python | Context. River (N1) is the Python counterpart used here |
| Z9 | **As cited in proposal:** "Read et al. (2012), *On the Evaluation of Data Stream Classification Algorithms*, Machine Learning 90, 1–30" | — | **Not found** | — | — | **Likely mis-citation.** The closest verified matches: (a) Gama, J., Sebastião, R., Rodrigues, P.P. (2013), *On evaluating stream learning algorithms*, Machine Learning 90:317–346, DOI 10.1007/s10994-012-5320-9 (prequential evaluation); (b) Žliobaitė, I., Bifet, A., Read, J., Pfahringer, B., Holmes, G. (2015), *Evaluation methods and decision theory for classification of streaming data with temporal dependence*, Machine Learning, DOI 10.1007/s10994-014-5441-4. **Recommendation:** replace Z9 with (a) in the final report. Needs user approval (DECISION_LOG P-17). |
| Z10 | Gomes, H.M., Bifet, A., Read, J., Barddal, J.P., Enembreck, F., Pfahringer, B., Holmes, G., Abdessalem, T. (2017). *Adaptive random forests for evolving data stream classification* | Machine Learning 106:1469–1495. DOI 10.1007/s10994-017-5642-8 (a correction was published: ML 108:1877–1878, 2019) | V | ARF: online bagging with per-tree drift detectors; includes a delayed-labelling evaluation | Classification. Online ensemble, not batch retraining | Shows delayed-label evaluation practice |

## 2. Additional literature identified in Phase 0

### 2.1 Closest work: cost-aware retraining decisions

| # | Reference | Venue / ID | Verification | Main contribution | Limitations for this project | Relevance |
|---|---|---|---|---|---|---|
| C1 | Žliobaitė, I., Budka, M., Stahl, F. (2015). *Towards cost-sensitive adaptation: When is it worth updating your predictive model?* | Neurocomputing 150 (Part A):240–249. DOI 10.1016/j.neucom.2014.05.084 | V | Frames model adaptation as an **investment decision**: a reference framework for identifying and combining the costs and benefits of updates (ROI view); proof of concept in a chemical-industry setting | A framework for *assessing* adaptation, not a decision algorithm with hard limits (as later summarised by Regol et al. 2025). No delayed-label mechanism | **Closest conceptual ancestor.** BAAP's "is the update worth its cost" gate operationalises this idea under hard caps |
| C2 | Mahadevan, A., Mathioudakis, M. (2024). *Cost-aware retraining for machine learning* (CARA) | Knowledge-Based Systems (2024); preprint arXiv:2310.04216 | **P**: journal and year from a bibliographic index; volume, pages and DOI **not verified**; arXiv verified | Retrain-or-keep decisions that trade a *staleness cost* against a *retraining cost*, considering data, model and query stream. Variants: threshold on estimated staleness, cumulative staleness, optimal frequency. Reports fewer retrains than drift-detector baselines, at lower total cost | Costs are combined into a single objective (soft trade-off), not hard caps on count and wall time. Relies on offline data to approximate staleness. Classification settings | **Most similar decision formulation.** Our distinction: hard dual constraints, measured wall-clock, delayed numeric labels, regression on returns |
| C3 | Regol, F., Schwinn, L., Sprague, K., Coates, M., Markovich, T. (2025). *When to retrain a machine learning model* | ICML 2025, PMLR 267:51369–51404 | V | A principled formulation of the retraining problem; uses forecasts of future model performance with uncertainty to make risk-averse retrain decisions; outperforms baselines on 7 classification datasets | Cost is a weighted trade-off parameter, not a hard budget. Classification. No delayed numeric feedback | Shows the problem is current in top venues. Its related-work section names Žliobaitė et al. 2015 and CARA as the main prior work |
| C4 | Dasari, S. (2026). *When to Retrain: An Empirical Study of Retraining Policies for Streaming ML Under Concept Drift, Budget, and Latency Constraints* | arXiv:2608.19488 (preprint, Aug 2026, not peer reviewed) | V-arXiv (abstract-level) | Compares periodic, error-threshold and ADWIN-triggered retraining against no-retraining under explicit retraining budgets and training-plus-deployment latency, over 3,933 runs. Finds that whether the model learns incrementally matters more than the policy; periodic beats reactive policies under abrupt and gradual drift, and reactive policies win only under recurring drift | The abstract does not say whether budgets are counts, time, or hard. Labels appear immediate. Accuracy metrics suggest classification. No finance data. Not peer reviewed | **Directly overlapping baseline set and budget framing.** Our study must cite it and position against it: delayed labels, hard dual budgets with measured wall-clock, a custom cost-aware policy, financial regression. Its "periodic is hard to beat" finding is a useful prior for our hypotheses |
| C5 | Bayram, F., Ahmed, B.S., Kassler, A. (2022). *From concept drift to model degradation: An overview on performance-aware drift detectors* | Knowledge-Based Systems 245:108632. DOI 10.1016/j.knosys.2022.108632 | V | Unified drift terminology; classifies performance-based detectors from the previous decade | Survey | Supports using performance-based (residual) monitoring |

### 2.2 Delayed labels and stream evaluation

| # | Reference | Venue / ID | Verification | Contribution | Relevance |
|---|---|---|---|---|---|
| E1 | Gama, J., Sebastião, R., Rodrigues, P.P. (2013). *On evaluating stream learning algorithms* | Machine Learning 90:317–346. DOI 10.1007/s10994-012-5320-9 | V | Prequential evaluation methodology for evolving streams | Basis of the test-then-train protocol; proposed replacement for Z9 |
| E2 | Grzenda, M., Gomes, H.M., Bifet, A. (2020). *Delayed labelling evaluation for data streams* | Data Mining and Knowledge Discovery 34(5):1237–1266. DOI 10.1007/s10618-019-00654-y | V | Shows that test-then-train assumes immediate labels; proposes continuous re-evaluation when verification latency exists | Supports the explicit reveal-time model (EXPERIMENTAL_PROTOCOL §2) |
| E3 | Žliobaitė, I. (2010). *Change with delayed labeling: When is it detectable?* | ICDM Workshops 2010, pp. 843–850. DOI 10.1109/ICDMW.2010.49 | V | Analyses when change can be detected if labels are delayed | Grounds H3 (delay → slower detection) |
| E4 | Montiel, J., Halford, M., Mastelini, S.M., et al. (2021). *River: machine learning for streaming data in Python* | JMLR 22(110):1–8 | V | Python stream-learning library (merger of Creme and scikit-multiflow) with drift detectors | Library for ADWIN / Page–Hinkley. API checked for v0.27.0 |
| E5 | Cerqueira, V., Torgo, L., Mozetič, I. (2020). *Evaluating time series forecasting models: an empirical study on performance estimation methods* | Machine Learning 109(11):1997–2028. DOI 10.1007/s10994-020-05910-7 | V | Compares estimation methods (cross-validation vs out-of-sample) across real and synthetic time series | Supports the chronological validation design |
| E6 | Page, E.S. (1954). *Continuous inspection schemes* | Biometrika 41:100–115 | NR | Origin of the Page–Hinkley / CUSUM family | Candidate detector for baseline P3 (P-31) and BAAP-v1's alarm |

### 2.3 Financial forecasting and instability

| # | Reference | Venue / ID | Verification | Contribution | Relevance |
|---|---|---|---|---|---|
| F1 | Cont, R. (2001). *Empirical properties of asset returns: stylized facts and statistical issues* | Quantitative Finance 1(2):223–236. DOI 10.1080/713665670 | V | Stylised facts: heavy tails, absence of linear autocorrelation, volatility clustering, volume–volatility correlation | Matches Phase 0 descriptive statistics. Design basis of the synthetic generator |
| F2 | Welch, I., Goyal, A. (2008). *A comprehensive look at the empirical performance of equity premium prediction* | Review of Financial Studies 21(4):1455–1508. DOI 10.1093/rfs/hhm014 | V | Popular predictors of the equity premium perform poorly out of sample and are unstable | Prior for H6 (weak real-data predictability). Motivates zero-forecast reference |
| F3 | Gu, S., Kelly, B., Xiu, D. (2020). *Empirical asset pricing via machine learning* | Review of Financial Studies 33(5):2223–2273. DOI 10.1093/rfs/hhaa009 | V | Large comparison of ML methods for return prediction; trees and neural nets gain from non-linear interactions | Motivates tree families. Note: monthly cross-sectional, US data; not directly comparable to daily single-stock forecasting |
| F4 | Pesaran, M.H., Timmermann, A. (2007). *Selection of estimation window in the presence of breaks* | Journal of Econometrics 137(1):134–161. DOI 10.1016/j.jeconom.2006.03.010 | V | Under breaks, pre-break data can still help; bias–variance trade-off in window choice; cross-validation for window selection | Basis for fixed-window default and W sensitivity |
| F5 | Diebold, F.X., Mariano, R.S. (1995). *Comparing predictive accuracy* | Journal of Business & Economic Statistics 13(3):253–263. DOI 10.1080/07350015.1995.10524599 | V | Tests of equal forecast accuracy allowing non-Gaussian, serially correlated loss differentials | Real-data per-stock tests. Diebold's later commentary (NBER WP 18391, 2012) warns DM compares forecasts, not models; we follow that |
| F6 | Bollerslev, T. (1986). *Generalized autoregressive conditional heteroskedasticity* | Journal of Econometrics 31:307–327 | NR | GARCH model | Synthetic volatility process |
| F7 | Bergmeir, C., Benítez, J.M. (2012). *On the use of cross-validation for time series predictor evaluation* | Information Sciences 191:192–213 | NR | CV vs out-of-sample for time series | Supports "no random CV" rule |
| F8 | Li, W. et al. (2022). *DDG-DA: Data distribution generation for predictable concept drift adaptation* | arXiv:2201.04038 (venue AAAI 2022, not verified) | V-arXiv (title only) | Forecasts the future data distribution to adapt to predictable drift; evaluated on stock trend forecasting among others | Shows drift adaptation in stock forecasting is studied, through distribution generation rather than budgeted retraining |

## 3. Synthesis

1. **Drift detection and adaptation are mature** (Z1, Z2, Z4–Z7, C5). Detectors answer *whether something changed*,
   not *whether acting is worth it*. Classification-oriented detectors (DDM) are not directly suitable for
   real-valued residuals.
2. **Delayed labels** are recognised as an evaluation and learning problem (Z3, E2, E3, Z10). Their interaction
   with resource-limited retraining policies is much less studied.
3. **Cost-aware retraining is an active topic** (C1–C4). Existing work treats cost mainly as a *soft* trade-off
   inside an objective (C2, C3) or as an assessment framework (C1). The one study with explicit budgets (C4) does
   not, from its abstract, model delayed labels or hard wall-clock limits.
4. **In financial forecasting**, daily returns are close to unpredictable (F1, F2), estimation windows matter under
   breaks (F4), and ML gains are documented mainly at monthly cross-sectional horizons (F3). Any adaptation benefit
   on daily single-stock returns is likely to be small. The synthetic setting with known drift is therefore
   essential for mechanistic evidence.

## 4. Research gap: assessment

The **individual ingredients are not new**: drift detection, delayed-feedback evaluation, cost-aware retraining,
and periodic/threshold/detector baselines.

What the reviewed literature does **not** appear to provide, based on this focused review only, is an empirical
study that, **within one financial forecasting setting**, combines:

* **delayed numeric labels** with configurable latency,
* **hard, simultaneously enforced** caps on deployed-update count **and** measured cumulative wall-clock
  retraining time (admission control plus a process-level stop, with failed and rejected fits charged),
* a **transparent retrain / wait / reject** policy with a volatility-normalised error signal, a cost-aware
  evidence threshold and a candidate acceptance test,
* **matched baselines** under the same budgets, with accuracy and cost reported separately, on both a
  sector-diversified NSE universe and controlled synthetic drift.

**Defensible contribution statement (proposed):** *"An open, reproducible framework and empirical study of
budget-constrained model adaptation under delayed feedback for daily equity-return forecasting, comparing a
transparent cost-aware policy with standard baselines under hard update-count and wall-clock retraining budgets."*

**Claims to avoid:** "first", "novel problem", "optimal policy", "outperforms" (before Phase 5 results), or
"generalises to the Indian market".

**Threat to the gap claim:** the closest works (C2, C4) were assessed from abstracts and secondary summaries. Before
the paper is written (Phase 7), their full texts must be read to confirm (i) whether C4's budgets are hard
wall-clock limits and (ii) whether CARA has been applied to regression with delayed labels. If either holds, the
contribution statement must be narrowed further.

## 5. Gaps in this review (to close before the paper)

* Full-text reading of C2 and C4. Verification of C2's volume, pages and DOI, and of F8's venue.
* A search for India- or NSE-specific studies of drift or retraining in return forecasting. None were searched
  specifically in Phase 0.
* Budgeted learning and anytime algorithms in the ML systems literature (e.g. training-time budgets), for
  completeness.
