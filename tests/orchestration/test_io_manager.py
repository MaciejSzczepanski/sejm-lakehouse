"""PolarsDuckLakeIOManager on a DuckDB file in place of the lake."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import dagster as dg
import duckdb
import polars as pl
import pytest

from orchestration.resources import DuckLakeResource, PolarsDuckLakeIOManager

TERMS = dg.StaticPartitionsDefinition(["9", "10"])


class FileLake(DuckLakeResource):
    path: str

    @contextmanager
    def connect(self) -> Generator[duckdb.DuckDBPyConnection]:
        con = duckdb.connect(self.path)
        try:
            yield con
        finally:
            con.close()


@pytest.fixture
def lake(tmp_path: Path) -> FileLake:
    lake = FileLake(path=str(tmp_path / "lake.duckdb"))
    with lake.connect() as con:
        for schema in ("raw", "derived"):
            con.execute(f"CREATE SCHEMA {schema}")
            con.execute(
                f"CREATE TABLE {schema}.things "
                "(id BIGINT, _loaded_at TIMESTAMPTZ, _dagster_partition_key VARCHAR)"
            )
    return lake


def load(lake: FileLake, ids: list[int], schema: str = "raw", **metadata) -> bool:
    """Materialize <schema>/things of term 10 with these rows; whether it succeeded."""

    @dg.asset(
        key=[schema, "things"],
        partitions_def=TERMS,
        io_manager_key="io",
        metadata=metadata,
    )
    def things():
        return pl.DataFrame({"id": ids}, schema={"id": pl.Int64})

    result = dg.materialize(
        [things],
        partition_key="10",
        resources={"io": PolarsDuckLakeIOManager(lake=lake)},
        raise_on_error=False,
    )
    return result.success


def stored(lake: FileLake, schema: str = "raw") -> list[int]:
    with lake.connect() as con:
        rows = con.execute(f"SELECT id FROM {schema}.things ORDER BY id").fetchall()
    return [i for (i,) in rows]


def test_replace(lake: FileLake):
    assert load(lake, [1, 2])
    assert load(lake, [3])
    assert stored(lake) == [3]


def test_no_rows_do_not_wipe_a_raw_partition(lake: FileLake):
    assert load(lake, [1, 2])
    assert not load(lake, [])
    assert stored(lake) == [1, 2]


def test_no_rows_to_append_are_a_fault_unless_allowed(lake: FileLake):
    assert load(lake, [1], write_mode="append")
    assert not load(lake, [], write_mode="append")
    assert load(lake, [], write_mode="append", allow_empty=True)
    assert stored(lake) == [1]


def test_computed_partition_may_become_empty(lake: FileLake):
    assert load(lake, [1], schema="derived")
    assert load(lake, [], schema="derived")
    assert stored(lake, "derived") == []
