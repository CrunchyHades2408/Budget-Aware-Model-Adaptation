"""The decisions schema and its builder: columns, nulls and refused rows (Phase 3 M3d)."""
from __future__ import annotations

import dataclasses
import math

import numpy as np
import pytest

from budget_adaptation.experiments.decision_log import DecisionLogError, DecisionRow, decision_table_columns
from budget_adaptation.persistence.schemas import DECISIONS, PREDICTIONS
from budget_adaptation.persistence.tables import ColumnClass, TableKind, validate_columns
from budget_adaptation.policies import REASON_CODES
from budget_adaptation.streams import LabelGate, load_real_streams, synthetic_stream
from budget_adaptation.streams.predictions import prediction_table_columns
from tests.fixtures.streams import SYMBOLS, MiniBuild, small_synthetic, walk

D, M = "deterministic", "measured"
APPROVED = [("stream_id", "string", False, D), ("origin_idx", "int64", False, D), ("origin_date", "date32", True, D),
            ("delay", "int64", False, D), ("policy", "string", False, D), ("config_ref", "string", True, D),
            ("forecast_made", "bool", False, D), ("model_version_before", "string", False, D),
            ("n_revealed", "int64", False, D), ("n_unavailable", "int64", False, D), ("decision", "string", False, D),
            ("reason_code", "string", False, D), ("fit_attempted", "bool", False, D),
            ("model_version_after", "string", False, D), ("policy_us", "float64", False, M)]
V = "fixture-v0"                                              # the version walk() records


def finished(stream, delay):
    """(prediction columns, consistent WAIT rows) of one pass with fixture forecasts."""
    gate, rows = LabelGate(stream, delay), []

    def note(s, out):
        new = [fb for at, fb in out["feedback"] if at == s]
        k = sum(fb.label_status == "revealed" for fb in new)
        rows.append(DecisionRow(s, s in out["features"], V, k, len(new) - k, "WAIT", "W_NO_RETRAINING_POLICY", False,
                                V, 1.5))
    walk(gate, stream, on_session=note)
    return prediction_table_columns(gate), rows


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    return load_real_streams(MiniBuild().write(tmp_path_factory.mktemp("b") / "build"), SYMBOLS)


def build(stream, rows, predictions, **over):
    return decision_table_columns(stream, rows, predictions, **{"delay": 1, "policy": "p", "config_ref": None, **over})


# ------------------------------------------------------------------ schema
def test_schema_is_exactly_the_approved_one():
    assert (DECISIONS.name, DECISIONS.version, DECISIONS.kind) == ("decisions", 1, TableKind.MEASUREMENT)
    assert [(c.name, c.type.value, c.nullable, c.column_class.value) for c in DECISIONS.columns] == APPROVED
    assert [c.name for c in DECISIONS.columns if c.column_class is not ColumnClass.DETERMINISTIC] == ["policy_us"]
    assert "policy_us" not in DECISIONS.projection().names()


def test_it_holds_no_outcome_and_leaves_predictions_alone():
    assert not {"y_true", "y_hat", "error", "label_status", "unavailable_reason"} & set(DECISIONS.names())
    assert (PREDICTIONS.version, len(PREDICTIONS.columns)) == (1, 19)


# ------------------------------------------------------------------ builder
@pytest.mark.parametrize("delay", [0, 1, 5, 20])
def test_columns_of_a_real_stream(real, delay):
    stream = real["AAA"]                                      # sessions 90..129; origin 100 has no label
    predictions, rows = finished(stream, delay)
    t = build(stream, rows, predictions, delay=delay, config_ref="cfg")
    assert validate_columns(DECISIONS, t) == 40 and list(t) == [c[0] for c in APPROVED]
    assert t["origin_idx"].tolist() == list(range(90, 130))
    assert t["origin_date"].tolist() == list(stream.session_dates[90:130]) and not t["origin_date"].mask.any()
    assert set(t["stream_id"]) == {"real_AAA"} and set(t["config_ref"]) == {"cfg"} and set(t["delay"]) == {delay}
    at = [90 + i for i, k in enumerate(t["n_unavailable"]) if k]
    assert at == ([101 + delay] if delay < 20 else [121])
    assert t["n_unavailable"].sum() == 1 and t["n_revealed"].sum() == 40 - 1 - delay - 1


