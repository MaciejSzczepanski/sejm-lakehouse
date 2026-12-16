import json
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from typing import Any

import dagster as dg
import duckdb
import pendulum
import polars as pl
from pydantic import PrivateAttr

from sejm.ingestion.client import SejmApiClient
from utils.db import connect_lake


class DuckLakeResource(dg.ConfigurableResource):
    """The DuckLake warehouse (see utils.db). Configured from DUCKLAKE_* environment variables.

    Each connect() opens a fresh in-memory DuckDB with the lake attached; it's cheap, and
    nothing is shared between threads or processes, so there is no pool to manage.
    """

    env_prefix: str = "DUCKLAKE_PG"

    @contextmanager
    def connect(self) -> Generator[duckdb.DuckDBPyConnection]:
        con = connect_lake(self.env_prefix)
        try:
            yield con
        finally:
            con.close()


def _dump_nested_value(v: object) -> str | None:
    if v is None:
        return None
    # map_elements hands List-column rows over as a Series (not a plain Python list);
    # json.dumps() can't serialize that and silently stringifies it via default=str.
    if isinstance(v, pl.Series):
        v = v.to_list()
    return json.dumps(v, default=str)


def _is_nested_type(data_type: str) -> bool:
    """A DuckDB column type that holds a list or a struct natively: BIGINT[], VARCHAR[3],
    STRUCT(...), MAP(...)."""
    return data_type.endswith("]") or data_type.startswith(("STRUCT", "MAP", "UNION"))


def _jsonify_nested_columns(
    df: pl.DataFrame, native: frozenset[str] = frozenset()
) -> pl.DataFrame:
    """Every pl.List/pl.Struct column -> JSON text, so it lands in a JSON column; except the
    `native` ones, whose table column is a list or struct type and takes them as they are."""
    exprs = [
        pl.col(name).map_elements(_dump_nested_value, return_dtype=pl.Utf8).alias(name)
        for name, dtype in df.schema.items()
        if isinstance(dtype, (pl.List, pl.Struct)) and name not in native
    ]
    return df.with_columns(exprs) if exprs else df


def _decode_json_columns(df: pl.DataFrame, columns: list[str]) -> pl.DataFrame:
    """JSON columns come out of DuckDB as text; decode them back into List/Struct columns, the
    shape the producing asset returned before _jsonify_nested_columns."""
    # Series-level json_decode infers the dtype from the data (the Expr one needs it given).
    decoded = [
        df[name].str.json_decode(infer_schema_length=None)
        for name in columns
        if name in df.columns and df[name].null_count() < df.height
    ]
    return df.with_columns(decoded) if decoded else df


# Schema of the tables loaded from the API as they are; the others are computed from them.
RAW_SCHEMA = "raw"


def _ident(*parts: str) -> str:
    return ".".join('"' + p.replace('"', '""') + '"' for p in parts)


