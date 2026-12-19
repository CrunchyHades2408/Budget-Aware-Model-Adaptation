"""Corporate-action records, classification precedence and the NSE corporate-action parser."""
import datetime as dt
from types import SimpleNamespace

import pandas as pd
import pytest

from budget_adaptation.data import corporate_actions as ca
from budget_adaptation.data.sources.base import ParsedRaw
from tests.conftest import REPO

D = dt.date


def series(divs=(), splits=()):
    p = ParsedRaw(bars=pd.DataFrame(), dividends=pd.DataFrame(list(divs), columns=["date", "amount"]),
                  splits=pd.DataFrame(list(splits), columns=["date", "ratio"]))
    return SimpleNamespace(parsed=p)


SESS = [D(2020, 1, 1), D(2020, 1, 2), D(2020, 1, 3), D(2020, 1, 6)]
EMPTY_REG = pd.DataFrame(columns=ca.REGISTRY_COLUMNS)


def reg_row(**kw):
    r = {c: "" for c in ca.REGISTRY_COLUMNS}
    r.update({"symbol": "A", "ex_date": D(2020, 1, 2), "action": "rights", "ratio_text": "1:15",
              "entitlement_new": "1", "entitlement_held": "15", "issue_price": "50", "factor_method": "rights_nse_fo",
              "reference_price": "100", "source_class": "secondary_press", "evidence_status": "secondary_only",
              "source_ref": "test"})
    r.update(kw)
    return r
EMPTY_NSE = pd.DataFrame(columns=["symbol", "ex_date", "action", "dividend_amount", "purpose", "file"])


def test_repo_registry_loads_and_covers_known_events():
    reg = ca.load_registry(REPO / "configs" / "corporate_actions.csv")
    keys = {(r.symbol, r.ex_date, r.action) for r in reg.itertuples()}
    assert ("RELIANCE", D(2023, 7, 20), "demerger") in keys
    assert ("BHARTIARTL", D(2021, 9, 27), "rights") in keys and ("TATASTEEL", D(2018, 1, 31), "rights") in keys
    assert all(reg["evidence_status"] != "") and all(reg["source_class"] != "")   # provenance declared (P-38)
    assert all(reg["source_ref"] != "")


def test_classification_precedence_and_mapping():
    s = {"A": series(divs=[(D(2020, 1, 2), 1.0), (D(2020, 1, 3), 2.0)], splits=[(D(2020, 1, 3), 2.0)]),
         "B": series(divs=[(D(2020, 1, 4), 1.5)])}               # Saturday ex-date -> mapped to Monday
    events, cls = ca.build_event_table(s, SESS, ["A", "B"], EMPTY_REG, EMPTY_NSE)
    c = cls.set_index(["symbol", "date"])["event_class"]
    assert c[("A", D(2020, 1, 2))] == "cash_dividend"
    assert c[("A", D(2020, 1, 3))] == "share_basis_event"       # split dominates the dividend
    assert c[("B", D(2020, 1, 6))] == "cash_dividend"
    assert bool(cls.set_index(["symbol", "date"]).loc[("B", D(2020, 1, 6)), "mapped_to_next_session"])


def test_registry_only_event_is_share_basis():
    reg = pd.DataFrame([reg_row()])
    events, cls = ca.build_event_table({"A": series()}, SESS, ["A"], reg, EMPTY_NSE)
    assert cls.iloc[0]["event_class"] == "share_basis_event"
    x = ca.audit_registry_vs_yahoo(events)
    assert "no Yahoo split event" in x.iloc[0]["note"]


def test_registry_rejects_bad_rows(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text(",".join(ca.REGISTRY_COLUMNS) + "\n"
                 "A,notadate,split,2:1,2,1,,split_ratio,,,,,yahoo_event,self_referential_only,y,,,,\n")
    with pytest.raises(ValueError):
        ca.load_registry(p)


@pytest.mark.parametrize("purpose,action,amount", [
    ("Dividend - Rs 8 Per Share", "dividend", 8.0),
    ("Final Dividend - Rs 8 Per Share/Special Dividend - Rs 2.50 Per Share", "dividend", 10.5),
    ("Bonus 1:1", "bonus", None),
    ("Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 1/- Per Share", "split", None),
    ("Rights 1:15 @ Premium Rs 1247/-", "rights", None),
    ("Demerger", "demerger", None),
    ("Annual General Meeting", "non_price_event", None),
])
def test_nse_purpose_classification(purpose, action, amount):
    a, amt = ca.classify_purpose(purpose)
    assert a == action and (amt == pytest.approx(amount) if amount else amt is None)


def test_nse_corporate_action_export_parsed(tmp_path):
    d = tmp_path / "raw" / "nse" / "corporate_actions"
    d.mkdir(parents=True)
    (d / "CF-CA-equities.csv").write_text(
        '"SYMBOL","COMPANY NAME","SERIES","PURPOSE","FACE VALUE","EX-DATE","RECORD DATE"\n'
        '"INFY","Infosys","EQ","Bonus 1:1","5","04-Sep-2018","05-Sep-2018"\n'
        '"INFY","Infosys","EQ","Interim Dividend - Rs 7 Per Share","5","25-Oct-2018","26-Oct-2018"\n'
        '"OTHER","X","EQ","Bonus 1:1","5","04-Sep-2018","05-Sep-2018"\n')
    df, files = ca.load_nse_corporate_actions(tmp_path, "raw/nse/corporate_actions/**/*.csv", ["INFY"])
    assert len(df) == 2 and set(df["action"]) == {"bonus", "dividend"} and files[0]["records"] == 2
    assert df.loc[df["action"] == "dividend", "dividend_amount"].iloc[0] == 7.0


def test_split_factor_after():
    sp = pd.DataFrame([(D(2017, 6, 1), 2.0), (D(2022, 7, 28), 10.0)], columns=["date", "ratio"])
    assert ca.split_factor_after(sp, D(2016, 1, 1)) == 20.0
    assert ca.split_factor_after(sp, D(2017, 6, 1)) == 10.0          # strictly after the ex-date
    assert ca.split_factor_after(sp, D(2023, 1, 1)) == 1.0
