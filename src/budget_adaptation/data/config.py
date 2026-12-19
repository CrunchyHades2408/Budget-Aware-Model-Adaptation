"""Validated data configuration (configs/data.yaml)."""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..utils.hashing import stable_hash
from ..utils.paths import repo_root, resolve_data_dir


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Instrument(_Strict):
    symbol: str
    yahoo: str
    company: str
    sector: str


class Universe(_Strict):
    stocks: list[Instrument]
    benchmark: Instrument

    @model_validator(mode="after")
    def _unique(self) -> "Universe":
        syms = [s.symbol for s in self.stocks] + [self.benchmark.symbol]
        if len(set(syms)) != len(syms):
            raise ValueError("duplicate symbols in universe")
        return self

    @property
    def all(self) -> list[Instrument]:
        return [*self.stocks, self.benchmark]

    def by_symbol(self, symbol: str) -> Instrument:
        for x in self.all:
            if x.symbol == symbol:
                return x
        raise KeyError(symbol)


class Period(_Strict):
    start: dt.date
    end: dt.date | Literal["latest"] = "latest"


class Checks(_Strict):
    max_start_gap_days: int = 7
    max_end_gap_days: int = 7
    min_rows_per_year: int = 230


class Acquisition(_Strict):
    method: Literal["yfinance", "chart_api"] = "yfinance"
    max_attempts: int = Field(5, ge=1, le=20)
    backoff_base_s: float = 2.0
    backoff_max_s: float = 60.0
    rate_limit_sleep_s: float = 90.0
    pause_between_symbols_s: float = 1.5
    timeout_s: int = 30
    checks: Checks = Checks()


class CalendarCfg(_Strict):
    complete_after_ist: str = "16:00"
    special_sessions_file: str
    holidays_file: str
    suspect_low_volume_ratio: float = 0.25

    @field_validator("complete_after_ist")
    @classmethod
    def _hhmm(cls, v: str) -> str:
        dt.datetime.strptime(v, "%H:%M")
        return v


class CorporateActionsCfg(_Strict):
    registry_file: str
    nse_corporate_actions_glob: str


class NseCfg(_Strict):
    raw_glob: str


class ReturnsCfg(_Strict):
    tol_price_rel: float = 5e-4
    tol_index_rel: float = 1e-4
    tol_factor_log: float = 1e-3
    tol_dividend_abs: float = 0.005
    tol_adjclose_nondiv: float = 1e-4
    tol_adjclose_div_mult: float = 1.5
    tol_adjclose_div_add: float = 1e-4
    extreme_abs_return: float = 0.15


class FeaturesCfg(_Strict):
    set: Literal["core18_v1"] = "core18_v1"


class PartitionsCfg(_Strict):
    warmup_sessions: int = 30
    initial_pool_end: dt.date
    validation_start: dt.date
    validation_end: dt.date
    test_start: dt.date

    @model_validator(mode="after")
    def _ordered(self) -> "PartitionsCfg":
        if not (self.initial_pool_end < self.validation_start <= self.validation_end < self.test_start):
            raise ValueError("partition boundaries must be strictly ordered")
        return self


class Paths(_Strict):
    data_dir: str = "data"
    artifacts_dir: str = "artifacts"


class DataConfig(_Strict):
    schema_version: int
    paths: Paths
    universe: Universe
    period: Period
    acquisition: Acquisition
    calendar: CalendarCfg
    corporate_actions: CorporateActionsCfg
    nse: NseCfg
    returns: ReturnsCfg
    features: FeaturesCfg
    partitions: PartitionsCfg

    # resolved at load time (not part of the file)
    _root: Path | None = None
    _source: Path | None = None

    def root(self) -> Path:
        return self._root or repo_root()

    def data_dir(self, allow_onedrive: bool = False) -> Path:
        return resolve_data_dir(self.paths.data_dir, self.root(), allow_onedrive=allow_onedrive)

    def artifacts_dir(self) -> Path:
        p = Path(self.paths.artifacts_dir)
        return p if p.is_absolute() else self.root() / p

    def repo_path(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else self.root() / p

    def content_hash(self) -> str:
        return stable_hash(self.model_dump(mode="json"))


def load_config(path: str | Path | None = None, root: Path | None = None) -> DataConfig:
    root = Path(root) if root else repo_root()
    path = Path(path) if path else root / "configs" / "data.yaml"
    with Path(path).open(encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    cfg = DataConfig.model_validate(raw)
    cfg._root = root
    cfg._source = Path(path)
    return cfg
