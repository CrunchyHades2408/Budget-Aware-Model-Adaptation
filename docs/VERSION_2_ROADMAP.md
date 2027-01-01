# Version 2 Roadmap

Recorded on 2 January 2027 together with the decision to deliver Version 1 first (A-119). Nothing here is implemented, and nothing here is authorised.

**Names.** *Version 1* and *Version 2* are releases of the project. *BAAP-v1* and *BAAP-v2* are adaptation policies. BAAP-v2 exists only as a proposal.

## 1. What is deferred from Version 1

Nothing is deleted. `PHASE_5_RESEARCH_PLAN.md` in this folder stays as the detailed basis of Version 2.

| Earlier experiment | In Version 1 | Deferred |
|---|---|---|
| E1 forecast diagnostics | Existing results: no skill on real stocks, skill on synthetic data | Model grid, three start years, feature diagnostics |
| E2 detector study | The explanation why P3 stays silent | Threshold calibration, scaled P3 |
| E3 benefit ceiling | – | All |
| E4 window designs, BAAP-v2 | The bias is disclosed | All |
| E5 audit of rejected candidates | The 33-case comparison, as an exploratory note | All |
| E6 tuning | – | All |
| E7 ablations | A1 cost term, A2 alarm, A3 acceptance, A5 cooldown | A4 and A6 to A9 |
| E8 budget factorial | 2 × 2 | 3 × 3, more families |
| E9 ten-stock validation | With BAAP-v1 and approved P3 | With tuned policies and BAAP-v2 |
| E10 synthetic check | Part of X2 | Separate check seeds |
| E11 repeats and replay | 24 repeats, 170 replays | Larger set |
| E12 final test | **Locked** | After your explicit permission |

## 2. Improvements in order

Version 2 continues from the accepted Version 1: same engine, data, run storage and dashboard. New policies are added beside the old ones, so Version 1 stays as the reference.

| Order | Improvement | Why, with present evidence | Depends on | Value | Risk | Effort |
|---:|---|---|---|---|---|---|
| **1** | **Benefit ceiling and window size** (E3) | With 750 training sessions, half of the harm of an abrupt change disappears only after about 220 new sessions. Shows what any policy could gain | V1 controls | **High**: may redirect everything else | Low | Small; 2 h of runs |
| **2** | **BAAP-v2 windows and rejection audit** (E4, E5) | Trigger and acceptance used the same 40 labels in all 243 attempts. Accepted models looked 3.2% better and were 0.2% better afterwards | V1 | **High** | Medium: first decision moves from session 80 to 120 | Medium; 1 h of runs |
| **3** | **Scaled P3 and alarm calibration** (E2) | All 18 approved settings are out of reach for errors of this size | V1 | **High**: makes P3 a fair baseline | Medium: may mainly detect volatility | Medium; 1 h of runs |
| **4** | **Full tuning and frozen settings** (E6) | Required by the specification | 2, 3 | High | High: over-fitting to three years | Medium; 12 h of runs |
| **5** | **Remaining ablations and budget factorial** (E7, E8) | Shows which components earn their place | 4 | Medium | Low | Small; 5 h of runs |
| **6** | **Better budget allocation** | The count limit never acted in the approved profiles; holdout and start-up costs are uncharged | 5 | Medium | Medium | Medium; not yet designed |
| **7** | **Strong validation** (E9 to E11) | Separate check seeds, four delays, intervals that respect shared market days | 4, 5 | High | Low | Small; 9 h of runs, plus replay |
| **8** | **Final test** (E12) | The only confirmatory evidence | 1 to 7 frozen, **your explicit permission** | **Highest** | One attempt only | Small; 14 h of runs |
| **9** | **Forecasting improvements** | No model shows skill on next-day returns | A new approved question | Uncertain | High: easy to find false skill | Large; not yet designed |
| **10** | **Complete paper** | Specification deliverable | 8 | High | Low | Medium |

**Two rules**

- Item 9 must not run on the reserved test before item 8 is finished.
- If item 1 shows that even perfect timing brings no relevant gain, Version 2 concentrates on cost control, and items 4 and 6 are reduced.

## 3. Seeds and the final test

Seeds 1010–1019 are unused and kept as separate check seeds of Version 2. Seeds 2000–2029 and the sessions from 2022 on are reserved for the single final
evaluation. It needs frozen settings, a frozen analysis and the owner's explicit permission at that time (`PHASE_5_RESEARCH_PLAN.md`, section L.3).
