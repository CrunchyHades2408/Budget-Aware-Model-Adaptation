"""Runs, measures, tables, reader and dashboard views of Version 1 on short made-up streams. Nothing here is a result."""
import ast
import dataclasses
import hashlib
import json
import math
import sys

import numpy as np
import pandas as pd
import pytest

from budget_adaptation.experiments.phase4_config import load_baap
from budget_adaptation.experiments.phase4_storage import verify_run
from budget_adaptation.experiments.storage import rows_of
from budget_adaptation.persistence.reader import RunReader
from budget_adaptation.persistence.runs import ResultsFolder, StorageError
from budget_adaptation.utils.paths import repo_root
from budget_adaptation.version1 import driver as D
from budget_adaptation.version1 import plan as P
from budget_adaptation.version1 import tables as T
from budget_adaptation.version1.measures import run_measures
from tests.fixtures.phase4 import custom, make_stream, scripted, store
from tests.fixtures.runs import contents, short_folder

sys.path.insert(0, str(repo_root() / "dashboard"))
import views as V  # noqa: E402

CONFIG = P.load_v1_config()
CHANGE = 120                                                # make_stream changes the relation here, counted from the stage start


def variant(name):
    return P.make_v1_policy(CONFIG, P.V1Run("x", (P.REAL, "INFY"), "ridge", 0, "moderate", P.VARIANT_PREFIX + name))[0]


@pytest.fixture(scope="module")
def data():
    stream, source = make_stream(10, missing=(7, 50))
    meta = {**source.stream.meta, "change_points": [stream.stage_start + CHANGE]}
    return stream, dataclasses.replace(source, stream=dataclasses.replace(source.stream, meta=meta))


@pytest.fixture(scope="module")
def results():
    with short_folder() as root, ResultsFolder(root / "r") as r:
        yield r


@pytest.fixture(scope="module")
def stored(results, data):
    """P0, P1 and BAAP-v1 in the part x2_core, and every change of BAAP-v1 in x4_strong."""
    out = {n: store(results, data, name=n, experiment="v1_x2_core")[0] for n in ("p0_no_retraining", "p1_periodic", "p4_baap_v1")}
    return out | {n: store(results, data, policy=variant(n), experiment="v1_x4_strong")[0] for n in P.VARIANTS}


def deployments(run):
    return [d["origin_idx"] for d in rows_of(run.table("decisions")) if d["decision"] == "RETRAIN"]


# ------------------------------------------------------------------ changes of BAAP-v1
def test_every_change_is_stored_under_its_own_name_and_verified(stored):
    for n in P.VARIANTS:
        run = stored[n]
        verify_run(run)
        assert run.manifest["key"]["policy"] == P.VARIANT_PREFIX + n == run.config["policy"]["name"]
        assert {k: v for k, v in run.config["policy"]["parameters"].items() if k in P.VARIANTS[n]} == dict(P.VARIANTS[n])


def test_accept_all_deploys_what_the_base_policy_rejects_and_keeps_the_limits(results, data):
    k = 1
    run, _ = store(results, data, policy=variant("accept_all"), request=custom(k, 1024.0), experiment="accept")
    attempts = rows_of(run.table("attempts"))
    assert all(a["accepted"] and a["deployed"] for a in attempts) and len(deployments(run)) == k
    assert any(a["holdout_mae_candidate"] > 0.99 * a["holdout_mae_current"] for a in rows_of(stored_attempts(results, data)))
    assert "R_BUDGET_COUNT_EXHAUSTED" in run.table("decisions")["reason_code"].tolist()
    tight, _ = store(results, data, policy=variant("accept_all"), request=custom(50, 1.5), experiment="accept")
    c = tight.json("compliance.json")
    assert c["used"]["charged_s"] <= 1.5 and c["counts"]["blocked_by_time"] > 0


def stored_attempts(results, data):
    return store(results, data, policy=variant("accept_all"), experiment="accept_free")[0].table("attempts")


def test_no_cooldown_and_ignored_alarm(stored):
    assert "W_COOLDOWN" in stored["p4_baap_v1"].table("decisions")["reason_code"].tolist()
    assert "W_COOLDOWN" not in stored["no_cooldown"].table("decisions")["reason_code"].tolist()
    assert "T_DETERIORATION_WITH_ALARM" not in stored["alarm_ignored"].table("decisions")["trigger"].tolist()


