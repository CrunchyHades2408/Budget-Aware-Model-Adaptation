"""End-to-end pipeline on controlled synthetic raw files (offline)."""
import datetime as dt
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from budget_adaptation.data.cli import main as cli_main
from budget_adaptation.data.diagnostics import make_diagnostics
from budget_adaptation.data.pipeline import STAGES, build
from budget_adaptation.data.raw_store import RawStore
from budget_adaptation.data.schema import USABLE_STATUSES
from budget_adaptation.utils.hashing import sha256_file
from tests.fixtures import synth

EXPECTED = {
    (synth.DEFECT[0], "INFY"): "MISSING_DATA",
    (synth.HBL[0], "MARUTI"): "MISSING_DATA",
    (synth.DIV_OK[0], "SUNPHARMA"): "UNVERIFIED",
    (synth.DIV_BAD[0], "HINDUNILVR"): "MISSING_DIVIDEND_INCONSISTENT",
    (synth.SPLIT[0], "LT"): "MISSING_UNVERIFIED_EVENT",
    (synth.RIGHTS[0], "TATASTEEL"): "MISSING_UNVERIFIED_EVENT",
}


@pytest.fixture
def built(cfg, downloaded):
    return build(cfg, log=lambda *a: None)


def test_all_outputs_written(built):
    d = built.build_dir
    for f in ["raw_quality_issues.csv", "calendar.csv", "clean_panel.csv", "exclusions.csv", "aligned_sessions.csv",
              "corporate_action_events.csv", "session_event_classes.csv", "nse_evidence.csv", "returns.csv",
              "nifty.csv", "features.csv", "feature_specs.json", "partitions.json", "build_manifest.json",
              "reports/data_quality_report.md", "reports/data_quality_report.json",
              "reports/corporate_action_audit.md", "reports/corporate_action_audit.json"]:
        assert (d / f).exists(), f
    m = json.loads((d / "build_manifest.json").read_text())
    assert m["stages_completed"] == STAGES
    for name, h in m["files"].items():
        assert sha256_file(d / name) == h


def test_injected_anomalies_get_the_expected_status(built):
    r = pd.read_csv(built.build_dir / "returns.csv", parse_dates=["date"]).set_index(["date", "symbol"])
    for (d, s), status in EXPECTED.items():
        assert r.loc[(pd.Timestamp(d), s), "status"] == status, (d, s)
    # the session after a defect has no return either (no two-session returns)
    nxt = r.xs("INFY", level="symbol").index
    after = nxt[nxt > pd.Timestamp(synth.DEFECT[0])][0]
    assert r.loc[(after, "INFY"), "status"] == "MISSING_DATA"
    assert set(r["status"]) <= {"UNVERIFIED", "MISSING_DATA", "MISSING_UNVERIFIED_EVENT", "MISSING_DIVIDEND_INCONSISTENT"}
    assert not (r["status"] == "VERIFIED").any(), "nothing is VERIFIED without NSE evidence"
    usable = r["status"].isin(USABLE_STATUSES)
    assert r.loc[usable, "r_tr"].notna().all() and r.loc[~usable, "r_tr"].isna().all()


def test_nifty_gap_excludes_origins_for_every_stock(built):
    f = pd.read_csv(built.build_dir / "features.csv", parse_dates=["date"])
    g = f[f["date"] == pd.Timestamp(synth.NIFTY_NULL)]
    assert len(g) == 10 and (~g["origin_ok"]).all()
    assert g["exclusion_reason"].str.contains("NIFTY").all()


def test_partitions_and_evaluation_mask(built):
    f = pd.read_csv(built.build_dir / "features.csv", parse_dates=["date"])
    assert (f.loc[f["partition"] == "warmup", "origin_ok"] == False).all()  # noqa: E712
    ok = f[f["origin_ok"]]
    assert ok[["target"] + [c for c in f.columns if c.startswith(("r_", "mkt_", "beta", "ma20", "log", "dlog", "hl_"))]] \
        .notna().all().all()
    by_date = f.groupby("date")["partition"].nunique()
    assert (by_date == 1).all(), "one partition per session for all stocks"


def test_raw_data_untouched_and_rebuild_reproducible(cfg, built):
    store = RawStore(cfg.data_dir())
    recs = store.records(built.summary["download_id"])
    for r in recs:
        store.load_files(r, verify=True)                       # raises if any raw byte changed
    again = build(cfg, log=lambda *a: None)
    assert again.build_id != built.build_id and built.build_dir.exists()
    for f in ["returns.csv", "features.csv", "calendar.csv", "clean_panel.csv"]:
        assert sha256_file(again.build_dir / f) == sha256_file(built.build_dir / f), f


