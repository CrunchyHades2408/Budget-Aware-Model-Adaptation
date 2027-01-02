"""Results folders for the tests of stored runs."""
from __future__ import annotations

import contextlib
import errno
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from budget_adaptation.persistence import runs as R


@contextlib.contextmanager
def short_folder():
    """A new temporary folder with a short path: Windows limits the path of a run file to 259 characters."""
    root = Path(tempfile.mkdtemp(prefix="m3h")).resolve()
    try:
        yield root
    finally:
        shutil.rmtree(root)


def _readable(path: Path) -> None:
    """Windows refuses to read a ``.lock`` that is held, by this process too. Here every system does, so that a test which tries it
    fails everywhere and not only on Windows."""
    if os.name != "nt" and path.name == R._LOCK:
        with path.open("rb") as f:
            try:
                R._lock(f.fileno())
            except BlockingIOError as e:
                raise PermissionError(errno.EACCES, "the lock is held: use snapshot() for an open results folder", str(path)) from e


def contents(folder: Path) -> dict[str, bytes]:
    """Every file with its bytes. For a results folder that is open, use ``snapshot``: its ``.lock`` cannot be read while it is held."""
    out = {}
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            _readable(p)
            out[p.relative_to(folder).as_posix()] = p.read_bytes()
    return out


def snapshot(results) -> dict[str, bytes | int]:
    """Every file of an open results folder with its bytes; for ``.lock`` of the folder itself its size and file time.

    The fixture holds the lock of the results folder during the whole test. Windows locks a byte of ``.lock`` against
    every other handle, this process included, so its bytes cannot be read then. Only this one path is treated
    differently; it is not left out, and any other file that cannot be read is an error. The file is always empty, so
    size and time describe it completely. That the lock itself works is tested separately (test_pilot, test_version1_repeats).
    """
    lock = results.root / R._LOCK
    results.require_lock()
    out: dict[str, bytes | int] = {}
    for p in sorted(results.root.rglob("*")):
        if p.is_file() and p != lock:
            _readable(p)
            out[p.relative_to(results.root).as_posix()] = p.read_bytes()
    state = lock.stat()
    assert state.st_size == 0
    return {**out, ".lock": state.st_mtime_ns}


ENTER = """
import sys
from budget_adaptation.persistence.runs import ResultsFolder, StorageError
try:
    with ResultsFolder(sys.argv[1]):
        print("entered")
except StorageError as e:
    print(e)
"""


def enter(root) -> str:
    """What a second process gets when it opens the results folder."""
    source = Path(R.__file__).resolve().parents[2]
    p = subprocess.run([sys.executable, "-B", "-c", ENTER, str(root)], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(source)})
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()
