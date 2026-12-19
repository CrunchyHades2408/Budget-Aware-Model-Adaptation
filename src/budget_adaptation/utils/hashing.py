"""Content hashing helpers (SHA-256)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def normalize_line_endings(data: bytes) -> bytes:
    """Return ``data`` with every CRLF pair replaced by LF (A-38, P-40).

    Only the two-byte sequence ``\r\n`` is changed; a lone ``\r`` or ``\n`` is left as it is. The input bytes are
    not modified (a new object is returned). Used only for *text* configuration files, so that the same logical
    content checked out with Windows (CRLF) or Linux (LF) line endings gives the same hash.
    """
    return data.replace(b"\r\n", b"\n")


def sha256_text_normalized(path: Path) -> str:
    """SHA-256 of a text file after CRLF -> LF normalisation (A-38). Reads the file; never writes it.

    The ordinary :func:`sha256_file` (exact bytes) stays the provenance hash of record; this function gives the
    OS-independent hash used in build IDs and synthetic-configuration hashes from pipeline 1.2.0 on.
    """
    return sha256_bytes(normalize_line_endings(Path(path).read_bytes()))


def stable_hash(obj: Any, length: int = 12) -> str:
    """Deterministic short hash of a JSON-serialisable object (keys sorted)."""
    payload = json.dumps(obj, sort_keys=True, default=str, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(payload)[:length]
