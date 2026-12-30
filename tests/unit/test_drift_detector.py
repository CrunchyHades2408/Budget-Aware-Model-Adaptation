"""The River wrapper and the policy descriptor of P3 (Phase 3 M3f). Invented errors."""
from __future__ import annotations

import hashlib
import importlib.metadata
import inspect
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import budget_adaptation
from budget_adaptation.drift import DETECTORS, DriftError, ErrorDetector
from budget_adaptation.experiments.config import load_phase3_config
from budget_adaptation.experiments.descriptor import descriptor_bytes, descriptor_ref, p3_policy
from budget_adaptation.persistence.jsonio import canonical_json_bytes
from budget_adaptation.policies import DriftRetraining, ErrorThreshold, NoRetraining

CFG = load_phase3_config()
P3 = CFG.policies.p3_drift_detector
APPROVED = {"adwin": {"delta": 0.002, "grace_period": 30, "clock": 32, "max_buckets": 5, "min_window_length": 5},
            "page_hinkley": {"mode": "up", "threshold": 50.0, "delta": 0.005, "min_instances": 30, "alpha": 0.9999}}
each_detector = pytest.mark.parametrize("kind", sorted(APPROVED))


def river(kind):
    from river.drift import ADWIN, PageHinkley
    return {"adwin": ADWIN, "page_hinkley": PageHinkley}[kind]


def alarms(detector, values) -> list:
    return [k for k, v in enumerate(values) if detector.update(v)]


def python(code) -> str:
    env = {**os.environ, "PYTHONPATH": str(Path(budget_adaptation.__file__).resolve().parents[1])}
    r = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=600, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


# ------------------------------------------------------------------ parameters
@each_detector
def test_the_preliminary_settings_are_all_the_constructor_parameters(kind):
    """Nothing is left to a River default, and the project configuration is the approved one (A-50, A-53)."""
    names = [n for n in inspect.signature(river(kind).__init__).parameters if n != "self"]
    assert set(names) == set(DETECTORS[kind]) == set(APPROVED[kind]) and set(DETECTORS) == set(APPROVED)
    got = p3_policy(P3, kind)
    assert dict(got.params) == APPROVED[kind]
    assert {n: type(v) for n, v in got.params.items()} == {n: type(v) for n, v in APPROVED[kind].items()}
    inside = got._monitor._river
    assert type(inside) is river(kind) and {n: getattr(inside, n) for n in names} == APPROVED[kind]


@each_detector
def test_every_parameter_is_passed_explicitly(kind, monkeypatch):
    from river import drift
    calls, name = [], river(kind).__name__
    monkeypatch.setattr(drift, name, lambda *a, **k: calls.append((a, k)))
    ErrorDetector(kind, APPROVED[kind])
    assert calls == [((), APPROVED[kind])]


@pytest.mark.parametrize("kind, change", [
    ("adwin", {"delta": None}), ("adwin", {"delta": 0.0}), ("adwin", {"delta": 1.0}), ("adwin", {"delta": math.nan}),
    ("adwin", {"clock": 32.0}), ("adwin", {"clock": True}), ("adwin", {"grace_period": 0}),
    ("adwin", {"threshold": 50.0}), ("page_hinkley", {"threshold": 50}), ("page_hinkley", {"threshold": math.inf}),
    ("page_hinkley", {"threshold": 0.0}), ("page_hinkley", {"delta": -0.005}), ("page_hinkley", {"alpha": 1.5}),
    ("page_hinkley", {"alpha": np.float64(0.5)}), ("page_hinkley", {"mode": "both"}),
    ("page_hinkley", {"mode": "down"}), ("page_hinkley", {"min_instances": -1})])
def test_invalid_parameters_are_refused(kind, change):
    with pytest.raises(DriftError, match=next(iter(change))):
        DriftRetraining(kind, {**APPROVED[kind], **change})


@each_detector
def test_incomplete_parameters_and_unknown_detectors_are_refused(kind):
    for name in APPROVED[kind]:
        with pytest.raises(DriftError, match="exactly the parameters"):
            ErrorDetector(kind, {k: v for k, v in APPROVED[kind].items() if k != name})
    for other in ("ADWIN", "kswin", "", None):
        with pytest.raises(DriftError, match="must be one of"):
            ErrorDetector(other, APPROVED[kind])
    with pytest.raises(ValueError, match="must be one of"):
        p3_policy(P3, "ADWIN")


@each_detector
@pytest.mark.parametrize("value", [-0.1, math.nan, math.inf, 1, None, np.float64(0.1), "0.1"])
def test_only_finite_absolute_errors_are_taken(kind, value):
    with pytest.raises(DriftError, match="absolute error"):
        ErrorDetector(kind, APPROVED[kind]).update(value)


# ------------------------------------------------------------------ behaviour at the preliminary settings
RISE, FALL = [0.1] * 64 + [5.0] * 96, [5.0] * 64 + [0.1] * 96


def test_adwin_alarms_when_the_error_rises_and_when_it_falls():
    for values in (RISE, FALL):
        got = alarms(ErrorDetector("adwin", APPROVED["adwin"]), values)
        assert got and got[0] >= 64 and got[0] % 32 == 31     # it looks at every 32nd error


def test_page_hinkley_alarms_when_the_error_rises_only():
    got = alarms(ErrorDetector("page_hinkley", APPROVED["page_hinkley"]), RISE)
    assert got and got[0] >= 64
    assert alarms(ErrorDetector("page_hinkley", APPROVED["page_hinkley"]), FALL) == []


@each_detector
def test_no_alarm_without_a_change(kind):
    noise = np.abs(np.random.default_rng(3).normal(size=400) * 0.015).tolist()
    for values in ([0.0] * 400, [0.3] * 400, noise):
        assert alarms(ErrorDetector(kind, APPROVED[kind]), values) == []


@each_detector
def test_the_answers_are_those_of_a_bare_river_detector(kind):
    rng = np.random.default_rng(11)
    for scale in (0.02, 1.0, 40.0):
        values = np.abs(rng.normal(size=600) * np.repeat([1, 9, 1, 25, 3, 0.2], 100) * scale).tolist()
        bare, expected = river(kind)(**APPROVED[kind]), []
        for k, v in enumerate(values):
            bare.update(v)
            if bare.drift_detected:
                expected.append(k)
        assert alarms(ErrorDetector(kind, APPROVED[kind]), values) == expected
    assert expected                                           # the largest scale does alarm


@each_detector
def test_the_answer_belongs_to_the_last_error_only(kind):
    d = ErrorDetector(kind, APPROVED[kind])
    first = alarms(d, RISE)[0]
    d = ErrorDetector(kind, APPROVED[kind])
    assert [d.update(v) for v in RISE[:first + 2]] == [False] * first + [True, False]


# ------------------------------------------------------------------ imports
def test_river_is_loaded_with_the_first_detector_only():
    got = python("import sys\n"
                 "import budget_adaptation.policies, budget_adaptation.drift, budget_adaptation.experiments.runner\n"
                 "import budget_adaptation.experiments.descriptor\n"
                 "from budget_adaptation.drift import ErrorDetector, check_params\n"
                 f"check_params('adwin', {APPROVED['adwin']!r})\n"
                 "a = 'river' in sys.modules\n"
                 f"ErrorDetector('adwin', {APPROVED['adwin']!r})\n"
                 "print(a, 'river' in sys.modules)")
    assert got == "False True"


def test_the_wrapper_knows_nothing_of_the_project():
    got = python("import sys, budget_adaptation.drift\n"
                 "print(sorted(m for m in sys.modules if m.startswith('budget_adaptation')))")
    assert got == "['budget_adaptation', 'budget_adaptation.drift', 'budget_adaptation.drift.detector']"
    public = [n for n in vars(ErrorDetector) if not n.startswith("_")]
    assert public == ["update"] and list(inspect.signature(ErrorDetector.update).parameters) == ["self", "abs_error"]


# ------------------------------------------------------------------ descriptor (A-94)
EXPECTED = {                                                # written out, not generated
    "adwin": '{\n "detector": "adwin",\n "params": {\n  "clock": 32,\n  "delta": 0.002,\n  "grace_period": 30,\n'
             '  "max_buckets": 5,\n  "min_window_length": 5\n },\n "policy": "p3_drift_detector",\n'
             ' "river": "0.27.0"\n}\n',
    "page_hinkley": '{\n "detector": "page_hinkley",\n "params": {\n  "alpha": 0.9999,\n  "delta": 0.005,\n'
                    '  "min_instances": 30,\n  "mode": "up",\n  "threshold": 50.0\n },\n'
                    ' "policy": "p3_drift_detector",\n'
                    ' "river": "0.27.0"\n}\n'}


@each_detector
def test_descriptor_bytes_and_hash(kind):
    policy = p3_policy(P3, kind)
    data = descriptor_bytes(policy)
    assert data == EXPECTED[kind].encode("utf-8")             # indentation and the trailing newline included
    assert descriptor_ref(policy) == hashlib.sha256(EXPECTED[kind].encode("utf-8")).hexdigest()
    content = json.loads(data)
    assert content == {"policy": "p3_drift_detector", "detector": kind, "params": APPROVED[kind],
                       "river": importlib.metadata.version("river")}
    assert data == canonical_json_bytes(content)
    compact = json.dumps(content, sort_keys=True, separators=(",", ":")).encode()
    assert descriptor_ref(policy) not in (hashlib.sha256(compact).hexdigest(), hashlib.sha256(data[:-1]).hexdigest(),
                                          CFG.sha256())


@each_detector
def test_equivalent_descriptors_are_identical(kind):
    """Another object and another order of the parameters: same bytes. Use changes nothing."""
    a, b = p3_policy(P3, kind), DriftRetraining(kind, dict(reversed(APPROVED[kind].items())))
    assert list(a.params) != list(b.params) and descriptor_bytes(a) == descriptor_bytes(b)
    b._monitor.update(1.0)
    assert descriptor_ref(a) == descriptor_ref(b)
    with pytest.raises(TypeError):
        a.params["delta"] = 0.5


def test_every_component_changes_the_hash(monkeypatch):
    refs = {descriptor_ref(p3_policy(P3, kind)) for kind in APPROVED}
    assert len(refs) == 2
    for kind, change in (("adwin", {"delta": 0.01}), ("adwin", {"clock": 31}), ("page_hinkley", {"alpha": 1.0}),
                         ("page_hinkley", {"threshold": math.nextafter(50.0, 51)})):
        refs.add(descriptor_ref(DriftRetraining(kind, {**APPROVED[kind], **change})))
    monkeypatch.setattr(importlib.metadata, "version", lambda name: "0.27.1")
    refs |= {descriptor_ref(p3_policy(P3, kind)) for kind in APPROVED}
    assert len(refs) == 8


def test_descriptor_in_a_separate_process():
    got = python("from budget_adaptation.experiments.config import load_policies_config\n"
                 "from budget_adaptation.experiments.descriptor import descriptor_ref, p3_policy\n"
                 "c = load_policies_config().p3_drift_detector\n"
                 "print(*(descriptor_ref(p3_policy(c, k)) for k in ('adwin', 'page_hinkley')))")
    assert got.split() == [hashlib.sha256(EXPECTED[k].encode()).hexdigest() for k in ("adwin", "page_hinkley")]


def test_only_p3_has_a_descriptor():
    for other in (NoRetraining(), ErrorThreshold(0.3, 40), None):
        with pytest.raises(TypeError, match="only P3"):
            descriptor_bytes(other)
