"""The running dashboard shows exactly the engine's values (acceptance gate of Phase 7). Needs Streamlit, so it runs in the dashboard environment:

    set BAMA_RESULTS to a results folder of Version 1, then: python -m pytest dashboard/tests -q
"""
import hashlib
import os
import sys
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import views as V  # noqa: E402

from budget_adaptation.persistence.reader import RunReader  # noqa: E402

ROOT = os.environ.get("BAMA_RESULTS", "")
READER = RunReader(ROOT)


def hashes() -> dict:
    base = Path(ROOT) / "aggregates"
    return {p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(base.rglob("*")) if p.is_file()}


def open_view(view=None, **chosen) -> AppTest:
    app = AppTest.from_file(str(HERE / "app.py"), default_timeout=120).run()
    if view:
        app.radio(key="view").set_value(view).run()
    for column, value in chosen.items():
        app.selectbox(key=f"filter_{column}").set_value(value).run()
    assert not app.exception, app.exception
    return app


def shown(app, number=0) -> pd.DataFrame:
    return app.dataframe[number].value.reset_index(drop=True)


def same(a: pd.DataFrame, b: pd.DataFrame) -> None:
    pd.testing.assert_frame_equal(a, b.reset_index(drop=True), check_dtype=False, check_exact=True)


def selected(app):
    (run_id,) = V.select(READER.runs(), {c: app.selectbox(key=f"filter_{c}").value for c in V.FILTERS}).run_id
    return READER.run(run_id)


def test_overview_counts_and_limits():
    app, c = open_view(), READER.summary()["counts"]
    values = {m.label: m.value for m in app.metric}
    assert values["Unique experiment runs"] == str(c["completed"]) and values["Runs within both budgets"] == str(c["compliant"])
    text = " ".join(m.value for m in app.markdown)
    assert "final test is locked" in text and "None is confirmatory" in text
    same(shown(app), READER.table("overhead_summary.csv"))


def test_every_view_opens():
    for view in V.VIEWS:
        if view not in V.DEFERRED:
            assert len(open_view(view).dataframe) >= 1, view


@pytest.mark.parametrize("view,frame", [
    (V.VIEWS[0], V.returns), (V.VIEWS[1], V.errors), (V.VIEWS[2], V.drift_events), (V.VIEWS[3], lambda r: V.decisions(r, only_requests=True)),
    (V.VIEWS[4], lambda r: pd.DataFrame([V.count_budget(r)])), (V.VIEWS[5], lambda r: pd.DataFrame([V.time_budget(r)])), (V.VIEWS[8], V.history)])
@pytest.mark.parametrize("number", range(3))
def test_views_of_one_run_equal_the_stored_run(view, frame, number):
    runs = READER.runs()
    part = list(dict.fromkeys(runs.part))[number % runs.part.nunique()]
    app = open_view(view, part=part)
    run = selected(app)
    same(shown(app), frame(run))
    assert any(run.run_id in c.value for c in app.caption)


def test_comparisons_equal_the_tables():
    app = open_view(V.VIEWS[6])
    same(shown(app, 0), V.strategies(READER))
    same(shown(app, 1), V.tests(READER))
    same(shown(open_view(V.VIEWS[7])), READER.table("model_comparison.csv"))
    same(shown(open_view(V.VIEWS[9])), V.synthetic_and_real(READER))


def test_real_data_never_shows_a_true_change():
    runs = READER.runs()
    part = runs[runs.data_kind == "real"].part.iloc[0]
    app = open_view(V.VIEWS[2], part=part)
    assert V.KNOWN not in shown(app).kind.tolist()
    assert any("Nobody knows the true changes" in m.value for m in app.markdown)


def test_artificial_runs_say_so():
    runs = READER.runs()
    for part in ("x2_strong",):
        if part in set(runs.part):
            assert any("Artificial" in w.value for w in open_view(V.VIEWS[0], part=part).warning)


def test_using_the_dashboard_changes_no_file():
    before = hashes()
    for view in V.VIEWS:
        open_view(view)
    assert hashes() == before


def test_a_wrong_folder_gives_a_message(monkeypatch, tmp_path):
    monkeypatch.setenv("BAMA_RESULTS", str(tmp_path))
    app = AppTest.from_file(str(HERE / "app.py"), default_timeout=60).run()
    assert app.error and "cannot be read" in app.error[0].value
