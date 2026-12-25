"""Experiment environment record and single-thread limits (Phase 3 M2.2; A-49, A-54, A-40 item 4).

``experiment_environment()`` wraps the unchanged Phase 2 :func:`numerical_environment` and adds what Phase 3 runs need
to record: modelling and monitoring package versions, thread environment variables, native thread pools (without file
paths), CPU model and logical core count, and PyArrow's own CPU and IO thread-pool sizes. Every value is JSON-safe
(str, int, bool, None, lists and dicts of them).

``single_thread()`` limits every native BLAS and OpenMP thread pool that threadpoolctl detects to one thread, reports
the effective limits and restores the previous limits on exit, also when the body raises. It does not read or change
environment variables.

Notes:

* threadpoolctl sees only native libraries already loaded in the process. Pools loaded later (for example the OpenMP
  runtime that scikit-learn's compiled modules load on import) are neither recorded nor limited until they are loaded,
  so callers record the environment and enter ``single_thread()`` after importing the modelling libraries.
* PyArrow's CPU and IO thread pools are **not** controlled by threadpoolctl. They are recorded separately
  (``pyarrow`` block) and ``single_thread()`` leaves them unchanged.
* This module imports neither scikit-learn nor joblib; joblib's version is read from package metadata only.
* ``numerical_environment`` (A-40) is defined in ``synthetic/reproducibility.py`` (Phase 2, unchanged) and is imported
  inside ``experiment_environment()``: the only upward dependency of ``utils`` (SOFTWARE_ARCHITECTURE §3).
"""
from __future__ import annotations

import importlib.metadata as md
import os
import platform
from contextlib import contextmanager
from typing import Iterator

import threadpoolctl

SCHEMA = "bama.experiment_environment/1"

# Distribution names whose versions every Phase 3 run records (kickoff §6; A-49).
EXPERIMENT_PACKAGES = ("numpy", "scipy", "pandas", "pydantic", "pyyaml", "scikit-learn", "river", "pyarrow",
                       "joblib", "threadpoolctl")

# Environment variables that set native thread-pool sizes (recorded, never changed by this module).
THREAD_ENV_VARS = ("OMP_NUM_THREADS", "OMP_THREAD_LIMIT", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                   "BLIS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS")

# threadpoolctl user APIs that single_thread() limits.
SUPPORTED_USER_APIS = ("blas", "openmp")

_POOL_FIELDS = ("user_api", "internal_api", "prefix", "version", "num_threads")


def package_versions(names: tuple[str, ...] = EXPERIMENT_PACKAGES) -> dict[str, str | None]:
    """Installed distribution versions from package metadata (None if not installed); nothing is imported."""
    out: dict[str, str | None] = {}
    for name in names:
        try:
            out[name] = md.version(name)
        except md.PackageNotFoundError:
            out[name] = None
    return out


def thread_env() -> dict[str, str | None]:
    """Current values of the thread environment variables (None if unset)."""
    return {name: os.environ.get(name) for name in THREAD_ENV_VARS}


def thread_pools() -> list[dict]:
    """Native thread pools detected by threadpoolctl, without file paths, in a stable order."""
    pools = []
    for info in threadpoolctl.threadpool_info():
        pool = {k: info.get(k) for k in _POOL_FIELDS}
        pool["num_threads"] = int(pool["num_threads"]) if pool["num_threads"] is not None else None
        pools.append(pool)
    return sorted(pools, key=lambda p: tuple("" if p[k] is None else str(p[k]) for k in _POOL_FIELDS[:4]))


def _cpu_model() -> tuple[str | None, str]:
    system = platform.system()
    if system == "Windows":
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            return str(value).strip(), "windows-registry"
        except OSError:
            pass
    if system == "Linux":
        try:
            with open("/proc/cpuinfo", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.lower().startswith("model name"):
                        return line.split(":", 1)[1].strip(), "proc-cpuinfo"
        except OSError:
            pass
    proc = platform.processor().strip()
    return (proc or None), "platform.processor"


def cpu_info() -> dict:
    model, source = _cpu_model()
    return {"model": model, "model_source": source, "logical_cores": os.cpu_count()}


def pyarrow_threads() -> dict:
    """PyArrow's own CPU and IO thread-pool sizes (not controlled by threadpoolctl)."""
    try:
        import pyarrow as pa
    except ImportError:                                     # pragma: no cover - pyarrow is a declared dependency
        return {"version": None, "cpu_count": None, "io_thread_count": None, "controlled_by_threadpoolctl": False}
    return {"version": pa.__version__, "cpu_count": int(pa.cpu_count()), "io_thread_count": int(pa.io_thread_count()),
            "controlled_by_threadpoolctl": False}


def experiment_environment() -> dict:
    """Environment record for an experiment run (JSON-safe; see the module docstring for what is and isn't seen)."""
    # Deferred import: the A-40 function lives in the Phase 2 package and is wrapped, not moved (Phase 2 code is
    # frozen). Importing it here keeps `import budget_adaptation.utils.environment` free of the synthetic package;
    # SOFTWARE_ARCHITECTURE §3 records this one upward dependency of `utils`.
    from ..synthetic.reproducibility import numerical_environment

    return {
        "schema": SCHEMA,
        "numerical_environment": numerical_environment(),     # Phase 2 function, output unchanged (A-40)
        "packages": package_versions(),
        "thread_env": thread_env(),
        "thread_pools": thread_pools(),
        "cpu": cpu_info(),
        "pyarrow": pyarrow_threads(),
    }


def supported_pools(pools: list[dict] | None = None) -> list[dict]:
    """The detected pools that single_thread() limits (user API blas or openmp)."""
    return [p for p in (thread_pools() if pools is None else pools) if p["user_api"] in SUPPORTED_USER_APIS]


@contextmanager
def single_thread() -> Iterator[dict]:
    """Limit every detected BLAS/OpenMP pool to one thread; yield the effective limits; restore on exit.

    The yielded report: ``{"limited_user_apis": [...], "pools": [...], "all_single_threaded": bool,
    "pyarrow": {...}}``, where ``pools`` are the supported pools as reported *inside* the context. Restoration uses
    threadpoolctl's own record of the previous limits and runs in ``finally``, so it also happens when the body raises;
    nested contexts each restore what they found. Environment variables are not touched; PyArrow pools are recorded
    but not changed.
    """
    limiter = threadpoolctl.threadpool_limits(limits=1, user_api=None)
    try:
        pools = supported_pools()
        yield {"limited_user_apis": list(SUPPORTED_USER_APIS), "pools": pools,
               "all_single_threaded": all(p["num_threads"] == 1 for p in pools),
               "pyarrow": pyarrow_threads()}
    finally:
        limiter.restore_original_limits()
