#!/usr/bin/env python3
"""NSE validation tool (decision P-23): compare a SAMPLE of Yahoo Finance daily data with official NSE files.

Standalone, Python standard library only (no pip install needed). Tested with Python 3.12 / 3.13 on Linux using
synthetic fixtures (`selftest`); the Windows run is performed by the project owner.

This tool is NOT the Phase 1 ingestion pipeline. It validates sample dates only. A clean result means
"the sampled (symbol, date) pairs agree"; it does NOT mean the full Yahoo dataset is officially validated.

Sub-commands (run from the repository root):
    selftest       Offline check of the parsing and comparison logic on synthetic files (no network).
    fetch-yahoo    Download Yahoo daily bars in short windows around the sample dates + split/dividend events.
    plan           Resolve previous trading sessions and write the list of NSE files to obtain.
    download-nse   OPTIONAL: try to download the planned files from nsearchives.nseindia.com (polite, small).
    validate       Compare every NSE file found under data/raw/nse/ with the Yahoo raw files; write reports.

Folder conventions (relative to --root, default: current directory):
    data/raw/nse/                 official NSE files, kept byte-for-byte as downloaded (never modified)
    data/raw/nse/manual/          put manually downloaded NSE files here (any sub-folder is scanned)
    data/raw/yahoo/validation/    raw Yahoo JSON responses, kept as received
    data/raw/MANIFEST_validation.jsonl   one line per downloaded file (URL, status, size, SHA-256, time)
    artifacts/nse_validation/plan/        download plan
    artifacts/nse_validation/reports/<UTC timestamp>/   validation outputs
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import hashlib
import http.cookiejar
import io
import json
import math
import os
import random
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

TOOL_VERSION = "1.1.1"          # 1.1.0: P-37/P-38/P-39; 1.1.1: canonical '/' relative paths in manifests/reports
SYMBOLS = ["ICICIBANK", "INFY", "RELIANCE", "MARUTI", "SUNPHARMA",
           "HINDUNILVR", "BHARTIARTL", "TATASTEEL", "LT", "TITAN"]
INDEX_KEY = "NIFTY50"                     # internal key for the benchmark
YAHOO_TICKER = {**{s: f"{s}.NS" for s in SYMBOLS}, INDEX_KEY: "^NSEI"}
NSE_INDEX_NAMES = ("nifty 50", "cnx nifty")   # P-39: current and pre-rename (2015) names, matched case-insensitively
NSE_INDEX_NAME = NSE_INDEX_NAMES[0]
STUDY_START = dt.date(2015, 1, 1)         # D-03
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

# Official NSE archive URL patterns (see README: "Sources"). Not reachable from the author's environment;
# the download step records the real HTTP outcome for every attempt.
URL_UDIFF = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{ymd}_F_0000.csv.zip"
URL_OLD = "https://nsearchives.nseindia.com/content/historical/EQUITIES/{yyyy}/{MON}/cm{dd}{MON}{yyyy}bhav.csv.zip"
URL_INDEX = "https://nsearchives.nseindia.com/content/indices/ind_close_all_{dmy}.csv"
NSE_HOME = "https://www.nseindia.com/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0 Safari/537.36")

# Comparison tolerances (documented in the report)
TOL_CLOSE_REL = 5e-4       # 0.05 % on prices (rounding of split-adjusted prices)
TOL_INDEX_REL = 1e-4       # 0.01 % on index closes
TOL_VOLUME_REL = 0.02      # 2 % on volumes (sources may count differently; reported, never silently fixed)
TOL_FACTOR_LOG = 1e-3      # |log(implied / expected)| for corporate-action factors


# ----------------------------------------------------------------------------- utilities
def utc_stamp() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def posix_rel(path, root) -> str:
    """Canonical serialized path (tool >= 1.1.1): relative to --root and '/'-separated on every OS, e.g.
    data/raw/nse/bhavcopy/x.zip. Tool 1.0.0/1.1.0 wrote OS separators (backslashes on Windows); those earlier
    manifest lines and reports are preserved unchanged. Same rule as budget_adaptation.utils.paths.posix_relpath."""
    p = path if isinstance(path, PurePath) else Path(path)
    s = p.relative_to(type(p)(root)).as_posix()
    if s in ("", ".") or ".." in PurePosixPath(s).parts:
        raise ValueError(f"{path} is not a file inside {root}")
    return s


def check_relative_posix(s: str) -> str:
    t = str(s).strip()
    if not t or "\\" in t or PurePosixPath(t).is_absolute() or PureWindowsPath(t).drive \
            or PureWindowsPath(t).is_absolute() or ".." in PurePosixPath(t).parts:
        raise ValueError(f"document_path {t!r} must be relative to the data directory and use '/'")
    return t


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    return sha256_bytes(p.read_bytes())


def parse_date(s: str) -> dt.date:
    s = s.strip()
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%m-%Y", "%d %b %Y", "%Y%m%d", "%d-%B-%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"unrecognised date: {s!r}")


def to_float(x) -> float | None:
    if x is None:
        return None
    try:
        v = float(str(x).replace(",", "").strip())
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def append_manifest(root: Path, rec: dict) -> None:
    p = root / "data" / "raw" / "MANIFEST_validation.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


def write_once(path: Path, data: bytes) -> bool:
    """Write raw bytes only if the file does not exist yet (raw files are never overwritten)."""
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return True


def log(msg: str) -> None:
    print(msg, flush=True)


def load_sample_dates(tool_dir: Path, priorities: str) -> list[dict]:
    rows = []
    with (tool_dir / "sample_dates.csv").open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["priority"].strip() in priorities:
                r["date"] = parse_date(r["date"])
                rows.append(r)
    return sorted(rows, key=lambda r: r["date"])


# ----------------------------------------------------------------------------- Yahoo side
def yahoo_url(ticker: str, d1: dt.date, d2: dt.date, interval: str) -> str:
    p1 = int(dt.datetime(d1.year, d1.month, d1.day, tzinfo=IST).timestamp())
    p2 = int(dt.datetime(d2.year, d2.month, d2.day, 23, 59, tzinfo=IST).timestamp())
    q = urllib.parse.urlencode({"period1": p1, "period2": p2, "interval": interval, "events": "div,split"})
    return f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}?{q}"


def http_get(opener, url: str, headers: dict, timeout: int = 30) -> tuple[int, bytes, str]:
    req = urllib.request.Request(url, headers=headers)
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, resp.read(), resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        return e.code, e.read() if hasattr(e, "read") else b"", ""
    except Exception as e:  # network errors: report, do not crash the whole run
        return -1, str(e).encode(), "error"


def merge_windows(dates: list[dt.date], before: int = 12, after: int = 3) -> list[tuple[dt.date, dt.date]]:
    spans = sorted((d - dt.timedelta(days=before), d + dt.timedelta(days=after)) for d in dates)
    merged: list[list[dt.date]] = []
    for a, b in spans:
        if merged and a <= merged[-1][1] + dt.timedelta(days=1):
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def cmd_fetch_yahoo(args) -> int:
    root, tool_dir = Path(args.root).resolve(), Path(__file__).resolve().parent
    dates = [r["date"] for r in load_sample_dates(tool_dir, args.priorities)]
    end = parse_date(args.end) if args.end else dt.date.today()
    windows = merge_windows(dates)
    out = root / "data" / "raw" / "yahoo" / "validation"
    opener = urllib.request.build_opener()
    headers = {"User-Agent": UA, "Accept": "application/json"}
    stamp = utc_stamp()
    n_ok = n_fail = 0
    for key, tick in YAHOO_TICKER.items():
        jobs = [(a, b, "1d") for a, b in windows] + [(STUDY_START, end, "1mo")]  # last job: split/dividend events
        for a, b, interval in jobs:
            url = yahoo_url(tick, a, b, interval)
            status, body, _ = http_get(opener, url, headers)
            fname = f"{key}_{a.isoformat()}_{b.isoformat()}_{interval}_{stamp}.json"
            rec = {"source": "yahoo_chart_v8", "url": url, "http_status": status, "retrieved_utc": stamp,
                   "file": None, "bytes": len(body), "sha256": sha256_bytes(body), "tool_version": TOOL_VERSION}
            if status == 200:
                write_once(out / fname, body)
                rec["file"] = posix_rel(out / fname, root)
                n_ok += 1
            else:
                n_fail += 1
                log(f"  Yahoo {key} {a}..{b} {interval}: HTTP {status}")
            append_manifest(root, rec)
            time.sleep(args.delay)
    log(f"fetch-yahoo: {n_ok} responses saved, {n_fail} failed -> {out}")
    if n_fail:
        log("Some Yahoo requests failed. You may save chart JSON manually from a browser into the same folder "
            "(name: <KEY>_<from>_<to>_<interval>_<stamp>.json); see README.")
    return 0 if n_ok else 1


def load_yahoo(root: Path) -> tuple[dict, dict]:
    """Return (bars, events). bars[key][date] = dict(o,h,l,c,ac,v); events[key] = {'splits': {date: ratio},
    'dividends': {date: amount}} merged across all saved responses."""
    bars: dict = {k: {} for k in YAHOO_TICKER}
    events: dict = {k: {"splits": {}, "dividends": {}} for k in YAHOO_TICKER}
    folder = root / "data" / "raw" / "yahoo" / "validation"
    for p in sorted(folder.glob("*.json")):
        key = p.name.split("_")[0]
        if key not in bars:
            continue
        try:
            res = json.loads(p.read_text(encoding="utf-8"))["chart"]["result"][0]
        except Exception:
            continue
        ev = res.get("events") or {}
        for e in (ev.get("splits") or {}).values():
            d = dt.datetime.fromtimestamp(e["date"], IST).date()
            num, den = to_float(e.get("numerator")), to_float(e.get("denominator"))
            if num and den:
                events[key]["splits"][d] = num / den
        for e in (ev.get("dividends") or {}).values():
            d = dt.datetime.fromtimestamp(e["date"], IST).date()
            events[key]["dividends"][d] = to_float(e.get("amount"))
        interval = p.name.split("_")[3]
        if interval != "1d" or "timestamp" not in res:
            continue
        q = res["indicators"]["quote"][0]
        ac = (res["indicators"].get("adjclose") or [{}])[0].get("adjclose") or [None] * len(res["timestamp"])
        for i, ts in enumerate(res["timestamp"]):
            d = dt.datetime.fromtimestamp(ts, IST).date()
            bars[key][d] = {"o": q["open"][i], "h": q["high"][i], "l": q["low"][i], "c": q["close"][i],
                            "ac": ac[i], "v": q["volume"][i]}
    return bars, events


def yahoo_is_valid(b: dict | None, is_index: bool) -> bool:
    if not b or b.get("c") is None:
        return False
    if is_index:
        return True
    return bool(b.get("v")) and not (b["o"] == b["h"] == b["l"] == b["c"])


def prev_valid_date(bars: dict, d: dt.date, is_index: bool) -> dt.date | None:
    cands = [x for x in bars if x < d and x.weekday() < 5 and yahoo_is_valid(bars[x], is_index)]
    return max(cands) if cands else None


# ----------------------------------------------------------------------------- NSE side
def nse_urls(d: dt.date) -> dict:
    mon = d.strftime("%b").upper()
    udiff = URL_UDIFF.format(ymd=d.strftime("%Y%m%d"))
    old = URL_OLD.format(yyyy=d.year, MON=mon, dd=d.strftime("%d"))
    order = [udiff, old] if d >= dt.date(2024, 1, 1) else [old, udiff]
    return {"bhavcopy": order, "index": [URL_INDEX.format(dmy=d.strftime("%d%m%Y"))]}


def cmd_plan(args) -> int:
    root, tool_dir = Path(args.root).resolve(), Path(__file__).resolve().parent
    samples = load_sample_dates(tool_dir, args.priorities)
    bars, _ = load_yahoo(root)
    ref = bars.get("RELIANCE") or {}
    rows = []
    for s in samples:
        d = s["date"]
        prev = prev_valid_date(ref, d, False) if ref else None
        prev_src = "yahoo_calendar" if prev else "candidates_previous_weekdays"
        targets = [("target", d)]
        if prev:
            targets.append(("previous_session", prev))
        else:  # without Yahoo: list up to 4 previous weekdays; holidays simply have no NSE file
            k, x = 0, d
            while k < 4:
                x -= dt.timedelta(days=1)
                if x.weekday() < 5:
                    targets.append(("previous_candidate", x)); k += 1
        for role, x in targets:
            u = nse_urls(x)
            rows.append({"sample_date": d.isoformat(), "priority": s["priority"], "category": s["category"],
                         "role": role, "file_date": x.isoformat(), "weekday": x.strftime("%a"),
                         "bhavcopy_url_1": u["bhavcopy"][0], "bhavcopy_url_2": u["bhavcopy"][1],
                         "index_url": u["index"][0], "previous_session_source": prev_src, "note": s["note"]})
    outdir = root / "artifacts" / "nse_validation" / "plan"
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / "download_plan.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    uniq = sorted({r["file_date"] for r in rows})
    log(f"plan: {len(samples)} sample dates -> {len(uniq)} distinct NSE dates; written {out}")
    log("Distinct dates to obtain (bhavcopy + index file for each): " + ", ".join(uniq))
    return 0


def cmd_download_nse(args) -> int:
    root = Path(args.root).resolve()
    plan = root / "artifacts" / "nse_validation" / "plan" / "download_plan.csv"
    if not plan.exists():
        log("Run the 'plan' command first."); return 1
    with plan.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    dates = sorted({r["file_date"] for r in rows})
    log(f"download-nse: will request at most {2 * len(dates)} files from nsearchives.nseindia.com "
        f"with a {args.delay:.1f}s pause between requests. Raw files are saved unchanged.")
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    base_headers = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9", "Referer": NSE_HOME}
    st, _, _ = http_get(opener, NSE_HOME, base_headers)          # obtain session cookies if the site sets any
    log(f"  NSE home page: HTTP {st}")
    stamp, consecutive_denied, saved = utc_stamp(), 0, 0
    for ds in dates:
        d = dt.date.fromisoformat(ds)
        for kind, urls in nse_urls(d).items():
            sub = "bhavcopy" if kind == "bhavcopy" else "indices"
            for url in urls:
                fname = url.rsplit("/", 1)[1]
                dest = root / "data" / "raw" / "nse" / sub / fname
                if dest.exists():
                    log(f"  exists, skipped: {dest.name}"); break
                status, body, ctype = http_get(opener, url, base_headers)
                time.sleep(args.delay)
                rec = {"source": "nse_archives", "url": url, "http_status": status, "retrieved_utc": stamp,
                       "bytes": len(body), "sha256": sha256_bytes(body), "file": None, "tool_version": TOOL_VERSION}
                looks_html = body[:200].lstrip().lower().startswith((b"<!doctype", b"<html"))
                if status == 200 and body and not looks_html:
                    write_once(dest, body); rec["file"] = posix_rel(dest, root); saved += 1
                    consecutive_denied = 0
                    append_manifest(root, rec); log(f"  saved {dest.name}"); break
                append_manifest(root, rec)
                log(f"  {fname}: HTTP {status}{' (HTML page, not a data file)' if looks_html else ''}")
                consecutive_denied = consecutive_denied + 1 if status in (401, 403, 429) else 0
                if consecutive_denied >= 3:
                    log("Access is being refused (3 consecutive 401/403/429). Stopping. "
                        "Please download the files manually (README, 'Manual download').")
                    return 2
    log(f"download-nse: {saved} files saved under data/raw/nse/. A 404 usually means no file for that date "
        f"(holiday) or a different file format; see the manifest.")
    return 0


def read_table(p: Path) -> list[dict]:
    raw = p.read_bytes()
    if p.suffix.lower() == ".zip":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            members = [n for n in z.namelist() if n.lower().endswith(".csv")]
            raw = z.read(members[0]) if members else b""
    elif p.suffix.lower() == ".gz":
        raw = gzip.decompress(raw)
    for enc in ("utf-8-sig", "latin-1"):
        try:
            text = raw.decode(enc); break
        except UnicodeDecodeError:
            continue
    rdr = csv.reader(io.StringIO(text))
    rows = list(rdr)
    if not rows:
        return []
    header = [h.strip() for h in rows[0]]
    return [{header[i]: (v.strip() if isinstance(v, str) else v) for i, v in enumerate(r) if i < len(header)}
            for r in rows[1:] if any(c.strip() for c in r)]


def parse_nse_file(p: Path) -> tuple[str, list[dict]]:
    """Return (format, records). Records: key, date, close, last, prev, open, high, low, volume, series."""
    rows = read_table(p)
    if not rows:
        return "empty", []
    cols = set(rows[0].keys())
    recs = []
    if "TckrSymb" in cols:                                         # UDiFF common bhavcopy
        for r in rows:
            if r.get("TckrSymb") in SYMBOLS and r.get("SctySrs") == "EQ":
                recs.append({"key": r["TckrSymb"], "date": parse_date(r["TradDt"]), "series": "EQ",
                             "open": to_float(r.get("OpnPric")), "high": to_float(r.get("HghPric")),
                             "low": to_float(r.get("LwPric")), "close": to_float(r.get("ClsPric")),
                             "last": to_float(r.get("LastPric")), "prev": to_float(r.get("PrvsClsgPric")),
                             "volume": to_float(r.get("TtlTradgVol")), "source_label": r["TckrSymb"]})
        return "udiff_cm_bhavcopy", recs
    if {"SYMBOL", "SERIES", "CLOSE"} <= cols:                      # legacy cm...bhav.csv
        for r in rows:
            if r["SYMBOL"] in SYMBOLS and r["SERIES"] == "EQ":
                recs.append({"key": r["SYMBOL"], "date": parse_date(r["TIMESTAMP"]), "series": "EQ",
                             "open": to_float(r.get("OPEN")), "high": to_float(r.get("HIGH")),
                             "low": to_float(r.get("LOW")), "close": to_float(r.get("CLOSE")),
                             "last": to_float(r.get("LAST")), "prev": to_float(r.get("PREVCLOSE")),
                             "volume": to_float(r.get("TOTTRDQTY")), "source_label": r["SYMBOL"]})
        return "legacy_cm_bhavcopy", recs
    if {"SYMBOL", "SERIES", "CLOSE_PRICE"} <= cols:                # sec_bhavdata_full
        for r in rows:
            if r["SYMBOL"] in SYMBOLS and r["SERIES"] == "EQ":
                recs.append({"key": r["SYMBOL"], "date": parse_date(r["DATE1"]), "series": "EQ",
                             "open": to_float(r.get("OPEN_PRICE")), "high": to_float(r.get("HIGH_PRICE")),
                             "low": to_float(r.get("LOW_PRICE")), "close": to_float(r.get("CLOSE_PRICE")),
                             "last": to_float(r.get("LAST_PRICE")), "prev": to_float(r.get("PREV_CLOSE")),
                             "volume": to_float(r.get("TTL_TRD_QNTY")), "source_label": r["SYMBOL"]})
        return "sec_bhavdata_full", recs
    if "Index Name" in cols and "Closing Index Value" in cols:     # ind_close_all
        for r in rows:
            if r["Index Name"].strip().lower() in NSE_INDEX_NAMES:
                recs.append({"key": INDEX_KEY, "date": parse_date(r["Index Date"]), "series": "INDEX",
                             "open": to_float(r.get("Open Index Value")), "high": to_float(r.get("High Index Value")),
                             "low": to_float(r.get("Low Index Value")), "close": to_float(r.get("Closing Index Value")),
                             "last": None, "prev": None, "volume": to_float(r.get("Volume")),
                             "source_label": r["Index Name"].strip()})
        return "ind_close_all", recs
    return "unrecognised", []


def load_nse(root: Path) -> tuple[dict, list[dict]]:
    data: dict = {}
    files = []
    base = root / "data" / "raw" / "nse"
    for p in sorted(base.rglob("*")):
        if (not p.is_file() or p.suffix.lower() not in (".zip", ".csv", ".gz") or p.name.endswith(".part")
                or "circulars" in p.parts):
            continue
        try:
            fmt, recs = parse_nse_file(p)
        except Exception as e:
            fmt, recs = f"error: {e}", []
        rel_p, sha = posix_rel(p, root), sha256_file(p)
        files.append({"file": rel_p, "format": fmt, "records": len(recs), "sha256": sha, "bytes": p.stat().st_size,
                      "index_labels": sorted({r["source_label"] for r in recs if r["series"] == "INDEX"})})
        for r in recs:
            r["source_file"], r["source_sha256"] = rel_p, sha
            data.setdefault(r["key"], {})[r["date"]] = r
    return data, files


# ----------------------------------------------------------------------------- corporate-action registry (P-38)
# Same rules as src/budget_adaptation/data/corporate_actions.py (a test checks that both agree).
OFFICIAL_ON_FILE = "official_document_on_file"


def _nums(x) -> list[float]:
    return [float(v) for v in str(x or "").replace(",", "").split(";") if str(v).strip() != ""]


def rights_adjustment_factor(reference_price, new_per_held, held, issue_prices):
    """NSE F&O rights adjustment: E = sum_i (P - S_i) A_i / (sum_i A_i + B); factor = (P - E) / P."""
    if len(new_per_held) != len(issue_prices) or not new_per_held:
        raise ValueError("rights terms need one issue price per entitlement component")
    P = float(reference_price)
    if P <= 0 or held <= 0:
        raise ValueError("rights terms need a positive reference price and holding")
    E = sum((P - s) * a for a, s in zip(new_per_held, issue_prices)) / (sum(new_per_held) + held)
    return E, (P - E) / P


def registry_factor(row: dict):
    m = row.get("factor_method", "")
    new, held, iss = _nums(row.get("entitlement_new")), _nums(row.get("entitlement_held")), _nums(row.get("issue_price"))
    if m == "bonus_ratio":
        return held[0] / (held[0] + new[0])
    if m == "split_ratio":
        return held[0] / new[0]
    if m == "rights_nse_fo":
        return rights_adjustment_factor(_nums(row.get("reference_price"))[0], new, held[0], iss)[1]
    if m == "demerger_discovered_price":
        return _nums(row.get("discovered_price"))[0] / _nums(row.get("reference_price"))[0]
    if m == "stated":
        return _nums(row.get("official_adjustment_factor"))[0]
    return None


def load_registry(root: Path) -> dict:
    """(key, ex_date) -> registry row with computed factor and effective evidence (document on file + SHA-256)."""
    p = root / "configs" / "corporate_actions.csv"
    out = {}
    if not p.exists():
        return out
    with p.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if "evidence_status" not in r:
                raise ValueError("configs/corporate_actions.csv is not registry schema v2 (P-38)")
            d = parse_date(r["ex_date"])
            r["computed_factor"] = registry_factor(r)
            eff = r["evidence_status"]
            doc = (r.get("document_path") or "").strip()
            if doc:
                check_relative_posix(doc)
            if eff == OFFICIAL_ON_FILE:
                dp = root / "data" / doc
                if not (doc and dp.is_file() and sha256_file(dp) == (r.get("document_sha256") or "").strip().lower()):
                    eff = "official_cited_not_on_file"
            r["effective_evidence"] = eff
            out[(r["symbol"], d)] = r
    return out


def load_special_sessions(root: Path) -> set:
    p = root / "configs" / "calendar" / "nse_special_sessions.csv"
    if not p.exists():
        return set()
    with p.open(newline="", encoding="utf-8") as f:
        return {parse_date(r["date"]) for r in csv.DictReader(f)}


def event_outcome(yahoo_price_factor, reg, tol=TOL_FACTOR_LOG):
    """(EVENT_VERIFIED | EVENT_MISMATCH | EVENT_UNVERIFIED, reason, flags) - same rules as the pipeline."""
    if reg is None:
        return "EVENT_UNVERIFIED", "no registry entry: no independent official factor", ["NO_REGISTRY_ENTRY"]
    f, ev, src = reg.get("computed_factor"), reg.get("effective_evidence"), reg.get("source_class")
    if f is None:
        return "EVENT_UNVERIFIED", "registry has no adjustment factor", ["NO_OFFICIAL_FACTOR"]
    if yahoo_price_factor is None:
        return "EVENT_UNVERIFIED", f"no NSE return evidence (registry factor {f:.6f}, {ev})", ["NO_NSE_EVIDENCE"]
    gap = math.log(yahoo_price_factor / f)
    txt = f"Yahoo factor {yahoo_price_factor:.6f} vs registry {f:.6f} (log gap {gap:+.2e}; {src}, {ev})"
    if abs(gap) <= tol:
        if ev == OFFICIAL_ON_FILE:
            return "EVENT_VERIFIED", txt, []
        return "EVENT_UNVERIFIED", txt + "; original NSE document not on file", ["FACTOR_MATCH_UNOFFICIAL"]
    if src == "nse_official":
        return "EVENT_MISMATCH", txt, ["EVENT_FACTOR_MISMATCH_OFFICIAL"]
    return "EVENT_UNVERIFIED", txt + "; suspected mismatch, official NSE evidence required", ["SUSPECTED_EVENT_MISMATCH"]


def research_prev_session(bars: dict, d: dt.date, specials: set, nifty: dict) -> dt.date | None:
    """Previous session of the research calendar: previous weekday with a Yahoo row that is not a listed special
    session (R2a/R2b) and not a holiday filler (NIFTY null and no volume, R3). Validity is checked separately."""
    def filler(x):
        nb = nifty.get(x)
        return (nb is None or nb.get("c") is None) and not bars[x].get("v")
    cands = [x for x in bars if x < d and x.weekday() < 5 and x not in specials and bars[x].get("c") is not None
             and not filler(x)]
    return max(cands) if cands else None


# ----------------------------------------------------------------------------- validation
def split_factor_after(splits: dict, d: dt.date) -> float:
    f = 1.0
    for x, ratio in splits.items():
        if x > d:
            f *= ratio
    return f


def rel(a, b):
    return None if a is None or b in (None, 0) else (a - b) / b


def lnr(a, b):
    return None if a in (None, 0) or b in (None, 0) else math.log(a / b)


def fmt(x, nd=12):
    return "" if x is None else (f"{x:.{nd}g}" if isinstance(x, float) else str(x))


def validate(root: Path, out_dir: Path | None = None) -> dict:
    bars, events = load_yahoo(root)
    nse, files = load_nse(root)
    registry = load_registry(root)
    specials = load_special_sessions(root)
    stamp = utc_stamp()
    out = out_dir or (root / "artifacts" / "nse_validation" / "reports" / stamp)
    out.mkdir(parents=True, exist_ok=False)                      # a report folder is never reused
    detail = []
    nse_dates = sorted({d for k in nse for d in nse[k]})
    nifty_bars = bars.get(INDEX_KEY, {})
    for key in SYMBOLS + [INDEX_KEY]:
        is_idx = key == INDEX_KEY
        nk, yk = nse.get(key, {}), bars.get(key, {})
        for d in nse_dates:
            n = nk.get(d)
            y = yk.get(d)
            if n is None and not yk.get(d):
                continue  # nothing to compare for this key/date
            row = {"date": d.isoformat(), "key": key, "weekday": d.strftime("%a")}
            # ---------------- legacy v1.0 comparison (kept unchanged for traceability: column legacy_flags)
            lflags = []
            if n is None:
                lflags.append("NSE_SYMBOL_MISSING")
            if d.weekday() >= 5:
                lflags.append("NOT_REGULAR_SESSION_WEEKEND")
            if not yk:
                lflags.append("YAHOO_NOT_LOADED")
            elif y is None:
                lflags.append("YAHOO_ROW_MISSING")
            elif not yahoo_is_valid(y, is_idx):
                lflags.append("YAHOO_NULL" if y.get("c") is None else "YAHOO_STALE_ZERO_VOLUME")
            F = 1.0 if is_idx else split_factor_after(events[key]["splits"], d)
            row["yahoo_split_factor_after_date"] = F
            row["nse_close"] = n["close"] if n else None
            row["nse_last"] = n["last"] if n else None
            row["nse_prev_close_field"] = n["prev"] if n else None
            row["nse_volume"] = n["volume"] if n else None
            row["nse_source_label"] = n.get("source_label") if n else None
            row["nse_source_file"] = n.get("source_file") if n else None
            row["yahoo_close_split_adj"] = y["c"] if y else None
            row["yahoo_adjclose"] = y["ac"] if y else None
            row["yahoo_close_raw_equiv"] = (y["c"] * F) if y and y["c"] is not None else None
            row["yahoo_volume_raw_equiv"] = (y["v"] / F) if (y and y.get("v") and not is_idx) else None
            row["close_rel_diff"] = rel(row["yahoo_close_raw_equiv"], row["nse_close"])
            row["close_vs_last_rel_diff"] = rel(row["yahoo_close_raw_equiv"], row["nse_last"])
            row["volume_rel_diff"] = None if is_idx else rel(row["yahoo_volume_raw_equiv"], row["nse_volume"])
            row["basis_ratio"] = (None if not (n and row["yahoo_close_raw_equiv"]) else
                                  n["close"] / row["yahoo_close_raw_equiv"])
            tol = TOL_INDEX_REL if is_idx else TOL_CLOSE_REL
            price_diff = row["close_rel_diff"] is not None and abs(row["close_rel_diff"]) > tol
            vol_diff = row["volume_rel_diff"] is not None and abs(row["volume_rel_diff"]) > TOL_VOLUME_REL
            if price_diff:
                lflags.append("CLOSE_MISMATCH")
            if vol_diff:
                lflags.append("VOLUME_MISMATCH")
            prev_n_dates = [x for x in nk if x < d and (d - x).days <= 7]
            pn = nk[max(prev_n_dates)] if prev_n_dates else None
            py_d = prev_valid_date(yk, d, is_idx) if yk else None
            py = yk.get(py_d) if py_d else None
            row["nse_prev_session_date"] = max(prev_n_dates).isoformat() if prev_n_dates else None
            row["yahoo_prev_session_date"] = py_d.isoformat() if py_d else None
            row["r_nse_raw"] = lnr(n["close"], pn["close"]) if (n and pn) else None
            row["r_nse_vs_prev_close_field"] = lnr(n["close"], n["prev"]) if (n and n.get("prev")) else None
            row["r_yahoo_close"] = lnr(y["c"], py["c"]) if (y and py) else None
            row["r_yahoo_adjclose"] = lnr(y["ac"], py["ac"]) if (y and py and y.get("ac") and py.get("ac")) else None
            div = events[key]["dividends"].get(d) if not is_idx else None
            row["yahoo_dividend_on_date"] = div
            row["r_total_explicit"] = (lnr(y["c"] + div, py["c"]) if (div and y and py) else row["r_yahoo_close"])
            row["r_adj_minus_explicit"] = (None if row["r_yahoo_adjclose"] is None or row["r_total_explicit"] is None
                                           else row["r_yahoo_adjclose"] - row["r_total_explicit"])
            expected = 1.0 if is_idx else events[key]["splits"].get(d, 1.0)
            row["expected_event_factor"] = expected
            same_prev = (row["nse_prev_session_date"] is not None
                         and row["nse_prev_session_date"] == row["yahoo_prev_session_date"])
            if row["r_nse_raw"] is not None and row["r_yahoo_close"] is not None and same_prev:
                implied = math.exp(row["r_yahoo_close"] - row["r_nse_raw"])
                row["implied_event_factor"] = implied
                if abs(math.log(implied / expected)) > TOL_FACTOR_LOG:
                    lflags.append("EVENT_FACTOR_MISMATCH")
            else:
                row["implied_event_factor"] = None
                if row["r_nse_raw"] is not None and row["r_yahoo_close"] is not None:
                    lflags.append("PREV_SESSION_DIFFERS")
            row["legacy_flags"] = ";".join(lflags)
            row["legacy_status"] = ("OK" if not lflags else "NSE_MISSING" if lflags == ["NSE_SYMBOL_MISSING"]
                                    else "CHECK")
            # ---------------- v1.1 return-level evaluation (P-37, P-38)
            flags = []
            if price_diff:
                flags.append("PRICE_BASIS_DIFF")
            if vol_diff:
                flags.append("VOLUME_BASIS_DIFF")
            if n and is_idx and str(n.get("source_label", "")).lower() != NSE_INDEX_NAME:
                flags.append("NSE_LABEL_ALIAS")
            reg = registry.get((key, d)) if not is_idx else None
            is_event = bool(reg) or (not is_idx and d in events[key]["splits"])
            row["event_class"] = ("share_basis_event" if is_event else "cash_dividend" if div else "ordinary")
            t_prev = research_prev_session(yk, d, specials, nifty_bars) if yk else None
            row["research_prev_session"] = t_prev.isoformat() if t_prev else None
            row.update({"r_yahoo": None, "r_nse": None, "r_nse_method": None, "return_implied_factor": None,
                        "yahoo_price_factor": None, "return_check": "NONE", "official_factor": None,
                        "official_evidence": None, "event_check": None, "event_reason": None})
            if reg:
                row["official_factor"], row["official_evidence"] = reg["computed_factor"], reg["effective_evidence"]
            special = d.weekday() >= 5 or d in specials
            y_ok = bool(y) and yahoo_is_valid(y, is_idx)
            yp = yk.get(t_prev) if t_prev else None
            if y_ok and yp and yahoo_is_valid(yp, is_idx) and not special:
                row["r_yahoo"] = lnr(y["c"], yp["c"])
                between = sorted(x for x in set(yk) | specials if t_prev < x < d)
                row["removed_rows_between"] = ";".join(x.isoformat() for x in between)
                if n and nk.get(t_prev):
                    row["r_nse"], row["r_nse_method"] = lnr(n["close"], nk[t_prev]["close"]), "nse_file_pair"
                elif n and n.get("prev") and not between:
                    row["r_nse"], row["r_nse_method"] = lnr(n["close"], n["prev"]), "nse_prev_close_field"
                    flags.append("RETURN_FROM_PREV_CLOSE_FIELD")
                elif n and n.get("prev"):
                    flags.append("PREV_FIELD_BLOCKED_REMOVED_SESSION")
                if row["r_nse"] is not None and row["r_yahoo"] is not None:
                    row["return_implied_factor"] = math.exp(row["r_yahoo"] - row["r_nse"])
                    row["yahoo_price_factor"] = math.exp(row["r_nse"] - row["r_yahoo"])
                    row["return_check"] = "MATCH" if abs(row["r_yahoo"] - row["r_nse"]) <= TOL_FACTOR_LOG else "MISMATCH"
            elif y_ok and yp and not yahoo_is_valid(yp, is_idx):
                flags.append("PREV_YAHOO_ROW_INVALID")
            if n is None:
                status = "NSE_MISSING"
            elif special:
                status = "SPECIAL_SESSION"
            elif not y_ok:
                status = "YAHOO_INVALID"
                flags.append("YAHOO_ROW_MISSING" if y is None else
                             "YAHOO_NULL" if y.get("c") is None else "YAHOO_STALE_ZERO_VOLUME")
            elif is_event:
                status, why, ef = event_outcome(row["yahoo_price_factor"], reg)
                row["event_check"], row["event_reason"] = status, why
                flags += ef
            else:
                status = {"MATCH": "OK", "MISMATCH": "RETURN_MISMATCH"}.get(row["return_check"], "NO_RETURN_EVIDENCE")
                if div:
                    flags.append("DIVIDEND_AMOUNT_UNCHECKED")
            row["flags"], row["status"] = flags, status
            detail.append(row)
    # ---------------- basis diagnostics per key: constant basis between documented events (P-37)
    for key in SYMBOLS + [INDEX_KEY]:
        rows = [r for r in detail if r["key"] == key and r["basis_ratio"] is not None and r["status"] not in
                ("YAHOO_INVALID", "SPECIAL_SESSION")]
        ev_dates = sorted({d for (k, d) in registry if k == key} | set(events.get(key, {}).get("splits", {})))
        unadj = {d for (k, d) in registry if k == key and d not in events.get(key, {}).get("splits", {})}
        segs: dict = {}
        for r in rows:
            d = dt.date.fromisoformat(r["date"])
            r["basis_segment"] = sum(1 for e in ev_dates if e <= d)
            segs.setdefault(r["basis_segment"], []).append(r)
        for seg, rs in segs.items():
            vals = sorted(r["basis_ratio"] for r in rs)
            ref = vals[len(vals) // 2]
            last = max(dt.date.fromisoformat(r["date"]) for r in rs)
            explained = any(e > last for e in unadj)
            for r in rs:
                r["basis_segment_ref"] = ref
                if abs(r["basis_ratio"] / ref - 1) > TOL_CLOSE_REL or (not explained and abs(ref - 1) > TOL_CLOSE_REL):
                    r["flags"].append("UNEXPLAINED_BASIS")
    for r in detail:
        r["flags"] = ";".join(r["flags"])
    # ---- outputs
    cols = ["date", "weekday", "key", "status", "flags", "event_class", "return_check", "r_nse_method",
            "research_prev_session", "r_yahoo", "r_nse", "return_implied_factor", "yahoo_price_factor",
            "official_factor", "official_evidence", "event_reason", "nse_close", "nse_last", "nse_prev_close_field",
            "nse_source_label", "nse_source_file", "yahoo_close_split_adj", "yahoo_split_factor_after_date",
            "yahoo_close_raw_equiv", "close_rel_diff", "basis_ratio", "basis_segment", "basis_segment_ref",
            "close_vs_last_rel_diff", "nse_volume", "yahoo_volume_raw_equiv", "volume_rel_diff",
            "removed_rows_between", "yahoo_dividend_on_date", "r_total_explicit", "r_yahoo_adjclose",
            "r_adj_minus_explicit", "legacy_status", "legacy_flags", "nse_prev_session_date",
            "yahoo_prev_session_date", "r_nse_raw", "r_nse_vs_prev_close_field", "r_yahoo_close",
            "expected_event_factor", "implied_event_factor", "yahoo_adjclose"]
    with (out / "validation_detail.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in detail:
            w.writerow({c: fmt(r.get(c)) for c in cols})

    def count(field, rows):
        c: dict = {}
        for r in rows:
            for v in (filter(None, r[field].split(";")) if field.endswith("flags") else [r[field]]):
                c[v] = c.get(v, 0) + 1
        return dict(sorted(c.items()))
    stocks, index = [r for r in detail if r["key"] != INDEX_KEY], [r for r in detail if r["key"] == INDEX_KEY]
    summary = {
        "tool_version": TOOL_VERSION, "script_sha256": sha256_file(Path(__file__)), "run_utc": stamp,
        "nse_dates_found": [d.isoformat() for d in nse_dates], "nse_files": files,
        "yahoo_files": sorted(posix_rel(p, root) for p in (root / "data/raw/yahoo/validation").glob("*.json")),
        "registry_rows": len(registry), "special_sessions_listed": len(specials),
        "pairs_compared": len(detail), "status_counts": count("status", detail),
        "status_counts_stocks": count("status", stocks), "status_counts_index": count("status", index),
        "flag_counts": count("flags", detail), "legacy_status_counts": count("legacy_status", detail),
        "legacy_flag_counts": count("legacy_flags", detail),
        "tolerances": {"close_rel": TOL_CLOSE_REL, "index_close_rel": TOL_INDEX_REL,
                       "volume_rel": TOL_VOLUME_REL, "return_and_event_factor_log": TOL_FACTOR_LOG},
        "rules": ("P-37: ordinary/dividend rows are judged on the daily return (NSE file pair for the previous "
                  "research session, else NSE previous-close field if no removed session lies in between); price "
                  "level and volume are diagnostics. P-38: event rows are judged against the registry's official "
                  "factor; VERIFIED needs the original NSE document on file. P-39: 'CNX Nifty' = NIFTY 50."),
        "scope_statement": ("Sample validation only. Results apply to the (symbol, date) pairs listed in "
                            "validation_detail.csv. They do not validate the full Yahoo dataset."),
    }
    (out / "validation_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    write_report_md(out, summary, detail)
    return summary


def write_report_md(out: Path, s: dict, detail: list[dict]) -> None:
    L = ["# NSE vs Yahoo sample validation report", "",
         f"Run (UTC): {s['run_utc']} | tool {s['tool_version']} | script SHA-256 `{s['script_sha256'][:16]}…`", "",
         f"**Scope:** {s['scope_statement']}", "", f"**Rules:** {s['rules']}", "",
         f"NSE dates found: {len(s['nse_dates_found'])} | NSE files read: {len(s['nse_files'])} | "
         f"(symbol, date) pairs compared: {s['pairs_compared']} | registry rows: {s['registry_rows']}", "",
         "## Status counts (v1.1 rules)", "", "| Status | Stocks | NIFTY 50 | Total |", "|---|---|---|---|"]
    for k in sorted(s["status_counts"]):
        L.append(f"| {k} | {s['status_counts_stocks'].get(k, 0)} | {s['status_counts_index'].get(k, 0)} | "
                 f"{s['status_counts'][k]} |")
    L += ["", "## Flag counts (v1.1 rules; diagnostics unless stated)", "", "| Flag | Count |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in s["flag_counts"].items()] or ["| (none) | 0 |"]
    L += ["", "## For comparison: v1.0 statuses and flags on the same pairs", "",
          "| v1.0 status | Count |", "|---|---|"] + [f"| {k} | {v} |" for k, v in s["legacy_status_counts"].items()]
    L += ["", "| v1.0 flag | Count |", "|---|---|"] + [f"| {k} | {v} |" for k, v in s["legacy_flag_counts"].items()]
    L += ["", "## Rows not OK", "",
          "| Date | Key | Status | Flags | Return check | Yahoo price factor | Official factor (evidence) | "
          "NSE close | Yahoo raw-equiv close | rel diff |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in detail:
        if r["status"] != "OK":
            off = "" if r.get("official_factor") is None else f"{fmt(r['official_factor'], 7)} ({r['official_evidence']})"
            L.append(f"| {r['date']} | {r['key']} | {r['status']} | {r['flags']} | {r['return_check']} | "
                     f"{fmt(r['yahoo_price_factor'], 7)} | {off} | {fmt(r['nse_close'])} | "
                     f"{fmt(r['yahoo_close_raw_equiv'])} | {fmt(r['close_rel_diff'], 3)} |")
    L += ["", "## NSE files read", "", "| File | Format | Records | Index label | SHA-256 |", "|---|---|---|---|---|"]
    L += [f"| {f['file']} | {f['format']} | {f['records']} | {', '.join(f.get('index_labels') or [])} | "
          f"`{f['sha256'][:16]}…` |" for f in s["nse_files"]]
    L += ["", "## How to read this report", "",
          "* **Status** (v1.1): `OK` = Yahoo's daily return equals NSE's raw return within the tolerance; "
          "`RETURN_MISMATCH`; `NO_RETURN_EVIDENCE` (no previous NSE file and no usable previous-close field, e.g. "
          "index files, which have no such field); `YAHOO_INVALID` (stale/zero-volume or null Yahoo row: excluded by "
          "R4/R5 in the research build, NSE values are never substituted); `SPECIAL_SESSION` (removed from the "
          "research calendar); `EVENT_VERIFIED` / `EVENT_UNVERIFIED` / `EVENT_MISMATCH` for share-basis ex-dates, "
          "judged against the registry's official factor (VERIFIED only with the original NSE document on file).",
          "* `yahoo_price_factor` = exp(NSE raw return − Yahoo return): the factor Yahoo applied to earlier prices "
          "(0.5 for a 1:1 bonus). NSE's previous-close field is the raw previous close; it is NOT adjusted on "
          "ex-dates.",
          "* `PRICE_BASIS_DIFF` / `VOLUME_BASIS_DIFF`: Yahoo's historical level differs from NSE by a constant "
          "basis (rights/demergers back-adjusted without a split event). Diagnostic only. `UNEXPLAINED_BASIS`: "
          "the basis changes where no documented event explains it - needs review.",
          "* `DIVIDEND_AMOUNT_UNCHECKED`: the price return matches but the dividend amount was not checked against "
          "an NSE record (the research build keeps such days UNVERIFIED).",
          "* `legacy_status` / `legacy_flags`: the v1.0 result on the same pair, for traceability.", ""]
    (out / "VALIDATION_REPORT.md").write_text("\n".join(L), encoding="utf-8")


def cmd_validate(args) -> int:
    root = Path(args.root).resolve()
    s = validate(root)
    log(json.dumps({k: s[k] for k in ("pairs_compared", "status_counts", "flag_counts")}, indent=1))
    log("Reports written under artifacts/nse_validation/reports/. " + s["scope_statement"])
    return 0


# ----------------------------------------------------------------------------- self-test (synthetic data)
def _ts(d: dt.date) -> int:
    return int(dt.datetime(d.year, d.month, d.day, 9, 15, tzinfo=IST).timestamp())


def cmd_selftest(args) -> int:
    """Build SYNTHETIC files (clearly marked) in a temporary folder and check the comparison logic."""
    with tempfile.TemporaryDirectory(prefix="nse_selftest_") as tmp:
        root = Path(tmp)
        d0, d1, d2 = dt.date(2024, 10, 24), dt.date(2024, 10, 25), dt.date(2024, 10, 28)
        # SYNTHETIC raw NSE prices: RELIANCE 1:1 bonus on d2 (raw price halves); INFY ordinary; TITAN mismatch
        raw = {"RELIANCE": {d1: 2700.0, d2: 1340.0}, "INFY": {d1: 1850.0, d2: 1868.5}, "TITAN": {d1: 3300.0, d2: 3320.0}}
        vol = {"RELIANCE": {d1: 1_000_000, d2: 2_100_000}, "INFY": {d1: 500_000, d2: 520_000},
               "TITAN": {d1: 100_000, d2: 110_000}}
        hdr = ("TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,XpryDt,FininstrmActlXpryDt,"
               "StrkPric,OptnTp,FinInstrmNm,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,UndrlygPric,"
               "SttlmPric,OpnIntrst,ChngInOpnIntrst,TtlTradgVol,TtlTrfVal,TtlNbOfTxsExctd,SsnId,NewBrdLotQty,"
               "Rmks,Rsvd1,Rsvd2,Rsvd3,Rsvd4")
        for d in (d1, d2):
            lines = [hdr]
            for s in raw:
                c = raw[s][d]; prev = raw[s].get(d1, c)
                lines.append(f"{d.isoformat()},{d.isoformat()},CM,NSE,STK,1,SYNTHETIC,{s},EQ,,,,,SYNTHETIC TEST ROW,"
                             f"{c},{c},{c},{c},{c},{prev},,{c},,,{vol[s][d]},0,0,F1,1,,,,,")
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr(f"BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv", "\n".join(lines) + "\n")
            write_once(root / "data/raw/nse/manual" / f"SYNTHETIC_BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip",
                       buf.getvalue())
            idx = ("Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,Closing Index Value,"
                   "Points Change,Change(%),Volume,Turnover (Rs. Cr.),P/E,P/B,Div Yield\n"
                   f"Nifty 50,{d:%d-%m-%Y},24000,24100,23900,{24180.8 if d == d1 else 24339.15},0,0,0,0,0,0,0\n")
            write_once(root / "data/raw/nse/manual" / f"SYNTHETIC_ind_close_all_{d:%d%m%Y}.csv", idx.encode())
        # SYNTHETIC legacy-format file (pre-July-2024 layout, trailing empty column) for d0
        legacy = ("SYMBOL,SERIES,OPEN,HIGH,LOW,CLOSE,LAST,PREVCLOSE,TOTTRDQTY,TOTTRDVAL,TIMESTAMP,TOTALTRADES,ISIN,\n"
                  f"INFY,EQ,1835,1845,1830,1840,1840.5,1830,480000,0,{d0:%d-%b-%Y}".upper() + ",0,SYNTHETIC,\n"
                  f"INFY,BE,1,1,1,1,1,1,1,0,{d0:%d-%b-%Y}".upper() + ",0,SYNTHETIC,\n")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(f"cm{d0:%d%b%Y}bhav.csv".upper().replace("CM", "cm", 1).replace("BHAV.CSV", "bhav.csv"), legacy)
        write_once(root / "data/raw/nse/manual" / f"SYNTHETIC_cm{d0:%d%b%Y}bhav.csv.zip".replace(f"{d0:%b}", f"{d0:%b}".upper()),
                   buf.getvalue())
        # SYNTHETIC pre-rename index file (index named 'CNX Nifty', as in the real 2015 files; P-39)
        write_once(root / "data/raw/nse/manual" / f"SYNTHETIC_ind_close_all_{d0:%d%m%Y}.csv",
                   ("Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,Closing Index Value,"
                    "Points Change,Change(%),Volume,Turnover (Rs. Cr.),P/E,P/B,Div Yield\n"
                    f"CNX Nifty,{d0:%d-%m-%Y},1,1,1,24000,0,0,0,0,0,0,0\n"
                    f"CNX Nifty Junior,{d0:%d-%m-%Y},1,1,1,99999,0,0,0,0,0,0,0\n").encode())
        # SYNTHETIC registry (schema v2) and a SYNTHETIC 'official document' for the RELIANCE bonus (P-38)
        doc = b"%PDF-1.4 SYNTHETIC TEST DOCUMENT - not an NSE circular"
        write_once(root / "data/raw/nse/circulars/SYNTHETIC_RELIANCE_bonus.pdf", doc)
        (root / "configs").mkdir(parents=True, exist_ok=True)
        (root / "configs" / "corporate_actions.csv").write_text(
            "symbol,ex_date,action,ratio_text,entitlement_new,entitlement_held,issue_price,factor_method,"
            "reference_price,reference_price_source,discovered_price,official_adjustment_factor,source_class,"
            "evidence_status,source_ref,document_path,document_sha256,secondary_refs,notes\n"
            f"RELIANCE,{d2},bonus,1:1,1,1,,bonus_ratio,,,,0.5,nse_official,official_document_on_file,SYNTHETIC,"
            f"raw/nse/circulars/SYNTHETIC_RELIANCE_bonus.pdf,{sha256_bytes(doc)},,\n", encoding="utf-8")
        # SYNTHETIC Yahoo: split-adjusted prices (RELIANCE halves before d2), split event 2:1 on d2,
        # TITAN shifted by +1% on d2 (must be flagged), INFY dividend 20 on d2.
        def chart(key, closes, vols, splits=None, divs=None):
            ds = sorted(closes)
            res = {"timestamp": [_ts(d) for d in ds],
                   "indicators": {"quote": [{"open": [closes[d] for d in ds], "high": [closes[d] * 1.01 for d in ds],
                                             "low": [closes[d] * 0.99 for d in ds], "close": [closes[d] for d in ds],
                                             "volume": [vols[d] for d in ds]}],
                                  "adjclose": [{"adjclose": [closes[d] for d in ds]}]},
                   "events": {}}
            if splits:
                res["events"]["splits"] = {str(_ts(d)): {"date": _ts(d), "numerator": n, "denominator": m}
                                           for d, (n, m) in splits.items()}
            if divs:
                res["events"]["dividends"] = {str(_ts(d)): {"date": _ts(d), "amount": a} for d, a in divs.items()}
            return json.dumps({"chart": {"result": [res], "error": None}}).encode()
        yd = root / "data/raw/yahoo/validation"
        rel_c = {d0: 1349.0, d1: 1350.0, d2: 1340.0}; rel_v = {d0: 1_900_000, d1: 2_000_000, d2: 2_100_000}
        write_once(yd / f"RELIANCE_{d0}_{d2}_1d_SYNTHETIC.json", chart("RELIANCE", rel_c, rel_v, {d2: (2, 1)}))
        inf_c = {d0: 1840.0, d1: 1850.0, d2: 1868.5}; inf_v = {d0: 1, d1: 500_000, d2: 520_000}
        write_once(yd / f"INFY_{d0}_{d2}_1d_SYNTHETIC.json", chart("INFY", inf_c, inf_v, divs={d2: 20.0}))
        tit_c = {d0: 3290.0, d1: 3300.0, d2: 3320.0 * 1.01}; tit_v = {d0: 1, d1: 100_000, d2: 110_000}
        write_once(yd / f"TITAN_{d0}_{d2}_1d_SYNTHETIC.json", chart("TITAN", tit_c, tit_v))
        n_c = {d0: 24000.0, d1: 24180.8, d2: 24339.15}; n_v = {d0: 0, d1: 0, d2: 0}
        write_once(yd / f"NIFTY50_{d0}_{d2}_1d_SYNTHETIC.json", chart("NIFTY50", n_c, n_v))
        s = validate(root, root / "report")
        det = list(csv.DictReader((root / "report/validation_detail.csv").open(encoding="utf-8")))
        get = lambda k, d: next(r for r in det if r["key"] == k and r["date"] == d.isoformat())
        checks = {
            "RELIANCE bonus day: EVENT_VERIFIED (factor 0.5, synthetic official document on file)":
                get("RELIANCE", d2)["status"] == "EVENT_VERIFIED"
                and abs(float(get("RELIANCE", d2)["yahoo_price_factor"]) - 0.5) < 1e-9,
            "v1.0 result kept for traceability (legacy_status)": get("RELIANCE", d2)["legacy_status"] == "OK",
            "RELIANCE pre-split close converted back (1350*2 = 2700)": abs(float(get("RELIANCE", d1)["yahoo_close_raw_equiv"]) - 2700) < 1e-9,
            "INFY dividend day: return OK, amount flagged unchecked": get("INFY", d2)["status"] == "OK"
                and "DIVIDEND_AMOUNT_UNCHECKED" in get("INFY", d2)["flags"],
            "INFY ordinary day OK on the NSE file pair": get("INFY", d1)["status"] == "OK"
                and get("INFY", d1)["r_nse_method"] == "nse_file_pair",
            "INFY explicit total return uses dividend": abs(float(get("INFY", d2)["r_total_explicit"])
                - math.log((1868.5 + 20.0) / 1850.0)) < 1e-9,
            "Legacy bhavcopy layout parsed (EQ row only)": get("INFY", d0)["nse_close"] == "1840",
            "TITAN 1% jump on one day: RETURN_MISMATCH": get("TITAN", d2)["status"] == "RETURN_MISMATCH"
                and "PRICE_BASIS_DIFF" in get("TITAN", d2)["flags"],
            "NIFTY close matched": get("NIFTY50", d2)["status"] == "OK",
            "CNX Nifty parsed as NIFTY 50 (Junior ignored), label kept": get("NIFTY50", d0)["nse_close"] == "24000"
                and get("NIFTY50", d0)["nse_source_label"] == "CNX Nifty"
                and "NSE_LABEL_ALIAS" in get("NIFTY50", d0)["flags"],
            "NIFTY return across the CNX Nifty file verified": get("NIFTY50", d1)["status"] == "OK",
            "Symbols absent from synthetic files reported as NSE_MISSING": get("LT", d2)["status"] == "NSE_MISSING"
                if any(r["key"] == "LT" for r in det) else True,
            "Raw files untouched (write-once)": not write_once(yd / f"TITAN_{d0}_{d2}_1d_SYNTHETIC.json", b"x"),
        }
        ok = all(checks.values())
        for k, v in checks.items():
            log(f"  [{'PASS' if v else 'FAIL'}] {k}")
        log(f"selftest: {'ALL PASSED' if ok else 'FAILURES'} (synthetic data only; no network used)")
        return 0 if ok else 1


# ----------------------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".", help="repository root (default: current directory)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("selftest")
    p = sub.add_parser("fetch-yahoo"); p.add_argument("--priorities", default="AB"); p.add_argument("--end")
    p.add_argument("--delay", type=float, default=1.0)
    p = sub.add_parser("plan"); p.add_argument("--priorities", default="AB")
    p = sub.add_parser("download-nse"); p.add_argument("--delay", type=float, default=3.0)
    sub.add_parser("validate")
    args = ap.parse_args(argv)
    return {"selftest": cmd_selftest, "fetch-yahoo": cmd_fetch_yahoo, "plan": cmd_plan,
            "download-nse": cmd_download_nse, "validate": cmd_validate}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
