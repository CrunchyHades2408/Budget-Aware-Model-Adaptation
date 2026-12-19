"""Phase 1 build pipeline: raw download -> validated, cleaned, aligned, adjusted dataset with features.

Stages (each writes its outputs into a new, write-once build directory):
    validate  raw-data quality checks (structural + financial)
    calendar  regular-session calendar (R1-R3)
    clean     per-stock validity (R4), NIFTY validity (R5)
    align     stocks and NIFTY on one session index
    adjust    corporate-action table, NSE evidence, adjustment audit
    returns   explicit total returns with statuses; NIFTY price returns
    features  core18_v1 features, target, partitions (A-21), evaluation mask
Reports (data-quality, corporate-action audit) are written for whatever stages ran.
"""
from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..features import core as feat
from ..utils.env import capture_environment
from ..utils.hashing import sha256_file, sha256_text_normalized, stable_hash
from ..utils.io import append_jsonl, write_once_csv, write_once_json
from ..utils.paths import posix_relpath
from . import calendar as cal_mod
from . import corporate_actions as ca
from . import nse as nse_mod
from . import partitions as part_mod
from . import quality
from .clean import clean_panel
from .config import DataConfig
from .load import load_download
from .raw_store import RawStore, utc_now
from .returns import nifty_returns, stock_returns, wide_usable
from .schema import ALL_STATUSES, USABLE_STATUSES

STAGES = ["validate", "calendar", "clean", "align", "adjust", "returns", "features"]
PIPELINE_VERSION = "1.2.0"
# 1.1.0: P-37/P-38/P-39; 1.1.1: canonical "/" paths; 1.1.2: config files in build hash;
# 1.2.0: build hash uses line-ending-normalised config-file hashes (A-38, P-40). Data outputs are unchanged; only the
#        build-ID suffix rule changed. Builds made with 1.1.2 (e.g. build-20261219T135331Z-b39f2445) keep their IDs.


@dataclass
class BuildResult:
    build_id: str
    build_dir: Path
    stages: list[str]
    summary: dict = field(default_factory=dict)


def config_files(cfg: DataConfig) -> list[dict]:
    """Files that data.yaml points to and that change the dataset (calendar lists, corporate-action registry):
    repository-relative '/' path and SHA-256 (A-28). Part of the build ID hash, so that a calendar or registry
    change gives a different build ID suffix even when data.yaml itself is unchanged (pipeline >= 1.1.2).

    Each entry keeps ``sha256`` (the exact bytes on disk, the provenance hash of record) and, from pipeline 1.2.0,
    adds ``sha256_normalized`` (CRLF -> LF before hashing, A-38). The build ID uses the normalised hash, so the same
    logical content gives the same build-ID suffix on Windows and Linux."""
    out = []
    for f in (cfg.calendar.special_sessions_file, cfg.calendar.holidays_file, cfg.corporate_actions.registry_file):
        p = Path(cfg.repo_path(f))
        try:
            rel = posix_relpath(p, cfg.root())
        except ValueError:
            rel = p.name                                   # outside the repository (tests): name only
        out.append({"file": rel, "sha256": sha256_file(p) if p.is_file() else None,
                    "sha256_normalized": sha256_text_normalized(p) if p.is_file() else None})
    return out


def _new_build_dir(data_dir: Path, download_id: str, cfg: DataConfig, until: str) -> tuple[str, Path]:
    stamp = utc_now().strftime("%Y%m%dT%H%M%SZ")
    h = stable_hash({"download": download_id, "config": cfg.content_hash(), "pipeline": PIPELINE_VERSION,
                     "until": until, "config_files": [f["sha256_normalized"] for f in config_files(cfg)]}, 8)
    bid = f"build-{stamp}-{h}"
    d = Path(data_dir) / "processed" / bid
    d.mkdir(parents=True, exist_ok=False)          # never reuse/overwrite a build directory
    return bid, d


