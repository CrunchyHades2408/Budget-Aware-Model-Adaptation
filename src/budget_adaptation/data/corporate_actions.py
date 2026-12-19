"""Corporate-action records, session classification and the adjustment audit trail (A-20 steps 3-4).

Sources, kept distinguishable (never merged into one 'truth'):
* ``yahoo``     dividend and split events delivered with the price download;
* ``registry``  configs/corporate_actions.csv (curated; every row cites its source and verification status);
* ``nse_ca``    optional NSE corporate-action CSV exports supplied by the user (parser tolerant; format
                unverified until a real file is supplied).

Classification of a (symbol, regular session) pair:
* ``share_basis_event`` if any source records a split, bonus, rights issue, demerger or other capital change
  with that ex-date;
* else ``cash_dividend`` if Yahoo records a cash dividend with that ex-date;
* else ``ordinary``.
An event whose ex-date is not a regular session is mapped to the next regular session (flagged).
"""
from __future__ import annotations

import bisect
import datetime as dt
import glob
import io
import math
import re
from pathlib import Path

import pandas as pd

from ..utils.hashing import sha256_bytes
from ..utils.paths import check_relative_posix, posix_relpath
from .schema import CASH_DIVIDEND, ORDINARY, SHARE_BASIS_EVENT

SHARE_BASIS_ACTIONS = {"split", "bonus", "rights", "demerger", "consolidation", "capital_reduction", "other"}

# ------------------------------------------------------------------ registry (P-38)
REGISTRY_COLUMNS = ["symbol", "ex_date", "action", "ratio_text", "entitlement_new", "entitlement_held",
                    "issue_price", "factor_method", "reference_price", "reference_price_source", "discovered_price",
                    "official_adjustment_factor", "source_class", "evidence_status", "source_ref", "document_path",
                    "document_sha256", "secondary_refs", "notes"]
FACTOR_METHODS = {"bonus_ratio", "split_ratio", "rights_nse_fo", "demerger_discovered_price", "stated", "none"}
# source_class -> evidence statuses it may carry (P-38). Only nse_official can ever give VERIFIED, and only
# when the original document is on file with a matching SHA-256.
SOURCE_CLASSES = {
    "nse_official": {"official_document_on_file", "official_cited_not_on_file"},
    "secondary_press": {"secondary_only"},
    "secondary_broker": {"secondary_only"},
    "yahoo_event": {"self_referential_only"},
}
EVIDENCE_STATUSES = set().union(*SOURCE_CLASSES.values())


def _nums(x: str) -> list[float]:
    return [float(v) for v in str(x).replace(",", "").split(";") if str(v).strip() != ""]


def load_registry(path: Path) -> pd.DataFrame:
    """Read configs/corporate_actions.csv (schema v2, P-38) and check every row's provenance fields."""
    df = pd.read_csv(path, dtype=str).fillna("")
    missing = [c for c in REGISTRY_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"registry {path} lacks columns {missing} (schema v2, P-38)")
    df["ex_date"] = pd.to_datetime(df["ex_date"], errors="coerce").dt.date
    bad = df[df["ex_date"].isna()]
    if len(bad):
        raise ValueError(f"registry rows without a valid ex_date: {bad.to_dict('records')}")
    unknown = set(df["action"]) - SHARE_BASIS_ACTIONS - {"dividend"}
    if unknown:
        raise ValueError(f"unknown registry actions: {unknown}")
    errors = []
    for r in df.itertuples():
        key = f"{r.symbol} {r.ex_date}"
        if r.factor_method not in FACTOR_METHODS:
            errors.append(f"{key}: factor_method {r.factor_method!r} not in {sorted(FACTOR_METHODS)}")
        if r.source_class not in SOURCE_CLASSES:
            errors.append(f"{key}: source_class {r.source_class!r} not in {sorted(SOURCE_CLASSES)}")
        elif r.evidence_status not in SOURCE_CLASSES[r.source_class]:
            errors.append(f"{key}: evidence_status {r.evidence_status!r} not allowed for source_class {r.source_class}")
        if not r.source_ref.strip():
            errors.append(f"{key}: source_ref is empty")
        if r.document_path.strip():
            try:
                check_relative_posix(r.document_path)
            except ValueError as e:
                errors.append(f"{key}: document_path: {e}")
        if r.evidence_status == "official_document_on_file" and not (r.document_path.strip() and
                                                                      r.document_sha256.strip()):
            errors.append(f"{key}: official_document_on_file needs document_path and document_sha256")
        try:
            registry_factor(r._asdict())
        except ValueError as e:
            errors.append(f"{key}: {e}")
    if errors:
        raise ValueError("registry errors:\n  " + "\n  ".join(errors))
    return df