# ------------------------------------------------------------------ leakage
def test_the_known_change_never_reaches_a_policy(results, data):
    """The same stream with another stated change point gives the same forecasts and decisions; only the measures differ."""
    stream, source = data
    moved = dataclasses.replace(source, stream=dataclasses.replace(source.stream, meta={**source.stream.meta, "change_points": [stream.stage_start + 5]}))
    a, b = (store(results, (stream, s), experiment=e)[0] for s, e in ((source, "leak_a"), (moved, "leak_b")))
    for name in ("predictions", "models", "attempts"):
        x, y = (pd.DataFrame({k: v.tolist() for k, v in r.table(name).items() if k not in ("evaluation_s",)}) for r in (a, b))
        pd.testing.assert_frame_equal(x, y)
    assert deployments(a) == deployments(b) and run_measures(a)["first_change"] != run_measures(b)["first_change"]


def test_only_the_measures_and_the_reader_open_the_ground_truth():
    """No module that decides, fits or plans a run reads the known change points."""
    root = repo_root() / "src" / "budget_adaptation"
    readers = {p.relative_to(root).as_posix() for p in root.rglob("*.py") if "GROUND_TRUTH_REF" in p.read_text(encoding="utf-8")}
    assert readers == {"experiments/phase4_storage.py", "experiments/storage.py", "persistence/reader.py", "persistence/runs.py",
                       "persistence/runs_phase4.py", "version1/measures.py"}
    assert "change_points" not in (root / "version1" / "driver.py").read_text(encoding="utf-8")


# ------------------------------------------------------------------ measures
def test_measures_against_a_direct_calculation(stored, data):
    first = data[0].stage_start + CHANGE
    for n in ("p0_no_retraining", "p1_periodic", "p4_baap_v1"):
        m, p = run_measures(stored[n]), pd.DataFrame({k: v.tolist() for k, v in stored[n].table("predictions").items()})
        p = p[p.label_status == "revealed"]
        for name, d in (("before", p[p.origin_idx < first]), ("after", p[p.origin_idx >= first])):
            e, y = (d.y_true - d.y_hat).astype(float), d.y_true.astype(float)
            assert m[f"n_scored_{name}"] == len(d)
            assert m[f"rmse_{name}"] == pytest.approx(math.sqrt((e ** 2).mean())) and m[f"mae_{name}"] == pytest.approx(e.abs().mean())
            assert m[f"rmse_vs_zero_{name}"] == pytest.approx(math.sqrt((e ** 2).mean() / (y ** 2).mean()))
        after = [s - first for s in deployments(stored[n]) if s >= first]
        assert m["first_deployment_delay"] == (after[0] if after else None) and m["deployments"] == len(deployments(stored[n]))
    assert run_measures(stored["p0_no_retraining"])["first_deployment_delay"] is None


def test_both_used_up_limits_are_visible(results, data):
    """``admit`` names the count first; the measures show both (plan, section I.2)."""
    run, _ = store(results, data, name="p1_periodic", request=custom(1, 1.5), experiment="limits")
    m = run_measures(run)
    assert m["budget"] == "test"                            # the name of the plan, without the prefix of the engine
    assert m["blocked_by_deployments"] > 0 == m["blocked_by_time"] and m["blocked_count_used_up"] == m["blocked_time_used_up"] > 0


# ------------------------------------------------------------------ tables, reader, views
@pytest.fixture(scope="module")
def built(results, stored, tmp_path_factory):
    parts = {p: {"runs": P.PART[p].size, "essential": P.PART[p].essential} for p in ("x2_core", "x4_strong")}
    D._write(D.decision_folder(results) / D.SET_FILE, {
        "schema_version": 1, "frozen_at": "x", "commit": "x", "gate_s_passed": True, "omitted_by_gate": {}, "parts": parts, "n_runs": 680, "repeats": [],
        "replays": []})
    pilot = tmp_path_factory.mktemp("p") / "model_comparison.csv"
    pilot.write_text("status,data_kind,scenario,family,delay,rmse_vs_zero,mae_vs_zero\ncompleted,real,,linear,0,1.5,1.25\n", encoding="utf-8", newline="\n")
    patch = pytest.MonkeyPatch()
    patch.setattr(T, "PILOT_SHA256", hashlib.sha256(pilot.read_bytes()).hexdigest())
    try:
        folder, summary = T.build(results, pilot, allow_incomplete=True)
        yield folder, summary, pilot, results
    finally:
        patch.undo()


