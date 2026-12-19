"""Approved corrections P-37 (return-level NSE verdicts), P-38 (official corporate-action evidence) and
P-39 (CNX Nifty alias). Test IDs T1-T10 follow docs/NSE_VALIDATION_ANALYSIS.md §4.

Price and return values marked REAL are copied from the user's NSE sample run (bhavcopies on file,
artifacts/nse_validation/reports/20261219T054135Z/validation_detail.csv); everything else is synthetic.
"""
import datetime as dt
import hashlib
import io
import math
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from budget_adaptation.data import corporate_actions as ca
from budget_adaptation.data import nse as nse_mod
from budget_adaptation.data.clean import CleanPanel
from budget_adaptation.data.returns import nifty_returns, stock_returns
from budget_adaptation.data.schema import (MISSING_DATA, MISSING_DIVIDEND_INCONSISTENT, MISSING_EVENT_MISMATCH,
                                           MISSING_SOURCE_MISMATCH, MISSING_UNVERIFIED_EVENT, UNVERIFIED, VERIFIED)
from tests.conftest import REPO

D = dt.date
TOL = dict(tol_price_rel=5e-4, tol_index_rel=1e-4, tol_factor_log=1e-3)
NO_SPLITS = pd.DataFrame(columns=["date", "ratio"])


def nse_frame(rows):
    """rows: (key, date, close, prev_field[, volume, label])"""
    out = []
    for r in rows:
        key, d, c, p = r[:4]
        out.append({"key": key, "date": d, "open": c, "high": c, "low": c, "close": c, "last": c, "prev": p,
                    "volume": r[4] if len(r) > 4 else 1000.0, "series": "EQ",
                    "source_label": r[5] if len(r) > 5 else key, "source_file": f"raw/nse/test/{d}.csv",
                    "source_sha256": "0" * 64})
    return pd.DataFrame(out, columns=nse_mod.NSE_RECORD_COLUMNS)


def one_evidence(nse_rows, sessions, yahoo_closes, *, symbol="X", splits=NO_SPLITS, removed=frozenset(),
                 valid=None, is_index=False):
    close = pd.Series(yahoo_closes, index=sessions, dtype=float)
    vs = None if valid is None else pd.Series(valid, index=sessions)
    e = nse_mod.evidence(nse_frame(nse_rows), symbol=symbol, sessions=sessions, close=close, splits=splits,
                         is_index=is_index, split_factor_after=ca.split_factor_after, valid=vs,
                         removed_dates=set(removed), **TOL)
    return {r["date"]: r for r in e.to_dict("records")}


# --------------------------------------------------------------------------------------- T1 basis-shifted days
def test_T1_basis_shifted_ordinary_day_confirms_on_return():
    """REAL: RELIANCE 2015-06-12/15. NSE 889.85 -> 901.75; Yahoo (rights + demerger back-adjusted, no split
    event) 203.40473938 x 4 -> 206.12487793 x 4. Price level differs by -8.57 %; the return agrees."""
    s = [D(2015, 6, 12), D(2015, 6, 15)]
    e = one_evidence([("RELIANCE", s[0], 889.85, 877.15), ("RELIANCE", s[1], 901.75, 889.85)], s,
                     [203.40473938, 206.12487793], symbol="RELIANCE",
                     splits=pd.DataFrame([(D(2017, 9, 7), 2.0), (D(2024, 10, 28), 2.0)], columns=["date", "ratio"]))
    row = e[s[1]]
    assert row["price_level_ok"] is False and "PRICE_BASIS_DIFF" in row["diag_flags"]
    assert row["price_rel_diff"] == pytest.approx(-0.085667, abs=1e-5)
    assert row["r_nse_method"] == "nse_file_pair" and row["return_ok"] is True
    assert abs(math.log(row["implied_factor"])) < 1e-6                          # T10: ordinary residual ~1e-8
    assert nse_mod.return_outcome(row)[0] == "CONFIRMS"