def build(cfg: DataConfig, *, download_id: str | None = None, until: str = "features",
          store: RawStore | None = None, log=print) -> BuildResult:
    if until not in STAGES:
        raise ValueError(f"until must be one of {STAGES}")
    stop = STAGES.index(until)
    data_dir = cfg.data_dir()
    store = store or RawStore(data_dir)
    did, series = load_download(cfg, store, download_id)
    bid, out = _new_build_dir(data_dir, did, cfg, until)
    bench = cfg.universe.benchmark.symbol
    stocks = [x.symbol for x in cfg.universe.stocks]
    end_cap = cfg.period.end if cfg.period.end != "latest" else None
    S: dict = {"build_id": bid, "download_id": did, "pipeline_version": PIPELINE_VERSION,
               "config_hash": cfg.content_hash(), "config_files": config_files(cfg), "created_utc": utc_now().isoformat(timespec="seconds"),
               "stages_completed": [], "files": {}}
    log(f"build {bid} from download {did} (until={until})")

    def save(name: str, df: pd.DataFrame | dict | list):
        p = out / name
        if isinstance(df, pd.DataFrame):
            write_once_csv(p, df)
        else:
            write_once_json(p, df)
        S["files"][name] = sha256_file(p)

    def done(stage: str):
        S["stages_completed"].append(stage)
        log(f"  stage {stage}: done")

    # ---------------- validate (raw quality)
    rows = []
    hard_end = end_cap or dt.date.max
    for sym, s in series.items():
        rows += quality.structural_checks(sym, s.parsed.bars, cfg.period.start, hard_end)
        rows += quality.financial_checks(sym, s.parsed.bars, s.is_index)
    raw_issues = quality.issues_frame(rows)
    save("raw_quality_issues.csv", raw_issues)
    S["raw"] = {sym: {"rows": int(len(s.parsed.bars)), "dividend_events": int(len(s.parsed.dividends)),
                      "split_events": int(len(s.parsed.splits)), "retrieved_utc": s.record["retrieved_utc"],
                      "actual_start": s.record.get("actual_start"), "actual_end": s.record.get("actual_end"),
                      "raw_files": s.record["files"], "notes": s.parsed.notes}
                for sym, s in series.items()}
    S["raw_issue_counts"] = (raw_issues.groupby(["check", "severity"]).size().reset_index(name="n")
                             .to_dict("records") if len(raw_issues) else [])
    done("validate")
    result = BuildResult(bid, out, S["stages_completed"], S)
    if stop < 1:
        return _finish(cfg, out, S, result, raw_issues=raw_issues)

    # ---------------- calendar
    specials = cal_mod.read_date_list(cfg.repo_path(cfg.calendar.special_sessions_file))
    holidays = cal_mod.read_date_list(cfg.repo_path(cfg.calendar.holidays_file))
    calendar, cal_info = cal_mod.build_calendar(series, benchmark=bench, start=cfg.period.start, end_cap=end_cap,
                                                complete_after_ist=cfg.calendar.complete_after_ist,
                                                special_sessions=specials, holidays=holidays,
                                                suspect_low_volume_ratio=cfg.calendar.suspect_low_volume_ratio)
    save("calendar.csv", calendar)
    S["calendar"] = cal_info | {"special_sessions_file_rows": int(len(specials)),
                                "official_holidays_file_rows": int(len(holidays)),
                                "calendar_verification": ("provisional: official NSE holiday list not supplied (V-04)"
                                                          if len(holidays) == 0 else "official holiday list applied")}
    done("calendar")
    if stop < 2:
        return _finish(cfg, out, S, result, raw_issues=raw_issues, calendar=calendar)

    # ---------------- clean
    panel = clean_panel(series, calendar, benchmark=bench, raw_issues=raw_issues)
    save("clean_panel.csv", panel.long())
    save("exclusions.csv", panel.exclusions)
    S["clean"] = {"sessions": len(panel.sessions), "first_session": panel.sessions[0].isoformat(),
                  "last_session": panel.sessions[-1].isoformat(),
                  "missing_by_stock": {s: int((~panel.valid[s]).sum()) for s in stocks},
                  "missing_reasons": panel.exclusions["reason"].value_counts().to_dict(),
                  "nifty_missing_sessions": int((~panel.nifty_valid).sum())}
    done("clean")
    if stop < 3:
        return _finish(cfg, out, S, result, raw_issues=raw_issues, calendar=calendar, panel=panel)

    # ---------------- align (NIFTY onto the common session index; missing preserved)
    aligned = pd.DataFrame({"date": panel.sessions, "nifty_close": panel.nifty_close.values,
                            "nifty_valid": panel.nifty_valid.values, "nifty_missing_reason": panel.nifty_reason.values,
                            "stocks_valid": panel.valid.sum(axis=1).values})
    save("aligned_sessions.csv", aligned)
    S["align"] = {"sessions": len(aligned), "sessions_nifty_missing": aligned.loc[~aligned["nifty_valid"], "date"]
                  .map(str).tolist(), "sessions_with_all_stocks_valid": int((aligned["stocks_valid"] == len(stocks)).sum())}
    done("align")
    if stop < 4:
        return _finish(cfg, out, S, result, raw_issues=raw_issues, calendar=calendar, panel=panel)

    # ---------------- adjust: corporate actions + NSE evidence
    registry = ca.load_registry(cfg.repo_path(cfg.corporate_actions.registry_file))
    nse_ca, nse_ca_files = ca.load_nse_corporate_actions(data_dir, cfg.corporate_actions.nse_corporate_actions_glob,
                                                         stocks)
    events, classes = ca.build_event_table(series, panel.sessions, stocks, registry, nse_ca)
    cross = ca.audit_registry_vs_yahoo(events)
    nse_recs, nse_files = nse_mod.load_nse_files(data_dir, cfg.nse.raw_glob, stocks + [bench], bench)
    removed = set(calendar.loc[~calendar["is_regular"], "date"])
    reg_checks = ca.registry_checks(registry, panel.sessions, data_dir, nse_recs, cfg.returns.tol_price_rel)
    event_registry = {(r["symbol"], r["session"]): r for r in reg_checks.to_dict("records")
                      if r["session"] is not None}
    ev_parts = []
    for sym in stocks + [bench]:
        is_idx = sym == bench
        close = panel.nifty_close if is_idx else panel.fields["close"][sym]
        ev_parts.append(nse_mod.evidence(nse_recs, symbol=sym, sessions=panel.sessions, close=close,
                                         splits=series[sym].parsed.splits, is_index=is_idx,
                                         tol_price_rel=cfg.returns.tol_price_rel,
                                         tol_index_rel=cfg.returns.tol_index_rel,
                                         tol_factor_log=cfg.returns.tol_factor_log,
                                         split_factor_after=ca.split_factor_after,
                                         valid=panel.nifty_valid if is_idx else panel.valid[sym],
                                         volume=None if is_idx else panel.fields["volume"][sym],
                                         removed_dates=removed))
    evidence = pd.concat([e for e in ev_parts if len(e)], ignore_index=True) if any(len(e) for e in ev_parts) \
        else pd.DataFrame(columns=nse_mod.EVIDENCE_COLUMNS)
    share = events[events["action"].isin(ca.SHARE_BASIS_ACTIONS | {"split_or_bonus"})] if len(events) else events
    ev_sessions = {s: sorted(set(g["session"].dropna())) for s, g in share.groupby("symbol")} if len(share) else {}
    yahoo_split_sessions = {(r.symbol, r.session) for r in share.itertuples() if r.source == "yahoo"} \
        if len(share) else set()
    unadjusted = {}
    for r in share.itertuples() if len(share) else []:
        if r.source != "yahoo" and (r.symbol, r.session) not in yahoo_split_sessions:
            unadjusted.setdefault(r.symbol, set()).add(r.session)
    if len(evidence):
        evidence = nse_mod.basis_diagnostics(evidence, ev_sessions, unadjusted, cfg.returns.tol_price_rel)
    save("corporate_action_events.csv", events)
    save("session_event_classes.csv", classes)
    save("corporate_action_crosscheck.csv", cross)
    save("nse_evidence.csv", evidence)
    save("corporate_action_registry_checks.csv", reg_checks)
    S["adjust"] = {"registry_rows": int(len(registry)), "nse_corporate_action_files": nse_ca_files,
                   "nse_files": nse_files, "nse_records": int(len(nse_recs)),
                   "registry_checks": reg_checks.astype(object).where(reg_checks.notna(), None)
                   .to_dict("records") if len(reg_checks) else [],
                   "nse_evidence_diag_flags": evidence["diag_flags"].fillna("").str.split(";").explode()
                   .loc[lambda x: x != ""].value_counts().to_dict() if len(evidence) else {},
                   "events_by_source_action": events.groupby(["source", "action"]).size().reset_index(name="n")
                   .to_dict("records") if len(events) else [],
                   "session_classes": classes["event_class"].value_counts().to_dict() if len(classes) else {},
                   "nse_validation": "NOT SUPPLIED (V-01 open)" if len(nse_recs) == 0 else
                   f"{len(nse_recs)} NSE records from {len(nse_files)} files"}
    done("adjust")
    if stop < 5:
        return _finish(cfg, out, S, result, raw_issues=raw_issues, calendar=calendar, panel=panel,
                       events=events, cross=cross)

    # ---------------- returns
    stock_ev = evidence[evidence["symbol"] != bench] if len(evidence) else evidence
    nifty_ev = evidence[evidence["symbol"] == bench] if len(evidence) else evidence
    rets = stock_returns(panel, classes, stock_ev, cfg.returns, event_registry=event_registry)
    nret = nifty_returns(panel, nifty_ev)
    save("returns.csv", rets)
    save("nifty.csv", nret)
    st = rets.groupby(["symbol", "status"]).size().unstack(fill_value=0).reindex(columns=list(ALL_STATUSES),
                                                                                fill_value=0)
    S["returns"] = {"status_counts_by_stock": st.to_dict(orient="index"),
                    "status_counts_total": rets["status"].value_counts().to_dict(),
                    "nifty_status_counts": nret["status"].value_counts().to_dict(),
                    "event_day_statuses": rets.loc[rets["event_class"] == "share_basis_event",
                                                   ["symbol", "date", "status", "status_detail", "flags"]]
                    .astype(str).to_dict("records"),
                    "flags": rets["flags"].str.split(";").explode().loc[lambda x: x != ""].value_counts().to_dict(),
                    "dividend_days": int((rets["event_class"] == "cash_dividend").sum()),
                    "share_basis_event_days": int((rets["event_class"] == "share_basis_event").sum()),
                    "adjclose_delta_nondiv_abs_quantiles": _quantiles(
                        rets.loc[(rets["event_class"] == "ordinary") & rets["adjclose_delta"].notna(), "adjclose_delta"].abs()),
                    "definition": "r_TR = ln((close_t + dividend_t)/close_t-); usable statuses VERIFIED, UNVERIFIED"}
    done("returns")
    if stop < 6:
        return _finish(cfg, out, S, result, raw_issues=raw_issues, calendar=calendar, panel=panel,
                       events=events, cross=cross, rets=rets, nret=nret)

    # ---------------- features, target, partitions, evaluation mask
    R = wide_usable(rets, panel.sessions, stocks)
    M = nret.set_index("date")["r_m"].reindex(panel.sessions)
    F = feat.compute_features(R, M, panel.fields["high"], panel.fields["low"], panel.fields["volume"],
                              panel.valid, panel.volume_valid)
    y = feat.target(R)
    long = feat.to_long(F, y)
    part = part_mod.assign(panel.sessions, cfg.partitions)
    long["partition"] = long["date"].map(part)
    tstat = rets.set_index(["date", "symbol"])["status"]
    nxt = dict(zip(panel.sessions[:-1], panel.sessions[1:]))
    long["target_date"] = long["date"].map(nxt)
    long["target_status"] = [tstat.get((td, s), "NO_NEXT_SESSION") if td is not None else "NO_NEXT_SESSION"
                             for td, s in zip(long["target_date"], long["symbol"])]
    fcols = feat.FEATURES
    nan_feat = long[fcols].isna().any(axis=1)
    reason = np.where(long["partition"] == "warmup", "WARMUP",
                      np.where(long["target"].isna(), "TARGET_UNDEFINED:" + long["target_status"].astype(str),
                               np.where(nan_feat, "FEATURE_NAN", "")))
    long["exclusion_reason"] = reason
    long["origin_ok"] = long["exclusion_reason"] == ""
    mkt_nan = long["mkt_r_lag1"].isna() | long["mkt_r_lag2"].isna() | long["mkt_std20"].isna()
    long.loc[(long["exclusion_reason"] == "FEATURE_NAN") & mkt_nan, "exclusion_reason"] = "FEATURE_NAN:NIFTY_WINDOW"
    cols = ["date", "symbol", "partition"] + fcols + ["target", "target_date", "target_status", "origin_ok",
                                                       "exclusion_reason"]
    save("features.csv", long[cols])
    save("feature_specs.json", feat.spec_table())
    psum = part_mod.summary(part)
    save("partitions.json", {"config": cfg.partitions.model_dump(mode="json"), "summary": psum,
                             "rule": "assigned by origin session; target = next session (label may lie in the next partition)"})
    ok = long[long["origin_ok"]]
    S["features"] = {"feature_set": cfg.features.set, "n_features": len(fcols),
                     "origins_total": int(len(long)), "origins_ok": int(len(ok)),
                     "origins_ok_by_partition_stock": ok.groupby(["partition", "symbol"]).size().unstack(fill_value=0)
                     .to_dict(orient="index"),
                     "exclusions": long.loc[~long["origin_ok"], "exclusion_reason"].str.split(":").str[0]
                     .value_counts().to_dict(),
                     "partitions": psum}
    done("features")
    return _finish(cfg, out, S, result, raw_issues=raw_issues, calendar=calendar, panel=panel, events=events,
                   cross=cross, rets=rets, nret=nret, features=long)


def _quantiles(x: pd.Series) -> dict:
    if len(x) == 0:
        return {}
    return {f"q{int(q * 100)}": float(x.quantile(q)) for q in (0.5, 0.9, 0.99, 1.0)}


def _finish(cfg: DataConfig, out: Path, S: dict, result: BuildResult, **parts) -> BuildResult:
    from . import reports
    S["environment"] = capture_environment(cfg.root())
    S["config"] = cfg.model_dump(mode="json")
    reports.write_reports(out, S, **parts)
    write_once_json(out / "build_manifest.json", S)
    append_jsonl(Path(cfg.data_dir()) / "manifests" / "builds.jsonl",
                 {"build_id": S["build_id"], "download_id": S["download_id"], "created_utc": S["created_utc"],
                  "stages_completed": S["stages_completed"], "config_hash": S["config_hash"],
                  "git": S["environment"].get("git"), "manifest_sha256": sha256_file(out / "build_manifest.json")})
    result.summary = S
    return result
