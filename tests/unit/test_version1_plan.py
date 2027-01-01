"""The plan of Version 1: sizes, seeds, scenarios, budgets, changes of BAAP-v1, and the files that must stay as approved (A-119 to A-123)."""
import dataclasses

import pytest
import yaml

from budget_adaptation.experiments.phase4_config import CONFIGURATIONS, P4, load_baap
from budget_adaptation.policies.baap import HoldoutComparison
from budget_adaptation.streams.data import StreamError, synthetic_stream
from budget_adaptation.utils.hashing import sha256_text_normalized
from budget_adaptation.utils.paths import repo_root
from budget_adaptation.version1 import plan as P

CONFIG = P.load_v1_config()
# SHA-256 (line endings normalised) at the merged main f72c862. Version 1 may not change these files (criteria E8 and E9).
UNCHANGED = {
    "src/budget_adaptation/streams/data.py":
        "0da644b8e75ff4a8c5aa0669ede02ca647a74c9a058be8fb8de8a998bb6a413a",
    "src/budget_adaptation/streams/gate.py":
        "08faae443bf44ac2e181d88672abb0ae0cad25840aaf1f59b82a6b303de71c9b",
    "src/budget_adaptation/experiments/config.py":
        "3bc0a6ae3b4635e4721d64f4563c82dd5ec6bee13f626954918ed3cdf91ed8ec",
    "src/budget_adaptation/policies/baap.py":
        "d7c7d203324daeec5fc2c45ecb47f5384f0faf59c7b1d3fb3e32ada72cbe8393",
    "src/budget_adaptation/policies/drift_detector.py":
        "690f835d00e9f8f535dd2841a94a4432e9fd15a15ac60901ec4e12d7454f472e",
    "src/budget_adaptation/drift/detector.py":
        "1e9315ea99e0e06f4c4e9d70f9fab561823d497bb011af5dfd0a3794b4524e47",
    "src/budget_adaptation/budget/enforcing.py":
        "1b7b1f9129a8861716d1658cea6fa431d43f296d57ea3af23ea4c407aa24c69d",
    "src/budget_adaptation/budget/profiles.py":
        "312872d11532109b300c704d6005d51ed082bffec538e8d6b1a446a6a241d00f",
    "src/budget_adaptation/budget/worker.py":
        "009a8db8c01dfc0aa8a65440a39d737f9a1a3ced8b40230c2d4d675183145490",
    "src/budget_adaptation/data/partitions.py":
        "90c6a12d44aa80fda5a81b63201ca50b57a51ec09e1198608da0481e30bcd68f",
    "configs/baap_v1.yaml":
        "dfe54f9f5ab2a4b0dcf07964c9e112e59a0c57a215726daf9afc292fe9e89d77",
    "configs/budgets.yaml":
        "ad0b1513e0e6434ceea58d801dfd1e00446eeeb079a5e76c7cca10ddda4d3216",
    "configs/budgets_phase4.yaml":
        "d76d4455100ce6b5464ff5a091d1c632749cf1fe44169ababeb6b41ece6fbb5d",
    "configs/data.yaml":
        "b8f35017def67592d4bae2b41f31ec6996dfbfb1342480124b66207853810485",
    "configs/models.yaml":
        "dc41927b48eff5da1837c3def527d53f9d979b57053b67f9751c81dc25a74e6b",
    "configs/policies.yaml":
        "66cb60c6bfa9ab17d1d73a2e31fdefb4e566f5b46f0bc43a70b627b8ca3290b3",
    "configs/synthetic_drift.yaml":
        "998f013b17d6e54cd26c7887b34ff5ca5c5f23c31a1b6cfaf7c978959d0eff0e",
    "configs/experiments/phase3_pilot.yaml":
        "15a36c7508c7dee3059bd727d374a4a2e33e17975dcfe442151cc4b4729eea05",
    "configs/experiments/phase4_validation.yaml":
        "e64b017c3d2ee005de2e6070631c542e21c0c1047d5fca79a3e145a395f49122",
}


@pytest.mark.parametrize("path", sorted(UNCHANGED))
def test_lock_and_approved_settings_are_those_of_main(path):
    assert sha256_text_normalized(repo_root() / path) == UNCHANGED[path]


def test_sizes_of_the_plan():
    assert P.totals(CONFIG) == {"unique": 1660, "essential": 1280, "gate": 120, "calibrations": 150}
    assert {p.name for p in P.PARTS if not p.essential} == set(P.CUT_ORDER)
    assert sum(P.PART[p].size for p in P.CUT_ORDER) == 380
    assert sum(p.size for p in P.PARTS if p.strong) == 320


def test_essential_parts_come_first():
    flags = [p.essential for p in P.PARTS]
    assert flags == sorted(flags, reverse=True)


def test_every_essential_question_has_all_stocks_or_seeds_and_all_policies():
    for part, n in (("x1_moderate", 10), ("x2_core", 50), ("x2_strong", 10), ("x3_budgets", 10), ("x4_real", 10)):
        assert len({r.stream for r in P.planned_runs(CONFIG, part)}) == n
    for part in ("x1_moderate", "x2_core", "x2_strong"):
        assert {r.configuration for r in P.planned_runs(CONFIG, part)} == set(CONFIGURATIONS)


@pytest.mark.parametrize("part,seed", [("x2_core", 2000), ("x2_core", 2029), ("x2_strong", 910), ("x2_strong", 900), ("x2_core", 1010),
                                       ("gate_s", 1000), ("gate_s", 900), ("gate_s", 2000)])