def test_tables_hold_the_values_of_the_runs(built, stored):
    folder, summary, _, results = built
    runs = pd.read_csv(folder / "runs.csv").set_index("run_id")
    assert summary["counts"]["completed"] == len(runs) == 11 and summary["label"] == T.LABEL
    for run in stored.values():
        assert runs.loc[run.run_id, "rmse_model"] == run.json("metrics.json")["errors"]["rmse"]["model"]
    base = runs.loc[stored["p0_no_retraining"].run_id]
    one = runs.loc[stored["p1_periodic"].run_id]
    assert one.change_vs_p0_after == one.rmse_after / base.rmse_after - 1 and base.change_vs_p0 == 0
    policy = pd.read_csv(folder / "policy_comparison.csv")
    assert set(policy.label) == {T.LABEL} and policy.n_completed.sum() == 11
    models = pd.read_csv(folder / "model_comparison.csv")
    assert models[models.source == "Phase 3 pilot"].rmse_vs_zero_mean.tolist() == [1.5]


def test_the_output_contract_for_the_dashboard(built, stored):
    """Every source that specification section 10.4 names for a view exists with the columns the view needs."""
    folder, _, _, results = built
    for name in ("runs.csv", "model_comparison.csv", "policy_comparison.csv", "statistical_tests.csv", "overhead_summary.csv", "summary.json"):
        assert (folder / name).is_file()
    run = stored["p4_baap_v1"]
    for name, columns in (("predictions", {"y_true", "y_hat", "y_hat_zero"}), ("decisions", {"decision", "reason_code"}), ("models", {"deployed_at_idx"}),
                          ("events", {"kind", "event"}), ("budget_events", {"n_deployed_after", "charged_after_s"}), ("attempts", {"result"})):
        assert columns <= set(run.table(name))
    assert {"mae", "rmse"} <= set(run.json("metrics.json")["errors"]) and run.json("ground_truth_ref.json")["change_points"]


def test_an_incomplete_execution_set_gives_no_tables(built):
    with pytest.raises(T.TableError, match="11 of 680 runs"):
        T.build(built[3], built[2])


def test_the_same_runs_give_the_same_tables(built):
    folder, summary, pilot, results = built
    assert T.build(results, pilot, allow_incomplete=True) == (folder, summary) and T.current_folder(results.root) == folder


def test_a_changed_pilot_table_is_refused(built, tmp_path):
    (tmp_path / "x.csv").write_bytes(built[2].read_bytes() + b"\n")
    with pytest.raises(T.TableError, match="accepted comparison table"):
        T.build(built[3], tmp_path / "x.csv", allow_incomplete=True)


def test_the_reader_changes_nothing_and_returns_copies(built, stored):
    reader, before = RunReader(built[3].root), contents(built[3].root / "aggregates")
    run = reader.run(stored["p4_baap_v1"].run_id)
    d = run.frame("decisions")
    d["decision"] = "changed"
    shown = reader.runs()
    shown["rmse_model"] = 0.0
    assert "changed" not in run.frame("decisions").decision.tolist() and (reader.runs().rmse_model > 0).all()
    assert contents(built[3].root / "aggregates") == before
    public = {n for c in (type(reader), type(run)) for n in dir(c) if not n.startswith("_")}
    assert public == {"root", "summary", "table_names", "table", "runs", "run", "figures", "run_id", "key", "completed", "budget", "metrics", "compliance",
                      "change_points", "frame"}


def test_the_reader_refuses_damage_and_other_folders(built, stored, tmp_path):
    reader = RunReader(built[3].root)
    for name in ("../x", "x", "aggregates"):
        with pytest.raises((StorageError, OSError)):
            reader.run(name)
    with pytest.raises(StorageError, match="no table"):
        reader.table("other.csv")
    import shutil
    shutil.copytree(built[3].root / "aggregates", tmp_path / "r" / "aggregates")
    copy = RunReader(tmp_path / "r")
    path = copy._tables() / "policy_comparison.csv"
    path.write_bytes(path.read_bytes().replace(b"ridge", b"RIDGE", 1))
    with pytest.raises(StorageError, match="changed after it was built"):
        copy.table("policy_comparison.csv")


