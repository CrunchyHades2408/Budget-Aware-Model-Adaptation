"""Environment capture for manifests and build records."""
from __future__ import annotations

import datetime as dt
import importlib.metadata as md
import platform
import subprocess
import sys
from pathlib import Path

PACKAGES = ["numpy", "pandas", "pydantic", "pyyaml", "yfinance", "matplotlib", "scipy", "pytest"]


def package_versions(names: list[str] | None = None) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for n in names or PACKAGES:
        try:
            out[n] = md.version(n)
        except md.PackageNotFoundError:
            out[n] = None
    return out


def git_state(root: Path) -> dict:
    def run(*args: str) -> str | None:
        try:
            r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=10)
            return r.stdout.strip() if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None
    status = run("status", "--porcelain")
    return {"commit": run("rev-parse", "HEAD"), "branch": run("rev-parse", "--abbrev-ref", "HEAD"),
            "dirty": None if status is None else bool(status)}


def capture_environment(root: Path | None = None) -> dict:
    env = {"python": sys.version.split()[0], "implementation": platform.python_implementation(),
           "platform": platform.platform(), "machine": platform.machine(),
           "captured_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "packages": package_versions()}
    if root is not None:
        env["git"] = git_state(root)
    return env
