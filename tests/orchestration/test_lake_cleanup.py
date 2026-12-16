"""On a DuckLake of its own, with the catalog in a file."""

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import duckdb
import pytest

from orchestration.assets.lake_cleanup import KEEP, clean_up
from utils.db import LAKE


@pytest.fixture
def con(tmp_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """A table written twice: the files of both versions are on disk."""
    with duckdb.connect() as con:
        con.execute("LOAD ducklake")
        con.execute(
            f"ATTACH 'ducklake:{tmp_path}/catalog.ducklake' AS {LAKE} "
            f"(DATA_PATH '{tmp_path}/data/')"
        )
        con.execute(f"USE {LAKE}")
        # Enough rows for a file: DuckLake keeps a few rows in the catalog.
        for rows in (1000, 2000):
            con.execute(f"CREATE OR REPLACE TABLE t AS SELECT * FROM range({rows})")
        yield con


def files(tmp_path: Path) -> int:
    return len(list(tmp_path.glob("data/**/*.parquet")))


def test_recent_versions_stay(con: duckdb.DuckDBPyConnection, tmp_path: Path):
    assert clean_up(con, KEEP) == (0, 0)
    assert files(tmp_path) == 2


def test_old_versions_are_deleted_and_the_current_one_stays(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
):
    _, deleted = clean_up(con, timedelta(0))
    assert deleted == 1
    assert files(tmp_path) == 1
    assert con.execute("SELECT count(*) FROM t").fetchall() == [(2000,)]
