"""Command-line interface for the Phase 1 data pipeline.

    bama-data doctor                          environment, config and data-directory checks
    bama-data download [--symbols S ...]      download the universe (or some symbols) into a new raw snapshot
    bama-data list-downloads                  show downloads and their status
    bama-data validate-raw [--download-id D]  raw-data quality checks only        (build stage: validate)
    bama-data calendar|clean|align|adjust|returns|features [--download-id D]   build up to that stage
    bama-data build [--download-id D]         all stages + reports (same as `features`)
    bama-data diagnostics --build-id B        descriptive charts for a build
    bama-data show --build-id B               print a build summary

Equivalent: python -m budget_adaptation.data.cli <command>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import load_config
from .raw_store import RawStore

STAGE_COMMANDS = {"validate-raw": "validate", "calendar": "calendar", "clean": "clean", "align": "align",
                  "adjust": "adjust", "returns": "returns", "features": "features", "build": "features"}


def _cfg(args):
    return load_config(args.config) if args.config else load_config()


def cmd_doctor(args) -> int:
    from ..utils.env import capture_environment
    from ..utils.paths import is_onedrive_path
    cfg = _cfg(args)
    env = capture_environment(cfg.root())
    print(json.dumps({"repo_root": str(cfg.root()), "onedrive_repo": is_onedrive_path(cfg.root()),
                      "data_dir": str(cfg.data_dir()), "python": env["python"], "platform": env["platform"],
                      "packages": env["packages"], "git": env.get("git"),
                      "universe": [x.symbol for x in cfg.universe.all], "period": cfg.period.model_dump(mode="json"),
                      "method": cfg.acquisition.method}, indent=1))
    ok = env["python"].startswith("3.12")
    if not ok:
        print(f"WARNING: approved Python is 3.12 (A-13); running {env['python']}", file=sys.stderr)
    return 0


def cmd_download(args) -> int:
    from .acquire import download_universe
    cfg = _cfg(args)
    if args.method:
        cfg.acquisition.method = args.method
    s = download_universe(cfg, symbols=args.symbols)
    print(json.dumps({k: s[k] for k in ("download_id", "method", "status", "complete")}, indent=1))
    return 0 if s["complete"] or args.symbols else 2


def cmd_list(args) -> int:
    cfg = _cfg(args)
    for r in RawStore(cfg.data_dir()).runs():
        print(f"{r['download_id']}  complete={r['complete']}  {r['status']}")
    return 0


def cmd_stage(args) -> int:
    from .pipeline import build
    cfg = _cfg(args)
    res = build(cfg, download_id=args.download_id, until=STAGE_COMMANDS[args.cmd])
    print(f"build_id: {res.build_id}\nbuild_dir: {res.build_dir}\nstages: {', '.join(res.stages)}")
    print(f"reports: {res.build_dir / 'reports'}")
    return 0


def cmd_diagnostics(args) -> int:
    from .diagnostics import make_diagnostics
    cfg = _cfg(args)
    d = make_diagnostics(cfg.data_dir() / "processed" / args.build_id)
    print(f"diagnostics: {d}")
    return 0


def cmd_show(args) -> int:
    cfg = _cfg(args)
    m = json.loads((cfg.data_dir() / "processed" / args.build_id / "build_manifest.json").read_text(encoding="utf-8"))
    keep = {k: m.get(k) for k in ("build_id", "download_id", "stages_completed", "calendar", "clean")}
    keep["returns"] = (m.get("returns") or {}).get("status_counts_total")
    keep["features"] = {k: (m.get("features") or {}).get(k) for k in ("origins_total", "origins_ok", "partitions")}
    print(json.dumps(keep, indent=1, default=str))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="bama-data", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="path to data.yaml (default: configs/data.yaml)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor").set_defaults(fn=cmd_doctor)
    p = sub.add_parser("download")
    p.add_argument("--symbols", nargs="+", help="subset of the approved universe (e.g. INFY NIFTY50)")
    p.add_argument("--method", choices=["yfinance", "chart_api"])
    p.set_defaults(fn=cmd_download)
    sub.add_parser("list-downloads").set_defaults(fn=cmd_list)
    for name in STAGE_COMMANDS:
        p = sub.add_parser(name)
        p.add_argument("--download-id")
        p.set_defaults(fn=cmd_stage)
    p = sub.add_parser("diagnostics")
    p.add_argument("--build-id", required=True)
    p.set_defaults(fn=cmd_diagnostics)
    p = sub.add_parser("show")
    p.add_argument("--build-id", required=True)
    p.set_defaults(fn=cmd_show)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
