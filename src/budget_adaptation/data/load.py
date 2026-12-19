"""Load an ACCEPTED download from the raw store into parsed per-symbol series (no cleaning)."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from .config import DataConfig
from .raw_store import RawStore
from .schema import ACCEPTED
from .sources import get_source
from .sources.base import ParsedRaw


@dataclass
class LoadedSeries:
    symbol: str
    is_index: bool
    parsed: ParsedRaw
    record: dict

    @property
    def retrieved_utc(self) -> dt.datetime:
        return dt.datetime.fromisoformat(self.record["retrieved_utc"])


def load_download(cfg: DataConfig, store: RawStore, download_id: str | None = None) -> tuple[str, dict[str, LoadedSeries]]:
    symbols = [x.symbol for x in cfg.universe.all]
    did = download_id or store.latest_complete_download(symbols)
    if did is None:
        raise FileNotFoundError("no download in which all 11 series were ACCEPTED; run `bama-data download` first")
    recs = {r["symbol"]: r for r in store.records(did)}
    missing = [s for s in symbols if recs.get(s, {}).get("status") != ACCEPTED]
    if missing:
        raise ValueError(f"download {did} is not usable: not ACCEPTED for {missing}")
    out = {}
    for s in symbols:
        rec = recs[s]
        files = store.load_files(rec, verify=True)
        parsed = get_source(rec["method"]).parse_raw(files)
        out[s] = LoadedSeries(symbol=s, is_index=(s == cfg.universe.benchmark.symbol), parsed=parsed, record=rec)
    return did, out
