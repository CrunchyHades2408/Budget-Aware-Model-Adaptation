"""The decision table of a run with limits (Phase 4 M4d; version 3, A-112): every policy, P0 included.

Version 2, then the request, the attempt, the budget before the decision and the supporting values of BAAP-v1. Every value that
follows from other records is recalculated here and must agree; nothing is corrected.
"""
from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from ..feedback.tracker import REVEALED
from ..policies.baap import BaapDiagnostics, BaapPolicy, cost_fraction
from ..policies.base import ALL_CODES, RETRAIN, WAIT, Diagnostics
from ..streams.data import StreamData
from ..streams.predictions import _nullable, _plain
from .decision_log import DecisionLogError, DecisionRow, _check_diagnostics, decision_table_columns
from .updates import ATTEMPT_REJECTIONS

VARIANT_PREFIX = "p4_baap_v1_variant_"                    # one change of BAAP-v1 each (Version 1, A-122); checked by the same rules
VALUES = (("elapsed_sessions", np.int64), ("n_errors", np.int64), ("mae_reference", np.float64), ("mae_recent", np.float64))
BAAP_VALUES = (("sessions_since_attempt", np.int64), ("skill_recent", np.float64), ("skill_reference", np.float64),
               ("deterioration", np.float64), ("cost_fraction", np.float64), ("threshold", np.float64), ("alarm", np.bool_),
               ("no_evidence_cause", object))


@dataclass(frozen=True)
class BudgetRow:
    """What the runner notes about the budget at one session, before the decision."""
    trigger: str | None
    attempt_idx: int | None
    remaining_deployments: int
    remaining_s: float
    next_cost_s: float


def is_request(decision: str, reason_code: str) -> bool:
    """A policy asked for an update, whatever became of it."""
    return decision != WAIT or reason_code == "W_NO_NEW_LABELS"


def _check_row(r: DecisionRow, forecastable: bool, versions: dict[int, str], released: Counter) -> None:
    rules = {
        "forecast_made": r.forecast_made is forecastable is (r.origin_idx in versions),
        "model_version_before": versions.get(r.origin_idx, r.model_version_before) == r.model_version_before,
        "feedback counts": (r.n_revealed, r.n_unavailable) == (released[r.origin_idx, True], released[r.origin_idx, False]),
        "reason_code": ALL_CODES.get(r.reason_code) == r.decision,
        "fit_attempted": r.fit_attempted is (r.decision == RETRAIN or r.reason_code in ATTEMPT_REJECTIONS),
        "model_version_after": (r.model_version_after != r.model_version_before) is (r.decision == RETRAIN),
        "policy_us": type(r.policy_us) is float and math.isfinite(r.policy_us) and r.policy_us >= 0,
    }
    broken = [name for name, ok in rules.items() if not ok]
    if broken:
        raise DecisionLogError(f"decision at session {r.origin_idx} is inconsistent: {', '.join(broken)}")


def _check_baap(r: DecisionRow, d: BaapDiagnostics, b: BudgetRow, n_errors: int, since: int | None) -> None:
    judged = r.reason_code not in ("W_INSUFFICIENT_FEEDBACK", "W_COOLDOWN")
    known = d.no_evidence_cause is None and judged
    rules = {
        "n_errors": d.n_errors == n_errors, "sessions_since_attempt": d.sessions_since_attempt == since,
        "alarm": type(d.alarm) is bool,
        "values": judged is (d.threshold is not None) is (d.cost_fraction is not None),
        "deterioration": d.deterioration == (d.skill_recent / d.skill_reference - 1 if known else None),
        "cost fraction": not judged or d.cost_fraction == cost_fraction(b.remaining_deployments, b.remaining_s, b.next_cost_s),
        "codes": (r.reason_code == "W_ALARM_WITHOUT_DETERIORATION") <= (d.alarm is True)
        and (d.no_evidence_cause is not None) <= (r.reason_code == "W_NO_EVIDENCE"),
    }
    broken = [name for name, ok in rules.items() if not ok]
    if broken:
        raise DecisionLogError(f"diagnostics at session {r.origin_idx} are inconsistent: {', '.join(broken)}")


def decision_table_columns_v3(stream: StreamData, rows: Sequence[DecisionRow], diagnostics: Sequence[Diagnostics | None],
                              budget: Sequence[BudgetRow], predictions: dict, *, delay: int, policy: str,
                              config_ref: str | None) -> dict[str, np.ndarray | np.ma.MaskedArray]:
    """Columns of ``DECISIONS_V3``."""
    out = decision_table_columns(stream, rows, predictions, delay=delay, policy=policy, config_ref=config_ref, check=_check_row)
    if not len(diagnostics) == len(budget) == len(rows):
        raise DecisionLogError(f"{len(diagnostics)} diagnostics and {len(budget)} budget rows for {len(rows)} decisions")
    baap = policy == BaapPolicy.name or policy.startswith(VARIANT_PREFIX)
    values = [(BaapDiagnostics() if baap else Diagnostics()) if d is None else d for d in diagnostics]
    revealed_at = Counter((at, version) for at, version, status in
                          zip(predictions["revealed_at_idx"].tolist(), predictions["model_version"],
                              predictions["label_status"]) if status == REVEALED)
    deployed_at, n_errors, last_attempt, n_attempts = stream.stage_start, 0, None, 0
    for r, d, b in zip(rows, values, budget):
        s = r.origin_idx
        n_errors += revealed_at[s, r.model_version_before]
        if isinstance(d, BaapDiagnostics) is not baap:
            raise DecisionLogError(f"session {s}: the supporting values are not those of {policy}")
        if baap:
            _check_baap(r, d, b, n_errors, None if last_attempt is None else s - last_attempt)
        else:
            _check_diagnostics(r, d, policy, s - deployed_at, n_errors)
        n_attempts += r.fit_attempted
        if (b.trigger is not None) is not is_request(r.decision, r.reason_code) or (r.decision == RETRAIN
                                                                                    and b.trigger != r.reason_code):
            raise DecisionLogError(f"session {s}: the request {b.trigger!r} does not belong to {r.reason_code}")
        if b.attempt_idx != (n_attempts if r.fit_attempted else None):
            raise DecisionLogError(f"session {s}: attempt {b.attempt_idx!r} is not the one of this session")
        if r.fit_attempted:
            last_attempt = s
        if r.decision == RETRAIN:
            deployed_at, n_errors = s, 0

    def column(items, name, dtype):
        return _nullable([getattr(x, name, None) for x in items], np.dtype(dtype), "" if dtype is object else 0)
    for name, dtype in (*VALUES, *BAAP_VALUES):
        out[name] = column(values, name, dtype)
    out |= {"trigger": column(budget, "trigger", object), "attempt_idx": column(budget, "attempt_idx", np.int64),
            "remaining_deployments": _plain([b.remaining_deployments for b in budget], np.int64),
            "remaining_s": _plain([b.remaining_s for b in budget], np.float64),
            "next_cost_s": _plain([b.next_cost_s for b in budget], np.float64)}
    return out
