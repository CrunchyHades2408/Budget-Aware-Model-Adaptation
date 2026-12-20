"""Phase 3 M1: configs/models.yaml, policies.yaml, budgets.yaml, experiments/phase3_pilot.yaml.

Approved values are present (A-43-A-52); unknown or missing keys are rejected; Phase 3 accepts only the permissive
budget; the pilot refuses the real test period, test stages and the synthetic test seeds (A-50); files are
cross-checked against configs/data.yaml and configs/synthetic_drift.yaml.
"""
from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from budget_adaptation.experiments import config as C
from budget_adaptation.utils.paths import repo_root

FILES = ["models.yaml", "policies.yaml", "budgets.yaml", "data.yaml", "synthetic_drift.yaml",
         "experiments/phase3_pilot.yaml"]


@pytest.fixture()
def root(tmp_path) -> Path:
    """A temporary repository root holding copies of the configuration files (the originals are never edited)."""
    for f in FILES:
        dst = tmp_path / "configs" / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(repo_root() / "configs" / f, dst)
    return tmp_path


def mutate(root: Path, file: str, fn) -> None:
    p = root / "configs" / file
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    fn(raw)
    p.write_bytes(yaml.safe_dump(raw, sort_keys=False).encode("utf-8"))      # LF on every OS


def load(root: Path) -> C.Phase3Config:
    return C.load_phase3_config(root=root)


@pytest.fixture(scope="module")
def cfg() -> C.Phase3Config:
    return C.load_phase3_config()


# ------------------------------------------------------------------------------------------- approved values
def test_models_approved_values(cfg):                                                   # A-44, A-45, A-48
    m = cfg.models
    assert m.feature_set == "core18_v1" and m.preprocessing == "standard_scaler"
    assert (m.training_window.rule, m.training_window.size) == ("sliding", 750)
    assert m.seeding.rule == "one_seed_per_run"
    assert sorted(m.seeding.stochastic_families) == ["gradient_boosting", "random_forest"]
    assert m.hyperparameters_fixed_during_retraining is True
    assert m.reference_forecasts == ["zero", "train_mean"]
    assert m.family_params("linear") == {"fit_intercept": True}
    assert m.family_params("ridge") == {"alpha": 1.0}
    assert m.family_params("random_forest") == {"n_estimators": 300, "max_depth": None, "min_samples_leaf": 20,
                                                "max_features": 0.33, "bootstrap": True, "n_jobs": 1}
    assert m.family_params("gradient_boosting") == {"n_estimators": 200, "learning_rate": 0.05, "max_depth": 3,
                                                    "subsample": 0.8, "min_samples_leaf": 20}
    assert {f: getattr(m.families, f).estimator for f in C.FAMILIES} == C.ESTIMATORS
    assert m.tuning_grids == {"linear": {}, "ridge": {"alpha": [0.1, 1.0, 10.0, 100.0]},
                              "random_forest": {"min_samples_leaf": [10, 20, 50]},
                              "gradient_boosting": {"n_estimators": [100, 200], "max_depth": [2, 3]}}


def test_policies_approved_values(cfg):                                                 # A-50, A-23, protocol §1
    p = cfg.policies
    assert p.common.deploy_every_completed_candidate and p.common.require_new_labelled_row
    assert p.p1_periodic.pilot_period_sessions == 63
    assert p.p1_periodic.profile_periods.model_dump() == {"strict": 126, "moderate": 63, "relaxed": 21}
    assert p.p1_periodic.sensitivity_grid == [21, 42, 63, 126, 252]
    p2 = p.p2_error_threshold
    assert (p2.min_new_factor, p2.pilot.tau_e, p2.pilot.n_e) == (2, 0.3, 40)
    assert len(p2.grid.tau_e) * len(p2.grid.n_e) == 18
    p3 = p.p3_drift_detector
    assert (p3.input, p3.trigger, p3.reset_after_deployment, p3.selection_tie_break) == \
        ("abs_residual", "on_drift_detected", True, "adwin")
    assert (p3.pilot.adwin.delta, p3.pilot.adwin.grace_period) == (0.002, 30)
    ph = p3.pilot.page_hinkley
    assert (ph.mode, ph.threshold, ph.delta) == ("up", 50.0, 0.005)
    assert p3.grid_size() == 18


def test_budgets_permissive_only(cfg):                                                  # A-04, A-43
    b = cfg.budgets
    assert (b.scope, b.profile) == ("per_stream", "permissive")
    perm = b.profiles.permissive
    assert perm.max_deployments is None and perm.max_charged_seconds is None and perm.enforcement == "none"
    acc = b.accounting
    assert (acc.clock, acc.charged_interval, acc.initial_fit_charged, acc.failed_fit_charged, acc.threads) == \
        ("perf_counter", "pipeline_fit", False, True, 1)