def test_calendar_file_change_changes_build_hash(cfg, built):
    """A calendar change (e.g. P-36 adding Muhurat sessions) must give a different build-ID suffix and be recorded
    in the manifest, even though data.yaml itself is unchanged (pipeline >= 1.1.2)."""
    suffix = built.build_id.rsplit("-", 1)[1]
    same = build(cfg, log=lambda *a: None)
    assert same.build_id.rsplit("-", 1)[1] == suffix                      # same inputs -> same suffix
    special = Path(cfg.repo_path(cfg.calendar.special_sessions_file))
    special.write_text(special.read_text() + "2015-08-20,muhurat,yes,SYNTHETIC,unverified,test\n")
    changed = build(cfg, log=lambda *a: None)
    assert changed.build_id.rsplit("-", 1)[1] != suffix
    files = {f["file"]: f["sha256"] for f in changed.summary["config_files"]}
    assert any(v == sha256_file(special) for v in files.values())
    assert built.build_dir.exists() and same.build_dir.exists()          # earlier builds kept


def test_partial_stage_builds(cfg, downloaded):
    r = build(cfg, until="clean", log=lambda *a: None)
    assert r.summary["stages_completed"] == ["validate", "calendar", "clean"]
    assert (r.build_dir / "clean_panel.csv").exists() and not (r.build_dir / "returns.csv").exists()
    assert (r.build_dir / "reports" / "data_quality_report.md").exists()


def _write_bhavcopies(cfg, dates, symbols=("LT", "ICICIBANK")):
    """SYNTHETIC NSE bhavcopies on the raw (traded) share basis. The previous-close field is the raw close of
    the previous NSE trading day: NSE does NOT adjust it on ex-dates (observed on 8 real event days, P-37)."""
    import io, zipfile
    u = synth.make_universe()
    nse_dir = cfg.data_dir() / "raw" / "nse" / "manual"
    nse_dir.mkdir(parents=True, exist_ok=True)

    def raw_factor(sym, d):
        return 2.0 if (sym == "LT" and d < synth.SPLIT[0]) else 1.0

    for d in dates:
        rows = ["TradDt,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,LastPric,PrvsClsgPric,TtlTradgVol"]
        for sym in symbols:
            b = u[sym]["bars"].drop_duplicates("date").set_index("date")
            i = list(b.index).index(d)
            prev = b.index[i - 1]
            close = b.loc[d, "close"] * raw_factor(sym, d)
            pclose = b.loc[prev, "close"] * raw_factor(sym, prev)                    # unadjusted
            rows.append(f"{d.isoformat()},{sym},EQ,1,1,1,{float(close):.10f},{float(close):.10f},"
                        f"{float(pclose):.10f},{float(b.loc[d, 'volume']) * raw_factor(sym, d):.0f}")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("x.csv", "\n".join(rows) + "\n")
        (nse_dir / f"BhavCopy_NSE_CM_0_0_0_{d.strftime('%Y%m%d')}_F_0000.csv.zip").write_bytes(buf.getvalue())


def test_nse_evidence_labels_records_p37_p38(cfg, downloaded):
    """Return-level verdicts on ordinary days; the split day stays excluded because its terms come from Yahoo only."""
    _write_bhavcopies(cfg, [dt.date(2015, 6, 12), synth.SPLIT[0], dt.date(2015, 6, 16)])
    r = build(cfg, log=lambda *a: None)
    ret = pd.read_csv(r.build_dir / "returns.csv", parse_dates=["date"]).set_index(["date", "symbol"])
    split = ret.loc[(pd.Timestamp(synth.SPLIT[0]), "LT")]
    assert split["status"] == "MISSING_UNVERIFIED_EVENT"                 # Yahoo-only terms: never VERIFIED (P-38)
    assert "FACTOR_MATCH_UNOFFICIAL" in split["flags"] and np.isnan(split["r_tr"])
    assert ret.loc[(pd.Timestamp("2015-06-15"), "ICICIBANK"), "status"] == "VERIFIED"   # file pair 12 -> 15 Jun
    assert ret.loc[(pd.Timestamp("2015-06-16"), "ICICIBANK"), "status"] == "VERIFIED"
    assert ret.loc[(pd.Timestamp("2015-06-16"), "LT"), "status"] == "VERIFIED"
    assert ret.loc[(pd.Timestamp("2015-06-17"), "ICICIBANK"), "status"] == "UNVERIFIED"   # no NSE file
    assert ret.loc[(pd.Timestamp(synth.RIGHTS[0]), "TATASTEEL"), "status"] == "MISSING_UNVERIFIED_EVENT"
    ev = pd.read_csv(r.build_dir / "nse_evidence.csv")
    lt12 = ev[(ev["symbol"] == "LT") & (ev["date"] == "2015-06-12")].iloc[0]
    assert "PRICE_BASIS_DIFF" not in str(lt12["diag_flags"])         # Yahoo split factor converts the level back
    # provenance is serialized canonically on every OS: relative to the data directory, '/'-separated (B-12)
    assert ev["nse_source_file"].str.startswith("raw/nse/manual/").all()
    assert not ev["nse_source_file"].str.contains("\\", regex=False).any()
    assert ev["nse_source_sha256"].str.fullmatch(r"[0-9a-f]{64}").all()
    manifest = json.loads((r.build_dir / "build_manifest.json").read_text())
    nse_files = manifest["adjust"]["nse_files"]
    assert nse_files and all(f["file"].startswith("raw/nse/manual/") and "\\" not in f["file"] for f in nse_files)
    for f in nse_files:                                   # SHA-256 provenance still verifies against the raw file
        assert hashlib.sha256((cfg.data_dir() / f["file"]).read_bytes()).hexdigest() == f["sha256"]
    assert (r.build_dir / "corporate_action_registry_checks.csv").exists()


