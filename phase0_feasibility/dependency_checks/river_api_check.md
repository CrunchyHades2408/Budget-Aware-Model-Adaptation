# River API verification (2026-12-18, cloud workspace, Python 3.13.18)

`pip install river==0.27.0` (wheel river-0.27.0-cp313-cp313-manylinux_2_28_x86_64; latest on PyPI at check time).
License: BSD-3-Clause. Requires: narwhals, numpy, scipy.

Signatures (inspect.signature):
- `river.drift.PageHinkley(min_instances=30, delta=0.005, threshold=50.0, alpha=0.9999, mode='both')`
- `river.drift.ADWIN(delta=0.002, clock=32, max_buckets=5, min_window_length=5, grace_period=10)`
Usage: `det.update(x)` then read the boolean property `det.drift_detected`.

Smoke test (random.seed(0); Gaussian mean 0.8 -> 1.2 at i=1000, sd 0.6):
- PageHinkley(mode='up'): first alarm at i=1099
- ADWIN(): first alarm after the change at i=1055
These are smoke tests of the API only, not detector evaluations.

PyPI latest versions seen on 2026-12-18 (`pip index versions`): river 0.27.0, scikit-learn 1.10.0,
pandas 3.1.2, yfinance 1.9.0, streamlit 1.68.0.
