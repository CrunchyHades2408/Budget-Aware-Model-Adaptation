"""Official NSE files (user-supplied) as *evidence* for labelling Yahoo returns. Never merged into the dataset (A-11).

Formats (same as tools/nse_validation, re-implemented here because tools/ is not imported by src/; a test
checks both parsers agree on the same fixtures):
* UDiFF common bhavcopy  (TckrSymb, SctySrs, TradDt, ClsPric, LastPric, PrvsClsgPric, TtlTradgVol, ...)
* legacy cm bhavcopy     (SYMBOL, SERIES, TIMESTAMP, CLOSE, LAST, PREVCLOSE, TOTTRDQTY, ...)
* sec_bhavdata_full      (SYMBOL, SERIES, DATE1, CLOSE_PRICE, LAST_PRICE, PREV_CLOSE, TTL_TRD_QNTY, ...)
* ind_close_all          (Index Name, Index Date, Closing Index Value, ...) -> NIFTY 50 row. The index is named
                         'Nifty 50' in current files and 'CNX Nifty' in older ones (2015); both map to the
                         canonical key (P-39) and the original label is kept as ``source_label``.

Evidence per (symbol, regular session t), t- = previous regular session of the common calendar (P-37):
* return (primary):  NSE raw return ln(N_t / N_t-) from the files for t and t- (``nse_file_pair``); if the t- file is
                     absent, ln(N_t / PrvsClsgPric_t) (``nse_prev_close_field``), but only if no removed calendar row
                     (special session, weekend or filler row) lies between t- and t. NSE's previous-close field is
                     the raw (unadjusted) close of NSE's previous trading day: it is NOT adjusted on ex-dates.
                     implied factor = exp(r_yahoo_price - r_nse_raw) must be 1 on ordinary and dividend days.
* event factor:      Yahoo's applied price factor = exp(r_nse_raw - r_yahoo_price) on share-basis ex-dates, compared
                     with the official factor of the corporate-action registry (corporate_actions.event_outcome).
* diagnostics only:  price level (Yahoo close x Yahoo split factors after t vs NSE close), basis ratio
                     NSE close / Yahoo raw-equivalent close, volume difference. Historical price levels may differ
                     by a constant basis (rights/demergers that Yahoo back-adjusts without a split event);
                     ``basis_diagnostics`` flags basis changes that no documented event explains.
Outcome of :func:`return_outcome`: CONFIRMS | CONTRADICTS | NONE (no usable NSE return evidence).
"""
from __future__ import annotations

import csv
import datetime as dt
import glob
import gzip
import io
import math
import zipfile
from pathlib import Path

import pandas as pd

from ..utils.hashing import sha256_file
from ..utils.paths import posix_relpath

# P-39: names under which NSE has published the NIFTY 50 in ind_close_all files (matched case-insensitively)
NSE_INDEX_NAMES = ("nifty 50", "cnx nifty")
NSE_INDEX_NAME = NSE_INDEX_NAMES[0]          # canonical name (kept for backward compatibility)


def _parse_date(s: str) -> dt.date:
    s = s.strip()
    for f in ("%Y-%m-%d", "%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y", "%d%m%Y", "%d-%B-%Y"):
        try:
            return dt.datetime.strptime(s, f).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date: {s!r}")


