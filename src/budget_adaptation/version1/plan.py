"""What Version 1 runs: parts, runs, scenarios, budgets and the eight changes of BAAP-v1 (A-119 to A-123).

The plan is ``configs/version1/experiments.yaml``. Its sizes, seeds and roles are also fixed here, so that a changed file is refused and
not carried out. Streams of the reserved test are refused twice: by the role check here and by the unchanged loader of Phase 3.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Literal

import yaml

from ..budget.calibration import Calibration
from ..budget.profiles import PROFILES, ResolvedBudget, parse_request, resolve_budget
from ..experiments.config import SYNTHETIC_TEST_SEEDS, SYNTHETIC_VALIDATION_SEEDS, ConfigError, _Strict
from ..experiments.decision_log_v3 import VARIANT_PREFIX
from ..experiments.phase4_config import CONFIGURATIONS, P4, Phase4Config, baap_descriptor, load_phase4_config, make_policy
from ..experiments.pilot import Streams, load_streams
from ..experiments.storage import SyntheticSource
from ..persistence.jsonio import canonical_json_bytes
from ..policies.base import Policy
from ..policies.baap import BaapPolicy
from ..streams.data import synthetic_stream
from ..synthetic.config import SyntheticConfig, load_synthetic_config
from ..synthetic.generator import generate
from ..utils.hashing import sha256_bytes
from ..utils.paths import repo_root

REAL, SYNTHETIC = "real", "synthetic"
GATE_ROLE, EXPERIMENT_ROLE = "gate_s", "experiments"
STRONG, STRONG_NONE = "concept_abrupt_strong_artificial", "none_strong_signal_artificial"
CORE_SCENARIOS = ("none", "volatility_abrupt_medium", "concept_abrupt_medium", "concept_gradual_medium", "concept_recurring_medium")
LINEAR_AND_FOREST = ("ridge", "random_forest")
THREE = ("ridge", "random_forest", "gradient_boosting")
SEEDS = MappingProxyType({"consumed_design": tuple(range(900, 910)), GATE_ROLE: tuple(range(910, 920)),
                          EXPERIMENT_ROLE: tuple(range(1000, 1010))})
SIGNAL = (0.20, 0.4596)                                     # target R2 and concept severity of the artificial control
STRONG_MARK = "_r2-0p2_"                                    # in the name of every stream with the artificial signal
EXPERIMENT = "v1_{}"


class PlanError(ConfigError):
    """The plan is not the approved one."""


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise PlanError(message)


@dataclass(frozen=True)
class Part:
    """A block of runs that is carried out, or left out, as a whole."""
    name: str
    group: str                                              # X1 to X4, or the gate
    size: int
    essential: bool
    strong: bool                                            # waits for Gate S
    text: str


GATE = Part("gate_s", "Gate S", 120, True, False, "positive control and its counterpart without a change, seeds 910-919")
PARTS = (                                                   # in the order in which they are carried out: essential ones first
    Part("x1_moderate", "X1", 360, True, False, "ten stocks, three families, moderate budget, D=0 and D=5"),
    Part("x3_budgets", "X3", 120, True, False, "ten stocks, gradient boosting, count and time limit separately"),
    Part("x2_strong", "X2", 120, True, True, "artificial positive control, D=0"),
    Part("x2_core", "X2", 600, True, False, "five approved scenarios, D=0"),
    Part("x4_real", "X4", 80, True, False, "eight changes of BAAP-v1 on ten stocks"),
    Part("x1_strict", "X1", 180, False, False, "ten stocks, three families, strict budget, D=0"),
    Part("x2_strong_delay", "X2", 120, False, True, "artificial positive control, D=5"),
    Part("x4_strong", "X4", 80, False, True, "eight changes of BAAP-v1 on the artificial control"))
PART = MappingProxyType({p.name: p for p in (GATE, *PARTS)})
CUT_ORDER = ("x4_strong", "x2_strong_delay", "x1_strict")   # the only parts that may be left out for time, in this order


@dataclass(frozen=True)
class V1Run:
    """One planned run. ``stream``: ("real", stock) or ("synthetic", scenario, seed), as in ``pilot``."""
    part: str
    stream: tuple
    family: str
    delay: int
    budget: str
    configuration: str

    @property
    def name(self) -> str:
        return "|".join(map(str, (self.part, *self.stream, self.family, f"D{self.delay}", self.budget, self.configuration)))


# ------------------------------------------------------------------ the file
class ScenarioCfg(_Strict):
    mechanism: str
    pattern: str
    severity: str
    strong: bool


class BudgetCfg(_Strict):
    k: int | None
    b: float


class V1File(_Strict):
    schema_version: Literal[1]
    stage: Literal["validation"]
    test_data_access: Literal["forbidden"]
    phase4: str
    strong_control: str
    configurations: list[str]
    scenarios: dict[str, ScenarioCfg]
    seeds: dict[str, list[int]]
    budgets: dict[str, BudgetCfg]
    variants: dict[str, dict[str, float | int]]


class StrongFile(_Strict):
    schema_version: Literal[1]
    label: Literal["artificial_positive_control"]
    base: str
    target_r2: float
    concept_delta: float


VARIANTS = MappingProxyType({
    "kappa_zero": {"kappa": 0.0}, "alarm_ignored": {"gamma": 1.0}, "accept_all": {}, "no_cooldown": {"c": 1}, "delta_acc_zero": {"delta_acc": 0.0},
    "delta_acc_two_percent": {"delta_acc": 0.02}, "tau_low": {"tau0": 0.02}, "tau_high": {"tau0": 0.1}})
BUDGETS = MappingProxyType({"ktightbtight": (3, 3.5), "ktightbfree": (3, 60.0), "kfreebtight": (None, 3.5), "kfreebfree": (None, 60.0)})


@dataclass(frozen=True)
class V1Config:
    phase4: Phase4Config
    file: V1File
    strong: StrongFile

    @property
    def phase3(self):
        return self.phase4.phase3

    @property
    def stocks(self) -> list[str]:
        return self.phase3.pilot.real.stocks


def load_v1_config(path: str | Path | None = None, root: Path | None = None) -> V1Config:
    root = root or repo_root()
    path = Path(path) if path else root / "configs" / "version1" / "experiments.yaml"
    f = V1File.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    strong = StrongFile.model_validate(yaml.safe_load((root / f.strong_control).read_text(encoding="utf-8")))
    _need(tuple(f.configurations) == CONFIGURATIONS, f"configurations must be {list(CONFIGURATIONS)}")
    _need({k: tuple(v) for k, v in f.seeds.items()} == dict(SEEDS), "the seed roles are not the approved ones (A-121)")
    used = [s for v in SEEDS.values() for s in v]
    _need(len(set(used)) == len(used) and not set(used) & set(SYNTHETIC_TEST_SEEDS), "a seed has two roles or is reserved for the test")
    _need(set(SEEDS[EXPERIMENT_ROLE]) <= set(SYNTHETIC_VALIDATION_SEEDS), "experiments use approved validation seeds only (A-39)")
    _need(set(f.scenarios) == {*CORE_SCENARIOS, STRONG, STRONG_NONE}
          and {n for n, s in f.scenarios.items() if s.strong} == {STRONG, STRONG_NONE}, "the scenarios are not the approved ones")
    _need(all(n.startswith("_".join((s.mechanism, s.pattern, s.severity)) if s.mechanism != "none" else "none")
              for n, s in f.scenarios.items() if n != STRONG), "a scenario has the name of another one")
    _need({n: (b.k, b.b) for n, b in f.budgets.items()} == dict(BUDGETS), "the custom budgets are not the approved ones")
    _need({n: dict(v) for n, v in f.variants.items()} == dict(VARIANTS), "the changes of BAAP-v1 are not the approved ones")
    _need((strong.target_r2, strong.concept_delta) == SIGNAL, "the artificial control is not the approved one (A-120)")
    return V1Config(load_phase4_config(root / f.phase4, root), f, strong)


# ------------------------------------------------------------------ the runs
def planned_runs(config: V1Config, part: str) -> tuple[V1Run, ...]:
    """The runs of one part. The runs to be compared with each other follow one another."""
    real = [(REAL, s) for s in config.stocks]
    seeds = SEEDS[EXPERIMENT_ROLE]

    def streams(*scenarios: str, role: Sequence[int] = seeds) -> list[tuple]:
        return [(SYNTHETIC, c, s) for c in scenarios for s in role]
    changes = tuple(VARIANT_PREFIX + n for n in config.file.variants)
    p0, p1, p2 = CONFIGURATIONS[:3]
    blocks = {
        "gate_s": [(streams(STRONG, role=SEEDS[GATE_ROLE]), LINEAR_AND_FOREST, (0,), ("moderate",), (p0, p1, p2, P4)),
                   (streams(STRONG_NONE, role=SEEDS[GATE_ROLE]), LINEAR_AND_FOREST, (0,), ("moderate",), (p0, p1))],
        "x1_moderate": [(real, THREE, (0, 5), ("moderate",), CONFIGURATIONS)],
        "x1_strict": [(real, THREE, (0,), ("strict",), CONFIGURATIONS)],
        "x2_core": [(streams(*CORE_SCENARIOS), LINEAR_AND_FOREST, (0,), ("moderate",), CONFIGURATIONS)],
        "x2_strong": [(streams(STRONG), LINEAR_AND_FOREST, (0,), ("moderate",), CONFIGURATIONS)],
        "x2_strong_delay": [(streams(STRONG), LINEAR_AND_FOREST, (5,), ("moderate",), CONFIGURATIONS)],
        "x3_budgets": [(real, ("gradient_boosting",), (0,), tuple(config.file.budgets), (p1, p2, P4))],
        "x4_real": [(real, ("gradient_boosting",), (0,), ("moderate",), changes)],
        "x4_strong": [(streams(STRONG), ("random_forest",), (0,), ("moderate",), changes)]}
    _need(part in blocks, f"unknown part {part!r}")
    runs = tuple(V1Run(part, s, f, d, b, c) for ss, fs, ds, bs, cs in blocks[part] for s in ss for f in fs for d in ds for b in bs for c in cs)
    _need(len(runs) == PART[part].size == len(set(runs)), f"{part} has {len(runs)} runs, approved are {PART[part].size}")
    return runs


def check_roles(runs: Sequence[V1Run]) -> None:
    """Seeds 910-919 belong to the gate, 1000-1009 to the experiments, and no other seed may be used (A-121)."""
    for r in runs:
        if r.stream[0] == SYNTHETIC:
            role = GATE_ROLE if r.part == GATE.name else EXPERIMENT_ROLE
            _need(r.stream[2] in SEEDS[role], f"seed {r.stream[2]} may not be used for {r.part}")


def totals(config: V1Config) -> dict[str, int]:
    """Numbers of the whole plan; raises if they are not the approved ones."""
    runs = [r for p in PARTS for r in planned_runs(config, p.name)]
    _need(len({(r.stream, r.family, r.delay, r.budget, r.configuration) for r in runs}) == len(runs), "two parts contain the same run")
    out = {"unique": len(runs), "essential": sum(p.size for p in PARTS if p.essential), "gate": GATE.size,
           "calibrations": len({(r.stream, r.family) for r in runs})}
    _need(out == {"unique": 1660, "essential": 1280, "gate": 120, "calibrations": 150}, f"the plan has other sizes: {out}")
    return out


# ------------------------------------------------------------------ streams
def scenario_config(config: V1Config, name: str, seed: int) -> SyntheticConfig:
    s = config.file.scenarios[name]
    base, _ = load_synthetic_config(repo_root() / config.strong.base)
    change = {"seed": seed, "drift.mechanism": s.mechanism, "drift.pattern": s.pattern, "drift.severity": s.severity,
              "drift.placement.segment": "validation"}
    if s.strong:
        delta = {**base.severity.concept_delta, "high": config.strong.concept_delta}
        change |= {"signal.target_r2": config.strong.target_r2, "severity.concept_delta": delta}
    return base.with_overrides(**change)


def load_v1_streams(config: V1Config, build: str | Path | None, runs: Sequence[V1Run]) -> Streams:
    """Validation-stage streams. Roles are checked before anything is generated."""
    check_roles(runs)
    out = load_streams(config.phase3, build, [r for r in runs if r.stream[0] == REAL]) if any(r.stream[0] == REAL for r in runs) else {}
    for stream in dict.fromkeys(r.stream for r in runs if r.stream[0] == SYNTHETIC):
        made = generate(scenario_config(config, *stream[1:]))
        out[stream] = synthetic_stream(made), SyntheticSource(made)
    return out


def scenario_name(key: dict) -> str:
    """The scenario of a stored run, with the artificial control under its own name (its stored name is 'concept_abrupt_high')."""
    if key["data_kind"] == REAL:
        return REAL
    return {"concept_abrupt_high": STRONG, "none": STRONG_NONE}.get(key["scenario"], key["scenario"]) if STRONG_MARK in key["stream_id"] else key["scenario"]


# ------------------------------------------------------------------ policies and budgets
class AcceptAll(BaapPolicy):
    """Ablation A3: the candidate is compared and logged as always, and then deployed. All limits stay with the budget manager."""

    def accept(self, result) -> bool:
        super().accept(result)
        self._next_reference = result.skill_candidate
        return True


def make_v1_policy(config: V1Config, run: V1Run) -> tuple[Policy, str]:
    """A new policy object and its ``config_ref``. Without a change it is exactly that of Phase 4."""
    if not run.configuration.startswith(VARIANT_PREFIX):
        return make_policy(config.phase4, run.configuration, run.budget if run.budget in PROFILES else "relaxed")
    name = run.configuration.removeprefix(VARIANT_PREFIX)
    _need(name in config.file.variants, f"unknown change {name!r}")
    kind = type(f"Variant_{name}", (AcceptAll if name == "accept_all" else BaapPolicy,), {"name": run.configuration})
    policy = kind(replace(config.phase4.baap, **config.file.variants[name]))
    return policy, sha256_bytes(canonical_json_bytes(baap_descriptor(policy)))


def budget_for(config: V1Config, calibration: Calibration, stream, name: str) -> ResolvedBudget:
    length = stream.stage_end - stream.stage_start
    if name in PROFILES:
        request = {"profile": name}
    else:
        b = config.file.budgets[name]
        request = {"custom": {"label": name, "max_deployments": length if b.k is None else b.k,
                              "max_charged_seconds": b.b * calibration.tau_ref_s}}
    return resolve_budget(parse_request(request), stream_length=length, tau_ref_s=calibration.tau_ref_s, calibration_sha256=calibration.sha256)


def count(runs: Sequence[V1Run]) -> Counter:
    return Counter(r.part for r in runs)
