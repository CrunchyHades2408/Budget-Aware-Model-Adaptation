"""Validated Phase 4 configuration: ``baap_v1.yaml``, ``budgets_phase4.yaml`` and ``experiments/phase4_validation.yaml`` (M4d, M4f).

``baap_v1.yaml`` must hold exactly the approved starting values (D-09, A-109): a grid, another ``delta_acc`` or another
detector setting is refused here, so no Phase 5 experiment can start by accident under the name of Phase 4. Data, model
parameters, model seeds and baseline settings come from the unchanged Phase 3 configuration with its guards.
"""
from __future__ import annotations

import importlib.metadata
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml

from ..budget.profiles import PROFILES, load_budgets_phase4
from ..persistence.jsonio import canonical_json_bytes
from ..policies import ErrorThreshold, NoRetraining, PeriodicRetraining
from ..policies.baap import BaapParams, BaapPolicy
from ..policies.base import Policy
from ..utils.hashing import sha256_bytes
from ..utils.paths import repo_root
from .config import (APPROVED_DELAYS, SYNTHETIC_VALIDATION_SEEDS, ConfigError, Family, Phase3Config, _Strict,
                     load_phase3_config)
from .descriptor import descriptor_ref, p3_policy

P4 = BaapPolicy.name
CONFIGURATIONS = ("p0_no_retraining", "p1_periodic", "p2_error_threshold", "p3_adwin", "p3_page_hinkley", P4)


# ------------------------------------------------------------------ BAAP-v1
class DetectorParams(_Strict):
    mode: Literal["up"]
    threshold: float
    delta: float
    min_instances: int
    alpha: float


class DetectorCfg(_Strict):
    kind: Literal["page_hinkley"]
    input: Literal["abs_error_over_volatility"]
    sigma_min: float
    params: DetectorParams


class BaapConfig(_Strict):
    schema_version: Literal[1]
    policy: Literal["p4_baap_v1"]
    status: Literal["starting_values"]
    n_min: int
    n_r: int
    h: int
    c: int
    tau0: float
    kappa: float
    gamma: float
    delta_acc: float
    detector: DetectorCfg


APPROVED_BAAP = {"n_min": 40, "n_r": 40, "h": 40, "c": 20, "tau0": 0.05, "kappa": 0.1, "gamma": 0.5, "delta_acc": 0.01}
APPROVED_DETECTOR = {"sigma_min": 0.0001, "params": {"mode": "up", "threshold": 50.0, "delta": 0.005, "min_instances": 30,
                                                     "alpha": 0.9999}}


def load_baap(path: str | Path | None = None) -> BaapParams:
    path = Path(path) if path else repo_root() / "configs" / "baap_v1.yaml"
    c = BaapConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8"))).model_dump()
    different = [n for n, v in APPROVED_BAAP.items() if c[n] != v]
    different += [f"detector.{n}" for n, v in APPROVED_DETECTOR.items() if c["detector"][n] != v]
    if different:
        raise ConfigError(f"BAAP-v1 in Phase 4 has exactly the approved starting values (A-109); different: {different}")
    d = c["detector"]
    return BaapParams(**{n: c[n] for n in APPROVED_BAAP}, sigma_min=d["sigma_min"], detector=d["kind"], detector_params=d["params"])


def baap_descriptor(policy: BaapPolicy) -> dict:
    """Name, every parameter and the River version, read from the object that runs."""
    p = policy.params
    return {"policy": policy.name, "detector": p.detector, "detector_input": "abs_error_over_volatility",
            "params": {**{n: getattr(p, n) for n in (*APPROVED_BAAP, "sigma_min")}, "detector_params": dict(p.detector_params)},
            "river": importlib.metadata.version("river")}


# ------------------------------------------------------------------ the experiments
class RealA(_Strict):
    stocks: list[str]
    families: list[Family]


class SyntheticA(_Strict):
    scenarios: list[str]
    seeds: list[int]
    families: list[Family]


class SetA(_Strict):
    experiment_id: Literal["phase4_set_a"]
    profiles: list[str]
    delays: list[int]
    real: RealA
    synthetic: SyntheticA


class RealB(_Strict):
    stocks: list[str]
    profiles: dict[Family, list[str]]