def _f(x):
    try:
        v = float(str(x).replace(",", "").strip())
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def read_table(p: Path) -> list[dict]:
    raw = Path(p).read_bytes()
    if p.suffix.lower() == ".zip":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            members = [n for n in z.namelist() if n.lower().endswith(".csv")]
            raw = z.read(members[0]) if members else b""
    elif p.suffix.lower() == ".gz":
        raw = gzip.decompress(raw)
    text = None
    for enc in ("utf-8-sig", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    rows = list(csv.reader(io.StringIO(text or "")))
    if not rows:
        return []
    header = [h.strip() for h in rows[0]]
    return [{header[i]: v.strip() for i, v in enumerate(r) if i < len(header)} for r in rows[1:]
            if any(c.strip() for c in r)]


def parse_nse_file(p: Path, symbols: list[str], index_key: str) -> tuple[str, list[dict]]:
    rows = read_table(p)
    if not rows:
        return "empty", []
    cols = set(rows[0].keys())
    recs = []

    def rec(key, date, o, h, l, c, last, prev, vol, series, label=None):
        return {"key": key, "date": date, "open": _f(o), "high": _f(h), "low": _f(l), "close": _f(c),
                "last": _f(last), "prev": _f(prev), "volume": _f(vol), "series": series,
                "source_label": label if label is not None else key}

    if "TckrSymb" in cols:
        for r in rows:
            if r.get("TckrSymb") in symbols and r.get("SctySrs") == "EQ":
                recs.append(rec(r["TckrSymb"], _parse_date(r["TradDt"]), r.get("OpnPric"), r.get("HghPric"),
                                r.get("LwPric"), r.get("ClsPric"), r.get("LastPric"), r.get("PrvsClsgPric"),
                                r.get("TtlTradgVol"), "EQ"))
        return "udiff_cm_bhavcopy", recs
    if {"SYMBOL", "SERIES", "CLOSE"} <= cols:
        for r in rows:
            if r["SYMBOL"] in symbols and r["SERIES"] == "EQ":
                recs.append(rec(r["SYMBOL"], _parse_date(r["TIMESTAMP"]), r.get("OPEN"), r.get("HIGH"), r.get("LOW"),
                                r.get("CLOSE"), r.get("LAST"), r.get("PREVCLOSE"), r.get("TOTTRDQTY"), "EQ"))
        return "legacy_cm_bhavcopy", recs
    if {"SYMBOL", "SERIES", "CLOSE_PRICE"} <= cols:
        for r in rows:
            if r["SYMBOL"] in symbols and r["SERIES"] == "EQ":
                recs.append(rec(r["SYMBOL"], _parse_date(r["DATE1"]), r.get("OPEN_PRICE"), r.get("HIGH_PRICE"),
                                r.get("LOW_PRICE"), r.get("CLOSE_PRICE"), r.get("LAST_PRICE"), r.get("PREV_CLOSE"),
                                r.get("TTL_TRD_QNTY"), "EQ"))
        return "sec_bhavdata_full", recs
    if "Index Name" in cols and "Closing Index Value" in cols:
        for r in rows:
            if r["Index Name"].strip().lower() in NSE_INDEX_NAMES:
                recs.append(rec(index_key, _parse_date(r["Index Date"]), r.get("Open Index Value"),
                                r.get("High Index Value"), r.get("Low Index Value"), r.get("Closing Index Value"),
                                None, None, r.get("Volume"), "INDEX", r["Index Name"].strip()))
        return "ind_close_all", recs
    return "unrecognised", []


NSE_RECORD_COLUMNS = ["key", "date", "open", "high", "low", "close", "last", "prev", "volume", "series",
                      "source_label", "source_file", "source_sha256"]


def load_nse_files(data_dir: Path, pattern: str, symbols: list[str], index_key: str) -> tuple[pd.DataFrame, list[dict]]:
    recs, files = [], []
    for p in sorted(glob.glob(str(Path(data_dir) / pattern), recursive=True)):
        p = Path(p)
        if (not p.is_file() or p.suffix.lower() not in (".zip", ".csv", ".gz")
                or "corporate_actions" in p.parts or "circulars" in p.parts):
            continue
        try:
            fmt, r = parse_nse_file(p, symbols, index_key)
        except Exception as e:  # noqa: BLE001
            fmt, r = f"error: {e}", []
        rel, sha = posix_relpath(p, data_dir), sha256_file(p)
        for x in r:
            x["source_file"], x["source_sha256"] = rel, sha
        files.append({"file": rel, "format": fmt, "records": len(r), "sha256": sha,
                      "index_labels": sorted({x["source_label"] for x in r if x["series"] == "INDEX"})})
        recs += r
    df = pd.DataFrame(recs, columns=NSE_RECORD_COLUMNS)
    if len(df):
        df = df.drop_duplicates(subset=["key", "date"], keep="first")
    return df, files


EVIDENCE_COLUMNS = ["symbol", "date", "prev_session", "nse_source_file", "nse_source_sha256", "nse_source_label",
                    "nse_close", "nse_prev_field", "nse_volume", "yahoo_valid", "yahoo_close", "split_factor_after",
                    "yahoo_raw_equiv", "price_rel_diff", "price_level_ok", "basis_ratio", "volume_rel_diff",
                    "r_yahoo", "r_nse_file_pair", "r_nse_prev_field", "removed_rows_between", "r_nse",
                    "r_nse_method", "implied_factor", "yahoo_price_factor", "return_ok", "yahoo_split_ratio",
                    "diag_flags"]


def _num(x) -> float | None:
    """Positive finite float or None (NaN, None, 0 and non-numbers are 'no value')."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) and v > 0 else None


def evidence(nse: pd.DataFrame, *, symbol: str, sessions: list, close: pd.Series, splits: pd.DataFrame,
             is_index: bool, tol_price_rel: float, tol_index_rel: float, tol_factor_log: float,
             split_factor_after, valid: pd.Series | None = None, volume: pd.Series | None = None,
             removed_dates: set | frozenset = frozenset()) -> pd.DataFrame:
    """Per-session comparison fields for one series (rows only where NSE has a record for session t).

    ``removed_dates``: dates the research calendar removed (special sessions, weekend and filler rows); the NSE
    previous-close field is not used across them. ``valid``: per-session validity after R4/R5 (diagnostics only;
    statuses of invalid rows are decided by the cleaning rules, never by NSE evidence).
    """
    sub = nse[nse["key"] == symbol].set_index("date") if len(nse) else pd.DataFrame()
    if len(sub) == 0:
        return pd.DataFrame(columns=EVIDENCE_COLUMNS)
    ysplit = {r.date: float(r.ratio) for r in splits.itertuples()} if len(splits) else {}
    removed = sorted(removed_dates)
    out = []
    for k, d in enumerate(sessions):
        if d not in sub.index:
            continue
        n = sub.loc[d]
        yc = close.get(d)
        F = 1.0 if is_index else split_factor_after(splits, d)
        tol = tol_index_rel if is_index else tol_price_rel
        prev = sessions[k - 1] if k > 0 else None
        row = {c: None for c in EVIDENCE_COLUMNS}
        row.update({"symbol": symbol, "date": d, "prev_session": prev, "nse_source_file": n.get("source_file"),
                    "nse_source_sha256": n.get("source_sha256"), "nse_source_label": n.get("source_label"),
                    "nse_close": n["close"], "nse_prev_field": n["prev"], "nse_volume": n["volume"],
                    "yahoo_valid": None if valid is None else bool(valid.get(d, False)),
                    "yahoo_close": yc, "split_factor_after": F, "yahoo_split_ratio": ysplit.get(d)})
        flags = []
        if n.get("source_label") not in (None, symbol) and str(n.get("source_label")).lower() != NSE_INDEX_NAME:
            flags.append("NSE_LABEL_ALIAS")
        nc, npf, yc = _num(n["close"]), _num(n["prev"]), _num(yc)
        if yc is not None and nc is not None:
            raw_eq = yc * F
            rd = (raw_eq - nc) / nc
            row.update({"yahoo_raw_equiv": raw_eq, "price_rel_diff": float(rd), "price_level_ok": bool(abs(rd) <= tol),
                        "basis_ratio": nc / raw_eq})
            if abs(rd) > tol:
                flags.append("PRICE_BASIS_DIFF")
        if volume is not None and not is_index:
            yv, nv = _num(volume.get(d)), _num(n["volume"])
            if yv is not None and nv is not None:
                row["volume_rel_diff"] = float((yv / F - nv) / nv)
        yp = _num(close.get(prev)) if prev is not None else None
        if yc is not None and yp is not None:
            r_y = math.log(yc / yp)
            row["r_yahoo"] = r_y
            npc = _num(sub.loc[prev, "close"]) if prev in sub.index else None
            if npc is not None and nc is not None:
                row["r_nse_file_pair"] = math.log(nc / npc)
            between = [x for x in removed if prev < x < d]
            row["removed_rows_between"] = ";".join(x.isoformat() for x in between)
            if npf is not None and nc is not None:
                row["r_nse_prev_field"] = math.log(nc / npf)
            if row["r_nse_file_pair"] is not None:
                row["r_nse"], row["r_nse_method"] = row["r_nse_file_pair"], "nse_file_pair"
            elif row["r_nse_prev_field"] is not None and not between:
                row["r_nse"], row["r_nse_method"] = row["r_nse_prev_field"], "nse_prev_close_field"
            elif row["r_nse_prev_field"] is not None:
                flags.append("PREV_FIELD_BLOCKED_REMOVED_SESSION")
            if row["r_nse"] is not None:
                row["implied_factor"] = math.exp(r_y - row["r_nse"])
                row["yahoo_price_factor"] = math.exp(row["r_nse"] - r_y)
                row["return_ok"] = bool(abs(r_y - row["r_nse"]) <= tol_factor_log)
        row["diag_flags"] = ";".join(flags)
        out.append(row)
    return pd.DataFrame(out, columns=EVIDENCE_COLUMNS)


def basis_diagnostics(ev: pd.DataFrame, event_sessions: dict, unadjusted_events: dict,
                      tol_price_rel: float) -> pd.DataFrame:
    """Flag historical price-basis changes that no documented corporate action explains (P-37).

    For each series the NSE-dated rows are split into segments by its share-basis event sessions (an ex-date
    belongs to the segment that starts on it). Within a segment the basis ratio NSE close / Yahoo raw-equivalent
    close must be constant; a segment may differ from 1 only if a later event exists that Yahoo adjusts without a
    split event (``unadjusted_events``: rights, demergers). Rows with an invalid Yahoo row are skipped.
    Adds columns basis_segment, basis_segment_ref and appends UNEXPLAINED_BASIS to diag_flags.
    """
    ev = ev.copy()
    ev["basis_segment"], ev["basis_segment_ref"] = None, None
    for sym, g in ev.groupby("symbol"):
        evs = sorted(event_sessions.get(sym, []))
        later_unadj = sorted(unadjusted_events.get(sym, []))
        ok_rows = g[g["basis_ratio"].notna() & (g["yahoo_valid"] != False)]  # noqa: E712
        for seg, gs in ok_rows.groupby(ok_rows["date"].map(lambda d: sum(1 for e in evs if e <= d))):
            ref = float(gs["basis_ratio"].median())
            last_day = gs["date"].max()
            explained_nonunit = any(e > last_day for e in later_unadj)
            for i, r in gs.iterrows():
                ev.at[i, "basis_segment"], ev.at[i, "basis_segment_ref"] = int(seg), ref
                bad = abs(r["basis_ratio"] / ref - 1) > tol_price_rel or \
                    (not explained_nonunit and abs(ref - 1) > tol_price_rel)
                if bad:
                    f = [x for x in str(r["diag_flags"] or "").split(";") if x]
                    ev.at[i, "diag_flags"] = ";".join(f + ["UNEXPLAINED_BASIS"])
    return ev


def _clean(ev: dict | None) -> dict | None:
    if ev is None:
        return None
    return {k: (None if (v is None or (isinstance(v, float) and math.isnan(v))) else
                (bool(v) if hasattr(v, "dtype") and v.dtype == bool else v)) for k, v in ev.items()}


def return_outcome(ev: dict | None) -> tuple[str, str]:
    """Verdict of NSE evidence for an ordinary or dividend day (P-37): the daily return decides; the price level
    is a diagnostic. (CONFIRMS | CONTRADICTS | NONE, reason)."""
    ev = _clean(ev)
    if ev is None:
        return "NONE", "no NSE record"
    ok = ev.get("return_ok")
    basis = "" if ev.get("price_level_ok") in (True, None) else \
        f"; price level differs by a basis {ev.get('price_rel_diff'):+.2e} (diagnostic)"
    if ok is True:
        return "CONFIRMS", f"return matches NSE ({ev.get('r_nse_method')}){basis}"
    if ok is False and ev.get("r_nse") is not None and ev.get("r_yahoo") is not None:
        return "CONTRADICTS", (f"Yahoo return {ev.get('r_yahoo'):+.5f} vs NSE {ev.get('r_nse'):+.5f} "
                               f"({ev.get('r_nse_method')}){basis}")
    if "PREV_FIELD_BLOCKED_REMOVED_SESSION" in str(ev.get("diag_flags") or ""):
        return "NONE", "previous NSE file absent; previous-close field not usable across a removed session"
    return "NONE", "no NSE return evidence (previous NSE session not supplied)"


def outcome(event_class: str, ev: dict | None) -> tuple[str, str]:
    """Backward-compatible wrapper: return-level verdict for ordinary/dividend days. Share-basis event days are
    decided by corporate_actions.event_outcome (official factor), never here."""
    if event_class == "share_basis_event":
        raise ValueError("share-basis event days are decided by corporate_actions.event_outcome (P-37/P-38)")
    return return_outcome(ev)
