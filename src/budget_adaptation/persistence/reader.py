"""``RunReader``: the read-only door to finished runs and tables (A-15 to A-17; specification section 10.4).

For the dashboard and for reports. It opens files for reading only, takes no lock and has no method that writes, deletes, fits or
runs anything. Every run is checked against its manifest before it is shown. Frames are new copies, so changing one changes nothing else.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from .jsonio import loads_strict
from .runs import COMPLETED, GROUND_TRUTH_REF, StorageError
from .runs_phase4 import COMPLIANCE, METRICS, TABLES, EnforcedRun, read_enforced_run


@dataclass(frozen=True)
class RunView:
    """One finished run."""
    _run: EnforcedRun

    @property
    def run_id(self) -> str:
        return self._run.run_id

    @property
    def key(self) -> dict:
        return dict(self._run.manifest["key"])

    @property
    def completed(self) -> bool:
        return self._run.status == COMPLETED

    @property
    def budget(self) -> dict:
        return dict(self._run.config["budget"])

    def metrics(self) -> dict:
        return self._run.json(METRICS)

    def compliance(self) -> dict:
        return self._run.json(COMPLIANCE)

    def change_points(self) -> list[int]:
        """Known changes of a synthetic stream. A real stream has none: its alarms are never a ground truth."""
        return list(self._run.json(GROUND_TRUTH_REF)["change_points"]) if self.key["data_kind"] == "synthetic" else []

    def frame(self, name: str) -> pd.DataFrame:
        """A copy of one stored table, with the values of the file."""
        if f"{name}.parquet" not in TABLES:
            raise StorageError(f"there is no table {name!r}")
        return pd.DataFrame({k: v.tolist() for k, v in self._run.table(name).items()})


class RunReader:
    """Reads one results folder of Version 1."""

    def __init__(self, root: str | Path):
        self._root = Path(root).resolve()
        if not self._root.is_dir():
            raise StorageError(f"no results folder: {self._root}")

    @property
    def root(self) -> Path:
        return self._root

    def _tables(self) -> Path:
        base = self._root / "aggregates" / "version1"
        if not (base / "current.json").is_file():
            raise StorageError("no tables have been built yet")
        return base / "tables" / loads_strict((base / "current.json").read_bytes().decode("utf-8"))["tables"]

    def summary(self) -> dict:
        return loads_strict((self._tables() / "summary.json").read_bytes().decode("utf-8"))

    def table_names(self) -> list[str]:
        return sorted(self.summary()["files"])

    def table(self, name: str) -> pd.DataFrame:
        """A table exactly as the engine wrote it. Its hash is compared with the summary first."""
        import hashlib
        import io
        known = self.summary()["files"]
        if name not in known:
            raise StorageError(f"there is no table {name!r}; known are {sorted(known)}")
        data = (self._tables() / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != known[name]:
            raise StorageError(f"{name} was changed after it was built")
        return pd.read_csv(io.BytesIO(data), keep_default_na=False, na_values=[""])

    def runs(self) -> pd.DataFrame:
        return self.table("runs.csv")

    def run(self, run_id: str) -> RunView:
        folder = self._root / run_id
        if folder.parent != self._root:
            raise StorageError(f"not a run of this folder: {run_id!r}")
        return RunView(read_enforced_run(folder))

    def figures(self) -> dict[str, Path]:
        """Name -> file of the static figures that belong to the current tables."""
        folder = self._root / "aggregates" / "version1" / "figures" / self._tables().name
        return {p.stem: p for p in sorted(folder.glob("*.png"))} if folder.is_dir() else {}


__all__ = ["RunReader", "RunView"]