def test_pilot_approved_scope(cfg):                                                     # A-50
    p = cfg.pilot
    assert (p.purpose, p.stage, p.test_data_access, p.budget_profile) == \
        ("pilot", "validation", "forbidden", "permissive")
    assert p.policies == list(C.PHASE3_POLICIES) and p.delays == [0, 5]
    assert p.real.build_id == "build-20261219T135331Z-b39f2445"
    assert (p.real.period.start, p.real.period.end) == (dt.date(2019, 1, 1), dt.date(2021, 12, 31))
    assert p.real.families == list(C.FAMILIES) and len(p.real.stocks) == 10
    assert p.synthetic.seeds == [1000, 1001, 1002, 1003, 1004]
    assert p.synthetic.placement_segment == "validation"
    assert [s.name for s in p.synthetic.scenarios] == ["none", "concept_abrupt_medium", "volatility_abrupt_medium"]
    assert p.synthetic.families == ["ridge", "random_forest"]
    assert set(p.synthetic.families) | set(p.synthetic.smoke_check.families) == set(C.FAMILIES)   # gate G1


def test_fixed_guards_match_approved_decisions():
    assert C.REAL_TEST_START == dt.date(2022, 1, 1)                                     # A-21
    assert (C.REAL_VALIDATION_START, C.REAL_VALIDATION_END) == (dt.date(2019, 1, 1), dt.date(2021, 12, 31))
    assert list(C.SYNTHETIC_TEST_SEEDS) == list(range(2000, 2030))                      # A-39
    assert list(C.SYNTHETIC_VALIDATION_SEEDS) == list(range(1000, 1020))
    assert C.APPROVED_DELAYS == (0, 1, 5, 20)                                           # A-37


def test_model_seeds_loaded(cfg):                                                       # A-44, A-53
    assert (cfg.pilot.model_seeds.real, cfg.pilot.model_seeds.synthetic) == (42, 42)
    assert type(cfg.pilot.model_seeds.real) is int and type(cfg.pilot.model_seeds.synthetic) is int
    assert cfg.pilot.pending_items() == []
    cfg.assert_ready_to_run()                                                           # decided: no error


def test_model_seeds_do_not_change_generation_seeds(cfg):
    """Model estimator seeds are independent of the synthetic data-generation seeds (A-53)."""
    assert cfg.pilot.synthetic.seeds == [1000, 1001, 1002, 1003, 1004]
    assert cfg.pilot.model_seeds.synthetic not in C.SYNTHETIC_TEST_SEEDS


@pytest.mark.parametrize("key", ["real", "synthetic"])
def test_null_model_seed_blocks_execution(root, key):
    mutate(root, "experiments/phase3_pilot.yaml", _set(["model_seeds", key], None))
    c = load(root)                                                                      # loads: null = pending
    assert c.pilot.pending_items() == [f"model_seeds.{key}"]
    with pytest.raises(C.ConfigError, match="pending"):
        c.assert_ready_to_run()


@pytest.mark.parametrize("key", ["real", "synthetic"])
def test_model_seed_key_required(root, key):
    def drop(r):
        del r["model_seeds"][key]
    mutate(root, "experiments/phase3_pilot.yaml", drop)
    with pytest.raises(ValidationError):
        load(root)


@pytest.mark.parametrize("key", ["real", "synthetic"])
@pytest.mark.parametrize("value", ["42", 4.2, 42.0, True, -1, 2**32, "stream_seed", [42]])
def test_model_seed_must_be_valid_integer(root, key, value):
    mutate(root, "experiments/phase3_pilot.yaml", _set(["model_seeds", key], value))
    with pytest.raises(ValidationError):
        load(root)


@pytest.mark.parametrize("value", [0, 7, 2**32 - 1])
def test_model_seed_integer_range_accepted(root, value):
    mutate(root, "experiments/phase3_pilot.yaml", _set(["model_seeds", "real"], value))
    assert load(root).pilot.model_seeds.real == value


def test_pilot_settings_marked_provisional(cfg):                                        # A-50, A-53
    p = cfg.policies
    assert p.p1_periodic.pilot_status == "provisional"
    assert p.p2_error_threshold.pilot_status == "provisional"
    assert p.p3_drift_detector.pilot_status == "provisional"


@pytest.mark.parametrize("policy", ["p1_periodic", "p2_error_threshold", "p3_drift_detector"])
def test_pilot_status_cannot_claim_selected(root, policy):
    mutate(root, "policies.yaml", _set([policy, "pilot_status"], "selected"))
    with pytest.raises(ValidationError):
        load(root)