def rights_adjustment_factor(reference_price: float, new_per_held: list[float], held: float,
                             issue_prices: list[float]) -> tuple[float, float]:
    """NSE F&O rights adjustment: E = sum_i (P - S_i) A_i / (sum_i A_i + B); factor = (P - E) / P.

    P = closing price on the last cum-rights day, A_i = rights shares of component i per B shares held,
    S_i = issue price of component i (full issue price, also for partly paid shares). Returns (E, factor).
    """
    if len(new_per_held) != len(issue_prices) or not new_per_held:
        raise ValueError("rights terms need one issue price per entitlement component")
    P = float(reference_price)
    if P <= 0 or held <= 0:
        raise ValueError("rights terms need a positive reference price and holding")
    E = sum((P - s) * a for a, s in zip(new_per_held, issue_prices)) / (sum(new_per_held) + held)
    return E, (P - E) / P


def registry_factor(row: dict) -> float | None:
    """Price adjustment factor (multiplier for pre-event prices) implied by a registry row's terms.

    Raises ValueError when the terms are incomplete for the declared method."""
    m = row.get("factor_method", "")
    new, held, iss = _nums(row.get("entitlement_new", "")), _nums(row.get("entitlement_held", "")), \
        _nums(row.get("issue_price", ""))
    stated = _nums(row.get("official_adjustment_factor", ""))
    if m == "bonus_ratio":
        if len(new) != 1 or len(held) != 1:
            raise ValueError("bonus_ratio needs entitlement_new and entitlement_held")
        f = held[0] / (held[0] + new[0])
    elif m == "split_ratio":
        if len(new) != 1 or len(held) != 1:
            raise ValueError("split_ratio needs entitlement_new and entitlement_held")
        f = held[0] / new[0]
    elif m == "rights_nse_fo":
        ref = _nums(row.get("reference_price", ""))
        if len(held) != 1 or not ref:
            raise ValueError("rights_nse_fo needs entitlement_held and reference_price")
        f = rights_adjustment_factor(ref[0], new, held[0], iss)[1]
    elif m == "demerger_discovered_price":
        ref, disc = _nums(row.get("reference_price", "")), _nums(row.get("discovered_price", ""))
        if not ref or not disc:
            raise ValueError("demerger_discovered_price needs reference_price and discovered_price")
        f = disc[0] / ref[0]
    elif m == "stated":
        if not stated:
            raise ValueError("stated needs official_adjustment_factor")
        f = stated[0]
    else:
        return None
    return float(f)


def stated_factor_consistent(computed: float, stated_text: str) -> bool:
    """A stated factor is consistent if the computed factor rounds to it (half a unit of its last decimal)."""
    t = str(stated_text).strip()
    decimals = len(t.split(".")[1]) if "." in t else 0
    return abs(computed - float(t)) <= 0.5 * 10 ** (-decimals) + 1e-12


def registry_document_check(row: dict, data_dir: Path) -> dict:
    """Effective evidence status of a registry row: an official document counts only if it is on file and its
    SHA-256 matches the registry. A declared-but-missing document downgrades to official_cited_not_on_file."""
    from ..utils.hashing import sha256_file
    declared = row.get("evidence_status", "")
    out = {"declared_evidence": declared, "effective_evidence": declared, "document_found": False,
           "document_sha_ok": None, "document_note": ""}
    path = str(row.get("document_path", "")).strip()
    if path:
        p = Path(data_dir) / path
        out["document_found"] = p.is_file()
        if p.is_file():
            out["document_sha_ok"] = sha256_file(p) == str(row.get("document_sha256", "")).strip().lower()
            if not out["document_sha_ok"]:
                out["document_note"] = "document SHA-256 differs from the registry"
        else:
            out["document_note"] = f"document not found at {path}"
    if declared == "official_document_on_file" and not (out["document_found"] and out["document_sha_ok"]):
        out["effective_evidence"] = "official_cited_not_on_file"
    return out


