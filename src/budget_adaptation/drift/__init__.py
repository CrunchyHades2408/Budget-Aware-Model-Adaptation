"""Drift detectors of the baseline P3 (Phase 3 M3f; A-96). Importing this package does not load River."""
from .detector import DETECTORS, DriftError, ErrorDetector, check_params

__all__ = ["DETECTORS", "DriftError", "ErrorDetector", "check_params"]
