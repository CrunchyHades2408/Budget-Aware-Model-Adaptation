"""Typed, deterministic Parquet tables for Phase 3 run outputs (A-47, A-57 / B-13, A-58 / B-14; Phase 3 M2.3).

Types: int64, float64, bool, UTF-8 string, date32. No timestamps, decimals or nested types, and no implicit casting.

Nullable-column contract (A-57):

* A nullable column is written and read as ``numpy.ma.MaskedArray``; a non-nullable column as a plain ``ndarray``.
* Read results carry a full boolean mask (never ``nomask``). At masked positions the underlying buffer, still
  reachable through ``.data``, holds a fixed placeholder (0, 0.0, False, "", 1970-01-01). **The mask is
  authoritative: values at masked positions must never be interpreted as observations.** Nulls are never turned
  into 0 or NaN, and integer columns stay int64.
* On write, values at masked positions are ignored (they become Parquet nulls). Unmasked NaN, +inf, -inf and NaT are
  rejected: a missing value is a masked entry, never NaN.

Table kinds (A-57): a *deterministic* table contains only deterministic columns and the whole file takes part in
byte identity; a *measurement* table has at least one deterministic column and at least one measured or provenance
column, and only its deterministic columns take part in identity, through ``deterministic_digest``.

Writing uses ``pyarrow.parquet.ParquetWriter`` with every writer option set explicitly (``PARQUET_WRITER_OPTIONS``),
``store_schema=False`` and exactly four footer keys added with ``add_key_value_metadata`` (M2 D-4, D-7). Two
compression variants exist, zstd level 3 and uncompressed; ``SELECTED_PARQUET_VARIANT`` stays ``None`` until the M2.4
determinism evidence from Linux and Windows has been reviewed, and a call without an explicit variant raises
``VariantSelectionPending``. Reads go only through ``ParquetFile.read(use_threads=False)`` (M2 D-5): on Linux with
pyarrow 26.0.1, ``pq.read_table(..., use_threads=True)`` (the dataset reader) was observed to abort the interpreter
intermittently at exit, while ``ParquetFile.read`` and unthreaded reads did not (observed behaviour in this
environment, not a confirmed general defect). Pandas is not used.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from ..utils.hashing import sha256_bytes
from ..utils.io import write_once_bytes


class ColumnType(str, Enum):
    INT64 = "int64"
    FLOAT64 = "float64"
    BOOL = "bool"
    STRING = "string"
    DATE32 = "date32"


class ColumnClass(str, Enum):
    DETERMINISTIC = "deterministic"
    MEASURED = "measured"
    PROVENANCE = "provenance"


class TableKind(str, Enum):
    DETERMINISTIC = "deterministic"
    MEASUREMENT = "measurement"


class ParquetVariant(str, Enum):
    ZSTD3 = "zstd3"
    NONE = "none"


class TableError(ValueError):
    """Invalid schema definition or column data."""


class SchemaMismatchError(TableError):
    """A Parquet file or buffer does not match the expected schema or footer."""


class VariantSelectionPending(RuntimeError):
    """No Parquet variant was given and none has been selected yet (selection follows the M2.4 evidence)."""


_ARROW_TYPES = {ColumnType.INT64: pa.int64(), ColumnType.FLOAT64: pa.float64(), ColumnType.BOOL: pa.bool_(),
                ColumnType.STRING: pa.string(), ColumnType.DATE32: pa.date32()}
_NUMPY_DTYPES = {ColumnType.INT64: np.dtype("int64"), ColumnType.FLOAT64: np.dtype("float64"),
                 ColumnType.BOOL: np.dtype("bool"), ColumnType.STRING: np.dtype("object"),
                 ColumnType.DATE32: np.dtype("datetime64[D]")}
# Values under the mask of a nullable column after a read (M2 D-8). Never observations.
PLACEHOLDERS = MappingProxyType({ColumnType.INT64: np.int64(0), ColumnType.FLOAT64: np.float64(0.0),
                                 ColumnType.BOOL: np.bool_(False), ColumnType.STRING: "",
                                 ColumnType.DATE32: np.datetime64("1970-01-01", "D")})
_ARROW_PLACEHOLDERS = {ColumnType.INT64: pa.scalar(0, pa.int64()), ColumnType.FLOAT64: pa.scalar(0.0, pa.float64()),
                       ColumnType.BOOL: pa.scalar(False, pa.bool_()), ColumnType.STRING: pa.scalar("", pa.string()),
                       ColumnType.DATE32: pa.scalar(0, pa.int32()).cast(pa.date32())}

# Every pyarrow 26.0.1 writer option, set explicitly (compression and its level come from the variant).
PARQUET_WRITER_OPTIONS = MappingProxyType({
    "version": "2.6", "data_page_version": "1.0", "data_page_size": 1_048_576, "max_rows_per_page": 20_000,
    "write_batch_size": 1_024, "use_dictionary": True, "dictionary_pagesize_limit": 1_048_576,
    "write_statistics": True, "use_byte_stream_split": False, "column_encoding": None, "store_schema": False,
    "write_page_index": False, "write_page_checksum": False, "bloom_filter_options": None, "sorting_columns": None,
    "use_content_defined_chunking": False, "use_compliant_nested_type": True, "store_decimal_as_integer": False,
    "write_time_adjusted_to_utc": False, "coerce_timestamps": None, "use_deprecated_int96_timestamps": None,
    "allow_truncated_timestamps": False, "flavor": None, "filesystem": None, "encryption_properties": None,
    "writer_engine_version": None,
})
PARQUET_VARIANT_OPTIONS = MappingProxyType({
    ParquetVariant.ZSTD3: MappingProxyType({"compression": "zstd", "compression_level": 3}),
    ParquetVariant.NONE: MappingProxyType({"compression": "none", "compression_level": None}),
})
ROW_GROUP_SIZE = 1_048_576
FOOTER_KEYS = ("bama.schema_name", "bama.schema_version", "bama.table_kind", "bama.column_classes")
# Stays None throughout M2.3; set only after the M2.4 Linux and Windows determinism evidence (A-57).
SELECTED_PARQUET_VARIANT: ParquetVariant | None = None

_NAME = re.compile(r"^[a-z][a-z0-9_]*$")

Columns = Mapping[str, "np.ndarray | np.ma.MaskedArray"]


# ------------------------------------------------------------------------------------------------- schema
@dataclass(frozen=True)
class ColumnSpec:
    name: str
    type: ColumnType
    nullable: bool
    column_class: ColumnClass

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME.match(self.name):
            raise TableError(f"invalid column name {self.name!r} (expected {_NAME.pattern})")
        if not isinstance(self.type, ColumnType):
            raise TableError(f"column {self.name}: type must be a ColumnType, got {self.type!r}")
        if type(self.nullable) is not bool:
            raise TableError(f"column {self.name}: nullable must be a bool")
        if not isinstance(self.column_class, ColumnClass):
            raise TableError(f"column {self.name}: column_class must be a ColumnClass, got {self.column_class!r}")


@dataclass(frozen=True)
class TableSchema:
    name: str
    version: int
    kind: TableKind
    columns: tuple[ColumnSpec, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME.match(self.name):
            raise TableError(f"invalid table name {self.name!r} (expected {_NAME.pattern})")
        if type(self.version) is not int or self.version < 1:
            raise TableError(f"table {self.name}: version must be an int >= 1")
        if not isinstance(self.kind, TableKind):
            raise TableError(f"table {self.name}: kind must be a TableKind")
        if not isinstance(self.columns, tuple) or not self.columns:
            raise TableError(f"table {self.name}: columns must be a non-empty tuple of ColumnSpec")
        if not all(isinstance(c, ColumnSpec) for c in self.columns):
            raise TableError(f"table {self.name}: every column must be a ColumnSpec")
        names = [c.name for c in self.columns]
        if len(set(names)) != len(names):
            raise TableError(f"table {self.name}: duplicate column names")
        classes = {c.column_class for c in self.columns}
        if self.kind is TableKind.DETERMINISTIC and classes != {ColumnClass.DETERMINISTIC}:
            raise TableError(f"table {self.name}: a deterministic table may contain only deterministic columns")
        if self.kind is TableKind.MEASUREMENT:
            if ColumnClass.DETERMINISTIC not in classes:
                raise TableError(f"table {self.name}: a measurement table needs at least one deterministic column")
            if not classes & {ColumnClass.MEASURED, ColumnClass.PROVENANCE}:
                raise TableError(f"table {self.name}: a measurement table needs at least one measured or "
                                 "provenance column")

    def names(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.columns)

    def deterministic_columns(self) -> tuple[ColumnSpec, ...]:
        return tuple(c for c in self.columns if c.column_class is ColumnClass.DETERMINISTIC)

    def arrow_schema(self) -> pa.Schema:
        return pa.schema([pa.field(c.name, _ARROW_TYPES[c.type], nullable=c.nullable) for c in self.columns])

    def footer_metadata(self) -> dict[str, str]:
        classes = {c.name: c.column_class.value for c in self.columns}
        return {"bama.schema_name": self.name, "bama.schema_version": str(self.version),
                "bama.table_kind": self.kind.value,
                "bama.column_classes": json.dumps(classes, sort_keys=True, separators=(",", ":"))}

    def projection(self) -> "TableSchema":
        """The deterministic columns only, as a deterministic table."""
        return TableSchema(self.name, self.version, TableKind.DETERMINISTIC, self.deterministic_columns())


# ---------------------------------------------------------------------------------------- validation
def _validate_column(spec: ColumnSpec, value: object) -> tuple[np.ndarray, np.ndarray | None]:
    """Return (data, mask) for a valid column; mask is None for non-nullable columns."""
    name = spec.name
    if spec.nullable:
        if not isinstance(value, np.ma.MaskedArray):
            raise TableError(f"column {name}: nullable columns must be numpy.ma.MaskedArray, got "
                             f"{type(value).__name__}")
        data = np.ma.getdata(value)
        mask = np.ma.getmaskarray(value).astype(bool, copy=False)
    else:
        if isinstance(value, np.ma.MaskedArray) or not isinstance(value, np.ndarray):
            raise TableError(f"column {name}: non-nullable columns must be a plain numpy.ndarray, got "
                             f"{type(value).__name__}")
        data, mask = value, None
    if data.ndim != 1:
        raise TableError(f"column {name}: expected a 1-D array, got {data.ndim}-D")
    expected = _NUMPY_DTYPES[spec.type]
    if data.dtype != expected:
        raise TableError(f"column {name}: dtype {data.dtype} does not match {spec.type.value} (requires "
                         f"{expected}; no implicit casting)")
    observed = data if mask is None else data[~mask]
    if spec.type is ColumnType.FLOAT64 and not np.all(np.isfinite(observed)):
        raise TableError(f"column {name}: NaN or infinity in an unmasked position (a missing value must be masked)")
    if spec.type is ColumnType.DATE32 and np.any(np.isnat(observed)):
        raise TableError(f"column {name}: NaT in an unmasked position (a missing value must be masked)")
    if spec.type is ColumnType.STRING:
        for i, s in enumerate(observed):
            if type(s) is not str:
                raise TableError(f"column {name}: entry {i} of the unmasked values is {type(s).__name__}, not str")
            try:
                s.encode("utf-8")
            except UnicodeEncodeError as e:
                raise TableError(f"column {name}: entry {i} of the unmasked values is not valid UTF-8 text") from e
    return data, mask


def validate_columns(schema: TableSchema, columns: Columns) -> int:
    """Validate ``columns`` against ``schema``; return the row count. Raises ``TableError``."""
    if not isinstance(schema, TableSchema):
        raise TableError("schema must be a TableSchema")
    missing = [n for n in schema.names() if n not in columns]
    extra = sorted(set(columns) - set(schema.names()))
    if missing or extra:
        raise TableError(f"table {schema.name}: missing columns {missing}, unexpected columns {extra}")
    lengths = set()
    for spec in schema.columns:
        data, _ = _validate_column(spec, columns[spec.name])
        lengths.add(len(data))
    if len(lengths) != 1:
        raise TableError(f"table {schema.name}: columns have different lengths {sorted(lengths)}")
    return lengths.pop()


# ----------------------------------------------------------------------------------------------- writing
def _variant(variant: ParquetVariant | None) -> ParquetVariant:
    chosen = variant if variant is not None else SELECTED_PARQUET_VARIANT
    if chosen is None:
        raise VariantSelectionPending("no Parquet variant selected yet (M2.4 evidence pending); pass variant= "
                                      "explicitly")
    if not isinstance(chosen, ParquetVariant):
        raise TableError(f"variant must be a ParquetVariant, got {chosen!r}")
    return chosen


def _arrow_table(schema: TableSchema, columns: Columns) -> pa.Table:
    arrays = []
    for spec in schema.columns:
        data, mask = _validate_column(spec, columns[spec.name])
        if spec.type is ColumnType.STRING and mask is not None and mask.any():
            data = data.copy()
            data[mask] = ""                       # masked values are ignored; keep the buffer convertible
        arrays.append(pa.array(data, type=_ARROW_TYPES[spec.type], mask=mask))
    return pa.Table.from_arrays(arrays, schema=schema.arrow_schema())


def table_bytes(schema: TableSchema, columns: Columns, *, variant: ParquetVariant | None = None) -> bytes:
    """Serialise ``columns`` as a Parquet file in memory (see the module docstring for settings)."""
    chosen = _variant(variant)
    validate_columns(schema, columns)
    table = _arrow_table(schema, columns)
    sink = pa.BufferOutputStream()
    writer = pq.ParquetWriter(sink, schema.arrow_schema(), **PARQUET_WRITER_OPTIONS,
                              **PARQUET_VARIANT_OPTIONS[chosen])
    try:
        writer.write_table(table, row_group_size=ROW_GROUP_SIZE)
        writer.add_key_value_metadata(schema.footer_metadata())
    finally:
        writer.close()
    return sink.getvalue().to_pybytes()


def write_table(path: str | Path, schema: TableSchema, columns: Columns, *,
                variant: ParquetVariant | None = None) -> Path:
    """Write the table once (``utils.io.write_once_bytes``); never overwrites."""
    return write_once_bytes(Path(path), table_bytes(schema, columns, variant=variant))


# ----------------------------------------------------------------------------------------------- reading
def _metadata(data: bytes) -> pq.FileMetaData:
    try:
        return pq.read_metadata(pa.BufferReader(data))
    except (pa.ArrowException, OSError) as e:
        raise SchemaMismatchError(f"not a readable Parquet file: {e}") from e


def _check_footer(schema: TableSchema, meta: pq.FileMetaData) -> None:
    kv = {k.decode("utf-8"): v.decode("utf-8") for k, v in (meta.metadata or {}).items()}
    if set(kv) != set(FOOTER_KEYS):
        raise SchemaMismatchError(f"footer keys {sorted(kv)} differ from {list(FOOTER_KEYS)}")
    expected = schema.footer_metadata()
    for key in FOOTER_KEYS:
        if kv[key] != expected[key]:
            raise SchemaMismatchError(f"footer {key} is {kv[key]!r}, expected {expected[key]!r}")
    rows, groups = meta.num_rows, meta.num_row_groups
    if (rows > 0 and groups != 1) or (rows == 0 and groups not in (0, 1)):
        raise SchemaMismatchError(f"{groups} row groups for {rows} rows (expected one row group)")


def read_table_bytes(data: bytes, schema: TableSchema) -> dict[str, np.ndarray | np.ma.MaskedArray]:
    """Read a table written by ``table_bytes`` and check it against ``schema`` (single-threaded)."""
    meta = _metadata(data)
    _check_footer(schema, meta)
    table = pq.ParquetFile(pa.BufferReader(data)).read(use_threads=False)
    got = [(f.name, f.type, f.nullable) for f in table.schema]
    want = [(f.name, f.type, f.nullable) for f in schema.arrow_schema()]
    if got != want:
        raise SchemaMismatchError(f"columns {got} differ from the expected {want}")
    out: dict[str, np.ndarray | np.ma.MaskedArray] = {}
    for spec in schema.columns:
        col = table.column(spec.name).combine_chunks()
        nulls = col.null_count
        if not spec.nullable and nulls:
            raise SchemaMismatchError(f"column {spec.name}: {nulls} nulls in a non-nullable column")
        filled = pc.fill_null(col, _ARROW_PLACEHOLDERS[spec.type]) if nulls else col
        values = filled.to_numpy(zero_copy_only=False)
        if spec.type is ColumnType.STRING:
            values = np.asarray(values, dtype=object)
        values = np.array(values, dtype=_NUMPY_DTYPES[spec.type], copy=True)
        if values.dtype != _NUMPY_DTYPES[spec.type]:                       # pragma: no cover - defensive
            raise SchemaMismatchError(f"column {spec.name}: read as {values.dtype}")
        if spec.nullable:
            mask = np.array(col.is_null().to_numpy(zero_copy_only=False), dtype=bool, copy=True)
            out[spec.name] = np.ma.MaskedArray(values, mask=mask)
        else:
            out[spec.name] = values
    return out


def read_table(path: str | Path, schema: TableSchema) -> dict[str, np.ndarray | np.ma.MaskedArray]:
    """Read a table file (into memory, no memory map) and check it against ``schema``."""
    return read_table_bytes(Path(path).read_bytes(), schema)


def footer_summary(source: str | Path | bytes) -> dict:
    """Footer facts for audits: created_by, key-value metadata, rows, row groups and per-column chunk details."""
    data = source if isinstance(source, (bytes, bytearray)) else Path(source).read_bytes()
    meta = _metadata(bytes(data))
    columns = []
    for rg in range(meta.num_row_groups):
        group = meta.row_group(rg)
        for i in range(group.num_columns):
            c = group.column(i)
            columns.append({"row_group": rg, "path": c.path_in_schema, "physical_type": c.physical_type,
                            "compression": c.compression, "encodings": list(c.encodings),
                            "has_statistics": c.is_stats_set, "num_values": c.num_values})
    return {"created_by": meta.created_by,
            "metadata": {k.decode("utf-8"): v.decode("utf-8") for k, v in (meta.metadata or {}).items()},
            "num_rows": meta.num_rows, "num_row_groups": meta.num_row_groups, "columns": columns}


# --------------------------------------------------------------------------------- deterministic projection
def deterministic_projection_bytes(schema: TableSchema, columns: Columns, *,
                                   variant: ParquetVariant | None = None) -> bytes:
    """Parquet bytes of the deterministic columns only (schema order, projected schema footer)."""
    validate_columns(schema, columns)
    projected = schema.projection()
    return table_bytes(projected, {n: columns[n] for n in projected.names()}, variant=variant)


def deterministic_digest(schema: TableSchema, columns: Columns, *, variant: ParquetVariant | None = None) -> str:
    """SHA-256 of the deterministic projection; for a deterministic table this is the file's own SHA-256."""
    return sha256_bytes(deterministic_projection_bytes(schema, columns, variant=variant))
