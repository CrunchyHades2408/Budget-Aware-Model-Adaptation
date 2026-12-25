"""Phase 3 experiment layer. M1: validated configuration only (``experiments.config``); the runner comes later."""
from .config import Phase3Config, load_phase3_config

__all__ = ["Phase3Config", "load_phase3_config"]
