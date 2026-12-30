"""Zero and training-window-mean reference forecasts: schema, values and refused records (Phase 3 M3g; A-45, A-99)."""
from __future__ import annotations

import dataclasses
import math
from contextlib import nullcontext
from fractions import Fraction

import numpy as np
import pytest

from budget_adaptation.models import ModelError, forecaster
from budget_adaptation.persistence import tables as T
from budget_adaptation.persistence.compare import Outcome, compare_tables
from budget_adaptation.persistence.schemas import PREDICTIONS, PREDICTIONS_V2
from budget_adaptation.streams import LabelGate, LabelGateError, load_real_streams, synthetic_stream
from budget_adaptation.streams.gate import TrainingRows
from budget_adaptation.streams.predictions import (ZERO_FORECAST, PredictionTableError, ReferenceRow,
                                                   prediction_table_columns, prediction_table_columns_v2)
from tests.fixtures.streams import SYMBOLS, MiniBuild, small_synthetic, walk
from tests.integration.test_model_prequential import DELAYS, FAMILIES, VARIANTS, spec

each_family = pytest.mark.parametrize("family", FAMILIES)


@pytest.fixture(scope="module")
def streams(tmp_path_factory):
    real = load_real_streams(MiniBuild().write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)
    return {**real, "synthetic": synthetic_stream(small_synthetic())}


def finished(stream, delay=5):
    """(finished gate, matching reference rows) of one pass with fixture forecasts."""
    gate = LabelGate(stream, delay)
    origins = walk(gate, stream)["features"]
    return gate, [ReferenceRow(t, "fixture-v0", 0.25) for t in origins]


def rows_of(y, n_features=18) -> TrainingRows:
    y = np.array(y, dtype=np.float64)
    return TrainingRows(np.arange(len(y), dtype=np.int64),
                        np.random.default_rng(3).normal(size=(len(y), n_features)), y)


def fit(y, family="ridge", **kw):
    return forecaster.fit_model(spec(family), rows_of(y), stream_id="real_AAA", delay=5, version=1, **kw)


# ------------------------------------------------------------------ schema
def test_version_2_is_version_1_and_two_columns():
    assert (PREDICTIONS.version, len(PREDICTIONS.columns)) == (1, 19)
    assert (PREDICTIONS_V2.name, PREDICTIONS_V2.version, PREDICTIONS_V2.kind) == ("predictions", 2, PREDICTIONS.kind)
    assert PREDICTIONS_V2.columns[:19] == PREDICTIONS.columns
    assert [(c.name, c.type.value, c.nullable, c.column_class.value) for c in PREDICTIONS_V2.columns[19:]] == [
        ("y_hat_zero", "float64", False, "deterministic"), ("y_hat_train_mean", "float64", False, "deterministic")]


@pytest.mark.parametrize("delay", DELAYS)
def test_version_1_columns_are_not_touched(streams, delay):
    for stream in streams.values():
        gate, refs = finished(stream, delay)
        old, new = prediction_table_columns(gate), prediction_table_columns_v2(gate, refs)
        assert T.validate_columns(PREDICTIONS_V2, new) == len(refs) and list(new) == list(PREDICTIONS_V2.names())
        assert T.table_bytes(PREDICTIONS, {k: new[k] for k in old}, variant=VARIANTS[1]) == T.table_bytes(
            PREDICTIONS, old, variant=VARIANTS[1])
        assert new["y_hat_zero"].tobytes() == bytes(8 * len(refs)) and set(new["y_hat_train_mean"]) == {0.25}


def test_references_exist_where_the_label_does_not(streams):
    gate, refs = finished(streams["AAA"])                      # origin 100 has no label, 129 is withheld
    t = prediction_table_columns_v2(gate, refs)
    missing = t["label_status"] == "unavailable"
    assert t["origin_idx"][missing].tolist() == [100, 129]
    assert set(t["y_hat_zero"][missing]) == {0.0} and set(t["y_hat_train_mean"][missing]) == {0.25}


@pytest.mark.parametrize("variant", VARIANTS, ids=lambda v: v.value)
def test_round_trip_and_tolerance(streams, tmp_path, variant):
    """The mean follows A-40 between environments; the rows and the zero forecast are compared like any other value."""
    gate, refs = finished(streams["AAA"])
    a = prediction_table_columns_v2(gate, refs)
    back = T.read_table(T.write_table(tmp_path / "t.parquet", PREDICTIONS_V2, a, variant=variant), PREDICTIONS_V2)
    assert compare_tables(PREDICTIONS_V2, back, a).deterministic_content_identical is True
    near = {**a, "y_hat_train_mean": np.nextafter(a["y_hat_train_mean"], 1)}
    r = compare_tables(PREDICTIONS_V2, a, near)
    assert (r.outcome, r.deterministic_content_identical) == (Outcome.EQUIVALENT, False)
    for name in ("y_hat_zero", "y_hat_train_mean"):
        far = {**a, name: a[name] + 0.001}
        assert compare_tables(PREDICTIONS_V2, a, far).outcome is Outcome.NOT_EQUIVALENT
    assert T.table_bytes(PREDICTIONS_V2, a) == T.table_bytes(PREDICTIONS_V2, a, variant=T.ParquetVariant.ZSTD3)


