"""Serialized provenance paths are canonical on every OS (B-12, 2026-12-19): relative to the data/repository
root and '/'-separated. Found when the Windows rebuild failed: ``str(p.relative_to(root))`` gives
``raw\\nse\\manual\\x.zip`` on Windows. Windows-style inputs are tested here with ``PureWindowsPath``, which
works on Linux too, so the same assertions run on both systems."""
import hashlib
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

from budget_adaptation.data import corporate_actions as ca
from budget_adaptation.data import nse as nse_mod
from budget_adaptation.utils.paths import check_relative_posix, posix_relpath
from tests.conftest import REPO


def _tool():
    import importlib.util
    spec = importlib.util.spec_from_file_location("nse_validate", REPO / "tools" / "nse_validation" / "nse_validate.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


WIN_CASES = [
    (PureWindowsPath(r"C:\Users\ASUS\projects\bama\data\raw\nse\manual\BhavCopy_NSE_CM_0_0_0_20150612_F_0000.csv.zip"),
     PureWindowsPath(r"C:\Users\ASUS\projects\bama\data"), "raw/nse/manual/BhavCopy_NSE_CM_0_0_0_20150612_F_0000.csv.zip"),
    (PureWindowsPath(r"C:\Users\ASUS\projects\bama\data\raw\yahoo\validation\INFY_x.json"),
     PureWindowsPath(r"C:\Users\ASUS\projects\bama"), "data/raw/yahoo/validation/INFY_x.json"),
    (PurePosixPath("/home/u/bama/data/raw/nse/indices/ind_close_all_12062015.csv"),
     PurePosixPath("/home/u/bama/data"), "raw/nse/indices/ind_close_all_12062015.csv"),
]


def test_old_expression_reproduces_the_windows_failure():
    """The pre-B-12 expression str(p.relative_to(root)) gives backslashes for a Windows path: this is exactly the
    value seen in the failing Windows run (raw\\nse\\manual\\BhavCopy...)."""
    path, root, expected = WIN_CASES[0]
    assert str(path.relative_to(root)) == expected.replace("/", "\\")
    assert posix_relpath(path, root) == expected


@pytest.mark.parametrize("path,root,expected", WIN_CASES)
def test_posix_relpath_is_canonical_for_windows_and_posix_paths(path, root, expected):
    assert posix_relpath(path, root) == expected
    assert _tool().posix_rel(path, root) == expected            # tool and pipeline agree


@pytest.mark.parametrize("path,root", [
    (PureWindowsPath(r"D:\elsewhere\x.zip"), PureWindowsPath(r"C:\Users\ASUS\projects\bama\data")),
    (PurePosixPath("/tmp/x.zip"), PurePosixPath("/home/u/bama/data")),
    (PurePosixPath("/home/u/bama/data"), PurePosixPath("/home/u/bama/data")),     # the root itself is no file
])
def test_posix_relpath_refuses_paths_outside_root(path, root):
    with pytest.raises(ValueError):
        posix_relpath(path, root)
    with pytest.raises(ValueError):
        _tool().posix_rel(path, root)


def test_posix_relpath_on_this_os(tmp_path):
    f = tmp_path / "raw" / "nse" / "manual" / "x.csv"
    f.parent.mkdir(parents=True)
    f.write_text("x")
    assert posix_relpath(f, tmp_path) == "raw/nse/manual/x.csv"
    assert posix_relpath(str(f), str(tmp_path)) == "raw/nse/manual/x.csv"
    assert (tmp_path / posix_relpath(f, tmp_path)).read_text() == "x"         # resolves back to the same file


@pytest.mark.parametrize("value,ok", [
    ("raw/nse/circulars/FAOP36862.pdf", True),
    (r"raw\nse\circulars\FAOP36862.pdf", False),        # backslashes
    (r"C:\Users\ASUS\FAOP36862.pdf", False),            # absolute, drive
    ("C:/Users/ASUS/FAOP36862.pdf", False),             # drive with '/'
    ("/home/u/FAOP36862.pdf", False),                   # absolute POSIX
    ("../outside/FAOP36862.pdf", False),
    ("", False),
])
def test_registry_document_path_must_be_relative_posix(tmp_path, value, ok):
    if ok:
        assert check_relative_posix(value) == value
    else:
        with pytest.raises(ValueError):
            check_relative_posix(value)
    p = tmp_path / "r.csv"
    sha = "a" * 64
    p.write_text(",".join(ca.REGISTRY_COLUMNS) + "\n"
                 f"A,2020-01-02,split,2:1,2,1,,split_ratio,,,,,nse_official,official_cited_not_on_file,ref,"
                 f"\"{value}\",{sha if value else ''},,\n")
    if ok or value == "":
        ca.load_registry(p)
    else:
        with pytest.raises(ValueError, match="document_path"):
            ca.load_registry(p)


def test_nse_file_provenance_is_relative_posix_with_verifiable_sha(tmp_path):
    d = tmp_path / "raw" / "nse" / "manual"
    d.mkdir(parents=True)
    f = d / "ind_close_all_12062015.csv"
    f.write_text("Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,Closing Index Value,"
                 "Points Change,Change(%),Volume,Turnover (Rs. Cr.),P/E,P/B,Div Yield\n"
                 "CNX Nifty,12-06-2015,1,1,1,7982.9,0,0,0,0,0,0,0\n")
    df, files = nse_mod.load_nse_files(tmp_path, "raw/nse/**/*", [], "NIFTY50")
    assert files[0]["file"] == "raw/nse/manual/ind_close_all_12062015.csv"
    assert set(df["source_file"]) == {"raw/nse/manual/ind_close_all_12062015.csv"}
    assert files[0]["sha256"] == hashlib.sha256(f.read_bytes()).hexdigest() == df["source_sha256"].iloc[0]


def test_nse_corporate_action_files_are_relative_not_absolute(tmp_path):
    """Before B-12 the manifest stored the absolute glob path (machine-specific on every OS)."""
    d = tmp_path / "raw" / "nse" / "corporate_actions"
    d.mkdir(parents=True)
    f = d / "CF-CA-INFY.csv"
    f.write_text("SYMBOL,PURPOSE,EX-DATE\nINFY,Dividend - Rs 8 Per Share,30-May-2023\n")
    df, files = ca.load_nse_corporate_actions(tmp_path, "raw/nse/corporate_actions/**/*.csv", ["INFY"])
    assert files[0]["file"] == "raw/nse/corporate_actions/CF-CA-INFY.csv"
    assert not Path(files[0]["file"]).is_absolute() and str(tmp_path) not in files[0]["file"]
    assert files[0]["sha256"] == hashlib.sha256(f.read_bytes()).hexdigest()
    assert df["file"].iloc[0] == "raw/nse/corporate_actions/CF-CA-INFY.csv"


def test_tool_manifest_and_report_paths_are_canonical(tmp_path):
    """The tool's selftest writes NSE files and a report; every 'file' it serializes uses '/'."""
    import json
    tool = _tool()
    root = tmp_path / "root"
    root.mkdir()
    tool.write_once(root / "data/raw/nse/manual/ind_close_all_12062015.csv",
                    b"Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,Closing Index Value,"
                    b"Points Change,Change(%),Volume,Turnover (Rs. Cr.),P/E,P/B,Div Yield\n"
                    b"CNX Nifty,12-06-2015,1,1,1,7982.9,0,0,0,0,0,0,0\n")
    s = tool.validate(root, out_dir=root / "report")
    assert [f["file"] for f in s["nse_files"]] == ["data/raw/nse/manual/ind_close_all_12062015.csv"]
    saved = json.loads((root / "report" / "validation_summary.json").read_text())
    assert all("\\" not in f["file"] for f in saved["nse_files"])