def test_nullable_columns_of_a_synthetic_stream():
    stream = synthetic_stream(small_synthetic())
    predictions, rows = finished(stream, 1)
    t = build(stream, rows, predictions)
    assert validate_columns(DECISIONS, t) == 45
    for name in ("origin_date", "config_ref"):
        assert type(t[name]) is np.ma.MaskedArray and t[name].mask.all() and t[name].mask.shape == (45,)


def test_sessions_without_a_forecast_have_a_row(real):
    stream = real["BBB"]                                      # origin 95 has a missing feature
    predictions, rows = finished(stream, 1)
    t = build(stream, rows, predictions)
    assert np.flatnonzero(~t["forecast_made"]).tolist() == [5] and len(t["origin_idx"]) == 40
    assert 95 not in predictions["origin_idx"] and t["n_revealed"][5] == 1        # labels still arrive that day


@pytest.mark.parametrize("change, broken", [
    ({"forecast_made": False}, "forecast_made"), ({"forecast_made": 1}, "forecast_made"),
    ({"model_version_before": "x-v1", "model_version_after": "x-v1"}, "model_version_before"),
    ({"n_revealed": 0}, "feedback counts"), ({"n_unavailable": 1}, "feedback counts"),
    ({"n_revealed": 2}, "feedback counts"),
    ({"reason_code": "W_OTHER"}, "reason_code"), ({"decision": "REJECT"}, "reason_code"),
    ({"decision": "", "reason_code": "W_OTHER"}, "reason_code"),
    ({"fit_attempted": True}, "fit_attempted"), ({"model_version_after": "fixture-v1"}, "model_version_after"),
    ({"decision": "RETRAIN", "reason_code": "T_PERIODIC"}, "fit_attempted, model_version_after"),
    ({"decision": "REJECT", "reason_code": "R_FIT_FAILED"}, "fit_attempted"),
    ({"decision": "REJECT", "reason_code": "R_BUDGET_COUNT_EXHAUSTED", "fit_attempted": True}, "fit_attempted"),
    ({"policy_us": -1.0}, "policy_us"), ({"policy_us": math.nan}, "policy_us"), ({"policy_us": 1}, "policy_us"),
])
def test_inconsistent_rows_are_refused(real, change, broken):
    stream = real["CCC"]
    predictions, rows = finished(stream, 1)
    rows[20] = dataclasses.replace(rows[20], **change)
    with pytest.raises(DecisionLogError, match=f"session 110 is inconsistent: {broken}$"):
        build(stream, rows, predictions)


def test_every_session_exactly_once_in_order(real):
    stream = real["CCC"]
    predictions, rows = finished(stream, 1)
    for bad in (rows[1:], rows[:-1], rows[:5] + rows[6:], rows[:5] + rows[4:], rows[::-1], []):
        with pytest.raises(DecisionLogError, match="every session"):
            build(stream, bad, predictions)


def test_version_changes_need_a_decision(real):
    """A consistent update passes (the table is ready for M3e); a silent one does not."""
    stream = real["CCC"]
    predictions, rows = finished(stream, 1)
    new, versions = "fixture-v1", predictions["model_version"].copy()
    versions[21:] = new
    predictions = {**predictions, "model_version": versions}
    later = [dataclasses.replace(r, model_version_before=new, model_version_after=new) for r in rows[21:]]
    update = dataclasses.replace(rows[20], decision="RETRAIN", reason_code="T_PERIODIC", fit_attempted=True,
                                 model_version_after=new)
    assert build(stream, [*rows[:20], update, *later], predictions)["model_version_after"][20] == new
    with pytest.raises(DecisionLogError, match="without a decision"):
        build(stream, [*rows[:21], *later], predictions)


def test_all_approved_codes_fit_the_schema():
    assert {REASON_CODES[c] for c in REASON_CODES} == {"WAIT", "RETRAIN", "REJECT"}
