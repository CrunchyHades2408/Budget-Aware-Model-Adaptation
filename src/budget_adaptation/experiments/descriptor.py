"""The immutable policy descriptor of P3 (Phase 3 M3f; A-94 and its clarification).

The descriptor names the policy, the detector, every constructor parameter and the installed River version. It is read
from the policy object that runs, so it cannot name other settings. Its bytes are exactly those of
``persistence.jsonio.canonical_json_bytes``, indentation and trailing newline included, and the ``config_ref`` of P3 is
the SHA-256 of exactly these bytes. The compact serialization of the configuration hash is not used.

Nothing is written. P0, P1 and P2 have no descriptor.
"""
from __future__ import annotations

import importlib.metadata

from ..persistence.jsonio import canonical_json_bytes
from ..policies.drift_detector import DriftRetraining
from ..utils.hashing import sha256_bytes
from .config import P3Cfg


def p3_policy(cfg: P3Cfg, detector: str) -> DriftRetraining:
    """A new P3 with the pilot setting of ``detector``: ``adwin`` or ``page_hinkley`` (one object per run)."""
    pilot = cfg.pilot.model_dump()
    if detector not in pilot:
        raise ValueError(f"detector must be one of {sorted(pilot)}, got {detector!r}")
    return DriftRetraining(detector, pilot[detector])


def descriptor_bytes(policy: DriftRetraining) -> bytes:
    if not isinstance(policy, DriftRetraining):
        raise TypeError(f"only P3 has a descriptor, got {type(policy).__name__}")
    return canonical_json_bytes({"policy": policy.name, "detector": policy.detector, "params": dict(policy.params),
                                 "river": importlib.metadata.version("river")})


def descriptor_ref(policy: DriftRetraining) -> str:
    """The ``config_ref`` of a run of ``policy``."""
    return sha256_bytes(descriptor_bytes(policy))