def test_the_reader_stays_in_its_folder(built, stored):
    """A run one level up is never opened, although it exists and is intact."""
    inner = RunReader(built[3].root / "aggregates")
    with pytest.raises(StorageError, match="not a run of this folder"):
        inner.run(f"../{stored['p4_baap_v1'].run_id}")


def test_views_show_the_stored_values(built, stored):
    reader, source = RunReader(built[3].root), stored["p4_baap_v1"]
    run, metrics, c = reader.run(source.run_id), source.json("metrics.json"), source.json("compliance.json")
    e = V.errors(run).set_index("metric")
    assert e.loc["RMSE", "model"] == metrics["errors"]["rmse"]["model"] and e.loc["MAE", "model / zero"] == metrics["relative"]["mae_vs_zero"]
    assert V.returns(run).y_hat.tolist() == source.table("predictions")["y_hat"].tolist()
    assert V.decisions(run).reason_code.tolist() == source.table("decisions")["reason_code"].tolist()
    assert len(V.decisions(run, only_requests=True)) == metrics["updates"]["n_requests"]
    assert V.history(run).charged_s.tolist() == source.table("attempts")["charged_s"].tolist()
    assert V.count_budget(run)["used"] == c["used"]["deployments"] and V.time_budget(run)["charged, s"] == c["used"]["charged_s"]
    d = V.drift_events(run)
    assert d[d.kind == V.KNOWN].origin_idx.tolist() == source.json("ground_truth_ref.json")["change_points"]
    table = pd.read_csv(built[0] / "policy_comparison.csv")
    shown = V.strategies(reader)
    assert shown.rmse_vs_zero_mean.tolist() == table.rmse_vs_zero_mean.tolist()


def test_a_real_stream_never_has_a_known_change():
    class Real:
        key = {"data_kind": "real"}
        _run = None
    from budget_adaptation.persistence.reader import RunView
    assert RunView.change_points(Real()) == []


def test_all_ten_views_exist_and_the_mandatory_ones_are_not_deferred():
    assert len(set(V.VIEWS)) == 10 and len(V.MANDATORY) == 7 and not set(V.DEFERRED) & set(V.MANDATORY)


def _imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield from (f"{node.module}.{a.name}" for a in node.names)


def test_the_dashboard_cannot_run_or_write_anything():
    allowed = ("budget_adaptation.persistence.reader", "budget_adaptation.persistence.runs.StorageError", "budget_adaptation.version1.figures")
    for name in ("app.py", "views.py"):
        path = repo_root() / "dashboard" / name
        engine = [i for i in _imports(path) if i.startswith("budget_adaptation")]
        assert engine and all(i.startswith(allowed) for i in engine), engine
        text = path.read_text(encoding="utf-8")
        assert not [w for w in ("subprocess", "import requests", "urllib", "socket", "write_text", "write_bytes", "unlink", "rmtree", "mkdir", "draw_all", "open(")
                    if w in text.replace("open_reader(", "")]


def test_the_engine_never_imports_streamlit():
    root = repo_root() / "src"
    assert not [p for p in root.rglob("*.py") if any(i.split(".")[0] == "streamlit" for i in _imports(p))]


def test_repeats_and_replays_of_a_stored_run(results, data):
    from budget_adaptation.experiments.timing_trace import replay_run
    run, s = store(results, data, policy=variant("tau_low"), seconds=lambda n, job: 0.5 + n / 64, experiment="replay")
    assert replay_run(run, {**s, "policy": variant("tau_low")}).identical


def test_runs_of_reads_only_its_experiment(results, stored):
    assert {r.run_id for r in D.runs_of(results.root, "v1_x4_strong")} == {stored[n].run_id for n in P.VARIANTS}
    assert json.dumps(D.status(results.root))


def test_defaults_are_untouched():
    b = load_baap()
    assert (b.tau0, b.kappa, b.gamma, b.delta_acc, b.c, b.n_r, b.h, b.n_min) == (0.05, 0.1, 0.5, 0.01, 20, 40, 40, 40)
    assert np.isfinite(b.sigma_min) and scripted is not None
