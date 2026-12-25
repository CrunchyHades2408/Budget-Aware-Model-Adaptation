"""Validated Phase 3 configuration: ``configs/models.yaml``, ``policies.yaml``, ``budgets.yaml`` and
``configs/experiments/phase3_pilot.yaml`` (Phase 3 milestone M1).

Conventions (as in Phase 2): research parameters have **no Python defaults** (the YAML files are their only source),
unknown keys are rejected (``extra="forbid"``) and models are frozen. This module only validates configuration; it
builds no estimator, policy, budget manager or runner.

Guards that must not depend on an editable file are fixed here, from approved decisions:

* real final test period starts 2022-01-01 and validation is 2019-01-01 .. 2021-12-31 (A-21); cross-checked against
  ``configs/data.yaml``;
* synthetic test seeds 2000-2029 and validation seeds 1000-1019 (A-39);
* feedback delays {0, 1, 5, 20} (A-37); cross-checked against ``configs/synthetic_drift.yaml``;
* feature set ``core18_v1`` with exactly the 18 features of ``features.core`` (A-48);
* Phase 3 budget profile: permissive only (A-04, A-43); strict / moderate / relaxed are rejected;
* Phase 3 pilot: validation stage only, test data forbidden (A-50).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from ..utils.hashing import sha256_bytes, sha256_text_normalized
from ..utils.paths import repo_root

# ----------------------------------------------------------------------------------------------- fixed guards
REAL_VALIDATION_START = dt.date(2019, 1, 1)          # A-21
REAL_VALIDATION_END = dt.date(2021, 12, 31)          # A-21
REAL_TEST_START = dt.date(2022, 1, 1)                # A-21: final test stream, reserved (A-50: never in Phase 3)
SYNTHETIC_VALIDATION_SEEDS = range(1000, 1020)       # A-39
SYNTHETIC_TEST_SEEDS = range(2000, 2030)             # A-39: never in Phase 3 (A-50)
APPROVED_DELAYS = (0, 1, 5, 20)                      # A-37
FEATURE_SET = "core18_v1"                            # A-48
N_FEATURES = 18                                      # A-48
PHASE3_POLICIES = ("p0_no_retraining", "p1_periodic", "p2_error_threshold", "p3_drift_detector")  # A-18, A-42
FAMILIES = ("linear", "ridge", "random_forest", "gradient_boosting")                               # spec §5.1
STOCHASTIC_FAMILIES = ("random_forest", "gradient_boosting")                                       # A-44
MAX_MODEL_SEED = 2**32 - 1                           # largest seed scikit-learn accepts as random_state

Family = Literal["linear", "ridge", "random_forest", "gradient_boosting"]
PolicyName = Literal["p0_no_retraining", "p1_periodic", "p2_error_threshold", "p3_drift_detector"]


class ConfigError(ValueError):
    """Configuration files that are individually valid but inconsistent with each other or with approved guards."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _canonical(model: BaseModel) -> str:
    return json.dumps(model.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


# ============================================================================================== models.yaml
class LinearParams(_Strict):
    fit_intercept: bool


class RidgeParams(_Strict):
    alpha: float = Field(gt=0)


class RandomForestParams(_Strict):
    n_estimators: int = Field(ge=1)
    max_depth: int | None = Field(ge=1)
    min_samples_leaf: int = Field(ge=1)
    max_features: float = Field(gt=0, le=1)
    bootstrap: bool
    n_jobs: Literal[1]                       # single thread: reproducible timing (FORECASTING_MODEL_DESIGN §3)


class GradientBoostingParams(_Strict):
    n_estimators: int = Field(ge=1)
    learning_rate: float = Field(gt=0)
    max_depth: int = Field(ge=1)
    subsample: float = Field(gt=0, le=1)
    min_samples_leaf: int = Field(ge=1)


PARAM_MODELS: dict[str, type[_Strict]] = {"linear": LinearParams, "ridge": RidgeParams,
                                          "random_forest": RandomForestParams,
                                          "gradient_boosting": GradientBoostingParams}
ESTIMATORS = {"linear": "LinearRegression", "ridge": "Ridge", "random_forest": "RandomForestRegressor",
              "gradient_boosting": "GradientBoostingRegressor"}


class LinearSpec(_Strict):
    estimator: Literal["LinearRegression"]
    params: LinearParams


class RidgeSpec(_Strict):
    estimator: Literal["Ridge"]
    params: RidgeParams


class RandomForestSpec(_Strict):
    estimator: Literal["RandomForestRegressor"]
    params: RandomForestParams


class GradientBoostingSpec(_Strict):
    estimator: Literal["GradientBoostingRegressor"]
    params: GradientBoostingParams


class FamiliesCfg(_Strict):
    linear: LinearSpec
    ridge: RidgeSpec
    random_forest: RandomForestSpec
    gradient_boosting: GradientBoostingSpec


class TrainingWindowCfg(_Strict):
    rule: Literal["sliding"]
    size: int = Field(ge=1)


class SeedingCfg(_Strict):
    rule: Literal["one_seed_per_run"]
    stochastic_families: list[Family]

    @model_validator(mode="after")
    def _exact(self) -> "SeedingCfg":
        if sorted(self.stochastic_families) != sorted(STOCHASTIC_FAMILIES):
            raise ValueError(f"stochastic_families must be exactly {list(STOCHASTIC_FAMILIES)}")
        return self


class ModelsConfig(_Strict):
    schema_version: Literal[1]
    feature_set: Literal["core18_v1"]
    preprocessing: Literal["standard_scaler"]
    training_window: TrainingWindowCfg
    seeding: SeedingCfg
    hyperparameters_fixed_during_retraining: Literal[True]
    reference_forecasts: list[Literal["zero", "train_mean"]]
    families: FamiliesCfg
    tuning_grids: dict[Family, dict[str, list]]

    @model_validator(mode="after")
    def _grids(self) -> "ModelsConfig":
        if sorted(self.reference_forecasts) != ["train_mean", "zero"]:
            raise ValueError("reference_forecasts must be exactly [zero, train_mean] (A-45)")
        if set(self.tuning_grids) != set(FAMILIES):
            raise ValueError(f"tuning_grids needs exactly the families {list(FAMILIES)}")
        for fam, grid in self.tuning_grids.items():
            spec = getattr(self.families, fam)
            base = spec.params.model_dump()
            for name, values in grid.items():
                if name not in base:
                    raise ValueError(f"tuning_grids.{fam}.{name} is not a parameter of {fam}")
                if not values or len(set(map(repr, values))) != len(values):
                    raise ValueError(f"tuning_grids.{fam}.{name} must be a non-empty list without duplicates")
                if base[name] not in values:
                    raise ValueError(f"tuning_grids.{fam}.{name} must contain the configured value {base[name]!r}")
                for v in values:                      # every grid point must be a valid parameter value
                    PARAM_MODELS[fam].model_validate({**base, name: v})
        return self

    def family_params(self, family: str) -> dict:
        return getattr(self.families, family).params.model_dump()


# ============================================================================================ policies.yaml
class CommonPolicyCfg(_Strict):
    deploy_every_completed_candidate: Literal[True]
    require_new_labelled_row: Literal[True]
    residual_source: Literal["current_model_revealed"]


class P0Cfg(_Strict):
    pass


class ProfilePeriods(_Strict):
    strict: int = Field(ge=1)
    moderate: int = Field(ge=1)
    relaxed: int = Field(ge=1)


class P1Cfg(_Strict):
    pilot_status: Literal["provisional"]       # A-53: pilot setting derived from the design, not selected
    pilot_period_sessions: int = Field(ge=1)
    profile_periods: ProfilePeriods
    sensitivity_grid: list[int]

    @model_validator(mode="after")
    def _grid(self) -> "P1Cfg":
        if self.pilot_period_sessions not in self.sensitivity_grid:
            raise ValueError("p1 pilot_period_sessions must lie in the sensitivity grid")
        if any(p < 1 for p in self.sensitivity_grid) or self.sensitivity_grid != sorted(set(self.sensitivity_grid)):
            raise ValueError("p1 sensitivity_grid must be increasing positive integers")
        return self


class P2Setting(_Strict):
    tau_e: float = Field(gt=0)
    n_e: int = Field(ge=1)


class P2Grid(_Strict):
    tau_e: list[float]
    n_e: list[int]


class P2Cfg(_Strict):
    min_new_factor: Literal[2]
    pilot_status: Literal["provisional"]       # A-50: preliminary pilot setting, not selected
    pilot: P2Setting
    grid: P2Grid

    @model_validator(mode="after")
    def _grid(self) -> "P2Cfg":
        for v in self.grid.tau_e:
            P2Setting(tau_e=v, n_e=1)
        for v in self.grid.n_e:
            P2Setting(tau_e=1.0, n_e=v)
        if self.pilot.tau_e not in self.grid.tau_e or self.pilot.n_e not in self.grid.n_e:
            raise ValueError("p2 pilot setting must be a point of the grid")
        return self


class AdwinParams(_Strict):
    delta: float = Field(gt=0, lt=1)
    grace_period: int = Field(ge=1)
    clock: int = Field(ge=1)
    max_buckets: int = Field(ge=1)
    min_window_length: int = Field(ge=1)


class PageHinkleyParams(_Strict):
    mode: Literal["up"]                        # EXPERIMENTAL_PROTOCOL §1 / A-23
    threshold: float = Field(gt=0)
    delta: float = Field(ge=0)
    min_instances: int = Field(ge=1)
    alpha: float = Field(gt=0, le=1)


class P3Pilot(_Strict):
    adwin: AdwinParams
    page_hinkley: PageHinkleyParams


class AdwinGrid(_Strict):
    delta: list[float]
    grace_period: list[int]


class PageHinkleyGrid(_Strict):
    threshold: list[float]
    delta: list[float]


class P3Grid(_Strict):
    adwin: AdwinGrid
    page_hinkley: PageHinkleyGrid


class P3Cfg(_Strict):
    input: Literal["abs_residual"]
    trigger: Literal["on_drift_detected"]
    reset_after_deployment: Literal[True]
    selection_tie_break: Literal["adwin"]
    pilot_status: Literal["provisional"]       # A-50, A-53: pilot settings incl. written-out River defaults
    pilot: P3Pilot
    grid: P3Grid

    @model_validator(mode="after")
    def _grid(self) -> "P3Cfg":
        a, ph = self.pilot.adwin, self.pilot.page_hinkley
        for d in self.grid.adwin.delta:
            AdwinParams.model_validate({**a.model_dump(), "delta": d})
        for g in self.grid.adwin.grace_period:
            AdwinParams.model_validate({**a.model_dump(), "grace_period": g})
        for t in self.grid.page_hinkley.threshold:
            PageHinkleyParams.model_validate({**ph.model_dump(), "threshold": t})
        for d in self.grid.page_hinkley.delta:
            PageHinkleyParams.model_validate({**ph.model_dump(), "delta": d})
        if a.delta not in self.grid.adwin.delta or a.grace_period not in self.grid.adwin.grace_period:
            raise ValueError("p3 ADWIN pilot setting must be a point of the grid")
        if ph.threshold not in self.grid.page_hinkley.threshold or ph.delta not in self.grid.page_hinkley.delta:
            raise ValueError("p3 Page-Hinkley pilot setting must be a point of the grid")
        return self

    def grid_size(self) -> int:
        g = self.grid
        return (len(g.adwin.delta) * len(g.adwin.grace_period)
                + len(g.page_hinkley.threshold) * len(g.page_hinkley.delta))


class PoliciesConfig(_Strict):
    schema_version: Literal[1]
    common: CommonPolicyCfg
    p0_no_retraining: P0Cfg
    p1_periodic: P1Cfg
    p2_error_threshold: P2Cfg
    p3_drift_detector: P3Cfg


# ============================================================================================= budgets.yaml
class PermissiveProfile(_Strict):
    max_deployments: None                      # K = infinity, written as null (no JSON infinity)
    max_charged_seconds: None                  # B = infinity
    enforcement: Literal["none"]


class BudgetProfiles(_Strict):
    permissive: PermissiveProfile              # the only profile accepted in Phase 3 (A-04)


class AccountingCfg(_Strict):
    clock: Literal["perf_counter"]
    charged_interval: Literal["pipeline_fit"]
    initial_fit_charged: Literal[False]
    failed_fit_charged: Literal[True]
    threads: Literal[1]


class BudgetsConfig(_Strict):
    schema_version: Literal[1]
    scope: Literal["per_stream"]               # A-43
    profile: Literal["permissive"]             # A-04, A-42
    profiles: BudgetProfiles
    accounting: AccountingCfg


# =========================================================================================== pilot experiment
class ConfigRefs(_Strict):
    models: str
    policies: str
    budgets: str
    data: str
    synthetic: str


ModelSeed = Annotated[StrictInt, Field(ge=0, le=MAX_MODEL_SEED)]


class ModelSeeds(_Strict):
    """Model estimator random seeds (A-44, values A-53). They set ``random_state`` of the stochastic estimators and
    are **independent of the synthetic data-generation seeds** (``synthetic.seeds``), which they never change.
    One seed per data kind: every comparable run (all policies and delays of a stream x family) uses the same seed,
    and each run reuses it for every (re)fit. Both keys are required; ``null`` means pending and blocks execution.
    Strict integers only (no strings, floats or booleans)."""
    real: ModelSeed | None
    synthetic: ModelSeed | None


class Period(_Strict):
    start: dt.date
    end: dt.date


class RealPilot(_Strict):
    build_id: str = Field(pattern=r"^build-\d{8}T\d{6}Z-[0-9a-f]{8}$")
    stocks: list[str]
    families: list[Family]
    period: Period

    @model_validator(mode="after")
    def _validation_only(self) -> "RealPilot":
        p = self.period
        if not (REAL_VALIDATION_START <= p.start <= p.end <= REAL_VALIDATION_END):
            raise ValueError(f"real pilot period must lie inside the validation stream {REAL_VALIDATION_START} .. "
                             f"{REAL_VALIDATION_END} (A-21, A-50); got {p.start} .. {p.end}")
        if p.end >= REAL_TEST_START:
            raise ValueError("the real final test period (from 2022-01-01) is forbidden in Phase 3 (A-50)")
        if len(set(self.stocks)) != len(self.stocks) or len(set(self.families)) != len(self.families):
            raise ValueError("duplicate stocks or families")
        return self


class Scenario(_Strict):
    name: str = Field(pattern=r"^[a-z0-9_]+$")
    mechanism: Literal["none", "concept", "covariate", "volatility", "combined"]
    pattern: Literal["none", "abrupt", "gradual", "recurring"]
    severity: Literal["none", "low", "medium", "high"]


class SmokeCheck(_Strict):
    seeds: list[int]
    scenarios: list[str]
    families: list[Family]


class SyntheticPilot(_Strict):
    seeds: list[int]
    placement_segment: Literal["validation"]   # A-39: validation seeds carry their drift in the validation segment
    scenarios: list[Scenario]
    families: list[Family]
    smoke_check: SmokeCheck

    @model_validator(mode="after")
    def _seeds(self) -> "SyntheticPilot":
        for s in self.seeds + self.smoke_check.seeds:
            if s in SYNTHETIC_TEST_SEEDS:
                raise ValueError(f"synthetic test seed {s} is forbidden in Phase 3 (A-39, A-50)")
            if s not in SYNTHETIC_VALIDATION_SEEDS:
                raise ValueError(f"seed {s} is not a synthetic validation seed (1000-1019, A-39)")
        if len(set(self.seeds)) != len(self.seeds):
            raise ValueError("duplicate synthetic seeds")
        names = [sc.name for sc in self.scenarios]
        if len(set(names)) != len(names):
            raise ValueError("duplicate scenario names")
        if not set(self.smoke_check.seeds) <= set(self.seeds):
            raise ValueError("smoke_check seeds must be pilot seeds")
        if not set(self.smoke_check.scenarios) <= set(names):
            raise ValueError("smoke_check scenarios must be pilot scenarios")
        return self


class PilotConfig(_Strict):
    schema_version: Literal[1]
    experiment_id: str = Field(pattern=r"^[a-z0-9_]+$")
    purpose: Literal["pilot"]
    stage: Literal["validation"]               # A-50: the only stage in Phase 3
    test_data_access: Literal["forbidden"]     # A-50
    configs: ConfigRefs
    policies: list[PolicyName]
    delays: list[int]
    budget_profile: Literal["permissive"]
    model_seeds: ModelSeeds
    real: RealPilot
    synthetic: SyntheticPilot

    @model_validator(mode="after")
    def _lists(self) -> "PilotConfig":
        if len(set(self.policies)) != len(self.policies):
            raise ValueError("duplicate policies")
        if not self.delays or any(d not in APPROVED_DELAYS for d in self.delays) \
                or len(set(self.delays)) != len(self.delays):
            raise ValueError(f"delays must be distinct values from {list(APPROVED_DELAYS)} (A-37)")
        return self

    def pending_items(self) -> list[str]:
        """Settings that must be decided before any pilot run (None = not yet approved)."""
        out = []
        if self.model_seeds.real is None:
            out.append("model_seeds.real")
        if self.model_seeds.synthetic is None:
            out.append("model_seeds.synthetic")
        return out


# ================================================================================================== bundle
class Phase3Config(BaseModel):
    """All Phase 3 configuration, cross-checked. ``file_sha256`` holds line-ending-normalised hashes (A-38)."""
    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    models: ModelsConfig
    policies: PoliciesConfig
    budgets: BudgetsConfig
    pilot: PilotConfig
    file_sha256: dict[str, str]

    def canonical_json(self) -> str:
        return json.dumps({"models": json.loads(_canonical(self.models)),
                           "policies": json.loads(_canonical(self.policies)),
                           "budgets": json.loads(_canonical(self.budgets)),
                           "pilot": json.loads(_canonical(self.pilot))}, sort_keys=True, separators=(",", ":"))

    def sha256(self) -> str:
        return sha256_bytes(self.canonical_json().encode("utf-8"))

    def assert_ready_to_run(self) -> None:
        pending = self.pilot.pending_items()
        if pending:
            raise ConfigError(f"pilot settings still pending approval: {pending}")


def _yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_models_config(path: str | Path | None = None) -> ModelsConfig:
    return ModelsConfig.model_validate(_yaml(Path(path) if path else repo_root() / "configs" / "models.yaml"))


def load_policies_config(path: str | Path | None = None) -> PoliciesConfig:
    return PoliciesConfig.model_validate(_yaml(Path(path) if path else repo_root() / "configs" / "policies.yaml"))


def load_budgets_config(path: str | Path | None = None) -> BudgetsConfig:
    return BudgetsConfig.model_validate(_yaml(Path(path) if path else repo_root() / "configs" / "budgets.yaml"))


def default_pilot_path(root: Path | None = None) -> Path:
    return (root or repo_root()) / "configs" / "experiments" / "phase3_pilot.yaml"


def load_phase3_config(pilot_path: str | Path | None = None, root: str | Path | None = None) -> Phase3Config:
    """Load the pilot file and the files it references; validate each and cross-check them together."""
    from ..data.config import load_config as load_data_config
    from ..features.core import FEATURES
    from ..synthetic.config import load_synthetic_config

    root = Path(root) if root else repo_root()
    pilot_path = Path(pilot_path) if pilot_path else default_pilot_path(root)
    pilot = PilotConfig.model_validate(_yaml(pilot_path))
    refs = {k: root / v for k, v in pilot.configs.model_dump().items()}
    models = load_models_config(refs["models"])
    policies = load_policies_config(refs["policies"])
    budgets = load_budgets_config(refs["budgets"])
    data = load_data_config(refs["data"], root=root)
    synth, _ = load_synthetic_config(refs["synthetic"])

    # ---- cross-checks against approved guards and the Phase 1 / Phase 2 configurations (read only)
    if len(FEATURES) != N_FEATURES or models.feature_set != FEATURE_SET or data.features.set != FEATURE_SET:
        raise ConfigError("feature set must be core18_v1 with 18 features in models.yaml, data.yaml and code (A-48)")
    part = data.partitions
    if (part.validation_start, part.validation_end, part.test_start) != (REAL_VALIDATION_START, REAL_VALIDATION_END,
                                                                         REAL_TEST_START):
        raise ConfigError("configs/data.yaml partitions differ from the approved A-21 boundaries")
    if tuple(synth.feedback.delays) != APPROVED_DELAYS:
        raise ConfigError("configs/synthetic_drift.yaml delays differ from the approved A-37 set")
    universe = [s.symbol for s in data.universe.stocks]
    if sorted(pilot.real.stocks) != sorted(universe):
        raise ConfigError(f"real pilot stocks must be the approved universe (A-10): {universe}")
    if pilot.budget_profile != budgets.profile:
        raise ConfigError("pilot budget_profile differs from configs/budgets.yaml profile")
    for sc in pilot.synthetic.scenarios:          # every scenario must be a valid generator setting
        synth.with_overrides(**{"drift.mechanism": sc.mechanism, "drift.pattern": sc.pattern,
                                "drift.severity": sc.severity,
                                "drift.placement.segment": pilot.synthetic.placement_segment})

    hashes = {"pilot": sha256_text_normalized(pilot_path)}
    hashes.update({k: sha256_text_normalized(p) for k, p in refs.items()})
    return Phase3Config(models=models, policies=policies, budgets=budgets, pilot=pilot, file_sha256=hashes)
