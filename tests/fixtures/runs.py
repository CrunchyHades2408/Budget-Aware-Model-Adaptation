"""Results folders for the tests of stored runs."""
from __future__ import annotations

import contextlib
import shutil
import tempfile
from pathlib import Path


@contextlib.contextmanager
def short_folder():
    """A new temporary folder with a short path: Windows limits the path of a run file to 259 characters."""
    root = Path(tempfile.mkdtemp(prefix="m3h")).resolve()
    try:
        yield root
    finally:
        shutil.rmtree(root)


def contents(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}
