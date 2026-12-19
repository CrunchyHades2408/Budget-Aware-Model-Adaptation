"""Download failure handling, response checks, retries and the provenance manifest."""
import datetime as dt

import pytest

from budget_adaptation.data import acquire
from budget_adaptation.data.raw_store import RawStore
from budget_adaptation.data.schema import ACCEPTED, FAILED, REJECTED
from budget_adaptation.data.sources.base import (EmptyResponseError, RateLimitError, SymbolNotFoundError,
                                                 TransientSourceError)
from budget_adaptation.utils.io import WriteOnceError
from tests.conftest import FakeYahoo

FIXED = dt.datetime(2015, 7, 31, 12, 0, tzinfo=dt.timezone.utc)
REQUIRED_FIELDS = ["source", "symbol", "retrieved_utc", "requested_start", "requested_end", "actual_start",
                   "actual_end", "n_rows", "columns", "missing_values", "files", "status"]


@pytest.fixture(autouse=True)
def _fixed_time(monkeypatch):
    monkeypatch.setattr(acquire, "utc_now", lambda: FIXED)


def run(cfg, src, symbols=None, sleeps=None):
    return acquire.download_universe(cfg, source=src, symbols=symbols,
                                     sleep=sleeps.append if sleeps is not None else (lambda s: None),
                                     log=lambda *a: None)


def test_full_download_accepted_with_manifest(cfg):
    s = run(cfg, FakeYahoo())
    assert s["complete"] and set(s["status"].values()) == {ACCEPTED}
    recs = RawStore(cfg.data_dir()).records(s["download_id"])
    assert len(recs) == 11
    for r in recs:
        for k in REQUIRED_FIELDS:
            assert k in r, k
        assert r["requested_start"] == "2015-01-01" and r["requested_end"] == "2015-07-31"
        assert all(len(f["sha256"]) == 64 for f in r["files"])
        assert r["missing_values"]["close"] >= 1          # the empty weekend row is reported, not hidden


def test_single_symbol_download(cfg):
    s = run(cfg, FakeYahoo(), symbols=["INFY", "NIFTY50"])
    assert s["symbols"] == ["INFY", "NIFTY50"] and not s["complete"]


def test_unknown_symbol_rejected_before_any_request(cfg):
    with pytest.raises(ValueError):
        run(cfg, FakeYahoo(), symbols=["NTPC"])


def test_transient_errors_are_retried(cfg):
    src = FakeYahoo(fail_plan={"INFY.NS": [TransientSourceError("timeout"), TransientSourceError("reset")]})
    sleeps = []
    s = run(cfg, src, symbols=["INFY"], sleeps=sleeps)
    rec = RawStore(cfg.data_dir()).records(s["download_id"])[0]
    assert rec["status"] == ACCEPTED and rec["attempts"] == 3 and len(rec["attempt_errors"]) == 2
    assert len(sleeps) == 2


def test_rate_limit_waits_the_configured_time(cfg):
    src = FakeYahoo(fail_plan={"INFY.NS": [RateLimitError("429")]})
    sleeps = []
    run(cfg, src, symbols=["INFY"], sleeps=sleeps)
    assert sleeps[0] == cfg.acquisition.rate_limit_sleep_s


def test_persistent_failure_is_FAILED_not_empty_dataset(cfg):
    errs = [SymbolNotFoundError("no data")] * cfg.acquisition.max_attempts
    src = FakeYahoo(fail_plan={"INFY.NS": list(errs)})
    s = run(cfg, src, symbols=["INFY"])
    rec = RawStore(cfg.data_dir()).records(s["download_id"])[0]
    assert rec["status"] == FAILED and rec["files"] == [] and "n_rows" not in rec
    assert rec["check"]["blocking"] == ["NO_RESPONSE"] and len(rec["attempt_errors"]) == cfg.acquisition.max_attempts
    assert not (RawStore(cfg.data_dir()).raw_dir(s["download_id"], "INFY")).exists()


def test_empty_response_is_failure(cfg):
    src = FakeYahoo(fail_plan={"INFY.NS": [EmptyResponseError("0 rows")] * cfg.acquisition.max_attempts})
    s = run(cfg, src, symbols=["INFY"])
    assert s["status"]["INFY"] == FAILED


def test_incomplete_history_rejected_but_preserved(cfg):
    src = FakeYahoo(truncate_end={"INFY.NS": dt.date(2015, 6, 30)})
    s = run(cfg, src, symbols=["INFY"])
    rec = RawStore(cfg.data_dir()).records(s["download_id"])[0]
    assert rec["status"] == REJECTED and any(b.startswith("END_GAP") for b in rec["check"]["blocking"])
    assert rec["files"], "rejected responses are kept as evidence"


def test_wrong_symbol_rejected(cfg):
    s = run(cfg, FakeYahoo(wrong_symbol={"INFY.NS"}), symbols=["INFY"])
    rec = RawStore(cfg.data_dir()).records(s["download_id"])[0]
    assert rec["status"] == REJECTED and any("SYMBOL_MISMATCH" in b for b in rec["check"]["blocking"])


def test_duplicate_dates_reported_as_warning(cfg):
    s = run(cfg, FakeYahoo(), symbols=["TITAN"])
    rec = RawStore(cfg.data_dir()).records(s["download_id"])[0]
    assert rec["status"] == ACCEPTED and any(w.startswith("DUPLICATE_DATES") for w in rec["check"]["warnings"])


def test_raw_files_are_write_once_and_checksummed(cfg):
    s = run(cfg, FakeYahoo(), symbols=["INFY"])
    store = RawStore(cfg.data_dir())
    rec = store.records(s["download_id"])[0]
    with pytest.raises(WriteOnceError):
        store.save_files(s["download_id"], "INFY", {"bars.csv": b"x"})
    p = cfg.data_dir() / rec["files"][0]["file"]
    p.chmod(0o644)
    p.write_bytes(p.read_bytes() + b"\n")          # simulate tampering
    with pytest.raises(ValueError, match="checksum"):
        store.load_files(rec)


def test_repeated_downloads_get_new_ids(cfg):
    a = run(cfg, FakeYahoo(), symbols=["INFY"])["download_id"]
    b = run(cfg, FakeYahoo(), symbols=["INFY"])["download_id"]
    assert a != b
    assert RawStore(cfg.data_dir()).latest_complete_download(["INFY"]) == b
