import io
import json
from collections.abc import Mapping
from typing import Any, cast

import dagster as dg
import pendulum
import polars as pl
import psycopg
import sqlalchemy as sa
from psycopg import sql
from pydantic import PrivateAttr

from sejm.ingestion.client import SejmApiClient

# One engine per (process, connection string), not one per resource instance.
#
# Dagster builds fresh resource objects for every execution, and this codebase resolves two
# PostgresResources per run - the standalone `postgres` and the one nested inside
# PolarsPostgresIOManager. Creating an engine in setup_for_execution therefore meant a new
# pool per execution. One subprocess per run hides that, but anything running many executions
# in one process (tests, backfill loops, repeated sensor ticks) piled up pools until Postgres
# refused every client with "too many clients already". Disposing in teardown was not enough:
# measured at ~11 leaked connections per run even with it.
#
# Caching by connection string bounds a process at pool_size + max_overflow no matter how many
# resource instances Dagster builds. pool_pre_ping keeps checkouts valid across a database
# restart, which a long-lived code server would otherwise not survive.
_ENGINES: dict[str, sa.engine.Engine] = {}


def _shared_engine(connection_string: str) -> sa.engine.Engine:
    engine = _ENGINES.get(connection_string)
    if engine is None:
        engine = sa.create_engine(
            connection_string, pool_pre_ping=True, pool_size=5, max_overflow=5
        )
        _ENGINES[connection_string] = engine
    return engine


class PostgresResource(dg.ConfigurableResource):
    connection_string: str

    def get_engine(self) -> sa.engine.Engine:
        return _shared_engine(self.connection_string)


def _dump_nested_value(v: object) -> str | None:
    if v is None:
        return None
    # map_elements hands List-column rows over as a Series (not a plain Python list);
    # json.dumps() can't serialize that and silently stringifies it via default=str.
    if isinstance(v, pl.Series):
        v = v.to_list()
    return json.dumps(v, default=str)


def _jsonify_nested_columns(df: pl.DataFrame) -> pl.DataFrame:
    """Every pl.List/pl.Struct column -> JSON text, so it lands in a Postgres jsonb column."""
    exprs = [
        pl.col(name)
        .map_elements(_dump_nested_value, return_dtype=pl.Utf8)
        .alias(name)
        for name, dtype in df.schema.items()
        if isinstance(dtype, (pl.List, pl.Struct))
    ]
    return df.with_columns(exprs) if exprs else df


