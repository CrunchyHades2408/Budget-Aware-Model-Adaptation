"""Complete runs with limits (Phase 4 M4d): every policy, every outcome, one decision per session. Artificial times."""
from __future__ import annotations

import math
from collections import Counter

import numpy as np
import pytest

from budget_adaptation.budget import worker as W
from budget_adaptation.budget.permissive import PermissiveBudgetManager
from budget_adaptation.experiments import updates
from budget_adaptation.experiments.decision_log import DecisionLogError
from budget_adaptation.experiments.decision_log_v3 import decision_table_columns_v3
from budget_adaptation.experiments.phase4_config import CONFIGURATIONS, load_phase4_config, make_policy
from budget_adaptation.experiments.runner import RunError, run_stream
from budget_adaptation.experiments.storage import rows_of
from budget_adaptation.models.holdout import absolute_errors, split_holdout
from budget_adaptation.persistence.schemas_phase4 import DECISIONS_V3
from budget_adaptation.persistence.tables import validate_columns
from budget_adaptation.policies.base import NoRetraining, PolicyContext
from budget_adaptation.policies.periodic import PeriodicRetraining
from budget_adaptation.streams import LabelGate
from tests.fixtures.baap import RIDGE, START, baap, changing_stream
from tests.fixtures.baap import W as WINDOW
from tests.fixtures.budget import STOP_LATENCY, budget, manager


def run(policy=None, stream=None, delay=0, b=None, seconds=None, m=None):
    stream = stream or changing_stream()
    m = m or manager(stream.stream_id, b or budget(k=50, b=1024), seconds)
    with m:
        out = run_stream(stream, spec=RIDGE, delay=delay, window=WINDOW, policy=policy or baap(), budget=m, config_ref="c")
    return out, m, rows_of(out.decisions)


def codes(rows):
    return Counter(r["reason_code"] for r in rows)


# ------------------------------------------------------------------ BAAP against an independent calculation
def expected_baap(out, m, stream, delay):
    """All decisions again, from the finished prediction table, the attempts and the formulas alone."""
    p, L, X = rows_of(out.predictions), stream._labels, stream._X
    version, since_start, reference, first, last_attempt, used, charged = "ridge-v1", stream.stage_start, None, True, None, 0, 0.0
    attempts, log = {a.origin_idx: a for a in m.attempts}, []
    evaluations = dict(out.evaluations)
    for s in range(stream.stage_start, stream.stage_end):
        mine = [q for q in p if q["model_version"] == version and q["revealed_at_idx"] <= s and q["y_true"] is not None]
        mine.sort(key=lambda q: q["origin_idx"])
        e, y = [abs(q["error"]) for q in mine], [abs(q["y_true"]) for q in mine]
        if first and len(e) >= 40:
            reference = math.fsum(e[:40]) / math.fsum(y[:40])
        if len(e) < (80 if first else 40):
            log.append("W_INSUFFICIENT_FEEDBACK")
            continue
        if last_attempt is not None and s - last_attempt < 20:
            log.append("W_COOLDOWN")
            continue
        k, b = m.budget.max_deployments - used, m.budget.max_charged_seconds - charged
        cost = 1.25                                         # every made-up fit takes 1 s
        tau = 0.05 + 0.1 * min(1, max(1 / k, cost / b))
        change = math.fsum(e[-40:]) / math.fsum(y[-40:]) / reference - 1
        if change < tau:
            log.append("W_NO_EVIDENCE")
            continue
        a = attempts[s]
        last_attempt, charged = s, charged + 1.0
        ok = evaluations[a.index].accepted
        log.append("T_DETERIORATION" if ok else "R_CANDIDATE_NOT_BETTER")
        if ok:
            labelled = [t for t in range(20, s - delay) if L.ok(t)][-40:]
            candidate = next(mm for at, mm in out.models if at == s)
            errors = [abs(L.value(t) - candidate.predict(X[t])) for t in labelled]
            reference = math.fsum(errors) / math.fsum(abs(L.value(t)) for t in labelled)
            version, first, used = candidate.model_version, False, used + 1
    return log