def test_T1_no_false_missing_return_in_status():
    """Safeguard 5: a historical price-basis difference must not create a false missing return."""
    S = [D(2015, 6, 11), D(2015, 6, 12), D(2015, 6, 15)]
    p = _panel({"RELIANCE": [880.0 / 4.375, 203.40473938, 206.12487793]}, S)
    ev = pd.DataFrame([{**{c: None for c in nse_mod.EVIDENCE_COLUMNS}, "symbol": "RELIANCE", "date": S[2],
                        "price_level_ok": False, "price_rel_diff": -0.0857, "return_ok": True,
                        "r_nse_method": "nse_file_pair", "diag_flags": "PRICE_BASIS_DIFF"}])
    r = stock_returns(p, _classes([]), ev, RC).set_index("date")
    assert r.loc[S[2], "status"] == VERIFIED and not np.isnan(r.loc[S[2], "r_tr"])


# --------------------------------------------------------------------------------------- T2/T3 stale Yahoo rows
def test_T2_stale_rows_contradict_and_stay_missing():
    """REAL: BHARTIARTL 2025-03-17/18. Yahoo repeats 1639.15 with zero volume; NSE traded at 1627.30."""
    s = [D(2025, 3, 17), D(2025, 3, 18)]
    e = one_evidence([("BHARTIARTL", s[0], 1639.15, 1632.5), ("BHARTIARTL", s[1], 1627.30, 1639.15)], s,
                     [1639.15002441, 1639.15002441], symbol="BHARTIARTL", valid=[True, False])
    row = e[s[1]]
    assert row["return_ok"] is False and abs(math.log(row["implied_factor"])) > 7e-3   # T10: >> tolerance 1e-3
    assert nse_mod.return_outcome(row)[0] == "CONTRADICTS"
    # Safeguard 7: R4 marks the row invalid, so the status is MISSING_DATA whatever NSE shows; NSE is not substituted
    S = [D(2025, 3, 14), *s]
    p = _panel({"BHARTIARTL": [1632.5, 1639.15002441, 1639.15002441]}, S, valid={"BHARTIARTL": [True, True, False]})
    ev = pd.DataFrame([{k: v for k, v in row.items()}])
    r = stock_returns(p, _classes([]), ev, RC).set_index("date")
    assert r.loc[s[1], "status"] == MISSING_DATA and np.isnan(r.loc[s[1], "r_tr"])


def test_T3_stale_row_with_unchanged_nse_price_is_still_excluded_by_r4():
    """REAL: RELIANCE 2025-03-18. NSE closed at 1238.80 vs Yahoo's repeated 1238.85: the return check alone
    cannot see the zero-volume defect, so R4 must stay an independent safeguard."""
    s = [D(2025, 3, 17), D(2025, 3, 18)]
    e = one_evidence([("RELIANCE", s[0], 1238.85, 1247.9), ("RELIANCE", s[1], 1238.80, 1238.85)], s,
                     [1238.84997559, 1238.84997559], symbol="RELIANCE", valid=[True, False])
    assert e[s[1]]["return_ok"] is True                                        # would confirm on its own
    S = [D(2025, 3, 14), *s]
    p = _panel({"RELIANCE": [1247.9, 1238.85, 1238.85]}, S, valid={"RELIANCE": [True, True, False]})
    r = stock_returns(p, _classes([]), pd.DataFrame([e[s[1]]]), RC).set_index("date")
    assert r.loc[s[1], "status"] == MISSING_DATA


# --------------------------------------------------------------------------------------- event days T4-T7
def reg(factor_method="bonus_ratio", new="1", held="1", issue="", ref="", disc="", stated="",
        source_class="yahoo_event", evidence_status="self_referential_only", doc="", sha=""):
    row = {c: "" for c in ca.REGISTRY_COLUMNS}
    row.update({"factor_method": factor_method, "entitlement_new": new, "entitlement_held": held, "issue_price": issue,
                "reference_price": ref, "discovered_price": disc, "official_adjustment_factor": stated,
                "source_class": source_class, "evidence_status": evidence_status, "document_path": doc,
                "document_sha256": sha, "source_ref": "test"})
    f = ca.registry_factor(row)
    return {"computed_factor": f, "effective_evidence": evidence_status, "source_class": source_class,
            "stated_vs_computed_ok": None if not stated else ca.stated_factor_consistent(f, stated),
            "reference_price_matches_nse": None}


