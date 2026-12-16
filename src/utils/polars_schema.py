import re
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

import polars as pl

if TYPE_CHECKING:
    from polars._typing import PolarsDataType


def to_snake(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", name).lower()


def _instance(dtype: PolarsDataType) -> pl.DataType:
    """A type given as a class (pl.Date) as an instance of it. pl.Schema makes one of its
    columns' types, but the fields of a pl.Struct stay as they were given."""
    return dtype() if isinstance(dtype, type) else dtype


def _json_dtype(dtype: PolarsDataType) -> pl.DataType:
    """Replace Date/Datetime with String recursively for raw JSON dict construction."""
    dtype = _instance(dtype)
    if isinstance(dtype, (pl.Date, pl.Datetime)):
        return pl.String()
    if isinstance(dtype, pl.List):
        return pl.List(_json_dtype(dtype.inner))
    if isinstance(dtype, pl.Struct):
        return pl.Struct(
            {field.name: _json_dtype(field.dtype) for field in dtype.fields}
        )
    return dtype


def _has_temporal(dtype: PolarsDataType) -> bool:
    dtype = _instance(dtype)
    if isinstance(dtype, (pl.Date, pl.Datetime)):
        return True
    if isinstance(dtype, pl.List):
        return _has_temporal(dtype.inner)
    if isinstance(dtype, pl.Struct):
        return any(_has_temporal(field.dtype) for field in dtype.fields)
    return False


def _parse_temporal(expr: pl.Expr, dtype: PolarsDataType) -> pl.Expr:
    dtype = _instance(dtype)
    if isinstance(dtype, pl.Date):
        return expr.str.to_date()
    if isinstance(dtype, pl.Datetime):
        if dtype.time_zone is None:
            # Strip trailing "Z" / offset when the API sends one on a naive target column.
            return expr.str.replace(r"(Z|[+-]\d{2}:\d{2})$", "").str.to_datetime(
                time_unit=dtype.time_unit
            )
        return expr.str.to_datetime(
            time_unit=dtype.time_unit, time_zone=dtype.time_zone
        )
    if isinstance(dtype, pl.List):
        if _has_temporal(dtype.inner):
            return expr.list.eval(_parse_temporal(pl.element(), dtype.inner))
        return expr
    if isinstance(dtype, pl.Struct):
        if _has_temporal(dtype):
            # Preserve struct-level NULL instead of turning it into {null, null, ...}.
            return pl.when(expr.is_not_null()).then(
                pl.struct(
                    _parse_temporal(expr.struct.field(f.name), f.dtype).alias(f.name)
                    for f in dtype.fields
                )
            )
        return expr
    return expr


def from_json(
    data: Sequence[Mapping[str, Any]] | Mapping[str, Any],
    target_schema: pl.Schema,
    *,
    snake_case: bool = True,
) -> pl.DataFrame:
    """Build a Polars DataFrame from raw JSON records using an explicit target schema.

    Handles both a list of dicts and a single dict (wrapped into a 1-row list), avoids
    Polars' 100-row / first-struct-element inference cutoffs, parses ISO Date/Datetime
    strings (including nested ones), and converts top-level column names to snake_case.
    """
    records = [data] if isinstance(data, Mapping) else data
    raw_schema = pl.Schema(
        {name: _json_dtype(dtype) for name, dtype in target_schema.items()}
    )
    df = pl.DataFrame(records, schema=raw_schema)
    exprs = [
        (
            _parse_temporal(pl.col(name), dtype)
            if _has_temporal(dtype)
            else pl.col(name)
        ).alias(to_snake(name) if snake_case else name)
        for name, dtype in target_schema.items()
    ]
    return df.select(exprs)
