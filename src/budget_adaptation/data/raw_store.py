"""Immutable raw store and provenance manifests.

Layout (under the data directory):
    raw/yahoo/<download_id>/<SYMBOL>/<file>      files exactly as received (write-once)
    manifests/raw_downloads.jsonl                one line per (download_id, symbol): provenance + checks
    manifests/downloads.jsonl                    one line per download run (summary)

A download id is never reused and raw files are never overwritten (``WriteOnceError``).
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

from ..utils.hashing import sha256_bytes, sha256_file
from ..utils.io import append_jsonl, read_jsonl, write_once_bytes

RAW_MANIFEST = "raw_downloads.jsonl"
RUN_MANIFEST = "downloads.jsonl"


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


@dataclass
class RawStore:
    data_dir: Path

    @property
    def manifest_dir(self) -> Path:
        return Path(self.data_dir) / "manifests"

    def raw_dir(self, download_id: str, symbol: str | None = None) -> Path:
        p = Path(self.data_dir) / "raw" / "yahoo" / download_id
        return p / symbol if symbol else p

    def new_download_id(self, method: str, now: dt.datetime | None = None) -> str:
        now = now or utc_now()
        base = f"yahoo-{method}-{now.strftime('%Y%m%dT%H%M%SZ')}"
        did, k = base, 1
        while self.raw_dir(did).exists():
            k += 1
            did = f"{base}-{k}"
        self.raw_dir(did).mkdir(parents=True, exist_ok=False)
        return did

    def save_files(self, download_id: str, symbol: str, files: dict[str, bytes]) -> list[dict]:
        out = []
        for name, data in sorted(files.items()):
            p = write_once_bytes(self.raw_dir(download_id, symbol) / name, data)
            out.append({"file": p.relative_to(self.data_dir).as_posix(), "bytes": len(data),
                        "sha256": sha256_bytes(data)})
        return out

    def record(self, rec: dict) -> None:
        append_jsonl(self.manifest_dir / RAW_MANIFEST, rec)

    def record_run(self, rec: dict) -> None:
        append_jsonl(self.manifest_dir / RUN_MANIFEST, rec)

    def records(self, download_id: str | None = None) -> list[dict]:
        recs = read_jsonl(self.manifest_dir / RAW_MANIFEST)
        return [r for r in recs if download_id is None or r.get("download_id") == download_id]

    def runs(self) -> list[dict]:
        return read_jsonl(self.manifest_dir / RUN_MANIFEST)

    def load_files(self, rec: dict, verify: bool = True) -> dict[str, bytes]:
        """Read the raw files of one manifest record, verifying their SHA-256 against the manifest."""
        files = {}
        for f in rec.get("files", []):
            p = Path(self.data_dir) / f["file"]
            if verify and sha256_file(p) != f["sha256"]:
                raise ValueError(f"checksum mismatch for {p}: raw file changed after download")
            files[Path(f["file"]).name] = p.read_bytes()
        return files

    def latest_complete_download(self, symbols: list[str]) -> str | None:
        """Most recent download id in which every requested symbol was ACCEPTED."""
        by_id: dict[str, dict[str, str]] = {}
        order: list[str] = []
        for r in read_jsonl(self.manifest_dir / RAW_MANIFEST):
            did = r["download_id"]
            if did not in by_id:
                order.append(did)
            by_id.setdefault(did, {})[r["symbol"]] = r["status"]
        for did in reversed(order):
            st = by_id[did]
            if all(st.get(s) == "ACCEPTED" for s in symbols):
                return did
        return None
