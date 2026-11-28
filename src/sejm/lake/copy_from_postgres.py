"""One-off copy of the old Postgres warehouse (WAREHOUSE_PG_*) into the DuckLake warehouse.

    python -m sejm.lake.copy_from_postgres [--truncate]

Copies every raw/derived table the lake schema has (run `migrate upgrade` first) from the
same-named Postgres table, by column name:
- Postgres-only columns (the surrogate *_raw_id keys) are skipped and listed;
- jsonb -> JSON, char(n) -> VARCHAR with the padding trimmed, other types cast to the lake's;
- each table is copied by one INSERT ... SELECT, so it lands whole or not at all.

Refuses to run while any target table has rows, unless --truncate empties them first. Ends
with a row count comparison and exits non-zero if any table differs.
"""

import argparse
import os
import sys

import duckdb

from utils.db import connect_lake, sql_literal

SOURCE_PREFIX = "WAREHOUSE_PG"
SCHEMAS = ("raw", "derived")


def _attach_source(con: duckdb.DuckDBPyConnection) -> None:
    params = {
        "HOST": os.environ.get(f"{SOURCE_PREFIX}_HOST", "localhost"),
        "PORT": os.environ.get(f"{SOURCE_PREFIX}_PORT", "5432"),
        "DATABASE": os.environ[f"{SOURCE_PREFIX}_DB"],
        "USER": os.environ[f"{SOURCE_PREFIX}_USERNAME"],
        "PASSWORD": os.environ[f"{SOURCE_PREFIX}_PASSWORD"],
    }
    rendered = ", ".join(f"{k} {sql_literal(v)}" for k, v in params.items())
    con.execute(
        f"CREATE OR REPLACE SECRET warehouse_pg (TYPE postgres, {rendered})"
    )
    con.execute(
        "ATTACH '' AS pg (TYPE postgres, SECRET warehouse_pg, READ_ONLY)"
    )


def _ident(*parts: str) -> str:
    return ".".join('"' + p.replace('"', '""') + '"' for p in parts)


def _lake_tables(con) -> dict[tuple[str, str], list[tuple[str, str]]]:
    rows = con.execute(
        """
        SELECT schema_name, table_name, column_name, data_type
        FROM duckdb_columns()
        WHERE database_name = 'lake' AND schema_name IN $schemas
        ORDER BY schema_name, table_name, column_index
        """,
        {"schemas": list(SCHEMAS)},
    ).fetchall()
    tables: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for schema, table, column, data_type in rows:
        tables.setdefault((schema, table), []).append((column, data_type))
    return tables


def _source_columns(con) -> dict[tuple[str, str], dict[str, str]]:
    """Native Postgres types, which tell char(n) (padded) apart from text."""
    schemas = ", ".join(sql_literal(s) for s in SCHEMAS)
    query = (
        "SELECT table_schema, table_name, column_name, data_type "
        f"FROM information_schema.columns WHERE table_schema IN ({schemas})"
    )
    rows = con.execute(
        f"SELECT * FROM postgres_query('pg', {sql_literal(query)})"
    ).fetchall()
    columns: dict[tuple[str, str], dict[str, str]] = {}
    for schema, table, column, data_type in rows:
        columns.setdefault((schema, table), {})[column] = data_type
    return columns


def _select_expr(column: str, lake_type: str, pg_type: str) -> str:
    src = _ident(column)
    if pg_type == "character":
        src = f"rtrim({src})"
    return f"CAST({src} AS {lake_type}) AS {_ident(column)}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m sejm.lake.copy_from_postgres"
    )
    parser.add_argument(
        "--truncate",
        action="store_true",
        help="empty non-empty lake tables first",
    )
    args = parser.parse_args(argv)

    con = connect_lake()
    _attach_source(con)
    tables = _lake_tables(con)
    if not tables:
        print(
            "the lake has no raw/derived tables - run `migrate upgrade` first"
        )
        return 1
    source = _source_columns(con)

    def count(catalog: str, schema: str, table: str) -> int:
        return con.execute(
            f"SELECT count(*) FROM {_ident(catalog, schema, table)}"
        ).fetchone()[0]

    non_empty = [(s, t) for s, t in tables if count("lake", s, t)]
    if non_empty and not args.truncate:
        names = ", ".join(f"{s}.{t}" for s, t in non_empty)
        print(f"lake tables already have rows: {names} (use --truncate)")
        return 1
    if non_empty:
        con.execute("BEGIN")
        for schema, table in non_empty:
            con.execute(f"DELETE FROM {_ident('lake', schema, table)}")
        con.execute("COMMIT")
        print(f"emptied {len(non_empty)} lake tables")

    report = []
    for (schema, table), lake_columns in tables.items():
        name = f"{schema}.{table}"
        pg_columns = source.get((schema, table))
        if pg_columns is None:
            print(f"{name}: no such table in Postgres, skipped")
            report.append((name, None, count("lake", schema, table)))
            continue
        lake_names = {c for c, _ in lake_columns}
        shared = [(c, t) for c, t in lake_columns if c in pg_columns]
        skipped = sorted(set(pg_columns) - lake_names)
        missing = sorted(lake_names - set(pg_columns))
        if skipped:
            print(f"{name}: skipping Postgres-only columns {skipped}")
        if missing:
            print(f"{name}: no Postgres column for {missing}, left NULL")

        select = ", ".join(
            _select_expr(c, t, pg_columns[c]) for c, t in shared
        )
        target_cols = ", ".join(_ident(c) for c, _ in shared)
        # One statement, so it commits (or fails) as a whole.
        con.execute(
            f"INSERT INTO {_ident('lake', schema, table)} ({target_cols}) "
            f"SELECT {select} FROM {_ident('pg', schema, table)}"
        )
        report.append(
            (name, count("pg", schema, table), count("lake", schema, table))
        )
        print(f"{name}: copied")

    print(f"\n{'table':<45}{'postgres':>12}{'lake':>12}")
    mismatched = 0
    for name, pg_rows, lake_rows in report:
        if pg_rows is None:
            flag = "  (not in Postgres)"
        elif pg_rows != lake_rows:
            flag = "  <-- differs"
            mismatched += 1
        else:
            flag = ""
        print(
            f"{name:<45}{'-' if pg_rows is None else pg_rows:>12}{lake_rows:>12}{flag}"
        )
    return 1 if mismatched else 0


if __name__ == "__main__":
    sys.exit(main())