def registry_checks(registry: pd.DataFrame, sessions: list, data_dir: Path,
                    nse_records: pd.DataFrame | None = None, tol_price_rel: float = 5e-4) -> pd.DataFrame:
    """One row per registry event: computed factor, stated factor, consistency, document status, mapped session,
    and (when the NSE file is on file) whether the registry reference price equals NSE's last cum close."""
    rows = []
    nse_close = {}
    if nse_records is not None and len(nse_records):
        nse_close = {(r.key, r.date): r.close for r in nse_records.itertuples()}
    for r in registry.itertuples():
        d = r._asdict()
        f = registry_factor(d)
        stated = _nums(d["official_adjustment_factor"])
        consistent = None if (f is None or not stated) else stated_factor_consistent(f, d["official_adjustment_factor"])
        sess = r.ex_date if r.ex_date in set(sessions) else _next_session(sessions, r.ex_date)
        prev = None
        if sess is not None and sess in sessions and sessions.index(sess) > 0:
            prev = sessions[sessions.index(sess) - 1]
        ref = _nums(d["reference_price"])
        ref_nse = nse_close.get((r.symbol, prev)) if prev is not None else None
        ref_ok = None if (not ref or ref_nse is None) else bool(abs(ref[0] / ref_nse - 1) <= tol_price_rel)
        rows.append({"symbol": r.symbol, "ex_date": r.ex_date, "session": sess, "action": r.action,
                     "factor_method": r.factor_method, "computed_factor": f,
                     "stated_factor": stated[0] if stated else None, "stated_vs_computed_ok": consistent,
                     "reference_price": ref[0] if ref else None, "nse_last_cum_close": ref_nse,
                     "reference_price_matches_nse": ref_ok, "source_class": r.source_class,
                     **registry_document_check(d, data_dir), "source_ref": r.source_ref})
    return pd.DataFrame(rows)


def event_outcome(yahoo_price_factor: float | None, reg: dict | None, tol_factor_log: float) -> tuple[str, str, list]:
    """Verdict for a share-basis event day (P-37/P-38): (CONFIRMS | CONTRADICTS | NONE, reason, flags).

    * CONFIRMS only if Yahoo's applied factor equals the official factor AND the original NSE document is on file;
    * CONTRADICTS only if the factors differ AND the official factor comes from an NSE source (on file or cited);
    * otherwise NONE (the event stays MISSING_UNVERIFIED_EVENT). Yahoo's own split ratio is never evidence.
    """
    if reg is None:
        return "NONE", "no registry entry: no independent official factor", ["NO_REGISTRY_ENTRY"]
    f, ev, src = reg.get("computed_factor"), reg.get("effective_evidence"), reg.get("source_class")
    if f is None or (isinstance(f, float) and math.isnan(f)):
        return "NONE", "registry has no adjustment factor", ["NO_OFFICIAL_FACTOR"]
    flags = []
    if reg.get("stated_vs_computed_ok") is False:
        flags.append("REGISTRY_FACTOR_INCONSISTENT")
    if reg.get("reference_price_matches_nse") is False:
        flags.append("REFERENCE_PRICE_DIFFERS_FROM_NSE")
    if flags:
        return "NONE", "registry terms inconsistent: " + ",".join(flags), flags
    if yahoo_price_factor is None or (isinstance(yahoo_price_factor, float) and math.isnan(yahoo_price_factor)):
        return "NONE", f"no NSE return evidence for the ex-date (registry factor {f:.6f}, {ev})", ["NO_NSE_EVIDENCE"]
    gap = math.log(yahoo_price_factor / f)
    match = abs(gap) <= tol_factor_log
    txt = f"Yahoo factor {yahoo_price_factor:.6f} vs registry {f:.6f} (log gap {gap:+.2e}; {src}, {ev})"
    if match and ev == "official_document_on_file":
        return "CONFIRMS", txt, []
    if match:
        return "NONE", txt + ": factors match but the original NSE document is not on file (P-38)", ["FACTOR_MATCH_UNOFFICIAL"]
    if src == "nse_official":
        return "CONTRADICTS", txt, ["EVENT_FACTOR_MISMATCH"]
    return "NONE", txt + ": suspected mismatch, official NSE evidence required (P-38)", ["SUSPECTED_EVENT_MISMATCH"]


