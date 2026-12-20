"""A-40 reproducibility policy: per-platform byte identity; across platforms identical discrete content and floats
within REL_TOL / ABS_TOL; full-precision values; numerical environment recorded."""
from __future__ import annotations

import csv
import json
import math
import shutil

import pytest

from budget_adaptation.synthetic import generate, load_synthetic_config
from budget_adaptation.synthetic.cli import main
from budget_adaptation.synthetic.io import write_stream
from budget_adaptation.synthetic.reproducibility import (ABS_TOL, REL_TOL, compare_runs, compare_stream,
                                                         floats_agree, numerical_environment)


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    cfg, h = load_synthetic_config()
    cfg = cfg.with_overrides(**{"calibration.n_steps": 100_000, "seed": 2003, "drift.mechanism": "combined",
                                "drift.pattern": "abrupt", "drift.severity": "medium"})
    base = tmp_path_factory.mktemp("repro")
    a = write_stream(generate(cfg, config_file_sha256=h), base / "a")
    b = write_stream(generate(cfg, config_file_sha256=h), base / "b")
    return a, b


def _copy(src, dst):
    shutil.copytree(src, dst)
    return dst


def _edit_csv(path, fn):
    """Rewrite a CSV with fn(column, value_str, row_index) -> new value_str; LF line endings."""
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    head = rows[0]
    for i, r in enumerate(rows[1:]):
        rows[i + 1] = [fn(c, v, i) for c, v in zip(head, r)]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh, lineterminator="\n").writerows(rows)


def _nudge(c, v, i, cols=("return", "close", "high", "low", "oracle_mean", "cond_var")):
    if c in cols and v and i % 3 == 0:
        x = float(v)
        return repr(math.nextafter(math.nextafter(x, math.inf), math.inf))   # 2 units in the last place
    return v


def test_same_platform_runs_are_byte_identical(runs):
    a, b = runs
    r = compare_stream(a, b)
    assert r.byte_identical and r.equivalent
    pa, pb = (json.loads((d / "provenance.json").read_text()) for d in (a, b))
    assert pa["files_sha256"] == pb["files_sha256"]


def test_last_bit_differences_are_equivalent_not_identical(runs, tmp_path):
    a, _ = runs
    c = _copy(a, tmp_path / a.name)
    _edit_csv(c / "stream.csv", _nudge)
    _edit_csv(c / "ground_truth.csv", _nudge)
    meta = json.loads((c / "ground_truth.json").read_text())
    meta["calibration"]["regime_A"]["r2_batch_se"] = math.nextafter(meta["calibration"]["regime_A"]["r2_batch_se"], 1)
    (c / "ground_truth.json").write_text(json.dumps(meta, sort_keys=True, indent=1) + "\n")
    r = compare_stream(a, c)
    assert not r.byte_identical and r.equivalent, [f.problems for f in r.files]
    s = {f.name: f for f in r.files}
    assert s["stream.csv"].n_values_differing > 0 and s["stream.csv"].max_ulps == 2
    assert s["ground_truth.json"].n_values_differing == 1


def test_numeric_difference_beyond_tolerance_is_detected(runs, tmp_path):
    a, _ = runs
    c = _copy(a, tmp_path / a.name)
    _edit_csv(c / "stream.csv", lambda col, v, i: repr(float(v) + 1e-10) if col == "return" and i == 2000 else v)
    r = compare_stream(a, c)
    assert not r.equivalent
    assert any("'return'" in p for f in r.files for p in f.problems)


@pytest.mark.parametrize("column,new", [("regime", "A"), ("volume", "1"), ("segment", "validation")])
def test_discrete_differences_are_detected(runs, tmp_path, column, new):
    a, _ = runs
    c = _copy(a, tmp_path / a.name)
    name = "ground_truth.csv" if column == "regime" else "stream.csv"
    _edit_csv(c / name, lambda col, v, i: new if col == column and i == 2900 else v)
    assert (c / name).read_bytes() != (a / name).read_bytes()            # the edit really changed the file
    r = compare_stream(a, c)
    assert not r.equivalent and any(column in p for f in r.files for p in f.problems)


def test_json_discrete_and_missing_files_detected(runs, tmp_path):
    a, _ = runs
    c = _copy(a, tmp_path / a.name)
    meta = json.loads((c / "ground_truth.json").read_text())
    meta["change_points"] = [meta["change_points"][0] + 1]
    (c / "ground_truth.json").write_text(json.dumps(meta, sort_keys=True, indent=1) + "\n")
    r = compare_stream(a, c)
    assert not r.equivalent and any("change_points" in p for f in r.files for p in f.problems)
    (c / "stream.csv").unlink()
    assert any("missing" in p for f in compare_stream(a, c).files for p in f.problems)


def test_compare_runs_and_cli(runs, tmp_path, capsys):
    a, b = runs
    comps, only = compare_runs(a.parent, b.parent)
    assert len(comps) == 1 and not only and comps[0].byte_identical
    extra = tmp_path / "extra_run"
    _copy(a, extra / a.name)
    (extra / "syn_other").mkdir()
    _, only = compare_runs(a.parent, extra)
    assert only == ["syn_other"]
    assert main(["compare", str(a.parent), str(b.parent)]) == 0
    summary = json.loads(capsys.readouterr().out.strip().splitlines()[-1])["summary"]
    assert summary["equivalent"] and summary["rel_tol"] == REL_TOL and summary["abs_tol"] == ABS_TOL
    bad = tmp_path / "bad_run"
    _copy(a, bad / a.name)
    _edit_csv(bad / a.name / "stream.csv", lambda col, v, i: "99" if col == "volume" and i == 5 else v)
    assert main(["compare", str(a.parent), str(bad)]) == 1


def test_floats_agree_rule():
    assert floats_agree(1.0, math.nextafter(1.0, 2.0))
    assert floats_agree(0.0, 5e-16) and not floats_agree(0.0, 5e-15)          # absolute tolerance near zero
    assert floats_agree(100.0, 100.0 * (1 + 5e-13)) and not floats_agree(100.0, 100.0 * (1 + 5e-12))
    assert floats_agree(math.nan, math.nan) and not floats_agree(math.nan, 0.0)


def test_numerical_environment_recorded(runs):
    env = numerical_environment()
    for k in ("os", "os_release", "platform", "machine", "python", "python_implementation", "packages"):
        assert env[k] is not None, k
    for p in ("numpy", "scipy", "pandas"):
        assert env["packages"][p], p
    prov = json.loads((runs[0] / "provenance.json").read_text())
    assert prov["numerical_environment"]["packages"]["numpy"] == env["packages"]["numpy"]
    assert prov["numerical_environment"]["python"] == env["python"]


def test_full_precision_values_are_written(runs):
    """A-40 item 3: no rounding: every float field reads back to the exact value written (shortest repr)."""
    with open(runs[0] / "stream.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    j = rows[0].index("return")
    vals = [r[j] for r in rows[1:]]
    assert all(repr(float(v)) == v for v in vals)
    assert max(len(v.lstrip("-").replace("0.", "").replace("e", "")) for v in vals) > 12   # not cut to 12 digits
