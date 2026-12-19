# Windows wheel availability check (2026-12-18)

Command per package and Python version (run in the cloud workspace against PyPI):
`pip download <pkg> --python-version <X.Y> --platform win_amd64 --only-binary=:all: --no-deps`

Result: **all OK** for Python 3.11, 3.12 and 3.13 (win_amd64) for:
numpy, pandas, scikit-learn, river==0.27.0, scipy, matplotlib, pyarrow, streamlit, yfinance, pytest, pyyaml, pydantic.

Versions resolved for 3.12 (latest at check time):
matplotlib 3.11.2, numpy 2.5.5, pandas 3.1.2, pyarrow 26.0.1, pydantic 2.14.4, pytest 9.2.0, pyyaml 6.0.5,
river 0.27.0, scikit-learn 1.10.0, scipy 1.18.1, streamlit 1.68.0, yfinance 1.9.0.

Limitation: top-level packages only (`--no-deps`). Transitive dependencies are resolved and locked in Phase 1 on
the user's Windows machine.