class PolarsPostgresIOManager(dg.ConfigurableIOManager):
    """Persists an asset's pl.DataFrame into its matching <schema>.<table> Postgres table.

    Schema and table are derived from the asset key - its first path component is the schema
    (raw/deputies -> raw.deputies, derived/inquiry_duplicates -> derived.inquiry_duplicates). When the
    asset is partitioned, materializing a partition deletes any existing rows for that
    partition key first, so re-materializing is idempotent without needing upsert logic.

    Unpartitioned assets append by default. A whole-table transform that recomputes its output
    from scratch would double its own table that way, so it can opt into replace semantics
    with metadata={"postgres_write_mode": "replace"}, which truncates before loading. The
    truncate and the COPY share one transaction, so a failed load rolls the truncate back
    rather than leaving the table empty.
    """

    postgres: PostgresResource

    def _schema_table(
        self, asset_key: dg.AssetKey, metadata: Mapping[str, Any]
    ) -> tuple[str, str]:
        parts = list(asset_key.path)
        return parts[0], metadata.get("postgres_table", "_".join(parts[1:]))

    def handle_output(
        self, context: dg.OutputContext, obj: pl.DataFrame | None
    ) -> None:
        if obj is None:
            return
        schema, table = self._schema_table(
            context.asset_key, context.definition_metadata or {}
        )
        metadata = context.definition_metadata or {}
        renames = metadata.get("postgres_column_renames", {})
        partition_expr = metadata.get("partition_expr")
        primary_key = metadata.get("primary_key")
        write_mode = metadata.get("postgres_write_mode", "replace")
        allowed_modes = {"append", "replace", "upsert"}
        if write_mode not in allowed_modes:
            raise ValueError(
                f"postgres_write_mode must be in {allowed_modes}, got {write_mode!r}"
            )
        df = (
            _jsonify_nested_columns(obj)
            .rename(renames)
            .with_columns(_loaded_at=pendulum.now(tz="Europe/Warsaw"))
        )
        context.log.info(df)
        context.log.info(df.columns)
        context.log.info(df.schema)
        if context.has_partition_key and partition_expr is None:
            partition_expr = "_dagster_partition_key"
            df = df.with_columns(
                pl.lit(context.partition_key).alias(partition_expr)
            )

        # write_database's "sqlalchemy" engine round-trips through pandas; COPY via the
        # underlying psycopg cursor avoids that extra dependency and is faster besides.
        raw_conn = self.postgres.get_engine().raw_connection()
        # raw_conn.cursor() is typed against SQLAlchemy's generic DBAPICursor Protocol
        # (bare PEP 249, no __enter__/__exit__); go through driver_connection to get
        # psycopg's actual Connection/Cursor types, which do implement the context manager.
        conn = cast(psycopg.Connection, raw_conn.driver_connection)
        try:
            table_ident = sql.Identifier(schema, table)
            with conn.cursor() as cur:
                target_table_ident = sql.Identifier(*context.asset_key.path)
                cols = sql.SQL(", ").join(sql.Identifier(c) for c in df.columns)

                cur.execute(
                    sql.SQL(
                        "CREATE TEMP TABLE _tmp (LIKE {} INCLUDING DEFAULTS) ON COMMIT DROP"
                    ).format(target_table_ident)
                )

                buf = io.BytesIO()
                df.write_csv(buf)
                buf.seek(0)

                with cur.copy(
                    sql.SQL(
                        "COPY {} ({}) FROM STDIN WITH (FORMAT csv, HEADER true)"
                    ).format(sql.Identifier("_tmp"), cols)
                ) as copy:
                    copy.write(buf.read())

                stmt_insert = "INSERT INTO {} ({}) SELECT {} FROM _tmp"
                stmt_insert = sql.SQL(stmt_insert).format(
                    table_ident, cols, cols
                )

                if write_mode == "append":
                    # Explicit column list: without it Postgres maps SELECT items to the
                    # target's columns by position, and the target has a surrogate PK first.
                    cur.execute(stmt_insert)

                elif write_mode == "replace":
                    if partition_expr is None:
                        raise ValueError(
                            "replace mode requires a partitioned asset or "
                            "'partition_expr' metadata"
                        )
                    cur.execute(
                        sql.SQL(
                            """DELETE FROM {} WHERE {} = any(%s);"""
                        ).format(table_ident, sql.Identifier(partition_expr)),
                        # params must be a sequence of values for the placeholders,
                        # so the list for any(%s) has to be wrapped in a 1-tuple.
                        (list(context.asset_partition_keys),),
                    )
                    cur.execute(stmt_insert)

                elif write_mode == "upsert":
                    if not primary_key:
                        raise ValueError("Primary key is required for upsert")
                    update_cols = [c for c in df.columns if c != primary_key]
                    set_clause = sql.SQL(", ").join(
                        sql.SQL("{} = EXCLUDED.{}").format(
                            sql.Identifier(c), sql.Identifier(c)
                        )
                        for c in update_cols
                    )
                    stmt = stmt_insert + sql.SQL(
                        " ON CONFLICT ({}) DO UPDATE SET {}"
                    ).format(sql.Identifier(primary_key), set_clause)
                    cur.execute(stmt)

            conn.commit()

        finally:
            raw_conn.close()
        context.add_output_metadata(
            {"row_count": dg.MetadataValue.int(df.height)}
        )

    def load_input(self, context: dg.InputContext) -> pl.DataFrame:
        upstream = context.upstream_output
        if upstream is None:
            raise ValueError(f"No upstream output for input {context.name!r}")
        schema, table = self._schema_table(
            upstream.asset_key, upstream.definition_metadata or {}
        )
        query = f'select * from "{schema}"."{table}"'
        with self.postgres.get_engine().connect() as conn:
            if context.has_partition_key:
                return pl.read_database(
                    sa.text(f"{query} where _dagster_partition_key = :pk"),
                    connection=conn,
                    execute_options={
                        "parameters": {"pk": context.partition_key}
                    },
                    infer_schema_length=300,
                )
            return pl.read_database(sa.text(query), connection=conn)


class SejmApiResource(dg.ConfigurableResource):
    base_url: str = "https://api.sejm.gov.pl/sejm"
    _client: SejmApiClient = PrivateAttr()

    def setup_for_execution(self, context) -> None:
        self._client = SejmApiClient(base_url=self.base_url)

    def teardown_after_execution(self, context) -> None:
        self._client.close()

    @property
    def client(self) -> SejmApiClient:
        return self._client
