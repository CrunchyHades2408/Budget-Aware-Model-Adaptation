"""Structural/financial checks, trading-calendar rules R1-R3 and cleaning rules R4-R5."""
import datetime as dt

import numpy as np
import pandas as pd

from budget_adaptation.data import calendar as cal
from budget_adaptation.data import quality
from budget_adaptation.data.clean import clean_panel
from budget_adaptation.data.load import load_download
from budget_adaptation.data.raw_store import RawStore
from tests.fixtures import synth

D = dt.date


def bars(rows):
    return pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "adjclose", "volume"])


def test_duplicate_detection_identical_vs_conflicting():
    b = bars([(D(2015, 1, 1), 1, 2, 1, 1.5, 1.5, 10), (D(2015, 1, 1), 1, 2, 1, 1.5, 1.5, 10),
              (D(2015, 1, 2), 1, 2, 1, 1.5, 1.5, 10), (D(2015, 1, 2), 1, 2, 1, 1.6, 1.6, 10)])
    iss = quality.issues_frame(quality.structural_checks("X", b, D(2015, 1, 1), D(2015, 12, 31)))
    dup = iss[iss["check"] == "DUPLICATE_DATE"].set_index("date")["severity"]
    assert dup[D(2015, 1, 1)] == "info" and dup[D(2015, 1, 2)] == "error"


def test_invalid_financial_values():
    b = bars([(D(2015, 1, 1), 1, 2, 1, 1.5, 1.5, 10),        # ok
              (D(2015, 1, 2), 1, 1, 2, 1.5, 1.5, 10),        # high below low
              (D(2015, 1, 5), 1, 2, 1, 3.0, 3.0, 10),        # close above high
              (D(2015, 1, 6), -1, 2, 1, 1.5, 1.5, 10),       # negative price
              (D(2015, 1, 7), 1, 2, 1, 1.5, 1.5, -5),        # negative volume
              (D(2015, 1, 8), 1.5, 2, 1, 1.5, 1.5, 0),       # zero volume, prices moved -> warning
              (D(2015, 1, 9), 3, 2, 1, 1.5, 1.6, 10)])       # open outside range (warning), adjclose > close
    iss = quality.issues_frame(quality.financial_checks("X", b, is_index=False))
    got = {(r.date, r.check): r.severity for r in iss.itertuples()}
    assert got[(D(2015, 1, 2), "HIGH_BELOW_LOW")] == "error"
    assert got[(D(2015, 1, 5), "CLOSE_OUTSIDE_RANGE")] == "error"
    assert got[(D(2015, 1, 6), "NON_POSITIVE_PRICE")] == "error"
    assert got[(D(2015, 1, 7), "NEGATIVE_VOLUME")] == "error"
    assert got[(D(2015, 1, 8), "ZERO_VOLUME")] == "warning"
    assert got[(D(2015, 1, 9), "OPEN_OUTSIDE_RANGE")] == "warning"
    assert got[(D(2015, 1, 9), "ADJCLOSE_ABOVE_CLOSE")] == "warning"
    assert (D(2015, 1, 1), "HIGH_BELOW_LOW") not in got


def test_weekend_and_nonfinite_detected():
    b = bars([(D(2015, 2, 28), np.nan, np.nan, np.nan, np.nan, np.nan, np.nan),
              (D(2015, 3, 2), 1, np.inf, 1, 1, 1, 1)])
    iss = quality.issues_frame(quality.structural_checks("X", b, D(2015, 1, 1), D(2015, 12, 31)))
    assert set(iss["check"]) >= {"WEEKEND_ROW", "NULL_PRICE_ROW", "NON_FINITE_VALUE"}


def test_r1_incomplete_session_rule():
    ds = [D(2026, 12, 17), D(2026, 12, 18)]
    before = dt.datetime(2026, 12, 18, 9, 35, tzinfo=dt.timezone.utc)   # 15:05 IST: session still open
    after = dt.datetime(2026, 12, 18, 11, 0, tzinfo=dt.timezone.utc)    # 16:30 IST
    assert cal.last_complete_date(ds, before, "16:00") == D(2026, 12, 17)
    assert cal.last_complete_date(ds, after, "16:00") == D(2026, 12, 18)


