"""Command line for synthetic streams: ``bama-synth``.

    bama-synth calibrate                       population R^2 calibration for the approved levels (A-36)
    bama-synth generate --mechanism concept --pattern abrupt --severity medium --seed 1000
    bama-synth generate ... --change-points 2000          explicit change point(s) instead of random placement
    bama-synth samples --seed 1000                       one stream per pattern and mechanism (inspection set)

Streams go to ``output.dir`` (default data/synthetic, git-ignored). Nothing is overwritten.
"""
from __future__ import annotations

import argparse
import json
import sys

from .calibration import calibrate
from .config import load_synthetic_config
from .generator import generate
from .io import output_dir, write_stream

SAMPLE_SCENARIOS = [("none", "none", "none"), ("concept", "abrupt", "medium"), ("concept", "gradual", "medium"),
                    ("concept", "recurring", "medium"), ("covariate", "abrupt", "medium"),
                    ("volatility", "abrupt", "medium"), ("combined", "abrupt", "medium")]


def _scenario_overrides(a) -> dict:
    o: dict = {}
    if a.seed is not None:
        o["seed"] = a.seed
    if a.r2 is not None:
        o["signal.target_r2"] = a.r2
    if getattr(a, "mechanism", None):
        o["drift.mechanism"] = a.mechanism
    if getattr(a, "pattern", None):
        o["drift.pattern"] = a.pattern
    if getattr(a, "severity", None):
        o["drift.severity"] = a.severity
    if getattr(a, "segment", None):
        o["drift.placement.segment"] = a.segment
    if getattr(a, "change_points", None):
        o["drift.placement.mode"] = "explicit"
        o["drift.placement.change_points"] = [int(x) for x in a.change_points.split(",")]
    if getattr(a, "shocks", False):
        o["shocks.enabled"] = True
    return o


def _summary(s) -> dict:
    gt = s.ground_truth
    return {"stream_id": s.stream_id, "mechanism": s.meta["mechanism"], "pattern": s.meta["pattern"],
            "severity": s.meta["severity"], "change_points": s.meta["change_points"],
            "regime_counts": gt["regime"].value_counts().sort_index().to_dict(),
            "parameters_changed": s.meta["regime_parameters"]["changed"],
            "population_r2_A": round(s.meta["calibration"]["regime_A"]["r2"], 6),
            "population_r2_B": round(s.meta["calibration"].get("regime_B", {}).get("r2", float("nan")), 6),
            "n_shocks": s.meta["shocks"]["n_shocks"]}


def cmd_calibrate(a) -> int:
    cfg, _ = load_synthetic_config(a.config)
    levels = [a.r2] if a.r2 is not None else cfg.signal.approved_r2_levels
    for r2 in levels:
        R = calibrate(cfg.with_overrides(**{"signal.target_r2": r2}))
        print(json.dumps({"target_r2": r2, "approved": R.info["r2_level_approved"], "lambda": R.info["lambda"],
                          "regime_A": R.A, "population": R.info["regime_A"]}, sort_keys=True))
    return 0


def cmd_generate(a) -> int:
    cfg, fsha = load_synthetic_config(a.config)
    cfg = cfg.with_overrides(**_scenario_overrides(a))
    s = generate(cfg, config_file_sha256=fsha)
    d = write_stream(s, a.out or cfg.output.dir)
    print(json.dumps({**_summary(s), "dir": str(d)}, sort_keys=True))
    return 0


def cmd_samples(a) -> int:
    cfg, fsha = load_synthetic_config(a.config)
    base = _scenario_overrides(a)
    out = a.out or cfg.output.dir
    for mech, pat, sev in SAMPLE_SCENARIOS:
        c = cfg.with_overrides(**base, **{"drift.mechanism": mech, "drift.pattern": pat, "drift.severity": sev})
        s = generate(c, config_file_sha256=fsha)
        d = write_stream(s, out)
        print(json.dumps({**_summary(s), "dir": str(d)}, sort_keys=True))
    print(f"output: {output_dir(out)}", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="bama-synth", description=__doc__.split("\n")[0])
    p.add_argument("--config", default=None, help="synthetic config YAML (default configs/synthetic_drift.yaml)")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("calibrate", "generate", "samples"):
        q = sub.add_parser(name)
        q.add_argument("--seed", type=int, default=None)
        q.add_argument("--r2", type=float, default=None, help="population R^2 (approved: 0.02, 0.05, 0.10)")
        if name != "calibrate":
            q.add_argument("--out", default=None, help="output folder (default output.dir)")
            q.add_argument("--segment", choices=["initial_pool", "validation", "test"], default=None)
            q.add_argument("--shocks", action="store_true", help="enable optional shocks (labelled, not drift)")
        if name == "generate":
            q.add_argument("--mechanism", choices=["none", "concept", "covariate", "volatility", "combined"])
            q.add_argument("--pattern", choices=["none", "abrupt", "gradual", "recurring"])
            q.add_argument("--severity", choices=["none", "low", "medium", "high"])
            q.add_argument("--change-points", default=None, help="comma-separated session indices (explicit mode)")
    a = p.parse_args(argv)
    return {"calibrate": cmd_calibrate, "generate": cmd_generate, "samples": cmd_samples}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())