def yahoo_factor_on_event(nse_prev, nse_t, prev_field, y_prev, y_t):
    s = [D(2020, 1, 1), D(2020, 1, 2)]
    e = one_evidence([("X", s[0], nse_prev, None), ("X", s[1], nse_t, prev_field)], s, [y_prev, y_t])
    return e[s[1]]["yahoo_price_factor"]


def test_T4_bonus_verified_only_against_official_on_file_factor():
    """REAL: INFY 2015-06-15 bonus 1:1. NSE 1975.05 -> 990.45; Yahoo 493.762512207 x 4 -> 495.225006104 x 2."""
    yf = yahoo_factor_on_event(1975.05, 990.45, 1975.05, 493.762512207, 495.225006104)
    assert yf == pytest.approx(0.5, abs=1e-7)
    assert ca.event_outcome(yf, reg(), 1e-3)[0] == "NONE"                        # Yahoo-only terms
    assert "FACTOR_MATCH_UNOFFICIAL" in ca.event_outcome(yf, reg(), 1e-3)[2]
    on_file = reg(source_class="nse_official", evidence_status="official_document_on_file")
    assert ca.event_outcome(yf, on_file, 1e-3)[0] == "CONFIRMS"


def test_T5_rights_matching_official_factor():
    """REAL: BHARTIARTL 2019-04-23 rights 19:67 @220, NSE last cum close 349.40 (FAOP40799 terms)."""
    yf = yahoo_factor_on_event(349.4, 316.5, 349.4, 314.899291992, 310.667236328)
    r_cited = reg("rights_nse_fo", "19", "67", "220", "349.40", source_class="nse_official",
                  evidence_status="official_cited_not_on_file")
    assert r_cited["computed_factor"] == pytest.approx(0.918179, abs=5e-7)
    assert abs(math.log(yf / r_cited["computed_factor"])) < 1e-6
    assert ca.event_outcome(yf, r_cited, 1e-3)[0] == "NONE"                   # document not on file (P-38)
    r_file = dict(r_cited, effective_evidence="official_document_on_file")
    assert ca.event_outcome(yf, r_file, 1e-3)[0] == "CONFIRMS"
    r_press = dict(r_cited, source_class="secondary_press", effective_evidence="secondary_only")
    assert ca.event_outcome(yf, r_press, 1e-3)[0] == "NONE"                   # press never verifies


def test_T6_genuine_event_mismatches_remain_excluded():
    """REAL: TATASTEEL 2018-01-31 (NSE circular factor 0.942411 vs Yahoo 0.952737) -> MISSING_EVENT_MISMATCH;
    RELIANCE 2023-07-20 (press discovered price; Yahoo 0.923000) -> MISSING_UNVERIFIED_EVENT until the official
    NSE document is checked, then MISSING_EVENT_MISMATCH if Yahoo still differs."""
    yf_tata = yahoo_factor_on_event(775.85, 705.05, 775.85, 73.9180755615 * 10, 70.5049972534 * 10)
    tata = reg("rights_nse_fo", "4;2", "25", "510;615", "775.85", stated="0.942411", source_class="nse_official",
               evidence_status="official_cited_not_on_file")
    assert tata["stated_vs_computed_ok"] is True
    assert yf_tata == pytest.approx(0.952737, abs=1e-6)
    out, why, flags = ca.event_outcome(yf_tata, tata, 1e-3)
    assert out == "CONTRADICTS" and "EVENT_FACTOR_MISMATCH" in flags
    yf_rel = yahoo_factor_on_event(2841.85, 2619.85, 2841.85, 1311.51330566 * 2, 1309.92504883 * 2)
    rel_press = reg("demerger_discovered_price", ref="2841.85", disc="2580.00", source_class="secondary_press",
                    evidence_status="secondary_only")
    assert rel_press["computed_factor"] == pytest.approx(0.907859, abs=5e-7)
    out, why, flags = ca.event_outcome(yf_rel, rel_press, 1e-3)
    assert out == "NONE" and "SUSPECTED_EVENT_MISMATCH" in flags
    rel_official = dict(rel_press, source_class="nse_official", effective_evidence="official_document_on_file")
    assert ca.event_outcome(yf_rel, rel_official, 1e-3)[0] == "CONTRADICTS"
    # in the status table: both are excluded from usable returns
    S = [D(2018, 1, 29), D(2018, 1, 30), D(2018, 1, 31)]
    p = _panel({"TATASTEEL": [739.0, 739.180755615, 705.049972534]}, S)
    ev = pd.DataFrame([{**{c: None for c in nse_mod.EVIDENCE_COLUMNS}, "symbol": "TATASTEEL", "date": S[2],
                        "yahoo_price_factor": yf_tata}])
    cls = _classes([("TATASTEEL", S[2], "share_basis_event", 0.0, None, "rights[registry]", None, "registry", False)])
    r = stock_returns(p, cls, ev, RC, event_registry={("TATASTEEL", S[2]): tata}).set_index("date")
    assert r.loc[S[2], "status"] == MISSING_EVENT_MISMATCH and np.isnan(r.loc[S[2], "r_tr"])
    r2 = stock_returns(p, cls, ev, RC, event_registry={("TATASTEEL", S[2]): rel_press}).set_index("date")
    assert r2.loc[S[2], "status"] == MISSING_UNVERIFIED_EVENT and np.isnan(r2.loc[S[2], "r_tr"])


