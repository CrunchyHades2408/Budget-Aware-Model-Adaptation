"""Phase 0 feasibility probe for D-07 (runtime hard-stop / admission control).

FEASIBILITY SCRIPT ONLY — not the Phase 4 budget manager.

Question: can a candidate fit be stopped when it would exceed the remaining
cumulative retraining-time budget, and how large is the overshoot?

Mechanism tested: a persistent worker process (multiprocessing, "spawn" start
method, which is the only method available on Windows) receives (X, y, params),
fits a sklearn Pipeline and times the fit internally with perf_counter. The parent
waits on the result pipe with a deadline = remaining budget. If the deadline
passes, the parent terminates the worker and records:
  * charged time   = deadline (the budget is fully consumed by the aborted fit),
  * overshoot      = (time the worker was confirmed dead) - deadline,
  * restart cost   = time to spawn a fresh worker (monitoring overhead, NOT fit time).
Also measured: per-job IPC round-trip overhead for a W=750 x 18 matrix.

Usage: python watchdog_probe.py --out results_<machine>.json
"""
from __future__ import annotations

import os

for _v in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse
import json
import multiprocessing as mp
import platform
import statistics
import sys
import time


def worker_main(conn) -> None:
    import numpy as np  # noqa: F401  (import cost paid once, at worker start)
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import StandardScaler

    conn.send(("ready", None))
    while True:
        msg = conn.recv()
        if msg is None:
            break
        kind, X, y, n_estimators = msg
        model = (Ridge(alpha=1.0) if kind == "ridge" else
                 RandomForestRegressor(n_estimators=n_estimators, min_samples_leaf=20,
                                       max_features=0.33, n_jobs=1, random_state=0))
        pipe = Pipeline([("scale", StandardScaler()), ("model", model)])
        t0 = time.perf_counter(); pipe.fit(X, y); t1 = time.perf_counter()
        conn.send(("done", t1 - t0))


def start_worker(ctx):
    t0 = time.perf_counter()
    parent, child = ctx.Pipe()
    p = ctx.Process(target=worker_main, args=(child,), daemon=True)
    p.start()
    assert parent.recv()[0] == "ready"
    return p, parent, time.perf_counter() - t0


def main() -> None:
    import numpy as np
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); a = ap.parse_args()
    ctx = mp.get_context("spawn")
    rng = np.random.default_rng(0)
    X = rng.standard_normal((750, 18)); y = rng.standard_normal(750) * 0.02
    res = {"python": sys.version.split()[0], "platform": platform.platform(), "start_method": "spawn"}

    # 1) worker start-up cost (spawn + sklearn import)
    p, conn, startup = start_worker(ctx)
    res["worker_startup_s"] = startup

    # 2) IPC round-trip overhead: parent-measured wall time minus worker-measured fit time (Ridge)
    over = []
    for _ in range(30):
        t0 = time.perf_counter(); conn.send(("ridge", X, y, 0)); _, fit_s = conn.recv()
        over.append((time.perf_counter() - t0) - fit_s)
    res["ipc_overhead_s"] = {"median": statistics.median(over), "max": max(over)}

    # 3) completed fit inside budget (RF 300 trees), parent wall vs worker fit time
    t0 = time.perf_counter(); conn.send(("rf", X, y, 300)); _, fit_s = conn.recv()
    res["rf300_worker_fit_s"] = fit_s; res["rf300_parent_wall_s"] = time.perf_counter() - t0

    # 4) hard stop: RF with 3000 trees (~10x longer) against a deadline of 0.5 s
    trials = []
    for deadline in (0.25, 0.5, 1.0):
        t0 = time.perf_counter(); conn.send(("rf", X, y, 3000))
        finished = conn.poll(deadline)
        if finished:
            trials.append({"deadline_s": deadline, "finished": True}); conn.recv(); continue
        t_deadline = time.perf_counter() - t0
        p.terminate(); p.join()
        t_dead = time.perf_counter() - t0
        trials.append({"deadline_s": deadline, "finished": False, "poll_returned_at_s": t_deadline,
                       "worker_dead_at_s": t_dead, "overshoot_s": t_dead - deadline,
                       "exitcode": p.exitcode})
        p, conn, restart = start_worker(ctx)
        trials[-1]["restart_s"] = restart
    res["hard_stop_trials"] = trials
    conn.send(None); p.join(timeout=5)
    print(json.dumps(res, indent=1))
    with open(a.out, "w") as f:
        json.dump(res, f, indent=1)


if __name__ == "__main__":
    main()
