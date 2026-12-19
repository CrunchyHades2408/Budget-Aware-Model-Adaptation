"""A-38 (P-40): the build-ID suffix depends on configuration content, not on the line endings of the checkout."""
from __future__ import annotations

from pathlib import Path

from budget_adaptation.data.pipeline import PIPELINE_VERSION, build
from budget_adaptation.utils.hashing import sha256_file


def _config_paths(cfg) -> list[Path]:
    return [Path(cfg.repo_path(f)) for f in (cfg.calendar.special_sessions_file, cfg.calendar.holidays_file,
                                             cfg.corporate_actions.registry_file)]


def test_crlf_checkout_gives_same_build_suffix(cfg, downloaded):
    assert PIPELINE_VERSION >= "1.2.0"
    lf = build(cfg, until="calendar", log=lambda *a: None)
    exact_lf = {f["file"]: f["sha256"] for f in lf.summary["config_files"]}
    for p in _config_paths(cfg):                                  # simulate a Windows (CRLF) checkout
        data = p.read_bytes()
        assert b"\r\n" not in data
        p.write_bytes(data.replace(b"\n", b"\r\n"))
    crlf = build(cfg, until="calendar", log=lambda *a: None)
    assert crlf.build_id != lf.build_id                           # new, write-once build directory
    assert crlf.build_id.rsplit("-", 1)[1] == lf.build_id.rsplit("-", 1)[1]
    exact_crlf = {f["file"]: f["sha256"] for f in crlf.summary["config_files"]}
    assert all(exact_crlf[k] != exact_lf[k] for k in exact_lf)    # provenance still records the exact bytes
    norm = lambda r: {f["file"]: f["sha256_normalized"] for f in r.summary["config_files"]}
    assert norm(crlf) == norm(lf)
    for p in _config_paths(cfg):
        assert sha256_file(p) in exact_crlf.values()


def test_content_change_still_changes_build_suffix(cfg, downloaded):
    first = build(cfg, until="calendar", log=lambda *a: None)
    holidays = Path(cfg.repo_path(cfg.calendar.holidays_file))
    holidays.write_bytes((holidays.read_bytes() + b"2015-03-06,Holi,synthetic,test\n").replace(b"\n", b"\r\n"))
    second = build(cfg, until="calendar", log=lambda *a: None)
    assert second.build_id.rsplit("-", 1)[1] != first.build_id.rsplit("-", 1)[1]
