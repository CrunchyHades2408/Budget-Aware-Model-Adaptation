"""One River detector fed absolute forecast errors (Phase 3 M3f; A-95, A-96).

``ErrorDetector(kind, params)`` holds one new River detector: ``adwin`` or ``page_hinkley``. ``update(abs_error)`` hands
it one raw absolute error and returns its answer for that error, ``drift_detected``. River clears its own state at the
update after an alarm, so the answer says nothing about earlier alarms. Remembering an alarm is the task of the policy.

Every constructor parameter must be given, with its exact type, so no River default is ever used and ``50`` is not taken
for ``50.0``. River is imported when the first detector is created, not when this module is imported.

ADWIN is an empirical heuristic on this signal; its formal guarantees are not claimed (A-95). It may alarm when the
error rises or falls, Page-Hinkley with ``mode="up"`` when it rises.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from types import MappingProxyType

# kind -> every constructor parameter: (exact type, allowed values). The ranges are those of experiments/config.py.
DETECTORS = MappingProxyType({
    "adwin": MappingProxyType({
        "delta": (float, lambda v: 0 < v < 1), "clock": (int, lambda v: v >= 1), "max_buckets": (int, lambda v: v >= 1),
        "min_window_length": (int, lambda v: v >= 1), "grace_period": (int, lambda v: v >= 1)}),
    "page_hinkley": MappingProxyType({
        "min_instances": (int, lambda v: v >= 1), "delta": (float, lambda v: 0 <= v < math.inf),
        "threshold": (float, lambda v: 0 < v < math.inf), "alpha": (float, lambda v: 0 < v <= 1),
        "mode": (str, lambda v: v == "up")}),
})


class DriftError(ValueError):
    """An unknown detector, an incomplete or invalid parameter set, or a value that is not an absolute error."""


def check_params(kind: str, params: Mapping[str, object]) -> None:
    """Refuse anything but the complete and valid parameter set of a known detector."""
    if type(kind) is not str or kind not in DETECTORS:
        raise DriftError(f"detector must be one of {sorted(DETECTORS)}, got {kind!r}")
    rules = DETECTORS[kind]
    if set(params) != set(rules):
        raise DriftError(f"{kind} needs exactly the parameters {sorted(rules)}, got {sorted(params, key=str)}")
    for name, (wanted, allowed) in rules.items():
        if type(params[name]) is not wanted or not allowed(params[name]):
            raise DriftError(f"{kind}: invalid {name}={params[name]!r} ({wanted.__name__} expected)")


class ErrorDetector:
    def __init__(self, kind: str, params: Mapping[str, object]):
        check_params(kind, params)
        from river import drift                             # deferred: see the module docstring
        self._river = {"adwin": drift.ADWIN, "page_hinkley": drift.PageHinkley}[kind](**params)

    def update(self, abs_error: float) -> bool:
        """Hand over the next absolute error; whether the detector reports drift for it."""
        if type(abs_error) is not float or not 0 <= abs_error < math.inf:
            raise DriftError(f"an absolute error must be a finite float >= 0, got {abs_error!r}")
        self._river.update(abs_error)
        return bool(self._river.drift_detected)
