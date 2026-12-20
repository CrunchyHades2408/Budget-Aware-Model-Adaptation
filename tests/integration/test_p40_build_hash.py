"""A-38 (P-40): the build-ID suffix depends on configuration content, not on the line endings of the checkout.

The ``cfg`` fixture writes its temporary config files with ``Path.write_text`` (text mode), so their line endings
are LF on Linux and CRLF on Windows. These tests therefore do not rely on the fixture's line endings: they write
an explicit LF version and an explicit CRLF version of the same logical content with ``write_bytes``, which no
platform translates.
"""
from __future__ import annotations

from pathlib import Path

from budget_adaptation.data.pipeline import PIPELINE_VERSION, build
from budget_adaptation.utils.hashing import normalize_line_endings, sha256_bytes

HOLI = b"2015-03-06,Holi,synthetic,test\n"


def _config_paths(cfg) -> list[Path]:
    return [Path(cfg.repo_path(f)) for f in (cfg.calendar.special_sessions_file, cfg.calendar.holidays_file,
                                             cfg.corporate_actions.registry_file)]


def _lf_content(cfg) -> dict[Path, bytes]:
    """The fixture's logical config content as LF bytes, whatever line endings the fixture wrote."""
    out = {p: normalize_line_endings(p.read_bytes()) for p in _config_paths(cfg)}
    for data in out.values():
        assert b"\r" not in data and data.endswith(b"\n")
    return out


def _write(content: dict[Path, bytes], eol: bytes) -> dict[Path, bytes]:
    """Write every file with the given line ending as raw bytes; return the exact bytes written."""
    written = {}
    for p, lf in content.items():
        data = lf.replace(b"\n", eol)
        p.write_bytes(data)
        assert p.read_bytes() == data                       # no newline translation on any OS
        written[p] = data
    return written


def _suffix(result) -> str:
    return result.build_id.rsplit("-", 1)[1]


def _hashes(result, key: str) -> dict[str, str]:
    return {f["file"]: f[key] for f in result.summary["config_files"]}


def test_crlf_checkout_gives_same_build_suffix(cfg, downloaded):
    """Same logical content with LF and with CRLF: same normalised hashes and same build-ID suffix; the exact-byte
    provenance hashes still differ; building never modifies the config files."""
    assert PIPELINE_VERSION >= "1.2.0"
    lf_content = _lf_content(cfg)

    lf_bytes = _write(lf_content, b"\n")
    for data in lf_bytes.values():
        assert b"\r" not in data                            # explicit LF version
    lf = build(cfg, until="calendar", log=lambda *a: None)
    assert {p: p.read_bytes() for p in lf_bytes} == lf_bytes            # hashing did not modify the files

    crlf_bytes = _write(lf_content, b"\r\n")
    for data in crlf_bytes.values():                        # explicit CRLF version: every newline is CRLF
        assert data.count(b"\r\n") == data.count(b"\n") > 0 and b"\r\r" not in data
    crlf = build(cfg, until="calendar", log=lambda *a: None)
    assert {p: p.read_bytes() for p in crlf_bytes} == crlf_bytes

    assert crlf.build_id != lf.build_id                     # a new, write-once build directory
    assert _suffix(crlf) == _suffix(lf)                     # OS-independent build-ID suffix
    assert _hashes(crlf, "sha256_normalized") == _hashes(lf, "sha256_normalized")
    exact_lf, exact_crlf = _hashes(lf, "sha256"), _hashes(crlf, "sha256")
    assert all(exact_crlf[k] != exact_lf[k] for k in exact_lf)          # provenance records the exact bytes
    assert set(exact_lf.values()) == {sha256_bytes(b) for b in lf_bytes.values()}
    assert set(exact_crlf.values()) == {sha256_bytes(b) for b in crlf_bytes.values()}
    assert set(_hashes(lf, "sha256_normalized").values()) == {sha256_bytes(b) for b in lf_content.values()}


def test_content_change_still_changes_build_suffix(cfg, downloaded):
    """A real content change gives a different normalised hash and suffix, with LF and with CRLF alike."""
    lf_content = _lf_content(cfg)
    holidays = Path(cfg.repo_path(cfg.calendar.holidays_file))
    changed = {**lf_content, holidays: lf_content[holidays] + HOLI}
    assert changed[holidays] != lf_content[holidays]

    _write(lf_content, b"\n")
    base = build(cfg, until="calendar", log=lambda *a: None)
    results = {}
    for eol in (b"\n", b"\r\n"):
        written = _write(changed, eol)
        results[eol] = build(cfg, until="calendar", log=lambda *a: None)
        assert holidays.read_bytes() == written[holidays]                 # not modified by the build
    for r in results.values():
        assert _suffix(r) != _suffix(base)
        rel = [k for k in _hashes(r, "sha256_normalized") if k.endswith(holidays.name)]
        assert len(rel) == 1
        assert _hashes(r, "sha256_normalized")[rel[0]] != _hashes(base, "sha256_normalized")[rel[0]]
        assert _hashes(r, "sha256_normalized")[rel[0]] == sha256_bytes(changed[holidays])
    assert _suffix(results[b"\n"]) == _suffix(results[b"\r\n"])          # the change, not the line ending, counts
