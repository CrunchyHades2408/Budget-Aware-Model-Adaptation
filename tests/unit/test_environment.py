"""Phase 3 M2.2: ``utils.environment`` (experiment environment record and single-thread limits).

Native thread pools differ by platform, so pool checks use feature detection:

* OpenBLAS pools are expected for NumPy and SciPy only where their build configuration names an OpenBLAS (the pinned
  wheels on Linux and Windows vendor ``scipy-openblas``; NumPy and SciPy each ship their own copy, distinguishable by
  version). If a build reports another BLAS, the check is skipped with the reason.
* The OpenMP runtime is loaded by scikit-learn's compiled modules: GNU OpenMP (``libgomp``) on Linux, ``vcomp`` on
  Windows, ``libomp`` on macOS. The GNU-specific check is skipped where libgomp is not loaded; the generic OpenMP
  check runs wherever any OpenMP pool is detected.
* Restore checks start from a known state with every pool at two threads (fixture ``two_threads``), so a missing
  restore cannot pass by accident; they are skipped only if no detected pool accepts a limit of two threads.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
import threadpoolctl

from budget_adaptation.synthetic import reproducibility as R
from budget_adaptation.utils import environment as E

TOP_KEYS = {"schema", "numerical_environment", "packages", "thread_env", "thread_pools", "cpu", "pyarrow"}
NUMERICAL_ENV_KEYS = {"os", "os_release", "os_version", "platform", "machine", "byteorder", "python",
                      "python_implementation", "python_compiler", "packages", "numpy_blas"}


@pytest.fixture(scope="module", autouse=True)
def _load_native_pools():
    """Load the BLAS (NumPy, SciPy) and OpenMP (scikit-learn) runtimes so threadpoolctl can see them."""
    import numpy  # noqa: F401
    import scipy.linalg  # noqa: F401
    pytest.importorskip("sklearn.ensemble")


def _walk(obj, path="$"):
    yield path, obj
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk(v, f"{path}[{i}]")


def _threads_by_pool() -> dict[tuple, int]:
    return {(p["user_api"], p["internal_api"], p["prefix"], p["version"]): p["num_threads"]
            for p in E.supported_pools()}


@pytest.fixture()
def two_threads():
    """A known starting state with every pool at two threads, so a missing restore cannot pass unnoticed."""
    with threadpoolctl.threadpool_limits(limits=2):
        state = _threads_by_pool()
        if 2 not in state.values():
            pytest.skip(f"no detected pool accepts a two-thread limit here: {state}")
        yield state


# --------------------------------------------------------------------------------------- environment record
def test_expected_fields():
    env = E.experiment_environment()
    assert set(env) == TOP_KEYS
    assert env["schema"] == "bama.experiment_environment/1"
    assert set(env["packages"]) == set(E.EXPERIMENT_PACKAGES)
    assert {"scikit-learn", "river", "pyarrow", "joblib", "threadpoolctl"} <= set(env["packages"])
    assert set(env["thread_env"]) == set(E.THREAD_ENV_VARS)
    assert set(env["cpu"]) == {"model", "model_source", "logical_cores"}
    assert set(env["pyarrow"]) == {"version", "cpu_count", "io_thread_count", "controlled_by_threadpoolctl"}
    for pool in env["thread_pools"]:
        assert set(pool) == {"user_api", "internal_api", "prefix", "version", "num_threads"}


def test_package_versions_match_installed_distributions():
    import importlib.metadata as md
    env = E.experiment_environment()
    for name, version in env["packages"].items():
        assert version == md.version(name), name


def test_json_safe_without_nan_or_infinity():
    env = E.experiment_environment()
    text = json.dumps(env, allow_nan=False, sort_keys=True)         # raises on NaN / Infinity
    assert json.loads(text) == env
    for path, value in _walk(env):
        assert value is None or isinstance(value, (str, int, bool, dict, list)), f"{path}: {type(value).__name__}"


def test_numerical_environment_wrapped_unchanged():
    env = E.experiment_environment()
    assert env["numerical_environment"] == R.numerical_environment()
    assert set(R.numerical_environment()) == NUMERICAL_ENV_KEYS                      # Phase 2 output shape (A-40)
    assert R.NUMERICAL_PACKAGES == ("numpy", "scipy", "pandas", "pydantic", "pyyaml")


def test_no_file_paths_recorded():
    env = E.experiment_environment()
    for path, value in _walk(env):
        assert not path.endswith(".filepath")
        if isinstance(value, str):
            assert sys.prefix not in value and "site-packages" not in value, path


def test_thread_env_values_reflect_os_environ():
    env = E.experiment_environment()
    assert env["thread_env"] == {k: os.environ.get(k) for k in E.THREAD_ENV_VARS}


def test_cpu_and_pyarrow_records():
    import pyarrow as pa
    env = E.experiment_environment()
    assert env["cpu"]["logical_cores"] == os.cpu_count()
    assert env["cpu"]["model_source"] in {"windows-registry", "proc-cpuinfo", "platform.processor"}
    assert env["pyarrow"] == {"version": pa.__version__, "cpu_count": pa.cpu_count(),
                              "io_thread_count": pa.io_thread_count(), "controlled_by_threadpoolctl": False}


def test_thread_pools_match_threadpoolctl():
    recorded = E.experiment_environment()["thread_pools"]
    live = threadpoolctl.threadpool_info()
    assert len(recorded) == len(live)
    assert sorted((p["user_api"], p["internal_api"], p["num_threads"]) for p in recorded) == \
        sorted((p["user_api"], p["internal_api"], p["num_threads"]) for p in live)


def test_import_is_light():
    """Importing the module pulls in neither the synthetic package nor scikit-learn/joblib (deferred import)."""
    code = ("import sys, budget_adaptation.utils.environment; "
            "print(int('budget_adaptation.synthetic' in sys.modules), int('sklearn' in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split()
    assert out == ["0", "0"]


def test_module_does_not_import_sklearn_or_joblib():
    code = ("import sys, budget_adaptation.utils.environment as e; e.experiment_environment(); "
            "print(int('sklearn' in sys.modules), int('joblib' in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout.split()
    assert out == ["0", "0"]


# -------------------------------------------------------------------------------- platform-specific pools
def _openblas_versions_expected() -> list[tuple[str, str]]:
    import numpy
    import scipy
    expected = []
    for lib, mod in (("numpy", numpy), ("scipy", scipy)):
        try:
            blas = mod.__config__.CONFIG["Build Dependencies"]["blas"]
        except (AttributeError, KeyError, TypeError):
            continue
        if "openblas" in str(blas.get("name", "")).lower() and blas.get("version"):
            expected.append((lib, blas["version"]))
    return expected


def test_openblas_pools_of_numpy_and_scipy_detected_and_limited():
    expected = _openblas_versions_expected()
    if not expected:
        pytest.skip("neither NumPy nor SciPy reports an OpenBLAS build on this platform")
    detected = {p["version"] for p in E.supported_pools() if p["internal_api"] == "openblas"}
    for lib, version in expected:
        assert version in detected, f"{lib} OpenBLAS {version} not detected (detected: {sorted(detected)})"
    with E.single_thread() as report:
        inside = {p["version"]: p["num_threads"] for p in report["pools"] if p["internal_api"] == "openblas"}
        for lib, version in expected:
            assert inside[version] == 1, f"{lib} OpenBLAS {version}"


def test_gnu_openmp_limited_where_loaded():
    if not any(p["prefix"] == "libgomp" for p in E.supported_pools()):
        pytest.skip("GNU OpenMP (libgomp) is not loaded on this platform (Windows wheels use vcomp, macOS libomp); "
                    "covered by test_any_openmp_pool_limited")
    with E.single_thread() as report:
        assert [p["num_threads"] for p in report["pools"] if p["prefix"] == "libgomp"] == [1]


def test_any_openmp_pool_limited():
    if not any(p["user_api"] == "openmp" for p in E.supported_pools()):
        pytest.skip("no OpenMP runtime loaded (scikit-learn's compiled modules did not load one)")
    with E.single_thread() as report:
        assert all(p["num_threads"] == 1 for p in report["pools"] if p["user_api"] == "openmp")


# ------------------------------------------------------------------------------------------ single_thread
def test_every_detected_pool_reports_one_thread_inside():
    pools = E.supported_pools()
    if not pools:
        pytest.skip("no BLAS or OpenMP thread pool detected")
    with E.single_thread() as report:
        assert report["limited_user_apis"] == ["blas", "openmp"]
        assert report["all_single_threaded"] is True
        assert len(report["pools"]) == len(pools)
        assert all(p["num_threads"] == 1 for p in report["pools"])
        assert all(n == 1 for n in _threads_by_pool().values())              # live state agrees with the report
        assert report["pools"] == E.supported_pools()


def test_restored_after_normal_exit(two_threads):
    with E.single_thread() as report:
        assert report["all_single_threaded"] is True
    assert _threads_by_pool() == two_threads


def test_outer_two_thread_limit_restored_after_inner_context(two_threads):
    assert 2 in two_threads.values()
    with E.single_thread() as report:
        assert report["all_single_threaded"] is True
        assert all(n == 1 for n in _threads_by_pool().values())
    assert _threads_by_pool() == two_threads


def test_restored_when_the_body_raises(two_threads):
    class Boom(RuntimeError):
        pass

    with pytest.raises(Boom):
        with E.single_thread():
            assert all(n == 1 for n in _threads_by_pool().values())
            raise Boom("inside single_thread")
    assert _threads_by_pool() == two_threads


def test_nested_contexts(two_threads):
    with E.single_thread() as outer:
        assert outer["all_single_threaded"]
        with E.single_thread() as inner:
            assert inner["all_single_threaded"]
        assert all(n == 1 for n in _threads_by_pool().values())               # still limited by the outer context
    assert _threads_by_pool() == two_threads


def test_environment_variables_never_modified():
    before = dict(os.environ)
    E.experiment_environment()
    with E.single_thread():
        assert dict(os.environ) == before
    with pytest.raises(ValueError):
        with E.single_thread():
            raise ValueError("x")
    assert dict(os.environ) == before


def test_pyarrow_pools_recorded_not_controlled():
    import pyarrow as pa
    before = (pa.cpu_count(), pa.io_thread_count())
    with E.single_thread() as report:
        assert report["pyarrow"]["controlled_by_threadpoolctl"] is False
        assert (report["pyarrow"]["cpu_count"], report["pyarrow"]["io_thread_count"]) == before
        assert (pa.cpu_count(), pa.io_thread_count()) == before
    assert (pa.cpu_count(), pa.io_thread_count()) == before
