"""Which budget a run has: three profiles or a complete custom budget (Phase 4 M4c; D-05, D-06, A-106).

``parse_request`` reads what the user asks for, ``resolve_budget`` turns it into numbers for one run. Nothing is rounded
up, filled in or taken over from another budget: anything incomplete or impossible is refused before the run starts.
"""
from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from types import MappingProxyType

import yaml

from ..utils.paths import repo_root

PROFILE, CUSTOM = "profile", "custom"                       # source of a budget
_LABEL = re.compile(r"[a-z]{1,12}")

# The approved values (A-106). The file configs/budgets_phase4.yaml must state exactly these.
PROFILES = MappingProxyType({"strict": (126, 0.8), "moderate": (63, 1.0), "relaxed": (21, 1.25)})
DEFAULT_PROFILE = "moderate"
SAFETY_FACTOR, HISTORY = 1.25, 5
N_CALIBRATION_FITS, RETRIES_PER_FIT = 7, 1

_APPROVED_FILE = {
    "schema_version": 1, "scope": "per_run", "default_profile": DEFAULT_PROFILE,
    "profiles": {name: {"period_sessions": p, "multiplier": m} for name, (p, m) in PROFILES.items()},
    "calibration": {"n_fits": N_CALIBRATION_FITS, "retries_per_fit": RETRIES_PER_FIT},
    "estimate": {"safety_factor": SAFETY_FACTOR, "history": HISTORY},
    "accounting": {"charged_interval": "pipeline_fit", "stopped_fit_charge": "confirmed_stop_upper_bound",
                   "holdout_evaluation_charged": False}}


class BudgetConfigError(ValueError):
    """A budget that is not valid, or a configuration that is not the approved one."""


def _need(ok: bool, message: str) -> None:
    if not ok:
        raise BudgetConfigError(message)


def _typed(value: object) -> object:
    """Values with their types, so that ``1``, ``1.0`` and ``true`` are different."""
    if isinstance(value, dict):
        return {k: _typed(v) for k, v in value.items()}
    return type(value).__name__, value


def load_budgets_phase4(path: str | Path | None = None) -> dict:
    """The approved Phase 4 budget configuration. Any other content is refused."""
    path = Path(path) if path else repo_root() / "configs" / "budgets_phase4.yaml"
    found = yaml.safe_load(path.read_text(encoding="utf-8"))
    _need(_typed(found) == _typed(_APPROVED_FILE), f"{path.name} is not the approved Phase 4 budget configuration (A-106)")
    return found


@dataclass(frozen=True)
class BudgetRequest:
    """What was asked for. ``label`` is the name in run IDs and reports; a custom budget never has a profile's name."""
    source: str
    label: str
    max_deployments: int | None = None                      # custom only
    max_charged_seconds: float | None = None


def parse_request(budget: object = None) -> BudgetRequest:
    """``None``: moderate. Otherwise ``{"profile": name}`` or ``{"custom": {...}}``, complete, and never both."""
    if budget is None:
        return BudgetRequest(PROFILE, DEFAULT_PROFILE)
    _need(isinstance(budget, Mapping) and len(budget) == 1 and set(budget) <= {PROFILE, CUSTOM},
          f"a budget is either a profile or a custom budget, got {budget!r}")
    if PROFILE in budget:
        name = budget[PROFILE]
        _need(type(name) is str and name in PROFILES, f"unknown profile {name!r}, expected one of {list(PROFILES)}")
        return BudgetRequest(PROFILE, name)
    custom = budget[CUSTOM]
    _need(isinstance(custom, Mapping) and set(custom) == {"label", "max_deployments", "max_charged_seconds"},
          f"a custom budget needs exactly label, max_deployments and max_charged_seconds, got {custom!r}")
    label, k, b = custom["label"], custom["max_deployments"], custom["max_charged_seconds"]
    _need(type(label) is str and _LABEL.fullmatch(label) is not None, f"label must be 1-12 lowercase letters, got {label!r}")
    _need(type(k) is int and k >= 1, f"max_deployments must be an int >= 1, got {k!r}")
    _need(type(b) in (int, float) and math.isfinite(b) and b > 0, f"max_charged_seconds must be finite and > 0, got {b!r}")
    return BudgetRequest(CUSTOM, CUSTOM + label, k, float(b))


@dataclass(frozen=True)
class ResolvedBudget:
    """The budget of one run. ``period_sessions`` and ``multiplier`` are ``None`` for a custom budget."""
    source: str
    label: str
    max_deployments: int                                    # K
    max_charged_seconds: float                              # B
    stream_length: int                                      # L, the sessions of the stage that is run
    period_sessions: int | None
    multiplier: float | None
    tau_ref_s: float
    calibration_sha256: str

    def __post_init__(self) -> None:
        _need(type(self.max_deployments) is int and self.max_deployments >= 1, "K must be an int >= 1")
        for name in ("max_charged_seconds", "tau_ref_s"):
            value = getattr(self, name)
            _need(type(value) is float and math.isfinite(value) and value > 0, f"{name} must be a finite float > 0")
        _need(type(self.stream_length) is int and self.stream_length >= 1, "the stream length must be an int >= 1")
        _need(re.fullmatch(r"[0-9a-f]{64}", self.calibration_sha256) is not None, "a budget needs its calibration")

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, o: Mapping) -> "ResolvedBudget":
        return cls(**o)


def deployment_cap(profile: str, stream_length: int) -> int:
    """``round(L / P)``; an exact half goes to the even number. 0 is refused, never raised to 1."""
    k = round(stream_length / PROFILES[profile][0])
    _need(k >= 1, f"{profile}: round({stream_length}/{PROFILES[profile][0]}) = {k}; the stream is too short for this profile")
    return k


def resolve_budget(request: BudgetRequest, *, stream_length: int, tau_ref_s: float,
                   calibration_sha256: str) -> ResolvedBudget:
    """The numbers for one run. ``stream_length`` is that of the stream that is run, never of another one."""
    _need(type(stream_length) is int and stream_length >= 1, f"stream_length must be an int >= 1, got {stream_length!r}")
    _need(type(tau_ref_s) is float and math.isfinite(tau_ref_s) and tau_ref_s > 0, f"tau_ref must be > 0, got {tau_ref_s!r}")
    if request.source == CUSTOM:
        period, multiplier, k, b = None, None, request.max_deployments, request.max_charged_seconds
    else:
        period, multiplier = PROFILES[request.label]
        k = deployment_cap(request.label, stream_length)
        b = multiplier * k * tau_ref_s
    return ResolvedBudget(request.source, request.label, k, b, stream_length, period, multiplier, tau_ref_s, calibration_sha256)