class PolarsDuckLakeIOManager(dg.ConfigurableIOManager):
    """Persists an asset's pl.DataFrame into its matching <schema>.<table> DuckLake table.

    Schema and table are derived from the asset key - its first path component is the schema
    (raw/deputies -> raw.deputies, derived/inquiry_duplicates -> derived.inquiry_duplicates);
    metadata={"table": ...} overrides the table name. The table must already exist (created
    by a migration in sejm/lake/migrations); INSERT ... BY NAME fails on a column the table
    doesn't have instead of dropping it. pl.List/pl.Struct columns are written as JSON text
    into a JSON column, as they are into a list or struct column (BIGINT[], STRUCT(...)).

    A load of no rows into the raw schema fails: the API has something to answer wherever it
    is asked for a whole list, so nothing means a fault. metadata={"allow_empty": True} is for
    the assets that load only what is new.

    metadata={"write_mode": ...} picks how rows are written; every mode runs in one
    transaction, so a failed load leaves the table as it was:
    - "replace" (default): delete the rows of the materialized partition(s) - matched on
      `partition_expr` metadata, else _dagster_partition_key - then insert. Re-materializing a
      partition is idempotent.
    - "append": insert only, nothing is ever deleted. The table keeps every version of a
      record as it was loaded (snapshots of a list, a feed of changed records, a log of fetch
      attempts); its readers - staging, and the assets that query it - pick the latest
      version of each record. There is no upsert: a new version is appended, not swapped in.
      An asset taking such a table as an input gets the upstream's latest load (of the
      partition), not every load.
    """

    lake: DuckLakeResource

    def _schema_table(
        self, asset_key: dg.AssetKey, metadata: Mapping[str, Any]
    ) -> tuple[str, str]:
        parts = list(asset_key.path)
        return parts[0], metadata.get("table", "_".join(parts[1:]))

    def handle_output(
        self, context: dg.OutputContext, obj: pl.DataFrame | None
    ) -> None:
        if obj is None:
            return
        metadata = context.definition_metadata or {}
        schema, table = self._schema_table(context.asset_key, metadata)
        renames = metadata.get("column_renames", {})
        partition_expr = metadata.get("partition_expr")
        write_mode = metadata.get("write_mode", "replace")
        allowed_modes = {"append", "replace"}
        if write_mode not in allowed_modes:
            raise ValueError(
                f"write_mode must be in {allowed_modes}, got {write_mode!r}"
            )
        if schema == RAW_SCHEMA and obj.is_empty() and not metadata.get("allow_empty"):
            raise dg.Failure(
                f"no rows for {schema}.{table} - what it has stays as it was"
            )
        target = _ident(schema, table)
        insert = f"INSERT INTO {target} BY NAME SELECT * FROM _df"

        with self.lake.connect() as con:
            # Tables are owned by the migrations; say so instead of DuckDB's bare
            # "Table ... does not exist" from the DELETE/INSERT below.
            # fetchall, not fetchone: since DuckDB 2.0 a result that was not read to the
            # end blocks register() below ("connection has an unfinished result").
            column_types = dict(
                con.execute(
                    "SELECT column_name, data_type FROM duckdb_columns() WHERE "
                    "database_name = current_database() AND schema_name = $s "
                    "AND table_name = $t",
                    {"s": schema, "t": table},
                ).fetchall()
            )
            if not column_types:
                raise dg.Failure(
                    f"table {schema}.{table} does not exist - add it in a migration "
                    "(src/sejm/lake/migrations) and run `make db-upgrade`"
                )
            native = frozenset(
                name for name, dtype in column_types.items() if _is_nested_type(dtype)
            )
            df = _jsonify_nested_columns(obj.rename(renames), native).with_columns(
                _loaded_at=pendulum.now(tz="Europe/Warsaw")
            )
            if context.has_partition_key and partition_expr is None:
                partition_expr = "_dagster_partition_key"
                df = df.with_columns(
                    pl.lit(context.partition_key).alias(partition_expr)
                )
            context.log.info(f"{df.height} rows, schema {df.schema}")
            con.register("_df", df)
            con.execute("BEGIN")
            try:
                if write_mode == "replace":
                    if partition_expr is None:
                        raise ValueError(
                            "replace mode requires a partitioned asset or "
                            "'partition_expr' metadata"
                        )
                    con.execute(
                        f"DELETE FROM {target} WHERE {_ident(partition_expr)} "
                        "IN (SELECT unnest($keys))",
                        {"keys": list(context.asset_partition_keys)},
                    )
                con.execute(insert)
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise
        context.add_output_metadata({"row_count": dg.MetadataValue.int(df.height)})

    def load_input(self, context: dg.InputContext) -> pl.DataFrame:
        upstream = context.upstream_output
        if upstream is None:
            raise ValueError(f"No upstream output for input {context.name!r}")
        metadata = upstream.definition_metadata or {}
        schema, table = self._schema_table(upstream.asset_key, metadata)
        target = _ident(schema, table)
        rows = "TRUE"
        params = {}
        if context.has_partition_key:
            rows = "_dagster_partition_key = $pk"
            params["pk"] = context.partition_key
        if metadata.get("write_mode") == "append":
            # An appended table keeps every load (of the partition); the input is what the
            # upstream materialized - its latest load, whose rows share one _loaded_at.
            latest_load = f"SELECT max(_loaded_at) FROM {target} WHERE {rows}"
            rows += f" AND _loaded_at = ({latest_load})"
        with self.lake.connect() as con:
            # con.sql(...).pl(): DuckDB 2.0 dropped .pl() from execute() results.
            df = con.sql(f"SELECT * FROM {target} WHERE {rows}", params=params).pl()
            json_columns = [
                row[0]
                for row in con.execute(
                    "SELECT column_name FROM duckdb_columns() WHERE database_name = "
                    "current_database() AND schema_name = $s AND table_name = $t "
                    "AND data_type = 'JSON'",
                    {"s": schema, "t": table},
                ).fetchall()
            ]
        return _decode_json_columns(df, json_columns)


# Concurrency pool of every asset that calls the Sejm API (pool= on the asset). The limit is in
# dagster_home/dagster.yaml (concurrency > pools); granularity "op" with limit 1 ensures at most
# one API asset runs at a time, both across and within runs. definitions.py refuses an API asset
# without it.
SEJM_API_POOL = "sejm_api"


class SejmApiResource(dg.ConfigurableResource):
    base_url: str = "https://api.sejm.gov.pl/sejm"
    timeout: float = 60.0
    _client: SejmApiClient = PrivateAttr()

    def setup_for_execution(self, context) -> None:
        self._client = SejmApiClient(base_url=self.base_url, timeout=self.timeout)

    def teardown_after_execution(self, context) -> None:
        self._client.close()

    @property
    def client(self) -> SejmApiClient:
        return self._client