# ------------------------------------------------------------------ NSE corporate-action exports (optional)
_DIV_RE = re.compile(r"(?:RS|RE|INR)\.?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:/-)?\s*(?:PER\s*SH|PER\s*EQ|PS)", re.I)


def classify_purpose(purpose: str) -> tuple[str, float | None]:
    p = purpose.upper()
    if "DEMERGER" in p:
        return "demerger", None
    if "RIGHTS" in p:
        return "rights", None
    if "BONUS" in p:
        return "bonus", None
    if "SPLIT" in p or "SUB-DIVISION" in p or "SUBDIVISION" in p:
        return "split", None
    if "CONSOLIDATION" in p:
        return "consolidation", None
    if "CAPITAL REDUCTION" in p or "REDUCTION OF CAPITAL" in p:
        return "capital_reduction", None
    if "DIVIDEND" in p or "DIV " in p:
        amounts = [float(x) for x in _DIV_RE.findall(p)]
        return "dividend", (sum(amounts) if amounts else None)
    return "non_price_event", None


def load_nse_corporate_actions(data_dir: Path, pattern: str, symbols: list[str]) -> tuple[pd.DataFrame, list[dict]]:
    """Parse user-supplied NSE corporate-action CSV exports. Columns matched case-insensitively:
    SYMBOL, PURPOSE (or SUBJECT), EX-DATE (or EX DATE / EXDATE)."""
    rows, files = [], []
    for p in sorted(glob.glob(str(Path(data_dir) / pattern), recursive=True)):
        raw = Path(p).read_bytes()
        rel = posix_relpath(p, data_dir)          # canonical relative '/' path, never absolute
        try:
            df = pd.read_csv(io.BytesIO(raw), dtype=str, encoding="utf-8-sig").fillna("")
        except Exception as e:  # noqa: BLE001 - record and continue
            files.append({"file": rel, "status": f"unreadable: {e}"})
            continue
        cols = {c.strip().upper().replace("_", " ").replace("-", " "): c for c in df.columns}
        sym_c = cols.get("SYMBOL")
        pur_c = cols.get("PURPOSE") or cols.get("SUBJECT")
        ex_c = cols.get("EX DATE") or cols.get("EXDATE")
        if not (sym_c and pur_c and ex_c):
            files.append({"file": rel, "status": f"unrecognised columns: {list(df.columns)}"})
            continue
        n = 0
        for _, r in df.iterrows():
            sym = r[sym_c].strip().upper()
            if sym not in symbols:
                continue
            ex = pd.to_datetime(r[ex_c].strip(), dayfirst=True, errors="coerce")
            if pd.isna(ex):
                continue
            action, amount = classify_purpose(r[pur_c])
            rows.append({"symbol": sym, "ex_date": ex.date(), "action": action, "dividend_amount": amount,
                         "purpose": r[pur_c].strip(), "file": rel})
            n += 1
        files.append({"file": rel, "status": "parsed", "records": n, "sha256": sha256_bytes(raw)})
    return pd.DataFrame(rows, columns=["symbol", "ex_date", "action", "dividend_amount", "purpose", "file"]), files


# ------------------------------------------------------------------ classification
def _next_session(sessions: list, d: dt.date) -> dt.date | None:
    i = bisect.bisect_left(sessions, d)
    return sessions[i] if i < len(sessions) else None


