"""Machine-readable (JSON) and human-readable (Markdown) reports for a build.

* reports/data_quality_report.{json,md}
* reports/corporate_action_audit.{json,md}
Reports state scope and verification status explicitly; nothing is called 'verified' without NSE evidence.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from ..utils.io import write_once_json, write_once_text
from .schema import ALL_STATUSES


def _md_table(df: pd.DataFrame, max_rows: int = 60) -> str:
    if df is None or len(df) == 0:
        return "_(none)_\n"
    d = df.head(max_rows).astype(str)
    lines = ["| " + " | ".join(d.columns) + " |", "|" + "---|" * len(d.columns)]
    lines += ["| " + " | ".join(v.replace("|", "/") for v in row) + " |" for row in d.values.tolist()]
    more = f"\n_{len(df) - max_rows} more rows in the CSV._\n" if len(df) > max_rows else "\n"
    return "\n".join(lines) + more


def write_reports(out: Path, S: dict, raw_issues=None, calendar=None, panel=None, events=None, cross=None,
                  rets=None, nret=None, features=None) -> None:
    rep = out / "reports"
    rep.mkdir(exist_ok=False)
    _quality(rep, S, raw_issues, calendar, panel, rets, nret, features)
    if events is not None:
        _ca_audit(rep, S, events, cross, rets)


def _quality(rep, S, raw_issues, calendar, panel, rets, nret, features):
    q = {"build_id": S["build_id"], "download_id": S["download_id"], "stages_completed": S["stages_completed"],
         "scope": ("Automated checks on Yahoo Finance data. NSE validation status: "
                   + S.get("adjust", {}).get("nse_validation", "not evaluated (stage not run)")
                   + ". Passing these checks does not make the dataset officially validated (A-11 rule 6)."),
         "raw": S.get("raw"), "raw_issue_counts": S.get("raw_issue_counts"), "calendar": S.get("calendar"),
         "clean": S.get("clean"), "align": S.get("align"), "returns": S.get("returns"),
         "features": S.get("features")}
    write_once_json(rep / "data_quality_report.json", q)
    L = [f"# Data-quality report — {S['build_id']}", "",
         f"Download: `{S['download_id']}` · stages: {', '.join(S['stages_completed'])} · created {S['created_utc']} UTC",
         "", "> " + q["scope"], ""]
    L += ["## 1. Raw downloads", "", "| series | rows | first | last | dividends | splits | retrieved (UTC) |",
          "|---|---|---|---|---|---|---|"]
    for sym, r in (S.get("raw") or {}).items():
        L.append(f"| {sym} | {r['rows']} | {r['actual_start']} | {r['actual_end']} | {r['dividend_events']} | "
                 f"{r['split_events']} | {r['retrieved_utc']} |")
    L += ["", "## 2. Raw-data checks (structural and financial)", ""]
    if raw_issues is not None and len(raw_issues):
        cnt = raw_issues.groupby(["check", "severity"]).size().reset_index(name="n")
        L.append(_md_table(cnt))
        L += ["Errors (observation invalid):", "",
              _md_table(raw_issues[raw_issues["severity"] == "error"]),
              "Warnings (review):", "", _md_table(raw_issues[raw_issues["severity"] == "warning"], 80)]
    else:
        L.append("_(no issues)_\n")
    if calendar is not None:
        c = S["calendar"]
        L += ["## 3. Trading calendar (R1–R3)", "",
              f"* Window {c['start']} → {c['common_end']} (common last complete session; per series: "
              f"{c['last_complete_by_series']}).",
              f"* {c['n_rows_union']} dated rows; **{c['n_regular']} regular sessions**; removed: {c['removed_by_reason']}.",
              f"* Calendar status: {c['calendar_verification']}.",
              f"* Suspected special sessions (low relative volume; kept until confirmed): {c['suspected_special_sessions'] or 'none'}.",
              "", _md_table(calendar.loc[~calendar["is_regular"]], 80)]
    if panel is not None:
        cl = S["clean"]
        L += ["## 4. Missing observations after cleaning (R4, R5)", "",
              f"Sessions {cl['first_session']} → {cl['last_session']} ({cl['sessions']}).", "",
              "| stock | missing sessions |", "|---|---|"]
        L += [f"| {k} | {v} |" for k, v in cl["missing_by_stock"].items()]
        L += ["", f"NIFTY 50 missing on {cl['nifty_missing_sessions']} regular sessions (never imputed; origins "
              "whose NIFTY window is incomplete are excluded for every stock and strategy).", "",
              _md_table(panel.exclusions, 80)]
    if rets is not None:
        st = pd.DataFrame(S["returns"]["status_counts_by_stock"]).T.reindex(columns=list(ALL_STATUSES)).fillna(0)
        st = st.astype(int).reset_index().rename(columns={"index": "stock"})
        tot = {k: int(st[k].sum()) for k in ALL_STATUSES}
        L += ["## 5. Return statuses (A-20; NSE evidence rules P-37/P-38)", "",
              "Ordinary days are labelled from the daily return against NSE (price levels are diagnostics); "
              "dividend days stay UNVERIFIED unless the dividend amount is checked against an NSE record; "
              "share-basis ex-dates need the official factor with the original NSE document on file.", "",
              "**Stock returns** (10 stocks):", "", _md_table(st),
              "Stock totals: " + ", ".join(f"{k} {v}" for k, v in tot.items()), "",
              f"**NIFTY 50 index returns** (counted separately): {S['returns']['nifty_status_counts']}", "",
              f"Flags: {S['returns']['flags']}", "",
              f"|Adj Close cross-check delta| on ordinary days: {S['returns']['adjclose_delta_nondiv_abs_quantiles']}",
              "", "Flagged returns:", "", _md_table(rets.loc[rets["flags"] != "", ["date", "symbol", "event_class",
                                                                                   "status", "r_tr_raw", "adjclose_delta",
                                                                                   "flags"]], 80)]
    if features is not None:
        f = S["features"]
        L += ["## 6. Forecast origins and partitions (A-21)", "",
              f"Feature set `{f['feature_set']}` ({f['n_features']} features). Origins: {f['origins_ok']} usable of "
              f"{f['origins_total']}. Exclusions: {f['exclusions']}.", "",
              "| partition | first | last | sessions |", "|---|---|---|---|"]
        L += [f"| {k} | {v['first']} | {v['last']} | {v['sessions']} |" for k, v in f["partitions"].items()]
        ok = pd.DataFrame(f["origins_ok_by_partition_stock"]).T.fillna(0).astype(int).reset_index()
        L += ["", "Usable origins by partition and stock:", "", _md_table(ok.rename(columns={"index": "partition"}))]
    write_once_text(rep / "data_quality_report.md", "\n".join(L) + "\n")


def _ca_audit(rep, S, events, cross, rets):
    share = rets[rets["event_class"] == "share_basis_event"] if rets is not None else None
    divs = rets[rets["event_class"] == "cash_dividend"] if rets is not None else None
    audit = {"build_id": S["build_id"], "adjust": S.get("adjust"),
             "share_basis_event_returns": share.to_dict("records") if share is not None else None,
             "dividend_day_status_counts": divs["status"].value_counts().to_dict() if divs is not None else None,
             "crosscheck": cross.to_dict("records") if cross is not None else None,
             "method": ("A-20 with P-37/P-38: a share-basis ex-date return is usable (VERIFIED) only if Yahoo's "
                        "applied factor, measured against NSE's raw closes, equals the official factor from the "
                        "registry AND the original NSE document is on file with a matching SHA-256. A mismatch "
                        "against an NSE-sourced factor gives MISSING_EVENT_MISMATCH; every other case stays "
                        "MISSING_UNVERIFIED_EVENT. Yahoo split ratios are never evidence. Dividend days require "
                        "the Adj Close cross-check and are VERIFIED only with an independently checked amount. "
                        "Original Yahoo observations are preserved in the raw store; nothing is overwritten.")}
    write_once_json(rep / "corporate_action_audit.json", audit)
    L = [f"# Corporate-action audit — {S['build_id']}", "", "> " + audit["method"], "",
         f"NSE validation: **{S['adjust']['nse_validation']}**.", "",
         "## 1. Share-basis events: sources compared", "", _md_table(cross, 80)]
    if share is not None:
        L += ["## 2. Event-day returns and their status", "",
              _md_table(share[["date", "symbol", "close", "prev_close", "r_price", "r_tr_raw", "status", "flags",
                               "status_detail"]], 80)]
        rc = pd.DataFrame((S.get("adjust") or {}).get("registry_checks") or [])
        rc = rc.astype(object).where(rc.notna(), "")
        if len(rc):
            L += ["## 2a. Registry evidence checks (P-38)", "",
                  _md_table(rc[["symbol", "ex_date", "action", "factor_method", "computed_factor", "stated_factor",
                                "stated_vs_computed_ok", "reference_price", "nse_last_cum_close",
                                "reference_price_matches_nse", "source_class", "declared_evidence",
                                "effective_evidence", "document_note"]], 40)]
        L += ["## 3. Cash-dividend days", "", f"Status counts: {audit['dividend_day_status_counts']}", "",
              _md_table(divs.loc[divs["status"] != "UNVERIFIED", ["date", "symbol", "dividend", "r_price", "r_tr_raw",
                                                                  "adjclose_delta", "adjclose_tol", "status"]], 60)]
    L += ["## 4. All recorded events (by source)", "",
          _md_table(events.groupby(["source", "action"]).size().reset_index(name="n"))]
    write_once_text(rep / "corporate_action_audit.md", "\n".join(L) + "\n")