@pytest.mark.parametrize("delay", [0, 5])
def test_every_decision_of_a_run_matches_the_formulas(delay):
    stream = changing_stream()
    out, m, rows = run(stream=stream, delay=delay)
    assert [r["alarm"] for r in rows].count(True) == 0      # so the alarm rule plays no part here
    assert [r["reason_code"] for r in rows] == expected_baap(out, m, stream, delay)
    c = codes(rows)
    assert c["T_DETERIORATION"] >= 1
    if delay == 0:
        assert c["R_CANDIDATE_NOT_BETTER"] >= 1 and c["W_COOLDOWN"] >= 19
    first = next(r for r in rows if r["reason_code"] != "W_INSUFFICIENT_FEEDBACK")
    assert first["origin_idx"] == START + 80 + delay and first["n_errors"] == 80


# ------------------------------------------------------------------ records
@pytest.mark.parametrize("delay", [0, 5])
@pytest.mark.parametrize("name", CONFIGURATIONS)
def test_every_policy_writes_one_valid_decision_per_session(name, delay):
    policy, _ = make_policy(load_phase4_config(), name, "moderate")
    out, m, rows = run(policy, delay=delay)
    assert out.decisions_schema is DECISIONS_V3 and validate_columns(DECISIONS_V3, out.decisions) == len(rows) == 420
    assert [r["origin_idx"] for r in rows] == list(range(START, START + 420))
    assert [r["attempt_idx"] for r in rows if r["fit_attempted"]] == [a.index for a in m.attempts] == list(range(1, len(m.attempts) + 1))
    assert all((r["attempt_idx"] is None) is not r["fit_attempted"] for r in rows)
    assert rows[0]["remaining_deployments"] == 50 and rows[0]["next_cost_s"] == 1.25
    assert (len(m.attempts) > 0) == (name in ("p1_periodic", "p2_error_threshold", "p4_baap_v1"))
    assert len(out.evaluations) == (len(m.attempts) if name == "p4_baap_v1" else 0)


def test_baselines_decide_as_without_limits():
    """With a budget that never binds, P1 to P3 give the forecasts and decisions of the permissive manager."""
    for name in CONFIGURATIONS[:5]:
        stream, config = changing_stream(), load_phase4_config()
        a, _, _ = run(make_policy(config, name, "moderate")[0], stream)
        b = run_stream(stream, spec=RIDGE, delay=0, window=WINDOW, policy=make_policy(config, name, "moderate")[0],
                       budget=PermissiveBudgetManager(stream.stream_id), config_ref="c")
        assert np.array_equal(a.predictions["y_hat"], b.predictions["y_hat"])
        for c in ("decision", "reason_code", "fit_attempted", "model_version_after"):
            assert a.decisions[c].tolist() == b.decisions[c].tolist()
        assert b.decisions_schema.version in (1, 2) and b.evaluations == ()


def test_only_baap_gets_more_than_the_three_fields():
    seen = []

    class Spy(PeriodicRetraining):
        def decide(self, context):
            seen.append(type(context))
            return super().decide(context)
    run(Spy(63))
    assert set(seen) == {PolicyContext}


# ------------------------------------------------------------------ outcomes
@pytest.mark.parametrize("what, code", [(W.FIT_EXCEPTION, "R_FIT_FAILED"), (W.FIT_CRASH, "R_WORKER_CRASH"),
                                        (W.LOST_ANSWER, "R_WORKER_CRASH"), (W.INVALID_ANSWER, "R_INVALID_ANSWER")])