def test_river_version_pinned():
    """The detector parameters written out in policies.yaml are River 0.27.0 defaults; River must stay pinned."""
    pyproject = (repo_root() / "pyproject.toml").read_text(encoding="utf-8")
    assert '"river==0.27.*"' in pyproject
    lock = (repo_root() / "requirements" / "lock-py312-win_amd64.txt").read_text(encoding="utf-8").splitlines()
    i = next(k for k, line in enumerate(lock) if line.startswith("river=="))
    assert lock[i].split()[0] == "river==0.27.0"
    assert lock[i + 1].strip().startswith("--hash=sha256:")


# ------------------------------------------------------------------------------------- strict key handling
@pytest.mark.parametrize("file,path", [
    ("models.yaml", []), ("models.yaml", ["families", "ridge", "params"]), ("models.yaml", ["training_window"]),
    ("policies.yaml", []), ("policies.yaml", ["p3_drift_detector", "pilot", "adwin"]), ("policies.yaml", ["p0_no_retraining"]),
    ("budgets.yaml", []), ("budgets.yaml", ["profiles", "permissive"]),
    ("experiments/phase3_pilot.yaml", []), ("experiments/phase3_pilot.yaml", ["real"]),
    ("experiments/phase3_pilot.yaml", ["synthetic", "smoke_check"]),
])
def test_unknown_keys_rejected(root, file, path):
    def add(r):
        node = r
        for k in path:
            node = node[k]
        node["unexpected_key"] = 1
    mutate(root, file, add)
    with pytest.raises(ValidationError):
        load(root)


@pytest.mark.parametrize("file,path", [
    ("models.yaml", ["training_window", "size"]), ("models.yaml", ["families", "random_forest", "params", "n_jobs"]),
    ("policies.yaml", ["p2_error_threshold", "pilot"]), ("policies.yaml", ["p3_drift_detector", "pilot", "page_hinkley", "alpha"]),
    ("budgets.yaml", ["accounting", "clock"]), ("experiments/phase3_pilot.yaml", ["model_seeds", "real"]),
])
def test_missing_keys_rejected_no_python_defaults(root, file, path):
    def drop(r):
        node = r
        for k in path[:-1]:
            node = node[k]
        del node[path[-1]]
    mutate(root, file, drop)
    with pytest.raises(ValidationError):
        load(root)


# ----------------------------------------------------------------------------------------- invalid values
def _set(path, value):
    def fn(r):
        node = r
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = value
    return fn


@pytest.mark.parametrize("path,value", [
    (["feature_set"], "core18_v2"),                                               # A-48
    (["preprocessing"], "none"),
    (["training_window", "rule"], "expanding"),                                   # sensitivity only (Phase 5)
    (["seeding", "rule"], "seed_per_fit"),                                        # A-44
    (["seeding", "stochastic_families"], ["random_forest"]),
    (["hyperparameters_fixed_during_retraining"], False),                         # A-44
    (["reference_forecasts"], ["zero"]),                                          # A-45
    (["families", "random_forest", "params", "n_jobs"], 2),                       # single thread
    (["families", "ridge", "params", "alpha"], 0.0),
    (["families", "ridge", "estimator"], "Lasso"),
    (["families", "gradient_boosting", "params", "subsample"], 1.5),
    (["tuning_grids", "ridge", "alpha"], [0.1, 10.0]),                            # must contain the configured 1.0
    (["tuning_grids", "ridge", "solver"], ["auto"]),                              # not a configured parameter
    (["tuning_grids", "random_forest", "min_samples_leaf"], [0, 20]),             # invalid grid point
])
def test_invalid_model_values_rejected(root, path, value):
    mutate(root, "models.yaml", _set(path, value))
    with pytest.raises(ValidationError):
        load(root)


@pytest.mark.parametrize("path,value", [
    (["p3_drift_detector", "pilot", "page_hinkley", "mode"], "both"),             # protocol §1: mode "up"
    (["p3_drift_detector", "selection_tie_break"], "page_hinkley"),               # A-23
    (["p3_drift_detector", "input"], "standardised_residual"),                    # raw |e| for the baseline
    (["p3_drift_detector", "reset_after_deployment"], False),
    (["p3_drift_detector", "pilot", "adwin", "delta"], 0.003),                    # off the grid
    (["p2_error_threshold", "pilot", "tau_e"], 0.25),                             # off the grid
    (["p2_error_threshold", "min_new_factor"], 1),
    (["p1_periodic", "pilot_period_sessions"], 50),                               # not in the sensitivity grid
    (["common", "deploy_every_completed_candidate"], False),
])
def test_invalid_policy_values_rejected(root, path, value):
    mutate(root, "policies.yaml", _set(path, value))
    with pytest.raises(ValidationError):
        load(root)