def test_T7_event_without_official_factor_or_evidence():
    assert ca.event_outcome(0.5, None, 1e-3)[0] == "NONE"                     # no registry entry
    no_factor = {"computed_factor": None, "effective_evidence": "secondary_only", "source_class": "secondary_press"}
    assert ca.event_outcome(0.5, no_factor, 1e-3)[0] == "NONE"
    on_file = reg(source_class="nse_official", evidence_status="official_document_on_file")
    assert ca.event_outcome(None, on_file, 1e-3)[0] == "NONE"                 # no NSE files for the ex-date
    S = [D(2020, 1, 1), D(2020, 1, 2)]
    p = _panel({"A": [100.0, 50.5]}, S)
    cls = _classes([("A", S[1], "share_basis_event", 0.0, 2.0, "split_or_bonus[yahoo]", None, "yahoo", False)])
    r = stock_returns(p, cls, pd.DataFrame(columns=nse_mod.EVIDENCE_COLUMNS), RC).set_index("date")
    assert r.loc[S[1], "status"] == MISSING_UNVERIFIED_EVENT                  # Yahoo split ratio alone: never


def test_self_referential_yahoo_split_is_not_evidence():
    """Even a perfect match with Yahoo's own split ratio cannot verify an event."""
    assert ca.event_outcome(0.5, reg(), 1e-3)[0] != "CONFIRMS"


# --------------------------------------------------------------------------------------- T8 dividend days
@pytest.mark.parametrize("nse_div,expected", [
    (None, UNVERIFIED),                                   # price return confirmed, amount not checked
    (1.22571, VERIFIED),                                  # amount independently checked
    (1.50, MISSING_DIVIDEND_INCONSISTENT),                # NSE amount differs
])
def test_T8_dividend_day_needs_independent_amount(nse_div, expected):
    """REAL return values: BHARTIARTL 2016-08-11, NSE 346.45 -> 346.35, Yahoo dividend 1.22571 (amount synthetic
    in the NSE column: no NSE corporate-action export has been supplied)."""
    S = [D(2016, 8, 10), D(2016, 8, 11)]
    y = [346.45 / 1.109561, 346.35 / 1.109561]
    div = 1.22571 / 1.109561
    f = 1 - div / y[0]
    p = _panel({"BHARTIARTL": y}, S, adj={"BHARTIARTL": [y[0] * f, y[1]]})
    ev = pd.DataFrame([{**{c: None for c in nse_mod.EVIDENCE_COLUMNS}, "symbol": "BHARTIARTL", "date": S[1],
                        "return_ok": True, "r_nse_method": "nse_prev_close_field"}])
    nd = None if nse_div is None else nse_div / 1.109561
    cls = _classes([("BHARTIARTL", S[1], "cash_dividend", div, None, "", nd, "yahoo", False)])
    r = stock_returns(p, cls, ev, RC).set_index("date")
    assert r.loc[S[1], "status"] == expected
    if expected == UNVERIFIED:
        assert "PRICE_RETURN_CONFIRMED_DIVIDEND_UNCHECKED" in r.loc[S[1], "flags"]