def test_failed_candidate_is_logged_charged_and_followed_by_the_cooldown(what, code):
    out, m, rows = run(seconds=lambda n, job: what if n == 1 else 1.0)
    i = next(i for i, r in enumerate(rows) if r["fit_attempted"])
    assert (rows[i]["reason_code"], rows[i]["decision"], rows[i]["trigger"]) == (code, "REJECT", "T_DETERIORATION")
    assert [r["reason_code"] for r in rows[i + 1:i + 20]] == ["W_COOLDOWN"] * 19 and rows[i + 20]["reason_code"] != "W_COOLDOWN"
    assert rows[i + 1]["remaining_s"] == rows[i]["remaining_s"] - 0.5
    assert rows[i + 1]["remaining_deployments"] == rows[i]["remaining_deployments"]
    assert rows[i]["model_version_after"] == rows[i]["model_version_before"]


def test_timeout_ends_all_fitting_and_every_later_request_is_logged():
    out, m, rows = run(b=budget(k=9, b=8.0), seconds=lambda n, job: 99.0)
    i = next(i for i, r in enumerate(rows) if r["fit_attempted"])
    assert rows[i]["reason_code"] == "R_FIT_TIMEOUT" and len(m.attempts) == 1 and m.state("made_up").overrun_s == STOP_LATENCY
    later = codes(rows[i + 1:])
    assert later["W_COOLDOWN"] == 19 and later["R_BUDGET_TIME_INSUFFICIENT"] > 1 and set(later) <= {
        "W_COOLDOWN", "R_BUDGET_TIME_INSUFFICIENT", "W_NO_EVIDENCE", "W_ALARM_WITHOUT_DETERIORATION"}
    assert len(out.models) == 1 and set(out.predictions["model_version"]) == {"ridge-v1"}


def test_deployment_limit_holds_and_blocks_are_logged():
    out, m, rows = run(PeriodicRetraining(20), b=budget(k=3, b=1024))
    c = codes(rows)
    assert (c["T_PERIODIC"], m.state("made_up").n_deployed) == (3, 3) and c["R_BUDGET_COUNT_EXHAUSTED"] > 100


def test_time_limit_holds():
    out, m, rows = run(PeriodicRetraining(20), b=budget(k=50, b=4.0))
    assert m.state("made_up").charged_s <= 4.0 and codes(rows)["R_BUDGET_TIME_INSUFFICIENT"] > 100
    assert [a.allowance_s for a in m.attempts] == [4.0, 3.0, 2.0]                # the fourth estimate is 1.25 s, 1 s is left


def test_rejected_candidate_is_never_used():
    policy = baap()
    policy.accept = lambda result: False
    out, m, rows = run(policy)
    assert len(m.attempts) > 1 and m.state("made_up").n_deployed == 0 and {a.version for a in m.attempts} == {2}
    assert len({a.index for a in m.attempts}) == len(m.attempts)
    assert set(out.predictions["model_version"]) == {"ridge-v1"} and len(out.models) == 1


def test_accepted_candidate_is_used_from_the_next_session():
    out, m, rows = run()
    at, model = out.models[1]
    p = dict(zip(out.predictions["origin_idx"].tolist(), out.predictions["model_version"]))
    assert (p[at], p[at + 1]) == ("ridge-v1", "ridge-v2") == (rows[at - START]["model_version_before"], rows[at - START]["model_version_after"])


# ------------------------------------------------------------------ holdout
@pytest.mark.parametrize("delay", [0, 5])
def test_holdout_is_the_latest_labels_and_never_reaches_the_worker(delay):
    stream = changing_stream(missing=(START + 30, START + 100))
    out, m, rows = run(stream=stream, delay=delay)
    jobs = [j for j, allowance in m._worker.jobs if allowance is not None]
    assert len(jobs) == len(m.attempts) > 0
    for a, j, (_, ev) in zip(m.attempts, jobs, out.evaluations):
        known = [t for t in range(20, a.origin_idx - delay) if stream._labels.ok(t)]
        assert j.rows.origin_idx.tolist() == known[-40 - WINDOW:-40]
        assert (ev.result.first_origin, ev.result.last_origin, ev.result.n) == (known[-40], known[-1], 40)
        assert j.rows.y.tolist() == [stream._labels.value(t) for t in known[-40 - WINDOW:-40]]


