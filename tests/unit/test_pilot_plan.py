"""Run matrix of the Phase 3 pilot (M3j; EXPERIMENTAL_PROTOCOL §4.1). No model is fitted and no pilot stream is read."""
from __future__ import annotations

import subprocess
import sys
from collections import Counter

import pytest

from budget_adaptation.experiments import pilot as P
from budget_adaptation.experiments.config import load_phase3_config
from budget_adaptation.experiments.descriptor import descriptor_ref

CONFIG = load_phase3_config()
STOCKS = ["ICICIBANK", "INFY", "RELIANCE", "MARUTI", "SUNPHARMA", "HINDUNILVR", "BHARTIARTL", "TATASTEEL", "LT",
          "TITAN"]
FIVE = [("p0_no_retraining", None), ("p1_periodic", None), ("p2_error_threshold", None),
        ("p3_drift_detector", "adwin"), ("p3_drift_detector", "page_hinkley")]
FOUR = ["linear", "ridge", "random_forest", "gradient_boosting"]


def changed(**parts):
    """The configuration with other pilot values: ``real__stocks=[...]``."""
    pilot = CONFIG.pilot
    for path, value in parts.items():
        outer, _, inner = path.partition("__")
        new = getattr(pilot, outer).model_copy(update={inner: value}) if inner else value
        pilot = pilot.model_copy(update={outer: new})
    return CONFIG.model_copy(update={"pilot": pilot})


def test_the_matrix_is_the_approved_one():
    """Written out here independently of the configuration."""
    expected = {("real", ("real", s), f, d, *c) for s in STOCKS for f in FOUR for d in (0, 5) for c in FIVE}
    expected |= {("synthetic", ("synthetic", n, s), f, d, *c) for n in (
        "none", "concept_abrupt_medium", "volatility_abrupt_medium") for s in range(1000, 1005)
        for f in ("ridge", "random_forest") for d in (0, 5) for c in FIVE}
    expected |= {("smoke", ("synthetic", "none", 1000), f, d, *c) for f in ("linear", "gradient_boosting")
                 for d in (0, 5) for c in FIVE}
    runs = P.pilot_runs(CONFIG)
    assert len(runs) == len(expected) == 720
    assert {(r.part, r.stream, r.family, r.delay, r.policy, r.detector) for r in runs} == expected
    assert Counter(r.part for r in runs) == {"real": 400, "synthetic": 300, "smoke": 20}
    assert set(Counter((r.policy, r.detector) for r in runs).values()) == {144}
    assert Counter(r.delay for r in runs) == {0: 360, 5: 360} and P.pilot_runs(CONFIG) == runs
    assert not any(2000 <= r.stream[2] < 2030 for r in runs if r.stream[0] == "synthetic")


@pytest.mark.parametrize("change", [
    {"delays": [0]}, {"delays": [0, 5, 20]}, {"policies": ["p0_no_retraining"]}, {"real__stocks": STOCKS[:9]},
    {"real__families": ["ridge"]}, {"synthetic__seeds": [1000]}, {"synthetic__families": ["ridge", "linear"]}])
def test_another_matrix_is_refused(change):
    with pytest.raises(P.PilotError):
        P.pilot_runs(changed(**change))


def test_a_pending_setting_is_refused():
    with pytest.raises(ValueError, match="pending"):
        P.pilot_runs(changed(model_seeds__real=None))


def test_the_policies_have_the_approved_settings():
    made = {c: P.make_policy(CONFIG, *c) for c in P.policy_configurations(CONFIG)}
    assert list(made) == FIVE
    p1, p2, adwin, ph = (made[c][0] for c in FIVE[1:])
    assert p1.period == 63 and (p2.tau_e, p2.n_e) == (0.3, 40)
    assert dict(adwin.params) == {"delta": 0.002, "grace_period": 30, "clock": 32, "max_buckets": 5,
                                  "min_window_length": 5}
    assert dict(ph.params) == {"mode": "up", "threshold": 50.0, "delta": 0.005, "min_instances": 30, "alpha": 0.9999}
    assert [made[c][1] for c in FIVE] == [CONFIG.sha256()] * 3 + [descriptor_ref(adwin), descriptor_ref(ph)]
    assert P.make_policy(CONFIG, *FIVE[1])[0] is not p1                    # every run gets a new object
    with pytest.raises(P.PilotError):
        P.make_policy(CONFIG, "p4", None)


def test_the_repeated_runs_follow_the_rule():
    """Every family, configuration and delay once per data kind; fixed before any result."""
    runs = P.repeated_runs(CONFIG)
    assert set(runs) <= set(P.pilot_runs(CONFIG)) and len(runs) == len(set(runs)) == 80
    assert {r.part: r.stream for r in runs} == {"real": ("real", "ICICIBANK"), "smoke": ("synthetic", "none", 1000),
                                                "synthetic": ("synthetic", "concept_abrupt_medium", 1000)}
    cells = Counter((r.stream[0], r.family, r.delay, r.policy, r.detector) for r in runs)
    assert set(cells.values()) == {1} and len(cells) == 2 * 4 * 2 * 5


def test_the_command_shows_the_plan_without_data():
    p = subprocess.run([sys.executable, "-B", "-m", "budget_adaptation.experiments.pilot", "plan"], capture_output=True,
                       text=True)
    assert p.returncode == 0, p.stderr
    assert p.stdout.startswith("720 runs {'real': 400, 'synthetic': 300, 'smoke': 20}; 80 repeated")


@pytest.mark.parametrize("action", ["run", "repeat"])
def test_the_command_needs_build_and_results(action, capsys):
    with pytest.raises(SystemExit) as e:
        P.main([action])
    assert e.value.code == 2 and "--build and --results are needed" in capsys.readouterr().err
