"""A-38 (P-40): cross-platform configuration hashing.

The exact-byte SHA-256 stays the provenance hash of record; the line-ending-normalised hash makes the same logical
text content hash identically with LF (Linux) and CRLF (Windows) line endings.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from budget_adaptation.utils.hashing import normalize_line_endings, sha256_file, sha256_text_normalized

REPO = Path(__file__).resolve().parents[2]
TEXT = "date,description,source,verification\n2015-01-26,Republic Day,synthetic,test\n"


def _write(path: Path, text: str, eol: str) -> Path:
    path.write_bytes(text.replace("\n", eol).encode("utf-8"))
    return path


def test_lf_and_crlf_have_same_normalized_hash(tmp_path):
    lf = _write(tmp_path / "lf.csv", TEXT, "\n")
    crlf = _write(tmp_path / "crlf.csv", TEXT, "\r\n")
    assert lf.read_bytes() != crlf.read_bytes()
    assert sha256_file(lf) != sha256_file(crlf)                       # exact-byte hash still sees the difference
    assert sha256_text_normalized(lf) == sha256_text_normalized(crlf)
    assert sha256_text_normalized(lf) == sha256_file(lf)              # an LF file: normalised hash == exact hash


def test_real_content_change_changes_normalized_hash(tmp_path):
    a = _write(tmp_path / "a.csv", TEXT, "\r\n")
    b = _write(tmp_path / "b.csv", TEXT.replace("Republic Day", "Republic Day (moved)"), "\r\n")
    c = _write(tmp_path / "c.csv", TEXT + "2015-03-06,Holi,synthetic,test\n", "\n")
    assert len({sha256_text_normalized(p) for p in (a, b, c)}) == 3


def test_only_crlf_pairs_are_normalized():
    assert normalize_line_endings(b"a\r\nb\rc\n\r\n") == b"a\nb\rc\n\n"   # lone CR is content, kept
    raw = b"x\r\ny"
    out = normalize_line_endings(raw)
    assert raw == b"x\r\ny" and out == b"x\ny"                          # input object not modified


def test_hashing_does_not_modify_the_file(tmp_path):
    p = _write(tmp_path / "cfg.csv", TEXT, "\r\n")
    before, mtime = p.read_bytes(), p.stat().st_mtime_ns
    sha256_text_normalized(p)
    sha256_file(p)
    assert p.read_bytes() == before and p.stat().st_mtime_ns == mtime


def test_provenance_format_kept(cfg):
    """config_files() keeps 'file' and exact-byte 'sha256' and adds 'sha256_normalized' (pipeline >= 1.2.0)."""
    from budget_adaptation.data.pipeline import config_files
    for f in config_files(cfg):
        assert set(f) == {"file", "sha256", "sha256_normalized"}
        assert len(f["sha256"]) == 64 and len(f["sha256_normalized"]) == 64
        assert all(ch in "0123456789abcdef" for ch in f["sha256"] + f["sha256_normalized"])
        assert "\\" not in f["file"]
    paths = [cfg.calendar.special_sessions_file, cfg.calendar.holidays_file, cfg.corporate_actions.registry_file]
    exact = {sha256_file(Path(cfg.repo_path(x))) for x in paths}
    assert {f["sha256"] for f in config_files(cfg)} == exact


def _git_available() -> bool:
    return shutil.which("git") is not None and (REPO / ".git").exists()


@pytest.mark.skipif(not _git_available(), reason="needs git and a Git checkout of the repository")
@pytest.mark.parametrize("path", ["configs/data.yaml", "configs/corporate_actions.csv",
                                  "configs/calendar/nse_special_sessions.csv",
                                  "configs/calendar/nse_trading_holidays.csv", "configs/synthetic_drift.yaml"])
def test_gitattributes_forces_lf_for_config_files(path):
    out = subprocess.run(["git", "check-attr", "text", "eol", "--", path], cwd=REPO, capture_output=True,
                         text=True, check=True, env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1"}).stdout
    assert f"{path}: text: set" in out and f"{path}: eol: lf" in out, out