class SetB(_Strict):
    experiment_id: Literal["phase4_set_b"]
    delays: list[int]
    real: RealB


class SetC(_Strict):
    repeat_of: Literal["set_b"]
    repeat_stocks: list[str]
    experiment_id: Literal["phase4_set_c"]


class ValidationConfig(_Strict):
    schema_version: Literal[1]
    purpose: Literal["implementation_verification"]
    stage: Literal["validation"]
    test_data_access: Literal["forbidden"]
    phase3_pilot: str
    budgets: str
    baap: str
    configurations: list[str]
    set_a: SetA
    set_b: SetB
    set_c: SetC


@dataclass(frozen=True)
class Phase4Config:
    phase3: Phase3Config
    budgets: dict
    baap: BaapParams
    validation: ValidationConfig

    def canonical_json(self) -> str:
        return json.dumps({"phase3": json.loads(self.phase3.canonical_json()), "budgets": self.budgets,
                           "baap": baap_descriptor(BaapPolicy(self.baap)), "validation": self.validation.model_dump(mode="json")},
                          sort_keys=True, separators=(",", ":"))

    def sha256(self) -> str:
        return sha256_bytes(self.canonical_json().encode("utf-8"))


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise ConfigError(message)


def load_phase4_config(path: str | Path | None = None, root: Path | None = None) -> Phase4Config:
    root = root or repo_root()
    path = Path(path) if path else root / "configs" / "experiments" / "phase4_validation.yaml"
    v = ValidationConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    phase3 = load_phase3_config(root / v.phase3_pilot, root)
    phase3.assert_ready_to_run()
    pilot, a, b, c = phase3.pilot, v.set_a, v.set_b, v.set_c
    _need(tuple(v.configurations) == CONFIGURATIONS, f"configurations must be {list(CONFIGURATIONS)}")
    _need(set(a.real.stocks) <= set(pilot.real.stocks) and b.real.stocks == pilot.real.stocks, "Set B needs the ten approved stocks, in order")
    _need(set(c.repeat_stocks) <= set(b.real.stocks) and len(c.repeat_stocks) > 0, "the repeats must be stocks of Set B")
    _need(set(a.synthetic.scenarios) <= {s.name for s in pilot.synthetic.scenarios}, "unknown scenario")
    _need(all(s in SYNTHETIC_VALIDATION_SEEDS and s in pilot.synthetic.seeds for s in a.synthetic.seeds),
          "only the approved synthetic validation seeds (A-39, A-50)")
    _need(all(d in APPROVED_DELAYS for d in a.delays + b.delays), "delays must be approved ones (A-37)")
    _need({*a.profiles, *(p for ps in b.real.profiles.values() for p in ps)} <= set(PROFILES), "unknown budget profile")
    for values in (a.profiles, a.delays, a.real.stocks, a.real.families, a.synthetic.seeds, a.synthetic.families, b.delays,
                   *b.real.profiles.values()):
        _need(len(values) > 0 and len(set(values)) == len(values), f"empty or repeated entries: {values}")
    return Phase4Config(phase3, load_budgets_phase4(root / v.budgets), load_baap(root / v.baap), v)


def make_policy(config: Phase4Config, name: str, profile: str) -> tuple[Policy, str]:
    """A new policy object and its ``config_ref``. P1 gets the period that belongs to the profile."""
    p = config.phase3.policies
    if name in ("p3_adwin", "p3_page_hinkley"):
        policy = p3_policy(p.p3_drift_detector, name.removeprefix("p3_"))
        return policy, descriptor_ref(policy)
    if name == P4:
        policy = BaapPolicy(config.baap)
        return policy, sha256_bytes(canonical_json_bytes(baap_descriptor(policy)))
    made = {"p0_no_retraining": NoRetraining,
            "p1_periodic": lambda: PeriodicRetraining(getattr(p.p1_periodic.profile_periods, profile)),
            "p2_error_threshold": lambda: ErrorThreshold(p.p2_error_threshold.pilot.tau_e, p.p2_error_threshold.pilot.n_e)}
    _need(name in made, f"{name} is not a policy configuration of Phase 4")
    return made[name](), config.sha256()
