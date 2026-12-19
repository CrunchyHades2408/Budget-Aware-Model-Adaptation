"""Synthetic financial-like streams with controlled drift (Phase 2; SYNTHETIC_DRIFT_DESIGN.md)."""
from .config import SyntheticConfig, load_synthetic_config
from .generator import GENERATOR_VERSION, SyntheticStream, generate

__all__ = ["GENERATOR_VERSION", "SyntheticConfig", "SyntheticStream", "generate", "load_synthetic_config"]
