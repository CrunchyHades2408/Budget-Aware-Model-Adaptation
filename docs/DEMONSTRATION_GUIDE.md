# Version 1: demonstration guide and handover notes

About 10 minutes. Everything runs offline on the laptop. Commands are for PowerShell.

## Before the review

1. Charger in; close other programs.
2. Run both commands below once.
3. Save a copy of the slides as PDF. If something fails on the day, show the slides and the figures in `Major\version1\results_42fbf67_20270102T165627\version1\figures`.

## 1. One live experiment (about one minute)

```powershell
cd C:\Users\ASUS\projects\bama-v1
.\.venv-v1\Scripts\python.exe -m budget_adaptation.version1.cli demo
```

One artificial stream with a known change, Ridge, BAAP-v1, moderate budget. It measures the fit time, sets the budget, prints every request with its reason, replays the run and shows that reserved data is refused. Nothing is kept.

Say: "Fit times are measured now, so the decisions can differ slightly each time. The replay from the stored times is always identical."
The last lines must say `IDENTICAL` and `refused`. Add `--strong` to show the strong artificial change.

## 2. Dashboard (about five minutes)

```powershell
cd C:\Users\ASUS\projects\bama-v1
powershell -ExecutionPolicy Bypass -File scripts\start_dashboard.ps1
```

The browser opens by itself; otherwise open `http://localhost:8501`. Stop it with Ctrl+C. It only reads stored results.

| Order | View | What to show |
|---|---|---|
| 1 | Overview | 1,660 runs, the label "exploratory", the open requirements |
| 2 | Actual and predicted returns; MAE and RMSE | A real stock: forecasts are close to zero and no better than zero |
| 3 | Drift events | A strong artificial stream: known change and detected alarms are separate |
| 4 | Decisions and reasons; retraining history | One BAAP-v1 run: request, rejection or update, with its reason |
| 5 | Update-count budget; fitting-time budget | The budget is never exceeded |
| 6 | Comparison of strategies | P1 is best after the strong change; BAAP-v1 gives part of the benefit with fewer updates |
| 7 | Comparison of models; synthetic against real | No model beats zero on real stocks |

Under "Drift events" only the detectors of P3 appear. The alarm of BAAP-v1 is under "Decisions and reasons".

## Questions to expect

| Question | Answer |
|---|---|
| Is BAAP-v1 better? | Not shown. After the strong change it is better than never updating and worse than periodic updating |
| Can it predict the market? | No. On real stocks no model beats a forecast of zero |
| Then what is the contribution? | A tested system that enforces an update budget, explains each decision and can be replayed, with an honest comparison |
| Why no final test? | It is reserved for frozen settings in Version 2 and has not been opened |
| Why do repeats differ? | The budget is measured in seconds. 9 of 24 repeats decided differently; replays are identical |

## Handover notes

- Commands and their order: README §8A and `VERSION_1_PLAN.md`. Repeats: `scripts/version1_repeats.py`, not `bama-v1 repeats`.
- Results: `bama-v1\results\v1_3606b8f`. Never edit them; `scripts/version1_resume_check.py` compares them with recorded hashes.
- Any change below `src` makes the stored calibrations invalid for new runs. This is intended.
- Faults: `VERSION_1_ACCEPTANCE.md` §4. Open requirements: `VERSION_1_REPORT.md` §10 and `VERSION_2_ROADMAP.md`.