# --------------------------------------------------------------------------------------- T9 special session
def test_T9_prev_close_field_not_used_across_removed_special_session():
    """The NSE previous-close field refers to NSE's previous trading day. If the research calendar removed a
    session between t- and t (e.g. a Muhurat session), the field is not comparable with Yahoo's t- -> t return."""
    t_prev, muhurat, t = D(2024, 10, 31), D(2024, 11, 1), D(2024, 11, 4)
    s = [t_prev, t]
    rows = [("X", t, 101.0, 100.5)]                       # field = Muhurat close; no NSE file for t- on file
    blocked = one_evidence(rows, s, [100.0, 101.0], removed={muhurat})[t]
    assert blocked["r_nse"] is None and "PREV_FIELD_BLOCKED_REMOVED_SESSION" in blocked["diag_flags"]
    assert nse_mod.return_outcome(blocked)[0] == "NONE"
    allowed = one_evidence(rows, s, [100.5, 101.0])[t]    # no removed row in between: the field is usable
    assert allowed["r_nse_method"] == "nse_prev_close_field" and allowed["return_ok"] is True
    pair = one_evidence([("X", t_prev, 100.0, 99.0), ("X", t, 101.0, 100.5)], s, [100.0, 101.0],
                        removed={muhurat})[t]               # with the t- file, the file pair is used
    assert pair["r_nse_method"] == "nse_file_pair" and pair["return_ok"] is True


def test_prev_session_file_pair_must_be_the_previous_regular_session():
    """REAL layout of 2024-10-31: the nearest NSE file is 2024-10-28 (not the previous session 2024-10-30); it
    must not be paired. The previous-close field (1343.90 = 2024-10-30 close) is used instead."""
    s = [D(2024, 10, 28), D(2024, 10, 30), D(2024, 10, 31)]
    e = one_evidence([("RELIANCE", s[0], 1340.0, 1330.0), ("RELIANCE", s[2], 1332.05, 1343.9)], s,
                     [1340.0, 1343.9, 1332.05004883], symbol="RELIANCE")
    assert e[s[2]]["r_nse_method"] == "nse_prev_close_field" and e[s[2]]["return_ok"] is True


# --------------------------------------------------------------------------------------- previous-close field
def test_nse_previous_close_field_is_unadjusted_on_event_days():
    """REAL: on all eight sampled ex-dates PrvsClsgPric equals the raw close of the previous session, so the
    field gives the raw (unadjusted) return. Using it as an 'adjusted' return would make every split look wrong."""
    # (PrvsClsgPric on the ex-date, NSE close of the previous session) as read from the two bhavcopies on file
    observed = {("INFY", "2015-06-15"): (1975.05, 1975.05), ("TATASTEEL", "2018-01-31"): (775.85, 775.85),
                ("BHARTIARTL", "2019-04-23"): (349.4, 349.4), ("RELIANCE", "2020-05-13"): (1479.25, 1479.25),
                ("BHARTIARTL", "2021-09-27"): (739.4, 739.4), ("RELIANCE", "2023-07-20"): (2841.85, 2841.85)}
    assert all(a == b for a, b in observed.values())
    s = [D(2015, 6, 12), D(2015, 6, 15)]
    via_field = one_evidence([("INFY", s[1], 990.45, 1975.05)], s, [493.762512207, 495.225006104],
                             symbol="INFY")[s[1]]
    assert via_field["r_nse_method"] == "nse_prev_close_field"
    assert via_field["yahoo_price_factor"] == pytest.approx(0.5, abs=1e-7)        # raw return, not adjusted
    assert via_field["return_ok"] is False                                       # an ex-date is never 'ordinary'


# --------------------------------------------------------------------------------------- rights factor
@pytest.mark.parametrize("P,new,held,issue,E,factor", [
    (775.85, [4, 2], 25, [510, 615], 44.680645, 0.942411),       # TATASTEEL 2018 (NSE circular: E = 44.680645)
    (349.40, [19], 67, [220], 28.588372, 0.918179),              # BHARTIARTL 2019
    (1479.25, [1], 15, [1257], 13.890625, 0.990610),             # RELIANCE 2020
    (739.40, [1], 14, [535], 13.626667, 0.981571),               # BHARTIARTL 2021
])
def test_rights_factor_formula(P, new, held, issue, E, factor):
    e, f = ca.rights_adjustment_factor(P, new, held, issue)
    assert e == pytest.approx(E, abs=5e-7) and f == pytest.approx(factor, abs=5e-7)


