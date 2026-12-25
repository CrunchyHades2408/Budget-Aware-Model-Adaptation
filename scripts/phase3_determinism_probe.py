"""Phase 3 M2.4 Parquet determinism probe: command-line wrapper.

All logic lives in ``budget_adaptation.persistence.determinism`` (see its docstring for the conditions, the report
and the exit codes). The probe uses fixed synthetic software-test data only and never selects a Parquet variant.

Examples (Windows, from the Phase 3 worktree with .venv-p3; one command per line)::

    .venv-p3\\Scripts\\python.exe scripts\\phase3_determinism_probe.py run
        --out C:\\Users\\ASUS\\projects\\bama-m24-evidence\\windows_<sha> --require-exercised C06,C07
    .venv-p3\\Scripts\\python.exe scripts\\phase3_determinism_probe.py compare
        WIN\\report.json LINUX\\report.json --files-a WIN --files-b LINUX --out comparison.json
"""
import sys

from budget_adaptation.persistence.determinism import main

if __name__ == "__main__":
    sys.exit(main())
