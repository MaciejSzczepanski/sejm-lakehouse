"""Connections to the DuckLake warehouse.

Data lives in Parquet files under DUCKLAKE_DATA_PATH; the catalog (which files make up which
table version) lives in a Postgres database given by DUCKLAKE_PG_HOST/PORT/USERNAME/PASSWORD/DB.
Every process opens its own in-memory DuckDB and attaches the lake as `lake`, so many
processes (Dagster run workers, the code server, dbt, a notebook) can read and write at once -
DuckLake retries a commit that conflicts with a concurrent one.

The catalog keeps DUCKLAKE_DATA_PATH as the absolute root of the lake and file paths relative
to it, so every client must see the same directory under the same path (docker-compose.yml
mounts it that way). Moving the lake means moving the files and that one path, the data_path
row of the catalog's ducklake_metadata table.
"""

import os

import duckdb

LAKE = "lake"


def sql_literal(value: str) -> str:
    """Single-quoted SQL string literal."""
    return "'" + value.replace("'", "''") + "'"


# Postgres secret holding the catalog connection; ATTACH points DuckLake at it with
# META_SECRET, so the password never has to be escaped into a libpq conninfo string.
# transform/profiles.yml creates the same secret for dbt.
CATALOG_SECRET = "ducklake_catalog"


def _catalog_secret_sql(prefix: str) -> str:
    params = {
        "HOST": os.environ.get(f"{prefix}_HOST", "localhost"),
        "PORT": os.environ.get(f"{prefix}_PORT", "5432"),
        "DATABASE": os.environ[f"{prefix}_DB"],
        "USER": os.environ[f"{prefix}_USERNAME"],
        "PASSWORD": os.environ[f"{prefix}_PASSWORD"],
    }
    rendered = ", ".join(f"{k} {sql_literal(v)}" for k, v in params.items())
    return f"CREATE OR REPLACE SECRET {CATALOG_SECRET} (TYPE postgres, {rendered})"


def data_path() -> str:
    path = os.environ["DUCKLAKE_DATA_PATH"]
    if not os.path.isabs(path):
        raise ValueError(
            f"DUCKLAKE_DATA_PATH must be absolute (the catalog keeps it as the lake root): {path!r}"
        )
    return path.rstrip("/") + "/"


def lake_init_sql(prefix: str = "DUCKLAKE_PG", read_only: bool = False) -> list[str]:
    """Statements that attach the lake as `lake` and make it the default catalog, so
    `raw.deputies` resolves to `lake.raw.deputies`. Needs the ducklake and postgres
    extensions loaded. `make lake-sql` feeds them to the duckdb CLI. read_only attaches the
    lake READ_ONLY: any write fails (the Streamlit app reads only)."""
    options = f"DATA_PATH {sql_literal(data_path())}, META_SECRET {sql_literal(CATALOG_SECRET)}"
    if read_only:
        options += ", READ_ONLY"
    return [
        _catalog_secret_sql(prefix),
        f"ATTACH 'ducklake:postgres:' AS {LAKE} ({options})",
        f"USE {LAKE}",
    ]


def connect_lake(
    prefix: str = "DUCKLAKE_PG", read_only: bool = False
) -> duckdb.DuckDBPyConnection:
    """In-memory DuckDB with the lake attached (see lake_init_sql)."""
    con = duckdb.connect()
    try:
        con.execute("LOAD ducklake; LOAD postgres;")
    except duckdb.Error:
        # Not pre-installed (host venv); the Docker image installs them at build time.
        con.execute("INSTALL ducklake; INSTALL postgres; LOAD ducklake; LOAD postgres;")
    for statement in lake_init_sql(prefix, read_only):
        con.execute(statement)
    return con
