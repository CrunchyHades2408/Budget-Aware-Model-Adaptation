"""Repository and data-directory resolution, with the A-03 'outside OneDrive' guard."""
from __future__ import annotations

import os
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

ENV_DATA_DIR = "BAMA_DATA_DIR"


def repo_root(start: Path | None = None) -> Path:
    """Walk upwards from ``start`` (default: this file) to the folder holding pyproject.toml."""
    p = Path(start or __file__).resolve()
    for cand in [p, *p.parents]:
        if (cand / "pyproject.toml").exists() and (cand / "configs").exists():
            return cand
    raise FileNotFoundError("repository root (pyproject.toml + configs/) not found")


def posix_relpath(path: str | os.PathLike, root: str | os.PathLike) -> str:
    """Canonical serialized form of a file under ``root`` for manifests, reports and CSV provenance:
    relative to ``root`` and '/'-separated on every operating system (``raw/nse/manual/x.zip``, never
    ``raw\\nse\\manual\\x.zip`` and never an absolute, machine-specific path). Raises ValueError if ``path``
    is not inside ``root``. Pure Windows paths are accepted, so the conversion is testable on any OS."""
    p = path if isinstance(path, PurePath) else Path(path)
    rel = p.relative_to(type(p)(root))
    s = rel.as_posix()
    if s in ("", ".") or ".." in PurePosixPath(s).parts:
        raise ValueError(f"{path} is not a file inside {root}")
    return s


def check_relative_posix(s: str) -> str:
    """Validate a path written in a config/registry (e.g. ``raw/nse/circulars/FAOP36862.pdf``): relative,
    '/'-separated, no '..'. pathlib accepts '/' on Windows, so such paths resolve on every OS."""
    t = str(s).strip()
    if not t:
        raise ValueError("empty path")
    if "\\" in t:
        raise ValueError(f"path {t!r} uses backslashes; write it with '/' (e.g. raw/nse/circulars/x.pdf)")
    if PurePosixPath(t).is_absolute() or PureWindowsPath(t).drive or PureWindowsPath(t).is_absolute():
        raise ValueError(f"path {t!r} must be relative to the data directory, not absolute")
    if ".." in PurePosixPath(t).parts:
        raise ValueError(f"path {t!r} must not contain '..'")
    return t


def is_onedrive_path(path: Path) -> bool:
    parts = [x.lower() for x in Path(path).resolve().parts]
    return any(x == "onedrive" or x.startswith("onedrive -") or x.startswith("onedrive-") for x in parts)


def resolve_data_dir(configured: str | os.PathLike, root: Path, allow_onedrive: bool = False) -> Path:
    """Resolve the data directory: env var BAMA_DATA_DIR > config value; relative paths are repo-relative.

    A-03: the active repository and its data live outside OneDrive. A OneDrive data path is refused unless
    ``allow_onedrive`` is set explicitly (sync can corrupt write-once files and manifests).
    """
    raw = os.environ.get(ENV_DATA_DIR) or str(configured)
    p = Path(raw)
    if not p.is_absolute():
        p = (root / p)
    p = p.resolve()
    if is_onedrive_path(p) and not allow_onedrive:
        raise ValueError(f"data directory {p} is inside OneDrive; A-03 requires it outside OneDrive "
                         f"(set {ENV_DATA_DIR} or data.paths.data_dir)")
    return p
