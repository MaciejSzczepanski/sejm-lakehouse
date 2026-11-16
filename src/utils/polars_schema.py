import re

import polars as pl


def _to_snake(name: str) -> str:
    return re.sub(r'(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])', '_', name).lower()


def align_to_schema(df: pl.DataFrame, target_schema: pl.Schema) -> pl.DataFrame:
    """Ensure DataFrame matches target schema exactly - add missing cols, drop extra, reorder, and cast."""
    target_snake_schema = {_to_snake(name): dtype for name, dtype in target_schema.items()}

    # A 0-row df.select() of an all-literal expression list (every target column missing from
    # df) produces a phantom 1-row all-null result - literals aren't bound to df's height when
    # nothing else anchors it. Build an explicitly empty frame instead of going through select.
    if df.height == 0:
        return pl.DataFrame(schema=target_snake_schema)

    exprs = []
    for col_name, dtype in target_schema.items():
        col_name_snake = _to_snake(col_name)
        if col_name in df.columns:
            exprs.append(pl.col(col_name).cast(dtype).alias(col_name_snake))
        else:
            exprs.append(pl.lit(None).cast(dtype).alias(col_name_snake))

    return df.select(exprs)