def test_rights_factor_tool_and_pipeline_agree():
    tool = _tool()
    for P, new, held, issue in [(775.85, [4, 2], 25, [510, 615]), (349.4, [19], 67, [220])]:
        assert tool.rights_adjustment_factor(P, new, held, issue) == ca.rights_adjustment_factor(P, new, held, issue)


def test_registry_factor_methods_and_consistency():
    assert ca.registry_factor({"factor_method": "bonus_ratio", "entitlement_new": "1", "entitlement_held": "10"}) \
        == pytest.approx(10 / 11)
    assert ca.registry_factor({"factor_method": "split_ratio", "entitlement_new": "10", "entitlement_held": "1"}) == 0.1
    with pytest.raises(ValueError):
        ca.registry_factor({"factor_method": "rights_nse_fo", "entitlement_new": "1", "entitlement_held": "15"})
    assert ca.stated_factor_consistent(0.9424107170699358, "0.942411")
    assert not ca.stated_factor_consistent(0.952737, "0.942411")


# --------------------------------------------------------------------------------------- provenance (P-38)
def test_repo_registry_provenance():
    r = ca.load_registry(REPO / "configs" / "corporate_actions.csv").set_index(["symbol", "ex_date"])
    tata = r.loc[("TATASTEEL", D(2018, 1, 31))]
    assert tata["source_class"] == "nse_official" and tata["evidence_status"] == "official_cited_not_on_file"
    rel = r.loc[("RELIANCE", D(2023, 7, 20))]
    assert rel["source_class"] == "secondary_press" and rel["evidence_status"] == "secondary_only"
    assert (r["evidence_status"] != "official_document_on_file").all()          # no NSE document on file yet
    assert len(r) == 12


@pytest.mark.parametrize("source_class,evidence_status,doc,ok", [
    ("secondary_press", "official_document_on_file", "x.pdf", False),     # press cannot claim official status
    ("secondary_broker", "official_cited_not_on_file", "", False),
    ("yahoo_event", "secondary_only", "", False),
    ("nse_official", "official_document_on_file", "", False),             # on file needs a path and a hash
    ("nse_official", "official_cited_not_on_file", "", True),
    ("secondary_press", "secondary_only", "", True),
])
def test_registry_source_rules(tmp_path, source_class, evidence_status, doc, ok):
    p = tmp_path / "r.csv"
    p.write_text(",".join(ca.REGISTRY_COLUMNS) + "\n"
                 f"A,2020-01-02,split,2:1,2,1,,split_ratio,,,,,{source_class},{evidence_status},ref,{doc},,,\n")
    if ok:
        ca.load_registry(p)
    else:
        with pytest.raises(ValueError):
            ca.load_registry(p)


