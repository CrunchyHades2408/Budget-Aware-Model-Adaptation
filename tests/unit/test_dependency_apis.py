"""Phase 3 M2.1: dependency and API validation for the pinned modelling and monitoring libraries.

Checks that the installed versions equal the approved Windows lock, that ``threadpoolctl`` is a declared direct
dependency (D-1) and ``joblib`` is not, that the four configured scikit-learn estimators (``configs/models.yaml``)
accept the configured parameters and every tuning-grid point, and that River 0.27.0's ADWIN and Page-Hinkley accept
the configured pilot and grid settings and behave as the Phase 3 configuration assumes.

No model is fitted here (estimator construction only; fitting is M4) and no data is read.
"""
from __future__ import annotations

import importlib.metadata as md
import inspect
import re

import numpy as np
import pytest

from budget_adaptation.experiments import config as C
from budget_adaptation.utils.paths import repo_root

sklearn_linear = pytest.importorskip("sklearn.linear_model")
sklearn_ensemble = pytest.importorskip("sklearn.ensemble")
river_drift = pytest.importorskip("river.drift")

ESTIMATOR_CLASSES = {                      # names must equal configs/models.yaml `estimator` (C.ESTIMATORS)
    "linear": sklearn_linear.LinearRegression,
    "ridge": sklearn_linear.Ridge,
    "random_forest": sklearn_ensemble.RandomForestRegressor,
    "gradient_boosting": sklearn_ensemble.GradientBoostingRegressor,
}
LOCK = repo_root() / "requirements" / "lock-py312-win_amd64.txt"


def _lock_pins() -> dict[str, str]:
    pins = {}
    for line in LOCK.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Za-z0-9_.\-]+)==([^\s\\]+)", line)
        if m:
            pins[m.group(1).lower().replace("_", "-")] = m.group(2)
    return pins


@pytest.fixture(scope="module")
def models() -> C.ModelsConfig:
    return C.load_models_config()


@pytest.fixture(scope="module")
def policies() -> C.PoliciesConfig:
    return C.load_policies_config()


# ------------------------------------------------------------------------------------------------ versions
@pytest.mark.parametrize("dist", ["scikit-learn", "river", "pyarrow", "joblib", "threadpoolctl",
                                  "numpy", "scipy", "pandas", "pydantic", "pyyaml"])
def test_installed_versions_equal_the_lock(dist):
    pins = _lock_pins()
    assert dist in pins, f"{dist} is not pinned in the lock"
    assert md.version(dist) == pins[dist], f"{dist}: installed {md.version(dist)}, lock {pins[dist]}"


def test_key_pins():
    pins = _lock_pins()
    assert (pins["scikit-learn"], pins["river"], pins["pyarrow"], pins["joblib"], pins["threadpoolctl"]) == \
        ("1.10.0", "0.27.0", "26.0.1", "1.6.0", "3.8.0")


def test_threadpoolctl_declared_and_joblib_not():                                     # D-1
    deps = md.requires("budget-adaptation") or []
    names = {re.split(r"[\s<>=!;\[]", d, maxsplit=1)[0].lower() for d in deps if "extra ==" not in d}
    assert "threadpoolctl" in names
    assert "joblib" not in names
    text = (repo_root() / "pyproject.toml").read_text(encoding="utf-8")
    assert '"threadpoolctl>=3.1"' in text
    assert "joblib" not in text


# --------------------------------------------------------------------------------- scikit-learn estimators
def test_estimator_classes_match_config(models):
    for fam, cls in ESTIMATOR_CLASSES.items():
        assert getattr(models.families, fam).estimator == cls.__name__ == C.ESTIMATORS[fam]


@pytest.mark.parametrize("family", list(ESTIMATOR_CLASSES))
def test_configured_parameters_accepted(models, family):
    params = models.family_params(family)
    cls = ESTIMATOR_CLASSES[family]
    sig = inspect.signature(cls.__init__).parameters
    assert set(params) <= set(sig), f"{family}: unknown constructor arguments {set(params) - set(sig)}"
    est = cls(**params)
    got = est.get_params()
    assert {k: got[k] for k in params} == params


@pytest.mark.parametrize("family", list(ESTIMATOR_CLASSES))
def test_every_grid_point_accepted(models, family):
    base = models.family_params(family)
    grid = models.tuning_grids[family]
    for name, values in grid.items():
        for v in values:
            est = ESTIMATOR_CLASSES[family](**{**base, name: v})
            assert est.get_params()[name] == v