def test_a_seed_of_another_role_is_refused(part, seed):
    run = P.V1Run(part, (P.SYNTHETIC, "none", seed), "ridge", 0, "moderate", "p0_no_retraining")
    with pytest.raises(P.PlanError, match=f"seed {seed}"):
        P.load_v1_streams(CONFIG, None, [run])


def test_the_loader_refuses_a_reserved_seed_by_itself():
    from budget_adaptation.synthetic.generator import generate
    made = generate(P.scenario_config(CONFIG, "none", 1000))
    with pytest.raises(StreamError, match="test seed"):
        synthetic_stream(dataclasses.replace(made, meta={**made.meta, "seed": 2000}))


def test_gate_and_experiment_seeds_are_disjoint():
    gate = {r.stream[2] for r in P.planned_runs(CONFIG, "gate_s")}
    used = {r.stream[2] for p in P.PARTS for r in P.planned_runs(CONFIG, p.name) if r.stream[0] == P.SYNTHETIC}
    assert gate == set(range(910, 920)) and used == set(range(1000, 1010))


@pytest.mark.parametrize("change", [
    lambda c: c["seeds"].update(gate_s=list(range(900, 910))), lambda c: c["seeds"].update(experiments=list(range(1000, 1011))),
    lambda c: c["scenarios"]["none"].update(strong=True), lambda c: c["scenarios"].pop("concept_gradual_medium"),
    lambda c: c["budgets"]["ktightbtight"].update(k=4), lambda c: c["variants"]["tau_low"].update(tau0=0.01),
    lambda c: c["variants"].update(more={"tau0": 0.2}), lambda c: c["configurations"].pop(), lambda c: c.update(stage="test"),
    lambda c: c.update(test_data_access="allowed"), lambda c: c.update(unknown=1)])
def test_a_changed_plan_is_refused(tmp_path, change):
    path = repo_root() / "configs" / "version1" / "experiments.yaml"
    content = yaml.safe_load(path.read_text(encoding="utf-8"))
    change(content)
    (tmp_path / "x.yaml").write_text(yaml.safe_dump(content), encoding="utf-8")
    with pytest.raises(ValueError):
        P.load_v1_config(tmp_path / "x.yaml")


def test_only_the_artificial_scenarios_leave_the_approved_levels():
    for name, s in CONFIG.file.scenarios.items():
        c = P.scenario_config(CONFIG, name, 1000)
        assert (c.signal.target_r2, c.severity.concept_delta["high"]) == ((0.20, 0.4596) if s.strong else (0.05, 0.06))
        assert c.drift.placement.segment == "validation"
        assert ("artificial" in name) is s.strong


def test_scenario_names_of_stored_runs():
    key = {"data_kind": "synthetic", "scenario": "concept_abrupt_high", "stream_id": "syn_concept_abrupt_high_r2-0p2_seed1000_x"}
    assert P.scenario_name(key) == P.STRONG
    assert P.scenario_name({**key, "stream_id": "syn_concept_abrupt_high_r2-0p05_seed1000_x"}) == "concept_abrupt_high"
    assert P.scenario_name({"data_kind": "synthetic", "scenario": "none", "stream_id": "syn_none_none_none_r2-0p2_seed910_x"}) == P.STRONG_NONE
    assert P.scenario_name({"data_kind": "real", "scenario": None, "stream_id": "real_INFY"}) == P.REAL


def _policy(name, budget="moderate"):
    return P.make_v1_policy(CONFIG, P.V1Run("x", (P.REAL, "INFY"), "ridge", 0, budget, name))


def test_the_policies_without_a_change_are_those_of_phase_4():
    from budget_adaptation.experiments.phase4_config import make_policy
    for name in CONFIGURATIONS:
        mine, ref = _policy(name)
        theirs, same = make_policy(CONFIG.phase4, name, "moderate")
        assert type(mine) is type(theirs) and ref == same and mine.name == theirs.name
    assert _policy(P4)[0].params == load_baap()
    assert [_policy("p1_periodic", b)[0].period for b in ("strict", "moderate", "ktightbfree")] == [126, 63, 21]


@pytest.mark.parametrize("name", sorted(P.VARIANTS))
def test_a_change_changes_one_thing_and_has_its_own_name(name):
    policy, ref = _policy(P.VARIANT_PREFIX + name)
    base = load_baap()
    different = {f.name: getattr(policy.params, f.name) for f in dataclasses.fields(base) if getattr(policy.params, f.name) != getattr(base, f.name)}
    assert different == dict(P.VARIANTS[name]) and policy.name == P.VARIANT_PREFIX + name and ref != _policy(P4)[1]


def test_accept_all_differs_only_in_the_answer():
    worse = HoldoutComparison(1, 40, 40, 2.0, 1.0, 1.3)
    policy, base = _policy(P.VARIANT_PREFIX + "accept_all")[0], _policy(P4)[0]
    assert policy.accept(worse) is True and base.accept(worse) is False
    assert policy._next_reference == 1.3
    with pytest.raises(ValueError):
        policy.accept(dataclasses.replace(worse, n=39))


def test_custom_budgets():
    class Calibration:
        tau_ref_s, sha256 = 0.5, "a" * 64

    class Stream:
        stage_start, stage_end = 100, 839
    b = {n: P.budget_for(CONFIG, Calibration, Stream, n) for n in (*P.BUDGETS, "moderate")}
    assert {n: (x.max_deployments, x.max_charged_seconds) for n, x in b.items()} == {
        "ktightbtight": (3, 1.75), "ktightbfree": (3, 30.0), "kfreebtight": (739, 1.75), "kfreebfree": (739, 30.0), "moderate": (12, 6.0)}