def test_registry_rejects_old_schema(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text("symbol,ex_date,action,ratio_text,official_price_factor,source_class,source_ref,verification,notes\n"
                 "A,2020-01-02,split,2:1,,x,y,z,\n")
    with pytest.raises(ValueError, match="schema v2"):
        ca.load_registry(p)


def test_document_on_file_requires_matching_hash(tmp_path):
    doc = tmp_path / "raw" / "nse" / "circulars" / "SYNTHETIC.pdf"
    doc.parent.mkdir(parents=True)
    doc.write_bytes(b"SYNTHETIC")
    good = hashlib.sha256(b"SYNTHETIC").hexdigest()
    row = {"evidence_status": "official_document_on_file", "document_path": "raw/nse/circulars/SYNTHETIC.pdf"}
    assert ca.registry_document_check({**row, "document_sha256": good}, tmp_path)["effective_evidence"] \
        == "official_document_on_file"
    assert ca.registry_document_check({**row, "document_sha256": "f" * 64}, tmp_path)["effective_evidence"] \
        == "official_cited_not_on_file"
    assert ca.registry_document_check({**row, "document_path": "raw/nse/circulars/missing.pdf",
                                       "document_sha256": good}, tmp_path)["effective_evidence"] \
        == "official_cited_not_on_file"


def test_evidence_rows_carry_nse_provenance():
    s = [D(2020, 1, 1), D(2020, 1, 2)]
    e = one_evidence([("X", s[0], 100.0, 99.0), ("X", s[1], 101.0, 100.0)], s, [100.0, 101.0])[s[1]]
    assert e["nse_source_file"] == "raw/nse/test/2020-01-02.csv" and len(e["nse_source_sha256"]) == 64
    assert e["nse_source_label"] == "X"


# --------------------------------------------------------------------------------------- basis diagnostics
def test_unexplained_basis_change_is_flagged():
    ev = pd.DataFrame([{**{c: None for c in nse_mod.EVIDENCE_COLUMNS}, "symbol": "X", "date": d, "basis_ratio": b,
                        "yahoo_valid": True, "diag_flags": ""}
                       for d, b in [(D(2015, 1, 1), 1.0937), (D(2016, 1, 1), 1.0937), (D(2017, 1, 1), 1.05),
                                    (D(2021, 1, 1), 1.0), (D(2022, 1, 1), 1.0)]])
    # documented, Yahoo-unadjusted event in 2020 explains a non-unit basis before it ...
    out = nse_mod.basis_diagnostics(ev, {"X": [D(2020, 1, 1)]}, {"X": {D(2020, 1, 1)}}, 5e-4).set_index("date")
    assert "UNEXPLAINED_BASIS" not in out.loc[D(2015, 1, 1), "diag_flags"]
    assert "UNEXPLAINED_BASIS" in out.loc[D(2017, 1, 1), "diag_flags"]          # ... but not a change inside it
    assert "UNEXPLAINED_BASIS" not in out.loc[D(2022, 1, 1), "diag_flags"]
    # without any documented event, a non-unit basis is unexplained
    out2 = nse_mod.basis_diagnostics(ev, {}, {}, 5e-4).set_index("date")
    assert "UNEXPLAINED_BASIS" in out2.loc[D(2015, 1, 1), "diag_flags"]


def test_basis_diagnostics_skip_invalid_yahoo_rows():
    ev = pd.DataFrame([{**{c: None for c in nse_mod.EVIDENCE_COLUMNS}, "symbol": "X", "date": D(2025, 3, 18),
                        "basis_ratio": 0.99, "yahoo_valid": False, "diag_flags": ""}])
    out = nse_mod.basis_diagnostics(ev, {}, {}, 5e-4)
    assert out.iloc[0]["diag_flags"] == ""                                     # stale rows are R4's business


# --------------------------------------------------------------------------------------- P-39 CNX Nifty
IDX_HDR = ("Index Name,Index Date,Open Index Value,High Index Value,Low Index Value,Closing Index Value,"
           "Points Change,Change(%),Volume,Turnover (Rs. Cr.),P/E,P/B,Div Yield\n")


@pytest.mark.parametrize("name", ["CNX Nifty", "Nifty 50", "NIFTY 50", "cnx nifty"])
def test_cnx_nifty_alias_both_parsers(tmp_path, name):
    """Layout of the REAL 2015 ind_close_all file (index named 'CNX Nifty'; 'CNX Nifty Junior' and 'CNX Nifty
    Dividend' must not match)."""
    p = tmp_path / "ind_close_all_12062015.csv"
    p.write_text(IDX_HDR + f"{name},12-06-2015,7959.85,7995.6,7940.3,7982.9,17.55,0.22,140839875,6737.25,22.12,3.4,1.49\n"
                 "CNX Nifty Junior,12-06-2015,18779.7,18899.7,18741.8,18880.2,39.6,0.21,54637717,1725.25,20.87,2.81,1.16\n"
                 "CNX Nifty Dividend,12-06-2015,-,-,-,31.94,0,-,-,-,-,-,-\n")
    fmt, recs = nse_mod.parse_nse_file(p, [], "NIFTY50")
    assert fmt == "ind_close_all" and len(recs) == 1
    assert recs[0]["key"] == "NIFTY50" and recs[0]["close"] == 7982.9 and recs[0]["source_label"] == name
    tool = _tool()
    f2, r2 = tool.parse_nse_file(p)
    assert f2 == fmt and len(r2) == 1 and r2[0]["key"] == tool.INDEX_KEY and r2[0]["close"] == 7982.9
    assert r2[0]["source_label"] == name


def test_cnx_nifty_alias_flag_and_index_return():
    s = [D(2015, 6, 12), D(2015, 6, 15)]
    e = one_evidence([("NIFTY50", s[0], 7982.9, None, 0.0, "CNX Nifty"), ("NIFTY50", s[1], 8013.9, None, 0.0, "CNX Nifty")],
                     s, [7982.89990234375, 8013.89990234375], symbol="NIFTY50", is_index=True)
    row = e[s[1]]
    assert "NSE_LABEL_ALIAS" in row["diag_flags"] and row["nse_source_label"] == "CNX Nifty"
    assert row["return_ok"] is True and nse_mod.return_outcome(row)[0] == "CONFIRMS"


def test_index_rows_without_prev_field_in_a_mixed_frame():
    """Regression (found on the real build): in a frame mixing bhavcopy and index records the index's missing
    previous-close field is NaN, which must mean 'no evidence', not a failed return check."""
    s = [D(2019, 5, 13), D(2019, 5, 14)]
    nse = nse_frame([("NIFTY50", s[1], 11222.05, None, 0.0, "Nifty 50"), ("A", s[1], 10.0, 9.9)])
    assert nse["prev"].isna().iloc[0]                                          # NaN, as in the real frame
    e = nse_mod.evidence(nse, symbol="NIFTY50", sessions=s, close=pd.Series([11148.2, 11222.05], index=s),
                         splits=NO_SPLITS, is_index=True, split_factor_after=ca.split_factor_after, **TOL)
    row = e.iloc[0].to_dict()
    assert row["return_ok"] is None and row["r_nse_method"] is None
    assert nse_mod.return_outcome(row)[0] == "NONE"


def test_nifty_status_counts_are_separate_from_stocks():
    """Safeguard 9: index statuses come from nifty_returns, stock statuses from stock_returns."""
    S = [D(2015, 6, 11), D(2015, 6, 12), D(2015, 6, 15)]
    p = _panel({"A": [1.0, 1.0, 1.0]}, S, nifty=[7900.0, 7982.9, 8013.9])
    ev = pd.DataFrame([{**{c: None for c in nse_mod.EVIDENCE_COLUMNS}, "symbol": "NIFTY50", "date": S[2],
                        "return_ok": True, "r_nse_method": "nse_file_pair"}])
    n = nifty_returns(p, ev).set_index("date")
    assert n.loc[S[2], "status"] == VERIFIED and "symbol" not in n.columns


# --------------------------------------------------------------------------------------- helpers
from types import SimpleNamespace  # noqa: E402

RC = SimpleNamespace(tol_adjclose_nondiv=1e-4, tol_adjclose_div_mult=1.5, tol_adjclose_div_add=1e-4,
                     extreme_abs_return=0.15, tol_factor_log=1e-3, tol_dividend_abs=0.005)


def _panel(closes: dict, S, valid=None, adj=None, nifty=None):
    close = pd.DataFrame(closes, index=S, dtype=float)
    adjf = pd.DataFrame(adj if adj is not None else closes, index=S, dtype=float)
    val = pd.DataFrame(valid if valid is not None else {k: [True] * len(S) for k in closes}, index=S)
    ones = close * 0 + 1.0
    nc = pd.Series(nifty if nifty is not None else [100.0 + i for i in range(len(S))], index=S, dtype=float)
    return CleanPanel(sessions=S, fields={"close": close, "adjclose": adjf, "high": ones, "low": ones, "open": ones,
                                          "volume": ones * 10}, valid=val, volume_valid=val,
                      reason=val.map(lambda v: "" if v else "STALE_ZERO_VOLUME"), nifty_close=nc,
                      nifty_valid=nc.notna(), nifty_reason=pd.Series(["" for _ in S], index=S))


def _classes(rows):
    return pd.DataFrame(rows, columns=["symbol", "date", "event_class", "yahoo_dividend", "yahoo_split_ratio",
                                       "share_basis_actions", "nse_ca_dividend", "sources", "mapped_to_next_session"])


def _tool():
    import importlib.util
    spec = importlib.util.spec_from_file_location("nse_validate", REPO / "tools" / "nse_validation" / "nse_validate.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool
