"""Stored runs with limits for the tests. Invented labels and artificial times; nothing here is a result."""
from __future__ import annotations

import copy
import dataclasses

import numpy as np

from budget_adaptation.budget.calibration import calibrate
from budget_adaptation.budget.profiles import parse_request, resolve_budget
from budget_adaptation.budget.protocol import FitJob
from budget_adaptation.experiments.phase4_config import load_phase4_config, make_policy
from budget_adaptation.experiments.phase4_storage import run_and_store_enforced
from budget_adaptation.experiments.storage import SyntheticSource
from budget_adaptation.policies import ErrorThreshold, NoRetraining, PeriodicRetraining
from budget_adaptation.policies.baap import BaapPolicy
from budget_adaptation.streams import LabelGate, synthetic_stream
from budget_adaptation.streams.data import LabelStore
from tests.fixtures.baap import RIDGE, W
from tests.fixtures.budget import ScriptedWorker
from tests.fixtures.streams import small_synthetic

CONFIG = load_phase4_config()
N = 300


def make_stream(seed: int = 7, flip: int | None = 120, missing=(), zero=(), scale: float = 1.0, grow: float = 1.0):
    """(stream, source). The relation between one feature and the return changes its sign ``flip`` sessions into the stage.
    ``scale``: all returns; ``grow``: the returns from session 120 of the stage on."""
    source = small_synthetic(seed=seed, **{"segments.initial_pool": 220, "segments.validation": N})
    stream = synthetic_stream(source)
    X, start = stream._X, stream.stage_start

    y, ok = stream._labels._y.copy(), stream._labels._ok.copy()
    t = np.arange(len(y))
    sign = np.where((flip is None) | (t < start + (flip or 0)), 1.0, -1.0)
    y[:] = 0.01 * sign * np.nan_to_num(X[:len(y), 0]) + 0.004 * np.random.default_rng(seed).normal(size=len(y))
    y *= scale * np.where(t < start + 120, 1.0, grow)
    y[[start + i for i in zero]] = 0.0
    y[[start + i for i in missing]], ok[[start + i for i in missing]] = np.nan, False
    return dataclasses.replace(stream, _labels=LabelStore(y, ok)), SyntheticSource(source)


def calibration_of(stream, tau: float = 1.0):
    """``tau_ref`` is ``tau`` exactly."""
    job = FitJob(RIDGE, LabelGate(stream, 0).initial_training_rows(W), 0, 1)
    return calibrate(job, stream.stream_id, make_worker=lambda j, s: ScriptedWorker(j, s, initial_s=tau))


def scripted(seconds=None, **k):
    return lambda job, sid: ScriptedWorker(job, sid, seconds, **k)


def custom(k: int, b: float, label: str = "test") -> dict:
    return {"custom": {"label": label, "max_deployments": k, "max_charged_seconds": b}}


def arguments(data, name="p4_baap_v1", request=None, delay=0, policy=None, experiment="x", tau=1.0) -> dict:
    """Arguments of ``run_and_store_enforced``."""
    stream, source = data
    c = calibration_of(stream, tau)
    b = resolve_budget(parse_request(request or custom(50, 1024.0)), stream_length=N, tau_ref_s=c.tau_ref_s, calibration_sha256=c.sha256)
    made, ref = make_policy(CONFIG, name, "moderate")
    return {"experiment_id": experiment, "stream": stream, "source": source, "spec": RIDGE, "delay": delay, "window": W,
            "policy": policy or made, "config_ref": ref, "budget": b, "calibration": c}


def store(results, data, seconds=None, make_worker=None, **k):
    """(stored run, what a replay needs). The replay gets a new policy object."""
    a = arguments(data, **k)
    run = run_and_store_enforced(results, make_worker=make_worker or scripted(seconds), **a)
    return run, settings(a)


def settings(a: dict) -> dict:
    s = {n: a[n] for n in ("stream", "spec", "delay", "window", "config_ref")}
    policy = a["policy"]
    fresh = type(policy)(**_init(policy)) if _init(policy) is not None else copy.deepcopy(policy)
    return {**s, "policy": fresh}


def _init(policy):
    kind = type(policy)
    return {NoRetraining: lambda: {}, PeriodicRetraining: lambda: {"period": policy.period},
            ErrorThreshold: lambda: {"tau_e": policy.tau_e, "n_e": policy.n_e}, BaapPolicy: lambda: {"params": policy.params},
            }.get(BaapPolicy if isinstance(policy, BaapPolicy) else kind, lambda: {"detector": policy.detector, "params": dict(policy.params)})()