def test_event_verified_only_with_official_document_on_file(cfg, downloaded, tmp_path):
    """P-38: the same split day becomes VERIFIED only when an official NSE document is on file with its SHA-256;
    a hash mismatch or a missing file keeps it excluded."""
    import hashlib
    _write_bhavcopies(cfg, [dt.date(2015, 6, 12), synth.SPLIT[0]])
    doc = cfg.data_dir() / "raw" / "nse" / "circulars" / "SYNTHETIC_LT_split_circular.pdf"
    doc.parent.mkdir(parents=True)
    doc.write_bytes(b"%PDF-1.4 SYNTHETIC TEST DOCUMENT - not an NSE circular")
    sha = hashlib.sha256(doc.read_bytes()).hexdigest()
    hdr = Path(cfg.corporate_actions.registry_file).read_text().splitlines()[0]

    def registry(sha_value):
        Path(cfg.corporate_actions.registry_file).write_text(
            hdr + "\nLT,2015-06-15,split,2:1,2,1,,split_ratio,,,,0.5,nse_official,official_document_on_file,"
            f"SYNTHETIC circular,raw/nse/circulars/SYNTHETIC_LT_split_circular.pdf,{sha_value},,\n")

    registry(sha)
    r = build(cfg, log=lambda *a: None)
    ret = pd.read_csv(r.build_dir / "returns.csv", parse_dates=["date"]).set_index(["date", "symbol"])
    assert ret.loc[(pd.Timestamp(synth.SPLIT[0]), "LT"), "status"] == "VERIFIED"
    registry("0" * 64)                                                    # wrong hash -> not on file in effect
    r2 = build(cfg, log=lambda *a: None)
    ret2 = pd.read_csv(r2.build_dir / "returns.csv", parse_dates=["date"]).set_index(["date", "symbol"])
    assert ret2.loc[(pd.Timestamp(synth.SPLIT[0]), "LT"), "status"] == "MISSING_UNVERIFIED_EVENT"
    chk = pd.read_csv(r2.build_dir / "corporate_action_registry_checks.csv")
    assert chk.loc[chk["symbol"] == "LT", "effective_evidence"].iloc[0] == "official_cited_not_on_file"


def test_cli_build_and_diagnostics(cfg, downloaded, capsys):
    assert cli_main(["--config", str(cfg._source), "build"]) == 0
    out = capsys.readouterr().out
    bid = [l.split(": ")[1] for l in out.splitlines() if l.startswith("build_id")][0]
    d = make_diagnostics(cfg.data_dir() / "processed" / bid)
    pngs = sorted(p.name for p in d.glob("*.png"))
    assert len(pngs) == 6
    assert json.loads((d / "diagnostics_summary.json").read_text())["stats"]
    assert cli_main(["--config", str(cfg._source), "show", "--build-id", bid]) == 0


def test_build_refuses_incomplete_download(cfg, fake, no_sleep, monkeypatch):
    from budget_adaptation.data import acquire
    monkeypatch.setattr(acquire, "utc_now", lambda: dt.datetime(2015, 7, 31, 12, 0, tzinfo=dt.timezone.utc))
    acquire.download_universe(cfg, source=fake, symbols=["INFY"], sleep=no_sleep[1], log=lambda *a: None)
    with pytest.raises(FileNotFoundError):
        build(cfg, log=lambda *a: None)
