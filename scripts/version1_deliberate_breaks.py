"""Deliberate breaks for Version 1: each new rule is switched off once, and a named test must notice it (criterion E4).

    python scripts/version1_deliberate_breaks.py --out NEW_FILE.json

The same procedure as ``phase4_deliberate_breaks.py``, with the breaks below: temporary copy, unbroken copy first, hashes before and after.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import phase4_deliberate_breaks as B  # noqa: E402

PLAN, GATE, STATS, RUNS = (f"tests/{n}.py" for n in ("unit/test_version1_plan", "unit/test_version1_gate", "unit/test_version1_statistics",
                                                     "integration/test_version1_runs"))
V1 = "version1/"
B.PARTS = (*B.PARTS, "dashboard")
B.BREAKS = [
    ("seed roles not checked", V1 + "plan.py", "_need(r.stream[2] in SEEDS[role]", "_need(True", PLAN + "::test_a_seed_of_another_role_is_refused[x2_core-2000]"),
    ("gate seeds allowed in the experiments", V1 + "plan.py", "role = GATE_ROLE if r.part == GATE.name else EXPERIMENT_ROLE",
     "role = GATE_ROLE if r.stream[2] < 1000 else EXPERIMENT_ROLE", PLAN + "::test_a_seed_of_another_role_is_refused[x2_strong-910]"),
    ("changed limits of the plan accepted", V1 + "plan.py", "_need({n: dict(v) for n, v in f.variants.items()} == dict(VARIANTS)", "_need(True",
     PLAN + "::test_a_changed_plan_is_refused"),
    ("artificial scenario shown under the approved name", V1 + "plan.py", "if STRONG_MARK in key[\"stream_id\"]", "if False",
     PLAN + "::test_scenario_names_of_stored_runs"),
    ("accept-all also in the normal policy", V1 + "plan.py", "return make_policy(config.phase4, run.configuration, run.budget if run.budget in PROFILES else \"relaxed\")",
     "return (AcceptAll(config.phase4.baap), \"x\") if run.configuration == P4 else make_policy(config.phase4, run.configuration, run.budget if run.budget in PROFILES else \"relaxed\")",
     PLAN + "::test_the_policies_without_a_change_are_those_of_phase_4"),
    ("limit of S2 ignored", V1 + "driver.py", "better >= LIMITS[\"s2_seeds_better\"] and ", "", GATE + "::test_each_criterion_can_fail_alone"),
    ("incomplete gate accepted", V1 + "driver.py", "complete = set(P.SEEDS[P.GATE_ROLE]), {}, len(rows) == n_expected", "complete = set(P.SEEDS[P.GATE_ROLE]), {}, True",
     GATE + "::test_a_different_replay_or_a_missing_run_fails"),
    ("different replay accepted by the gate", V1 + "driver.py", "same = len(replays) > 0 and all(x[\"identical\"] for x in replays)", "same = len(replays) > 0",
     GATE + "::test_a_different_replay_or_a_missing_run_fails"),
    ("freeze without a passed gate", V1 + "driver.py", "_need(decided[\"passed\"] or bool(strong_omitted_reason),", "_need(True,",
     GATE + "::test_a_failed_gate_keeps_the_strong_parts_out"),
    ("experiments after a violated rule", V1 + "driver.py", "_need(decided[\"correctness_ok\"],", "_need(True,", GATE + "::test_a_violated_rule_stops_everything"),
    ("essential part left out", V1 + "driver.py", "_need(part in P.CUT_ORDER,", "_need(True or part in P.CUT_ORDER,",
     GATE + "::test_only_optional_parts_in_the_approved_order"),
    ("repeats drawn from optional runs", V1 + "driver.py", "for p in kept if p.essential for r in P.planned_runs", "for p in kept for r in P.planned_runs",
     GATE + "::test_frozen_set_after_a_passed_gate"),
    ("first session of the change counted as before it", V1 + "measures.py", "r[\"origin_idx\"] >= first], \"after\")", "r[\"origin_idx\"] > first], \"after\")",
     RUNS + "::test_measures_against_a_direct_calculation"),
    ("dates drawn separately for each stock", V1 + "statistics.py", "out[i] = 0.5 * np.mean(np.log((times @ ea) / (times @ eb)))",
     "out[i] = 0.5 * np.mean([math.log((w @ ea[:, j]) / (w @ eb[:, j])) for j in range(len(stocks)) for w in [np.bincount(rng.integers(0, t, t), minlength=t)]])",
     STATS + "::test_date_interval_draws_the_same_dates_for_all_stocks"),
    ("correction without the group size", V1 + "statistics.py", "min(1.0, (len(known) - k) * v)", "min(1.0, v)", STATS + "::test_holm"),
    ("equal pairs kept in the test", V1 + "statistics.py", "x = np.array([v for v in d if v != 0.0])", "x = np.array([v if v else 1e-12 for v in d])",
     STATS + "::test_pairs_without_a_difference_are_counted_and_left_out"),
    ("incomplete tables accepted", V1 + "tables.py", "_need(allow_incomplete or len(rows) == final[\"n_runs\"],", "_need(True,",
     RUNS + "::test_an_incomplete_execution_set_gives_no_tables"),
    ("other pilot table accepted", V1 + "tables.py", "_need(sha256_bytes(data) == PILOT_SHA256,", "_need(True,", RUNS + "::test_a_changed_pilot_table_is_refused"),
    ("damaged table shown", "persistence/reader.py", "if hashlib.sha256(data).hexdigest() != known[name]:", "if False:",
     RUNS + "::test_the_reader_refuses_damage_and_other_folders"),
    ("reader leaves its folder", "persistence/reader.py", "if folder.parent != self._root:", "if False:",
     RUNS + "::test_the_reader_stays_in_its_folder"),
]

if __name__ == "__main__":
    sys.exit(B.main())
