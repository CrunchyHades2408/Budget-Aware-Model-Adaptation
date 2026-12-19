#!/usr/bin/env bash
# Linux/macOS equivalent of scripts/phase1_run.ps1 (reproduction outside Windows; uses the same CLI).
# The lock file targets Windows; here dependencies are installed from pyproject.toml instead.
set -euo pipefail
cd "$(dirname "$0")/.."
stamp=$(date -u +%Y%m%dT%H%M%SZ); mkdir -p data/logs
exec > >(tee "data/logs/phase1_run_${stamp}.log") 2>&1
PY=${PY:-python3.12}
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -m pip install -q -e ".[data,dev]"
.venv/bin/python -m budget_adaptation.data.cli doctor
.venv/bin/python -m pytest -q
[ -n "${DOWNLOAD_ID:-}" ] || .venv/bin/python -m budget_adaptation.data.cli download
out=$(.venv/bin/python -m budget_adaptation.data.cli build ${DOWNLOAD_ID:+--download-id "$DOWNLOAD_ID"}); echo "$out"
bid=$(echo "$out" | sed -n 's/^build_id: //p')
.venv/bin/python -m budget_adaptation.data.cli diagnostics --build-id "$bid"
.venv/bin/python -m budget_adaptation.data.cli show --build-id "$bid"