def test_random_state_handling(models):
    """random_state is injected only for the configured stochastic families (A-44); the others are deterministic."""
    assert sorted(models.seeding.stochastic_families) == ["gradient_boosting", "random_forest"]
    for fam in models.seeding.stochastic_families:
        est = ESTIMATOR_CLASSES[fam](**models.family_params(fam), random_state=42)
        assert est.get_params()["random_state"] == 42
        assert "random_state" not in models.family_params(fam)        # comes from the run seed, not the config
    assert "random_state" not in ESTIMATOR_CLASSES["linear"]().get_params()
    # Ridge accepts random_state, but only its sag/saga solvers use it; the configured Ridge keeps solver="auto"
    ridge = ESTIMATOR_CLASSES["ridge"](**models.family_params("ridge"))
    assert ridge.get_params()["solver"] == "auto" and "solver" not in models.family_params("ridge")


def test_single_thread_parameters(models):
    assert models.family_params("random_forest")["n_jobs"] == 1
    assert "n_jobs" not in ESTIMATOR_CLASSES["gradient_boosting"]().get_params()
    assert "n_jobs" not in models.family_params("linear")          # LinearRegression n_jobs stays at its default


# ---------------------------------------------------------------------------------------- River detectors
DETECTORS = {"adwin": "ADWIN", "page_hinkley": "PageHinkley"}
RIVER_WRITTEN_OUT = {"adwin": ("clock", "max_buckets", "min_window_length"),
                     "page_hinkley": ("min_instances", "alpha")}


def _detector(kind: str, params: dict):
    return getattr(river_drift, DETECTORS[kind])(**params)


def _pilot(policies, kind: str) -> dict:
    return getattr(policies.p3_drift_detector.pilot, kind).model_dump()


def _first_alarm(det, xs) -> int | None:
    for i, x in enumerate(xs):
        det.update(float(x))
        if det.drift_detected:
            return i
    return None


@pytest.mark.parametrize("kind", list(DETECTORS))
def test_pilot_settings_accepted(policies, kind):
    params = _pilot(policies, kind)
    sig = inspect.signature(getattr(river_drift, DETECTORS[kind]).__init__).parameters
    assert set(params) <= set(sig), f"{kind}: unknown arguments {set(params) - set(sig)}"
    det = _detector(kind, params)
    assert det.drift_detected is False
    for k, v in params.items():
        assert getattr(det, k) == v


@pytest.mark.parametrize("kind", list(DETECTORS))
def test_written_out_parameters_equal_river_defaults(policies, kind):
    """The values written out in policies.yaml as [RIVER] are River 0.27.0's constructor defaults (A-53)."""
    sig = inspect.signature(getattr(river_drift, DETECTORS[kind]).__init__).parameters
    params = _pilot(policies, kind)
    for name in RIVER_WRITTEN_OUT[kind]:
        assert params[name] == sig[name].default, f"{kind}.{name}: config {params[name]}, River {sig[name].default}"


def test_every_grid_point_accepted_by_river(policies):
    g = policies.p3_drift_detector.grid
    a, ph = _pilot(policies, "adwin"), _pilot(policies, "page_hinkley")
    n = 0
    for d in g.adwin.delta:
        for gp in g.adwin.grace_period:
            det = _detector("adwin", {**a, "delta": d, "grace_period": gp})
            assert (det.delta, det.grace_period) == (d, gp)
            n += 1
    for t in g.page_hinkley.threshold:
        for d in g.page_hinkley.delta:
            det = _detector("page_hinkley", {**ph, "threshold": t, "delta": d})
            assert (det.threshold, det.delta, det.mode) == (t, d, "up")
            n += 1
    assert n == policies.p3_drift_detector.grid_size() == 18


def test_page_hinkley_mode_up_is_one_sided(policies):
    """mode='up' alarms on an increase of the monitored |residual| mean and not on a decrease (protocol §1)."""
    params = _pilot(policies, "page_hinkley")
    up = _first_alarm(_detector("page_hinkley", params), [0.0] * 200 + [5.0] * 200)
    down = _first_alarm(_detector("page_hinkley", params), [5.0] * 200 + [0.0] * 200)
    assert up is not None and 200 <= up < 400
    assert down is None


STEP = np.r_[np.tile([0.5, 1.5], 250), np.tile([3.5, 4.5], 250)]        # fixed series: mean 1 -> 4 at index 500


@pytest.mark.parametrize("kind", list(DETECTORS))
def test_alarms_are_deterministic_and_repeat_on_a_fresh_instance(policies, kind):
    """Same series -> same first alarm index; a new instance (the reset M7 will use) repeats it exactly."""
    params = _pilot(policies, kind)
    first = _detector(kind, params)
    i1 = _first_alarm(first, STEP)
    i2 = _first_alarm(_detector(kind, params), STEP)
    i3 = _first_alarm(first.clone(), STEP)                     # clone() = fresh detector with the same parameters
    assert i1 is not None and 500 <= i1 < 1000
    assert i1 == i2 == i3


@pytest.mark.parametrize("kind", list(DETECTORS))
def test_no_alarm_before_change(policies, kind):
    params = _pilot(policies, kind)
    assert _first_alarm(_detector(kind, params), STEP[:500]) is None


def test_river_version_is_the_pinned_one():
    import river
    assert river.__version__ == "0.27.0"
