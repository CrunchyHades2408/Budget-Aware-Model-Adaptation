# Phase 2 figures: synthetic data only

All three figures show **synthetic streams** from the Phase 2 generator (`bama-synth`, generator 1.0.0,
`configs/synthetic_drift.yaml`, seed 2000). They contain no NSE data and show no real market events. Seed 2000 is
a test seed, so its single drift episode lies in the test segment (A-39). Each figure is labelled "SYNTHETIC DATA".

| File | What it shows |
|---|---|
| `p2_drift_patterns.png` | The four drift patterns (none, abrupt at 2578, gradual 2578–2698, recurring 2040 and 2626), shown with one high-severity volatility change (noise variance × 4) so that the pattern is visible: daily returns, 21-session rolling sd against the true long-run noise sd, and the schedule weight w(n). |
| `p2_distribution_drift.png` | Covariate, volatility and combined drift (abrupt at 2578, medium): returns; the market factor's rolling sd against its true sd (only covariate drift moves it, 1.29 % → 3.23 %); the returns' rolling sd against the true noise sd (volatility and combined drift: 1.95 % → 3.08 %). |
| `p2_concept_drift.png` | Concept drift (abrupt at 2578, medium, Δ = 0.03): the true coefficients (own-history loadings a and κ fall to −0.078 of their regime-A value; market loading b unchanged); the own-history part of the true conditional mean against the 5-session mean return before and after the change; the market part (identical); the rolling volatility, which follows the no-drift stream with the same seed. |

Rolling sd uses the last 21 sessions (backward-looking). "True" values come from the ground-truth file of each
stream. Panels show the test segment (sessions 1735–2964).

Regenerate (from the repository root, refuses to overwrite):

```bash
python scripts/phase2_figures.py --out <new folder>
```

With the same matplotlib (3.11.2) the PNGs are byte-identical to these files (checked on Linux, 2026-12-20).
