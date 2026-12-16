"""Deletes the old versions of the lake's tables.

DuckLake keeps every version of every table until its snapshots are expired, and each dbt
build writes most tables anew, so without this the lake grows by their size with every build.

Left out on purpose: small files are not merged (a "replace" load drops the whole file of its
partition, which a merged file would prevent), and files the catalog doesn't know are not
looked for (a file another process is just writing looks the same), so what a killed process
left behind stays.
"""

from datetime import timedelta

import dagster as dg
import duckdb

from orchestration.resources import DuckLakeResource
from utils.db import LAKE

# How far back a table can be read or restored as it was.
KEEP = timedelta(days=7)


def clean_up(con: duckdb.DuckDBPyConnection, keep: timedelta) -> tuple[int, int]:
    """Number of snapshots expired and of files deleted. The current version of a table
    always stays."""
    snapshots = con.execute(
        f"CALL ducklake_expire_snapshots('{LAKE}', older_than => now() - $keep::INTERVAL)",
        {"keep": keep},
    ).fetchall()
    # cleanup_all: no grace period for running queries, as these files have been out of use
    # for `keep` already.
    files = con.execute(
        f"CALL ducklake_cleanup_old_files('{LAKE}', cleanup_all => true)"
    ).fetchall()
    return len(snapshots), len(files)


@dg.asset(kinds={"ducklake"}, group_name="lake_cleanup")
def lake_cleanup(lake: DuckLakeResource) -> dg.MaterializeResult:
    with lake.connect() as con:
        snapshots, files = clean_up(con, KEEP)
    return dg.MaterializeResult(
        metadata={"expired_snapshots": snapshots, "deleted_files": files}
    )
