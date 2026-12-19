"""Download individual symbols or the whole universe with retries, response checks and provenance.

Failures are recorded as FAILED (never as an empty dataset). Responses that fail the acceptance checks are
stored as REJECTED evidence. Only ACCEPTED responses are used by builds.
"""
from __future__ import annotations

import datetime as dt
import random
import time
from typing import Callable

from ..utils.env import capture_environment
from .checks import check_response
from .config import DataConfig, Instrument
from .raw_store import RawStore, utc_now
from .schema import ACCEPTED, FAILED
from .sources.base import EmptyResponseError, RateLimitError, SourceError, SymbolNotFoundError

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def requested_range(cfg: DataConfig, now_utc: dt.datetime) -> tuple[dt.date, dt.date, dt.date]:
    """(start, expected_end, end_exclusive). With end='latest' the request runs to tomorrow (IST) so that a
    completed same-day session is included; rule R1 later removes incomplete sessions."""
    start = cfg.period.start
    today_ist = now_utc.astimezone(IST).date()
    if cfg.period.end == "latest":
        expected_end = today_ist
    else:
        expected_end = min(cfg.period.end, today_ist)
    return start, expected_end, expected_end + dt.timedelta(days=1)


def download_symbol(source, inst: Instrument, *, cfg: DataConfig, store: RawStore, download_id: str,
                    is_index: bool, sleep: Callable[[float], None] = time.sleep,
                    now: Callable[[], dt.datetime] | None = None, log=print) -> dict:
    now = now or (lambda: utc_now())
    a = cfg.acquisition
    errors: list[dict] = []
    response = None
    for attempt in range(1, a.max_attempts + 1):
        t0 = now()
        start, expected_end, end_excl = requested_range(cfg, t0)
        try:
            response = source.fetch(inst.yahoo, start, end_excl, a.timeout_s)
            retrieved = now()
            break
        except RateLimitError as e:
            errors.append({"attempt": attempt, "kind": e.kind, "error": str(e)[:500], "utc": t0.isoformat()})
            wait = a.rate_limit_sleep_s
        except (SymbolNotFoundError, EmptyResponseError) as e:
            # Could be a genuine bad symbol or a transient Yahoo glitch: retry, then FAIL (never 'empty data')
            errors.append({"attempt": attempt, "kind": e.kind, "error": str(e)[:500], "utc": t0.isoformat()})
            wait = min(a.backoff_max_s, a.backoff_base_s * 2 ** (attempt - 1))
        except SourceError as e:
            errors.append({"attempt": attempt, "kind": e.kind, "error": str(e)[:500], "utc": t0.isoformat()})
            wait = min(a.backoff_max_s, a.backoff_base_s * 2 ** (attempt - 1)) * (1 + 0.25 * random.random())
        if attempt < a.max_attempts:
            log(f"  {inst.symbol}: attempt {attempt} failed ({errors[-1]['kind']}); retrying in {wait:.0f}s")
            sleep(wait)
    rec = {"download_id": download_id, "source": source.name, "method": source.method, "symbol": inst.symbol,
           "ticker": inst.yahoo, "is_index": is_index, "requested_start": start.isoformat(),
           "requested_end": expected_end.isoformat(), "attempts": len(errors) + (1 if response else 0),
           "attempt_errors": errors}
    if response is None:
        rec.update({"status": FAILED, "retrieved_utc": None, "files": [], "check": {
            "blocking": ["NO_RESPONSE"], "warnings": [], "stats": {}}})
        store.record(rec)
        return rec
    chk = check_response(response.parsed, symbol=inst.symbol, ticker=inst.yahoo, start=start,
                         expected_end=expected_end, is_index=is_index,
                         max_start_gap_days=a.checks.max_start_gap_days,
                         max_end_gap_days=a.checks.max_end_gap_days,
                         min_rows_per_year=a.checks.min_rows_per_year)
    files = store.save_files(download_id, inst.symbol, response.raw_files)
    st = chk.stats
    rec.update({
        "status": chk.status, "retrieved_utc": retrieved.isoformat(timespec="seconds"),
        "retrieved_ist": retrieved.astimezone(IST).isoformat(timespec="seconds"),
        "request": response.request, "actual_start": st.get("actual_start"), "actual_end": st.get("actual_end"),
        "n_rows": st.get("n_rows"), "columns": st.get("columns"), "missing_values": st.get("missing_values"),
        "files": files, "check": {"blocking": chk.blocking, "warnings": chk.warnings, "stats": st},
    })
    store.record(rec)
    return rec


def download_universe(cfg: DataConfig, *, symbols: list[str] | None = None, source=None,
                      store: RawStore | None = None, sleep: Callable[[float], None] = time.sleep,
                      log=print) -> dict:
    from .sources import get_source
    source = source or get_source(cfg.acquisition.method)
    store = store or RawStore(cfg.data_dir())
    targets = [x for x in cfg.universe.all if symbols is None or x.symbol in symbols]
    unknown = set(symbols or []) - {x.symbol for x in cfg.universe.all}
    if unknown:
        raise ValueError(f"symbols not in the approved universe: {sorted(unknown)}")
    did = store.new_download_id(source.method)
    started = utc_now()
    log(f"download {did}: {len(targets)} series via {source.method}")
    recs = []
    for k, inst in enumerate(targets):
        is_index = inst.symbol == cfg.universe.benchmark.symbol
        rec = download_symbol(source, inst, cfg=cfg, store=store, download_id=did, is_index=is_index,
                              sleep=sleep, log=log)
        log(f"  {inst.symbol:<11} {rec['status']:<8} rows={rec.get('n_rows')} "
            f"{rec.get('actual_start')}..{rec.get('actual_end')} {';'.join(rec['check']['blocking'])}")
        recs.append(rec)
        if k + 1 < len(targets):
            sleep(cfg.acquisition.pause_between_symbols_s)
    summary = {"download_id": did, "method": source.method, "started_utc": started.isoformat(timespec="seconds"),
               "finished_utc": utc_now().isoformat(timespec="seconds"), "config_hash": cfg.content_hash(),
               "symbols": [r["symbol"] for r in recs],
               "status": {r["symbol"]: r["status"] for r in recs},
               "complete": all(r["status"] == ACCEPTED for r in recs) and len(recs) == len(cfg.universe.all),
               "environment": capture_environment(cfg.root())}
    store.record_run(summary)
    return summary