def test_bama_p4_not_accepted(root):
    mutate(root, "policies.yaml", lambda r: r.update({"p4_baap": {}}))
    with pytest.raises(ValidationError):
        load(root)


# ------------------------------------------------------------------------------------------ budgets
@pytest.mark.parametrize("fn", [
    _set(["profile"], "moderate"),
    _set(["scope"], "shared"),                                                     # A-43
    _set(["profiles", "strict"], {"max_deployments": 10, "max_charged_seconds": 5.8, "enforcement": "hard"}),
    _set(["profiles", "permissive", "max_deployments"], 20),
    _set(["profiles", "permissive", "max_charged_seconds"], 14.6),
    _set(["profiles", "permissive", "enforcement"], "hard"),
    _set(["accounting", "initial_fit_charged"], True),
    _set(["accounting", "failed_fit_charged"], False),                             # spec §8.2
    _set(["accounting", "threads"], 4),
])
def test_non_permissive_budgets_rejected(root, fn):
    mutate(root, "budgets.yaml", fn)
    with pytest.raises(ValidationError):
        load(root)


# --------------------------------------------------------------------------- pilot: test data is refused
@pytest.mark.parametrize("path,value", [
    (["stage"], "test"),
    (["purpose"], "final"),
    (["test_data_access"], "allowed"),
    (["real", "period", "end"], "2022-01-03"),                                     # first real test session
    (["real", "period", "end"], "2026-12-18"),
    (["real", "period", "start"], "2018-12-31"),                                   # initial pool, not validation
    (["synthetic", "seeds"], [1000, 2000]),                                        # synthetic test seed
    (["synthetic", "seeds"], [2029]),
    (["synthetic", "seeds"], [999]),                                               # not a validation seed
    (["synthetic", "smoke_check", "seeds"], [2001]),
    (["synthetic", "placement_segment"], "test"),                                  # A-39
    (["delays"], [0, 3]),                                                          # A-37
    (["delays"], [0, 0]),
    (["policies"], ["p0_no_retraining", "p4_baap"]),                               # BAAP-v1 is Phase 4
    (["budget_profile"], "moderate"),
    (["real", "families"], ["linear", "lasso"]),
    (["model_seeds", "real"], -1),
])
def test_pilot_guards(root, path, value):
    mutate(root, "experiments/phase3_pilot.yaml", _set(path, value))
    with pytest.raises(ValidationError):
        load(root)


def test_guards_do_not_depend_on_editable_files(root):
    """Even an edited data.yaml cannot move the test boundary: the loader refuses inconsistent partitions."""
    mutate(root, "data.yaml", _set(["partitions", "test_start"], "2023-01-01"))
    with pytest.raises(C.ConfigError, match="A-21"):
        load(root)


# --------------------------------------------------------------------------------- cross-file consistency
def test_pilot_stocks_must_be_the_approved_universe(root):
    mutate(root, "experiments/phase3_pilot.yaml", _set(["real", "stocks"], ["INFY", "TCS"]))
    with pytest.raises(C.ConfigError, match="universe"):
        load(root)


def test_pilot_scenarios_must_be_valid_generator_settings(root):
    def bad(r):
        r["synthetic"]["scenarios"][0] = {"name": "broken", "mechanism": "none", "pattern": "abrupt",
                                          "severity": "none"}
        r["synthetic"]["smoke_check"]["scenarios"] = ["broken"]
    mutate(root, "experiments/phase3_pilot.yaml", bad)
    with pytest.raises(ValidationError):
        load(root)


def test_smoke_check_must_use_pilot_seeds_and_scenarios(root):
    mutate(root, "experiments/phase3_pilot.yaml", _set(["synthetic", "smoke_check", "scenarios"], ["other"]))
    with pytest.raises(ValidationError):
        load(root)


def test_synthetic_delays_must_match_a37(root):
    mutate(root, "synthetic_drift.yaml", _set(["feedback", "delays"], [0, 1, 5]))
    with pytest.raises((ValidationError, C.ConfigError)):
        load(root)


# ----------------------------------------------------------------------------------------- hashing (A-38)
def test_file_hashes_ignore_line_endings(root):
    before = load(root).file_sha256
    for f in ["models.yaml", "policies.yaml", "budgets.yaml", "experiments/phase3_pilot.yaml"]:
        p = root / "configs" / f
        p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    after = load(root).file_sha256
    assert after == before
    assert set(before) == {"pilot", "models", "policies", "budgets", "data", "synthetic"}


def test_canonical_hash_is_stable(cfg):
    assert cfg.sha256() == C.load_phase3_config().sha256()
    assert len(cfg.sha256()) == 64