def _load(cfg):
    store = RawStore(cfg.data_dir())
    return load_download(cfg, store)


def _calendar(cfg, series):
    return cal.build_calendar(series, benchmark="NIFTY50", start=cfg.period.start, end_cap=cfg.period.end,
                              complete_after_ist="16:00",
                              special_sessions=cal.read_date_list(cfg.repo_path(cfg.calendar.special_sessions_file)),
                              holidays=cal.read_date_list(cfg.repo_path(cfg.calendar.holidays_file)),
                              suspect_low_volume_ratio=0.25)


def test_calendar_rules_r2_r3(cfg, downloaded):
    _, series = _load(cfg)
    c, info = _calendar(cfg, series)
    reason = c.set_index("date")["reason"]
    assert reason[synth.WEEKEND_EMPTY] == "WEEKEND_ROW"
    assert reason[synth.FILLER] == "HOLIDAY_FILLER"
    assert reason[synth.SPECIAL] == "SPECIAL_SESSION_LISTED"
    assert reason[synth.NIFTY_NULL] == "REGULAR"            # stocks traded: NIFTY null is R5, not a holiday
    assert reason[synth.DEFECT[0]] == "REGULAR"
    assert info["n_regular"] == len(c) - 3


def test_unlisted_low_volume_session_is_only_flagged(cfg, downloaded, tmp_path):
    _, series = _load(cfg)
    c, info = cal.build_calendar(series, benchmark="NIFTY50", start=cfg.period.start, end_cap=cfg.period.end,
                                 complete_after_ist="16:00", special_sessions=pd.DataFrame(columns=["date"]),
                                 holidays=pd.DataFrame(columns=["date"]), suspect_low_volume_ratio=0.25)
    row = c.set_index("date").loc[synth.SPECIAL]
    assert row["is_regular"] and row["suspected_special_session"]
    assert synth.SPECIAL.isoformat() in info["suspected_special_sessions"]


def test_official_holiday_list_applied(cfg, downloaded):
    _, series = _load(cfg)
    hol = pd.DataFrame({"date": [D(2015, 4, 3)], "description": ["test holiday"]})
    c, _ = cal.build_calendar(series, benchmark="NIFTY50", start=cfg.period.start, end_cap=cfg.period.end,
                              complete_after_ist="16:00", special_sessions=pd.DataFrame(columns=["date"]),
                              holidays=hol, suspect_low_volume_ratio=0.25)
    assert c.set_index("date").loc[D(2015, 4, 3), "reason"] == "SPECIAL_SESSION_ON_HOLIDAY"


def test_cleaning_r4_r5_and_no_forward_fill(cfg, downloaded):
    _, series = _load(cfg)
    c, _ = _calendar(cfg, series)
    rows = []
    for s, x in series.items():
        rows += quality.financial_checks(s, x.parsed.bars, x.is_index)
    panel = clean_panel(series, c, benchmark="NIFTY50", raw_issues=quality.issues_frame(rows))
    d, s = synth.DEFECT
    assert not panel.valid.at[d, s] and panel.reason.at[d, s] == "STALE_ZERO_VOLUME_DEFECT"
    assert not panel.valid.at[synth.HBL[0], "MARUTI"] and panel.reason.at[synth.HBL[0], "MARUTI"] == "INVALID_VALUES"
    assert not panel.nifty_valid[synth.NIFTY_NULL] and pd.isna(panel.nifty_close[synth.NIFTY_NULL])
    assert panel.valid.drop(columns=["INFY", "MARUTI"]).all().all()
    # raw values are preserved; invalid observations are flagged, never replaced by neighbours
    raw = series["INFY"].parsed.bars.set_index("date")["close"]
    assert panel.fields["close"].at[d, "INFY"] == raw[d]
    assert synth.FILLER not in panel.sessions and synth.WEEKEND_EMPTY not in panel.sessions