def test_holdout_split_and_its_limits():
    stream = changing_stream()
    rows = LabelGate(stream, 0).initial_training_rows(100)
    a, b = split_holdout(rows, 40)
    assert np.array_equal(np.r_[a.origin_idx, b.origin_idx], rows.origin_idx) and len(b.y) == 40
    for h in (0, 100, 101, -1, 1.0):
        with pytest.raises(ValueError):
            split_holdout(rows, h)
    out, _, _ = run(stream=stream)
    with pytest.raises(ValueError, match="was trained up to"):
        absolute_errors(out.model, b)


def test_both_models_use_the_same_routine(monkeypatch):
    calls = []
    real = updates.absolute_errors
    monkeypatch.setattr(updates, "absolute_errors", lambda model, rows: calls.append((model.version, rows.origin_idx.tolist())) or real(model, rows))
    run()
    assert len(calls) % 2 == 0 and all(a[1] == b[1] and a[0] == b[0] + 1 for a, b in zip(calls[::2], calls[1::2]))


# ------------------------------------------------------------------ leakage
@pytest.mark.parametrize("delay", [0, 5])
def test_unreleased_labels_change_nothing(delay):
    """All labels that are released after session ``s`` are replaced: nothing up to ``s`` may differ."""
    stream = changing_stream()
    base, _, rows = run(stream=stream, delay=delay)
    for s in (START + 100, START + 200, START + 300):
        other = changing_stream()
        y = other._labels._y.copy()
        y[s - delay:] = np.random.default_rng(1).normal(size=len(y) - s + delay)
        other._labels._y = y
        _, _, again = run(stream=other, delay=delay)
        keep = [{k: v for k, v in r.items() if k != "policy_us"} for r in rows if r["origin_idx"] <= s]
        assert keep == [{k: v for k, v in r.items() if k != "policy_us"} for r in again if r["origin_idx"] <= s]
        assert rows != again


# ------------------------------------------------------------------ errors stop the run
def test_baap_needs_limits():
    stream = changing_stream()
    with pytest.raises(RunError, match="needs a budget with limits"):
        run_stream(stream, spec=RIDGE, delay=0, window=WINDOW, policy=baap(), budget=PermissiveBudgetManager(stream.stream_id))


def test_failed_restart_stops_the_run():
    stream = changing_stream()
    m = manager(stream.stream_id, budget(k=50, b=1024), lambda n, job: W.FIT_CRASH)
    real = m._start_worker

    def once(origin):
        if m.attempts:
            m._worker.start = lambda: (_ for _ in ()).throw(W.WorkerError("start_failed", "no process"))
        real(origin)
    m._start_worker = once
    with pytest.raises(RunError, match="restart_failed"):
        run(m=m, stream=stream)


def test_table_refuses_a_changed_record():
    stream = changing_stream()
    out, m, rows = run(NoRetraining(), stream)
    from budget_adaptation.experiments.decision_log import DecisionRow
    from budget_adaptation.experiments.decision_log_v3 import BudgetRow
    log = [DecisionRow(**{f: r[f] for f in DecisionRow.__dataclass_fields__}) for r in rows]
    b = [BudgetRow(None, None, 50, 1024.0, 1.25)] * len(log)

    def table(budget_rows):
        return decision_table_columns_v3(stream, log, [None] * len(log), budget_rows, out.predictions, delay=0, policy="p0_no_retraining", config_ref="c")
    assert len(table(b)["decision"]) == 420
    for bad in (BudgetRow("T_PERIODIC", None, 50, 1024.0, 1.25), BudgetRow(None, 1, 50, 1024.0, 1.25)):
        with pytest.raises(DecisionLogError):
            table([*b[:-1], bad])
