"""Local, read-only dashboard of Version 1 (Phase 7; A-15 to A-17).

    streamlit run dashboard/app.py -- --results FOLDER

It shows what the engine stored. It starts no experiment, trains no model, writes no file and uses no network service.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import views as V                                           # noqa: E402

from budget_adaptation.persistence.reader import RunReader  # noqa: E402
from budget_adaptation.persistence.runs import StorageError  # noqa: E402
from budget_adaptation.version1 import figures as F         # noqa: E402

OVERVIEW = "Overview"
NOTE = "Validation data, untuned policies, exploratory. Not investment advice."


def results_folder() -> str:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default=os.environ.get("BAMA_RESULTS", ""))
    return parser.parse_known_args(sys.argv[1:])[0].results


@st.cache_resource(show_spinner=False)
def open_reader(folder: str) -> RunReader:
    return RunReader(folder)


def table(frame: pd.DataFrame, name: str, key: str) -> None:
    """The stored values, and the same values as a file."""
    st.dataframe(frame, hide_index=True, width="stretch", key=f"table_{key}")
    st.download_button("Download this table (CSV)", frame.to_csv(index=False).encode("utf-8"), file_name=f"{name}.csv", mime="text/csv", key=f"save_{key}")


def figure(make, run) -> None:
    with plt.rc_context(F.STYLE):
        drawn = make(run)
        st.pyplot(drawn)
        plt.close(drawn)


def picture(reader: RunReader, name: str) -> None:
    files = reader.figures()
    if name in files:
        st.image(str(files[name]))
    else:
        st.info("This static figure does not belong to the present tables.")


def choose_run(reader: RunReader):
    runs, chosen = reader.runs(), {}
    with st.sidebar:
        st.subheader("Run")
        labels = {"part": "Experiment part", "scenario": "Data", "family": "Model", "policy": "Policy", "delay": "Feedback delay, sessions", "budget": "Budget",
                  "unit": "Stock or seed"}
        for column in V.FILTERS:
            values = V.options(runs, chosen, column)
            start = values.index("p4_baap_v1") if column == "policy" and "p4_baap_v1" in values else 0
            chosen[column] = st.selectbox(labels[column], values, index=start, key=f"filter_{column}")
    (run_id,) = V.select(runs, chosen).run_id
    return reader.run(run_id)


def overview(reader: RunReader) -> None:
    s = reader.summary()
    c, t = s["counts"], s["tests"]
    st.title("Budget-aware model adaptation: Version 1")
    st.write("When is retraining a forecasting model worth its cost? Ten Indian stocks and synthetic streams, five strategies, two hard budgets.")
    a, b, d, e = st.columns(4)
    a.metric("Unique experiment runs", c["completed"])
    b.metric("Independent repeats", c["repeats"])
    d.metric("Runs within both budgets", c["compliant"])
    e.metric("Candidates used after an overrun", c["deployed_after_overrun"])
    st.subheader("How to read the results")
    st.markdown(
        "- All results come from **validation data**. The final test is locked and was not run.\n"
        "- No policy was tuned. P3 is almost silent with its approved settings and then equals P0.\n"
        "- BAAP-v1 uses the same 40 labels to ask for an update and to accept it. This favours acceptance.\n"
        "- The strong change is an **artificial** positive control. Real markets need not contain anything like it.\n"
        f"- {t['tests_made']} tests were made, {t['exploratory']} of them exploratory and {t['descriptive']} descriptive. None is confirmatory.\n"
        "- The time budget covers fitting only. Worker starts and other overheads are measured, shown and not charged.")
    left = {**{p: "Gate S" for p in c["omitted_by_gate"]}, **{p: "time" for p in c["omitted_for_time"]}}
    st.write("Experiment parts left out: " + (", ".join(f"{p} ({why})" for p, why in left.items()) if left else "none") + ".")
    st.write("Views deferred to a later version: " + (", ".join(V.DEFERRED) if V.DEFERRED else "none") + ".")
    picture(reader, "overhead")
    table(reader.table("overhead_summary.csv"), "overhead_summary", "overhead")


def one_run(reader: RunReader, view: str) -> None:
    run = choose_run(reader)
    k = run.key
    st.title(view)
    st.caption(f"{run.run_id}")
    if "_r2-0p2_" in k["stream_id"]:
        st.warning("Artificial positive control: a strong, invented change.")
    if view == V.VIEWS[0]:
        figure(F.forecast_vs_actual, run)
        table(V.returns(run), "returns", "returns")
    elif view == V.VIEWS[1]:
        st.write("The error of the model next to always forecasting zero. A ratio above 1 means worse than zero.")
        table(V.errors(run), "errors", "errors")
    elif view == V.VIEWS[2]:
        if k["data_kind"] == "real":
            st.write("Real data: detected alarms only. Nobody knows the true changes of a market, so none are shown.")
        else:
            st.write("Synthetic data: the known change and the detected alarms are different things and are listed separately.")
        figure(F.decision_timeline, run)
        table(V.drift_events(run), "drift_events", "drift")
    elif view == V.VIEWS[3]:
        figure(F.decision_timeline, run)
        only = st.toggle("Only sessions with a request", value=True, key="only_requests")
        table(V.decisions(run, only_requests=only), "decisions", "decisions")
    elif view in (V.VIEWS[4], V.VIEWS[5]):
        values, make = (V.count_budget(run), F.budget_count) if view == V.VIEWS[4] else (V.time_budget(run), F.budget_time)
        figure(make, run)
        table(pd.DataFrame([values]), "budget", "budget")
    else:
        st.write("Every candidate that was fitted, its acceptance test and its cost.")
        table(V.history(run), "history", "history")


def comparison(reader: RunReader, view: str) -> None:
    st.title(view)
    if view == V.VIEWS[6]:
        st.write("RMSE change against never retraining. Negative is better. Each point is one stock or one seed.")
        picture(reader, "policy_comparison_real")
        picture(reader, "policy_comparison_strong")
        d = V.strategies(reader)
        for column, label in (("part", "Experiment part"), ("family", "Model")):
            pick = st.multiselect(label, list(dict.fromkeys(d[column])), key=f"strategy_{column}")
            d = d[d[column].isin(pick)] if pick else d
        table(d, "strategies", "strategies")
        st.subheader("Comparisons with BAAP-v1")
        st.write("Exploratory or descriptive. Correction within a group does not protect the whole programme.")
        table(V.tests(reader), "comparisons", "tests")
    elif view == V.VIEWS[7]:
        picture(reader, "model_comparison")
        table(V.models(reader), "models", "models")
    else:
        picture(reader, "synthetic_vs_real")
        table(V.synthetic_and_real(reader), "synthetic_and_real", "both")


def main() -> None:
    st.set_page_config(page_title="Budget-aware adaptation, Version 1", layout="wide")
    folder = results_folder()
    try:
        reader = open_reader(folder)
        reader.summary()
    except (StorageError, OSError) as error:
        st.error(f"The results cannot be read: {error}")
        st.stop()
    with st.sidebar:
        view = st.radio("View", (OVERVIEW, *(v for v in V.VIEWS if v not in V.DEFERRED)), key="view")
        st.caption(NOTE)
    if view == OVERVIEW:
        overview(reader)
    elif view in V.OF_ONE_RUN:
        one_run(reader, view)
    else:
        comparison(reader, view)


main()