# ------------------------------------------------------------------ the mean
@each_family
def test_mean_is_the_exact_mean_of_the_training_targets(family):
    y = np.random.default_rng(5).normal(size=60) * 0.02
    model = fit(y, family)
    assert model.train_mean == float(sum(map(Fraction, y.tolist()))) / 60 and type(model.train_mean) is float
    assert model.train_mean == fit(y, family).train_mean


def test_the_sum_is_exact():
    y = [1e16, 1.0, -1e16]
    assert (y[0] + y[1]) + y[2] == 0.0                         # one addition after the other loses the 1
    assert forecaster._train_mean(np.array(y)) == 1 / 3


def test_the_mean_is_not_part_of_the_model(monkeypatch):
    """Another mean, same fingerprint and same forecasts. It is taken outside the measured fit time."""
    y, order = np.linspace(-0.02, 0.03, 60), []

    class Timer(nullcontext):
        def __enter__(self):
            order.append("fit")
    original = forecaster._train_mean
    monkeypatch.setattr(forecaster, "_train_mean", lambda v: order.append("mean") or original(v) + 7.0)
    changed = fit(y, fit_timer=Timer())
    monkeypatch.undo()
    model, x = fit(y), np.full(18, 0.3)
    assert order == ["mean", "fit"] and changed.train_mean == model.train_mean + 7.0
    assert changed.training_sha256 == model.training_sha256 and changed.predict(x) == model.predict(x)


@pytest.mark.parametrize("y, message", [([], "no training rows"), ([0.01, np.nan], "finite"),
                                        ([0.01, np.inf], "finite"), ([-np.inf, 0.01], "finite"),
                                        ([1.7e308] * 3, "mean of the training targets")])
def test_no_mean_and_no_model_from_invalid_targets(y, message):
    entered = []

    class Timer(nullcontext):
        def __enter__(self):
            entered.append(1)
    with pytest.raises(ModelError, match=message):
        fit(y, fit_timer=Timer())
    assert not entered                                         # refused input: no fit was started, nothing is charged


@pytest.mark.parametrize("delay", DELAYS)
def test_too_few_labels_are_refused(streams, delay):
    """AAA has 59 valid initial-pool labels. The window is never shortened."""
    with pytest.raises(LabelGateError, match="60 required"):
        LabelGate(streams["AAA"], delay).initial_training_rows(60)


# ------------------------------------------------------------------ refused reference rows
def test_a_reference_row_cannot_be_changed():
    row = ReferenceRow(3, "ridge-v1", 0.1)
    assert (ZERO_FORECAST, row.zero) == (0.0, 0.0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        row.train_mean = 0.0


@pytest.mark.parametrize("change", [
    lambda r: r[1:], lambda r: r[:-1], lambda r: [], lambda r: r + r[-1:], lambda r: r[::-1],
    lambda r: [r[1], r[0], *r[2:]],
    lambda r: [dataclasses.replace(x, origin_idx=x.origin_idx + 1) for x in r],
    lambda r: [dataclasses.replace(r[0], model_version="fixture-v1"), *r[1:]]],
    ids=["first missing", "last missing", "none", "extra", "reversed", "two swapped", "shifted", "other model"])
def test_origin_mismatch_is_refused(streams, change):
    gate, refs = finished(streams["AAA"])
    with pytest.raises(PredictionTableError, match="do not match the model forecasts"):
        prediction_table_columns_v2(gate, change(refs))


@pytest.mark.parametrize("values, message", [
    ({"zero": 1e-300}, "zero forecast"), ({"zero": -0.0}, "zero forecast"), ({"zero": math.nan}, "zero forecast"),
    ({"zero": 0}, "zero forecast"), ({"zero": None}, "zero forecast"),
    ({"train_mean": math.nan}, "not finite"), ({"train_mean": math.inf}, "not finite"),
    ({"train_mean": None}, "not finite"), ({"train_mean": np.float64(0.25)}, "not finite"),
    ({"train_mean": 0.0}, "changed")])                         # also: zero in place of a mean
def test_invalid_reference_values_are_refused(streams, values, message):
    gate, refs = finished(streams["AAA"])
    refs[7] = dataclasses.replace(refs[7], **values)
    with pytest.raises(PredictionTableError, match=message):
        prediction_table_columns_v2(gate, refs)


def test_only_after_finish(streams):
    with pytest.raises(PredictionTableError, match="only after finish"):
        prediction_table_columns_v2(LabelGate(streams["AAA"], 0), [])
