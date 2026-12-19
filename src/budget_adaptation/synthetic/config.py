"""Validated configuration for the synthetic generator and feedback delays (configs/synthetic_drift.yaml).

Research parameters have **no Python defaults**: the YAML file is the single source of their values, so code and
configuration cannot disagree. Validation rejects unknown keys (``extra="forbid"``).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..utils.hashing import sha256_bytes, sha256_text_normalized
from ..utils.paths import repo_root

Mechanism = Literal["none", "concept", "covariate", "volatility", "combined"]
Pattern = Literal["none", "abrupt", "gradual", "recurring"]
Severity = Literal["none", "low", "medium", "high"]
SegmentName = Literal["initial_pool", "validation", "test"]
SEGMENT_ORDER = ("warmup", "initial_pool", "validation", "test")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SegmentsCfg(_Strict):
    """Stream layout in sessions; mirrors the approved D-10 partitions (A-21)."""
    warmup: int = Field(ge=21)              # >= MAX_WINDOW of core18_v1 (21) so features exist after warm-up
    initial_pool: int = Field(ge=1)
    validation: int = Field(ge=1)
    test: int = Field(ge=1)

    @property
    def total(self) -> int:
        return self.warmup + self.initial_pool + self.validation + self.test

    def bounds(self) -> dict[str, tuple[int, int]]:
        """Half-open [start, end) session ranges per segment."""
        out, start = {}, 0
        for name in SEGMENT_ORDER:
            n = getattr(self, name)
            out[name] = (start, start + n)
            start += n
        return out


class InnovationsCfg(_Strict):
    t_df: float = Field(gt=4)               # > 4 so the unit-variance t has a finite fourth moment


class MarketCfg(_Strict):
    mu: float                               # mean of m_n
    rho: float = Field(gt=-1, lt=1)         # AR(1) coefficient
    s: float = Field(gt=0)                  # innovation scale (sd of s * eta)


class GarchCfg(_Strict):
    alpha: float = Field(ge=0)
    beta: float = Field(ge=0)
    long_run_sd: float = Field(gt=0)        # regime A: sqrt(h_bar); omega = h_bar (1 - alpha - beta)

    @model_validator(mode="after")
    def _stationary(self) -> "GarchCfg":
        if self.alpha + self.beta >= 1:
            raise ValueError("GARCH(1,1) requires alpha + beta < 1")
        return self


class ConceptShape(_Strict):
    a: float
    b: float
    kappa: float


class SignalCfg(_Strict):
    target_r2: float = Field(gt=0, lt=1)    # population R^2 of g under regime A (A-36)
    approved_r2_levels: list[float]          # A-36: 0.02, 0.05 (default), 0.10
    intercept_c: float                      # c of regime A (not scaled)
    shape: ConceptShape                     # (a, b, kappa) before the calibrated multiplier
    s0: float = Field(gt=0)                 # tanh scale for the momentum term

    @model_validator(mode="after")
    def _levels(self) -> "SignalCfg":
        if any(not (0 < x < 1) for x in self.approved_r2_levels):
            raise ValueError("R^2 levels must lie in (0, 1)")
        return self


class VolumeCfg(_Strict):
    log_mean: float
    rho: float = Field(gt=-1, lt=1)
    loading: float = Field(ge=0)            # lambda_v on |u_n| / sqrt(h_bar_A)
    noise_sd: float = Field(ge=0)


class ShocksCfg(_Strict):
    enabled: bool
    probability: float = Field(ge=0, le=1)
    sd: float = Field(ge=0)


class CovariateSeverity(_Strict):
    s_multiplier: float = Field(gt=0)
    mu_shift_in_s: float                    # mu_B = mu_A + shift * s_A
    rho_shift: float                        # rho_B = rho_A + rho_shift (|rho_B| < 1 checked at build)


class ConceptDirection(_Strict):
    """Direction of the regime-B change, relative to regime A: d_a = da * a_A, d_b = db * b_A,
    d_kappa = dkappa * kappa_A, d_c = dc * sd(y_A). The step size along d is solved for the severity Delta."""
    dc: float
    da: float
    db: float
    dkappa: float


class SeverityCfg(_Strict):
    concept_delta: dict[Literal["low", "medium", "high"], float]       # E[(g_A - g_B)^2] / Var(y_A)
    concept_direction: ConceptDirection
    volatility_ratio: dict[Literal["low", "medium", "high"], float]    # h_bar_B / h_bar_A
    covariate: dict[Literal["low", "medium", "high"], CovariateSeverity]

    @model_validator(mode="after")
    def _complete(self) -> "SeverityCfg":
        for name in ("concept_delta", "volatility_ratio", "covariate"):
            if set(getattr(self, name)) != {"low", "medium", "high"}:
                raise ValueError(f"severity.{name} needs low, medium and high")
        if any(v <= 0 for v in self.concept_delta.values()) or any(v <= 0 for v in self.volatility_ratio.values()):
            raise ValueError("severity values must be positive")
        return self


class PlacementCfg(_Strict):
    mode: Literal["random", "explicit"]
    segment: SegmentName                    # where random change points are drawn
    middle_fraction: float = Field(gt=0, le=1)
    min_spacing: int = Field(ge=1)
    change_points: list[int] | None = None  # explicit mode: abrupt [n0]; gradual [start]; recurring [n1, n2, ...]


class DriftCfg(_Strict):
    mechanism: Mechanism
    pattern: Pattern
    severity: Severity
    gradual_width: int = Field(ge=2)
    recurring_switches: int = Field(ge=2)   # number of switch points (2 = A -> B -> A)
    placement: PlacementCfg

    @model_validator(mode="after")
    def _consistent(self) -> "DriftCfg":
        if (self.mechanism == "none") != (self.pattern == "none"):
            raise ValueError("mechanism 'none' and pattern 'none' go together (no drift = regime A throughout)")
        if (self.mechanism == "none") != (self.severity == "none"):
            raise ValueError("severity must be 'none' exactly when there is no drift")
        if self.placement.mode == "explicit" and self.pattern != "none":
            cps = self.placement.change_points
            if not cps:
                raise ValueError("explicit placement needs change_points")
            need = {"abrupt": 1, "gradual": 1}.get(self.pattern)
            if need is not None and len(cps) != need:
                raise ValueError(f"pattern {self.pattern} takes exactly {need} change point")
            if self.pattern == "recurring" and len(cps) < 2:
                raise ValueError("recurring drift needs at least two switch points")
            if any(y <= x for x, y in zip(cps, cps[1:])):
                raise ValueError("change points must be strictly increasing")
        return self


class CalibrationCfg(_Strict):
    seed: int = Field(ge=0)
    n_steps: int = Field(ge=10_000)
    burn_in: int = Field(ge=100)


class FeedbackCfg(_Strict):
    delays: list[int]                       # A-37: {0, 1, 5, 20}
    primary: list[int]                      # A-37: {0, 5}

    @model_validator(mode="after")
    def _delays(self) -> "FeedbackCfg":
        if any(d < 0 for d in self.delays) or len(set(self.delays)) != len(self.delays):
            raise ValueError("delays must be distinct non-negative integers")
        if not set(self.primary) <= set(self.delays):
            raise ValueError("primary delays must be a subset of delays")
        return self


class OutputCfg(_Strict):
    dir: str                                # repo-relative (git-ignored) or absolute
    stream_symbol: str                      # column/stream name used with core18_v1; not an NSE identifier

    @field_validator("stream_symbol")
    @classmethod
    def _sym(cls, v: str) -> str:
        if not v.startswith("SYN"):
            raise ValueError("synthetic stream symbols start with 'SYN' so they cannot be mistaken for NSE symbols")
        return v


class SyntheticConfig(_Strict):
    schema_version: Literal[1]
    seed: int = Field(ge=0)
    burn_in: int = Field(ge=100)
    initial_price: float = Field(gt=0)
    segments: SegmentsCfg
    innovations: InnovationsCfg
    market: MarketCfg
    garch: GarchCfg
    signal: SignalCfg
    volume: VolumeCfg
    shocks: ShocksCfg
    drift: DriftCfg
    severity: SeverityCfg
    calibration: CalibrationCfg
    feedback: FeedbackCfg
    output: OutputCfg

    def canonical_json(self) -> str:
        """Canonical JSON (sorted keys, no whitespace variation): the basis of ``config_sha256``."""
        return json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))

    def sha256(self) -> str:
        return sha256_bytes(self.canonical_json().encode("utf-8"))

    def with_overrides(self, **changes) -> "SyntheticConfig":
        """Return a validated copy with dotted-path overrides, e.g. ``{"drift.pattern": "abrupt"}``."""
        raw = copy.deepcopy(self.model_dump(mode="json"))
        for key, value in changes.items():
            node = raw
            parts = key.split(".")
            for p in parts[:-1]:
                node = node[p]
            if parts[-1] not in node:
                raise KeyError(f"unknown configuration key {key!r}")
            node[parts[-1]] = value
        return SyntheticConfig.model_validate(raw)


def default_config_path() -> Path:
    return repo_root() / "configs" / "synthetic_drift.yaml"


def load_synthetic_config(path: str | Path | None = None) -> tuple[SyntheticConfig, str]:
    """Load and validate the YAML. Returns (config, line-ending-normalised SHA-256 of the file, A-38)."""
    path = Path(path) if path else default_config_path()
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return SyntheticConfig.model_validate(raw), sha256_text_normalized(path)
