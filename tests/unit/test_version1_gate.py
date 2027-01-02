"""Gate S, the frozen execution set and what may be left out (A-120, A-122). Made-up numbers; no stream of Gate S is generated here."""
import pytest

from budget_adaptation.persistence.runs import COMPLETED, ResultsFolder
from budget_adaptation.version1 import driver as D
from budget_adaptation.version1 import plan as P
from tests.fixtures.runs import short_folder

CONFIG = P.load_v1_config()
SAME = [{"identical": True}] * 3


def rows(before=0.9, after=1.05, gain=-0.04, worse_seeds=0, none=0.001, cycles=7, **changes):
    out = []
    for f in P.LINEAR_AND_FOREST:
        for k, s in enumerate(range(910, 920)):
            base = {"status": COMPLETED, "family": f, "generation_seed": s, "within_deployments": 1, "deployed_after_overrun": 0, "overrun_s": 0.0,
                    "rmse_vs_zero_before": before, "rmse_vs_zero_after": after, "first_deployment_delay": None, "rmse_model": 1.0, "rmse_after": 1.0}
            for p in ("p0_no_retraining", "p1_periodic", "p2_error_threshold", "p4_baap_v1"):
                change = (0.005 if k < worse_seeds else gain) if p == "p1_periodic" else 0.0
                out.append(base | {"scenario": P.STRONG, "policy": p, "rmse_after": 1 + change,
                                   "first_deployment_delay": 30 if p == "p4_baap_v1" and k < cycles else None})
            for p in ("p0_no_retraining", "p1_periodic"):
                out.append(base | {"scenario": P.STRONG_NONE, "policy": p, "rmse_model": 1 + (none if p == "p1_periodic" else 0)})
    return [r | changes for r in out]


def test_the_planned_values_pass():
    d = D.decide_gate(rows(), replays=SAME)
    assert d["passed"] and d["complete"] and all(d["criteria"].values())


@pytest.mark.parametrize("name,changes", [
    ("S1", {"before": 1.01}), ("S1", {"after": 0.99}), ("S2", {"gain": -0.019}), ("S2", {"gain": -0.2, "worse_seeds": 3}),
    ("S3", {"none": 0.011}), ("S3", {"none": -0.011}), ("S4", {"cycles": 4}), ("S5", {"within_deployments": 0}), ("S5", {"deployed_after_overrun": 1})])
def test_each_criterion_can_fail_alone(name, changes):
    d = D.decide_gate(rows(**changes), replays=SAME)
    assert [k for k, ok in d["criteria"].items() if not ok] == [name] and not d["passed"]


def test_limits_at_the_edge():
    assert D.decide_gate(rows(gain=-0.3, worse_seeds=2), replays=SAME)["criteria"]["S2"]
    assert D.decide_gate(rows(cycles=5), replays=SAME)["criteria"]["S4"]


def test_a_different_replay_or_a_missing_run_fails():
    assert not D.decide_gate(rows(), replays=[*SAME, {"identical": False}])["criteria"]["S5"]
    assert not D.decide_gate(rows(), replays=[])["passed"]
    assert not D.decide_gate(rows()[:-1], replays=SAME)["passed"]
    without_one_p2 = [r for r in rows() if (r["policy"], r["generation_seed"], r["family"]) != ("p2_error_threshold", 913, "ridge")]
    assert not D.decide_gate(without_one_p2, replays=SAME)["complete"]


def test_accuracy_of_baap_is_not_a_criterion():
    bad = [r | ({"rmse_after": 5.0, "rmse_model": 5.0} if r["policy"] == "p4_baap_v1" else {}) for r in rows()]
    assert D.decide_gate(bad, replays=SAME)["passed"]


# ------------------------------------------------------------------ the execution set
@pytest.fixture
def results():
    with short_folder() as root, ResultsFolder(root / "r") as r:
        yield r


def decide(results, **answer):
    D._write(D.decision_folder(results) / D.GATE_FILE, {"passed": True, "correctness_ok": True} | answer)


def test_nothing_runs_before_the_gate_and_the_freeze(results):
    with pytest.raises(D.DriverError, match="not been decided"):
        D.freeze(results, CONFIG)
    with pytest.raises(D.DriverError, match="not frozen"):
        D.run_part(results, CONFIG, {}, {}, "x1_moderate", say=print)


def test_frozen_set_after_a_passed_gate(results):
    decide(results)
    s = D.freeze(results, CONFIG)
    assert s["n_runs"] == 1660 and len(s["repeats"]) == len(set(s["repeats"])) == 24 and len(s["replays"]) == len(set(s["replays"])) == 170
    drawn = D.by_name(CONFIG, [*s["repeats"], *s["replays"]])
    assert all(P.PART[r.part].essential for r in drawn)
    assert D.freeze(results, CONFIG) == s                   # written once


def test_a_failed_gate_keeps_the_strong_parts_out(results):
    decide(results, passed=False)
    with pytest.raises(D.DriverError, match="documented reason"):
        D.freeze(results, CONFIG)
    s = D.freeze(results, CONFIG, strong_omitted_reason="Gate S failed, no defect found, see report")
    assert s["n_runs"] == 1340 and set(s["omitted_by_gate"]) == {"x2_strong", "x2_strong_delay", "x4_strong"}
    with pytest.raises(D.DriverError, match="does not belong"):
        D.run_part(results, CONFIG, {}, {}, "x2_strong", say=print)


def test_a_violated_rule_stops_everything(results):
    decide(results, passed=False, correctness_ok=False)
    with pytest.raises(D.DriverError, match="S5"):
        D.freeze(results, CONFIG, strong_omitted_reason="whatever the reason is")


def test_a_passed_gate_cannot_be_used_to_leave_out_strong_parts(results):
    decide(results)
    with pytest.raises(D.DriverError, match="belong to the execution set"):
        D.freeze(results, CONFIG, strong_omitted_reason="not enough time for them")


def test_only_optional_parts_in_the_approved_order(results):
    decide(results)
    D.freeze(results, CONFIG)
    with pytest.raises(D.DriverError, match="may not be left out"):
        D.omit(results, "x3_budgets", "not enough time left")
    with pytest.raises(D.DriverError, match="first in the approved order"):
        D.omit(results, "x1_strict", "not enough time left")
    with pytest.raises(D.DriverError, match="reason"):
        D.omit(results, "x4_strong", " ")
    D.omit(results, "x4_strong", "not enough time left")
    s = D.execution_set(results)
    assert s["n_runs"] == 1580 and "x4_strong" not in s["parts"] and len(s["replays"]) == 170
    with pytest.raises(D.DriverError, match="not in the execution set"):
        D.omit(results, "x4_strong", "not enough time left")


def test_draws_do_not_depend_on_the_order():
    runs = P.planned_runs(CONFIG, "x1_moderate")
    assert D.draw(runs, 20) == D.draw(runs[::-1], 20)