def build_event_table(series: dict, sessions: list, stocks: list[str], registry: pd.DataFrame,
                      nse_ca: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (events, session_classes).

    events: one row per source event (symbol, source, ex_date, session, action, value, mapped, note)
    session_classes: one row per (symbol, session) with a non-ordinary class or any event
    """
    if not sessions:
        raise ValueError("empty calendar")
    first, last = sessions[0], sessions[-1]
    ev = []

    def add(sym, source, ex_date, action, value, ref=""):
        if ex_date < first or ex_date > last:
            return
        sess = ex_date if ex_date in set_sessions else _next_session(sessions, ex_date)
        ev.append({"symbol": sym, "source": source, "ex_date": ex_date, "session": sess, "action": action,
                   "value": value, "mapped_to_next_session": sess != ex_date, "ref": ref})

    set_sessions = set(sessions)
    for s in stocks:
        p = series[s].parsed
        for r in p.dividends.itertuples():
            if pd.notna(r.amount) and r.amount != 0:
                add(s, "yahoo", r.date, "dividend", float(r.amount))
        for r in p.splits.itertuples():
            if pd.notna(r.ratio) and r.ratio not in (0, 1):
                add(s, "yahoo", r.date, "split_or_bonus", float(r.ratio))
    for r in registry.itertuples():
        if r.symbol in stocks:
            add(r.symbol, "registry", r.ex_date, r.action, registry_factor(r._asdict()),
                f"{r.ratio_text} | {r.source_class} | {r.evidence_status}")
    for r in nse_ca.itertuples():
        if r.symbol in stocks and r.action != "non_price_event":
            add(r.symbol, "nse_ca", r.ex_date, r.action, r.dividend_amount, r.purpose)
    events = pd.DataFrame(ev, columns=["symbol", "source", "ex_date", "session", "action", "value",
                                       "mapped_to_next_session", "ref"])
    rows = []
    for (sym, sess), g in events.groupby(["symbol", "session"]):
        share = g[g["action"].isin(SHARE_BASIS_ACTIONS | {"split_or_bonus"})]
        ydiv = g[(g["source"] == "yahoo") & (g["action"] == "dividend")]
        nse_div = g[(g["source"] == "nse_ca") & (g["action"] == "dividend")]
        cls = SHARE_BASIS_EVENT if len(share) else (CASH_DIVIDEND if len(ydiv) else ORDINARY)
        ysplit = g[(g["source"] == "yahoo") & (g["action"] == "split_or_bonus")]
        rows.append({
            "symbol": sym, "date": sess, "event_class": cls,
            "yahoo_dividend": float(ydiv["value"].sum()) if len(ydiv) else 0.0,
            "yahoo_split_ratio": float(ysplit["value"].prod()) if len(ysplit) else None,
            "share_basis_actions": ";".join(sorted(f"{a}[{src}]" for a, src in zip(share["action"], share["source"]))),
            "nse_ca_dividend": float(nse_div["value"].dropna().sum()) if len(nse_div.dropna(subset=["value"])) else None,
            "sources": ";".join(sorted(set(g["source"]))),
            "mapped_to_next_session": bool(g["mapped_to_next_session"].any()),
        })
    classes = pd.DataFrame(rows, columns=["symbol", "date", "event_class", "yahoo_dividend", "yahoo_split_ratio",
                                          "share_basis_actions", "nse_ca_dividend", "sources",
                                          "mapped_to_next_session"])
    return events, classes


def split_factor_after(splits: pd.DataFrame, d: dt.date) -> float:
    """Product of Yahoo split ratios with ex-date strictly after ``d`` (raw-equivalent price = close x factor)."""
    f = 1.0
    for r in splits.itertuples():
        if r.date > d and pd.notna(r.ratio) and r.ratio not in (0,):
            f *= float(r.ratio)
    return f


def audit_registry_vs_yahoo(events: pd.DataFrame) -> pd.DataFrame:
    """Cross-source agreement for share-basis events: is each registry/NSE event also in Yahoo, and vice versa?"""
    share = events[events["action"].isin(SHARE_BASIS_ACTIONS | {"split_or_bonus"})]
    out = []
    for (sym, sess), g in share.groupby(["symbol", "session"]):
        srcs = set(g["source"])
        out.append({"symbol": sym, "session": sess, "sources": ";".join(sorted(srcs)),
                    "actions": ";".join(sorted(set(g["action"]))),
                    "in_yahoo_split_events": "yahoo" in srcs, "in_registry": "registry" in srcs,
                    "in_nse_ca": "nse_ca" in srcs,
                    "note": ("Yahoo split event without a registry entry: registry incomplete"
                             if srcs == {"yahoo"} else
                             "no Yahoo split event: Yahoo may not adjust this action (rights/demerger)"
                             if "yahoo" not in srcs else "")})
    return pd.DataFrame(out, columns=["symbol", "session", "sources", "actions", "in_yahoo_split_events",
                                      "in_registry", "in_nse_ca", "note"])
