"""A DuckDB file in place of the lake."""

from collections.abc import Generator
from contextlib import contextmanager

import duckdb

from orchestration.resources import DuckLakeResource


class FileLake(DuckLakeResource):
    path: str

    @contextmanager
    def connect(self) -> Generator[duckdb.DuckDBPyConnection]:
        con = duckdb.connect(self.path)
        try:
            yield con
        finally:
            con.close()
