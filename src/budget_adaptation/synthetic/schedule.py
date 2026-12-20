"""Drift schedules: the weight w(n) in theta(n) = (1 - w(n)) theta_A + w(n) theta_B (SYNTHETIC_DRIFT_DESIGN §3).

* none       w = 0 everywhere; no change points.
* abrupt     w = 0 for n < n0, 1 for n >= n0.
* gradual    linear parameter interpolation: w = 0 for n <= n0, (n - n0) / L on [n0, n0 + L), 1 for n >= n0 + L.
             Recorded points: start n0 and end n0 + L. w is exactly 0 or 1 outside the open transition (n0, n0 + L).
* recurring  A on [0, n1), B on [n1, n2), A on [n2, n3), ... for switch points n1 < n2 < ...

theta(n) governs origin n: the target r_{n+1} and the step-n market and volatility equations. A change at n0
therefore first affects the forecast made at origin n0 (target n0 + 1).

Random placement (design §4): change points are drawn per seed from the placement RNG stream, uniformly inside the
middle ``middle_fraction`` of the configured segment; recurring switch points are at least ``min_spacing`` apart.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .config import DriftCfg, SegmentsCfg

REGIME_A, REGIME_B, TRANSITION = "A", "B", "transition"


@dataclass(frozen=True)
class Schedule:
    w: np.ndarray                     # weight per session, length N
    change_points: list[int]          # abrupt [n0]; gradual [n0, n0 + L]; recurring [n1, n2, ...]
    events: list[dict]                # ordered, with kind / session / from / to
    transitions: list[tuple[int, int]]  # [start, end) intervals where 0 < w < 1 may occur (gradual only)
    window: tuple[int, int] | None    # [lo, hi) placement window (random mode)

    def regime_labels(self) -> list[str]:
        return [REGIME_A if x == 0.0 else REGIME_B if x == 1.0 else TRANSITION for x in self.w.tolist()]


def placement_window(seg: SegmentsCfg, drift: DriftCfg) -> tuple[int, int]:
    s, e = seg.bounds()[drift.placement.segment]
    margin = int(round((1.0 - drift.placement.middle_fraction) / 2.0 * (e - s)))
    return s + margin, e - margin


def _draw_points(rng: np.random.Generator, seg: SegmentsCfg, drift: DriftCfg) -> tuple[list[int], tuple[int, int]]:
    lo, hi = placement_window(seg, drift)
    seg_end = seg.bounds()[drift.placement.segment][1]
    if drift.pattern == "abrupt":
        return [int(rng.integers(lo, hi))], (lo, hi)
    if drift.pattern == "gradual":
        last = min(hi, seg_end - drift.gradual_width)          # whole ramp inside the segment
        if last <= lo:
            raise ValueError("gradual width does not fit in the placement window")
        return [int(rng.integers(lo, last))], (lo, hi)
    k, gap = drift.recurring_switches, drift.placement.min_spacing
    slack = (hi - 1 - lo) - (k - 1) * gap
    if slack < 0:
        raise ValueError(f"{k} switch points {gap} apart do not fit in [{lo}, {hi})")
    offs = np.sort(rng.integers(0, slack + 1, size=k))         # uniform over admissible configurations
    return [int(lo + o + i * gap) for i, o in enumerate(offs)], (lo, hi)


def build_schedule(seg: SegmentsCfg, drift: DriftCfg, rng: np.random.Generator) -> Schedule:
    N = seg.total
    w = np.zeros(N)
    if drift.pattern == "none":
        return Schedule(w=w, change_points=[], events=[], transitions=[], window=None)
    if drift.placement.mode == "explicit":
        pts, window = list(drift.placement.change_points or []), None
    else:
        pts, window = _draw_points(rng, seg, drift)
    if any(not (1 <= p < N) for p in pts):
        raise ValueError(f"change points {pts} must lie in [1, {N})")
    if drift.pattern == "abrupt":
        n0 = pts[0]
        w[n0:] = 1.0
        return Schedule(w, [n0], [{"kind": "abrupt", "session": n0, "from": REGIME_A, "to": REGIME_B}], [], window)
    if drift.pattern == "gradual":
        n0, L = pts[0], drift.gradual_width
        if n0 + L > N:
            raise ValueError("gradual transition runs past the end of the stream")
        w[n0:n0 + L] = (np.arange(n0, n0 + L) - n0) / L
        w[n0 + L:] = 1.0
        ev = [{"kind": "gradual_start", "session": n0, "from": REGIME_A, "to": TRANSITION},
              {"kind": "gradual_end", "session": n0 + L, "from": TRANSITION, "to": REGIME_B}]
        return Schedule(w, [n0, n0 + L], ev, [(n0, n0 + L)], window)
    # recurring
    ev, cur = [], 0.0
    for i, p in enumerate(pts):
        nxt = pts[i + 1] if i + 1 < len(pts) else N
        cur = 1.0 - cur
        w[p:nxt] = cur
        ev.append({"kind": "recurring_switch", "session": p,
                   "from": REGIME_B if cur == 0.0 else REGIME_A, "to": REGIME_A if cur == 0.0 else REGIME_B})
    return Schedule(w, pts, ev, [], window)
