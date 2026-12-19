"""Write-once file helpers. Raw data and build outputs are never silently overwritten."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pandas as pd


class WriteOnceError(FileExistsError):
    """Raised when code tries to overwrite an existing write-once file."""


def write_once_bytes(path: Path, data: bytes) -> Path:
    """Create ``path`` with ``data``. Fails (never overwrites) if the file already exists."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError as e:
        raise WriteOnceError(f"refusing to overwrite existing file: {path}") from e
    return path


def write_once_text(path: Path, text: str) -> Path:
    return write_once_bytes(path, text.encode("utf-8"))


def write_once_json(path: Path, obj: Any) -> Path:
    return write_once_text(path, json.dumps(obj, indent=1, sort_keys=False, default=str) + "\n")


def write_once_csv(path: Path, df: pd.DataFrame, index: bool = False) -> Path:
    """Write a DataFrame as CSV with full float precision (round-trip safe)."""
    text = df.to_csv(index=index, float_format=None, lineterminator="\n")
    return write_once_text(path, text)


def append_jsonl(path: Path, record: dict) -> None:
    """Append one JSON line (append-only manifests)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, sort_keys=False, default=str) + "\n")
        f.flush()
        os.fsync(f.fileno())


def read_jsonl(path: Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    out = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out
