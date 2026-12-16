from datetime import datetime, timedelta
from pathlib import Path

import dagster as dg
import polars as pl
import pytest

from orchestration.assets.sejm.raw import statements as module
from orchestration.resources import PolarsDuckLakeIOManager, SejmApiResource
from sejm.ingestion.config import WARSAW_TZ
from tests.orchestration.fakes import FileLake


def test_days_not_loaded_and_recent_ones_are_checked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    today = datetime.now(tz=WARSAW_TZ).date()
    # sitting -> age of the day, whether its statements are loaded
    days = {
        1: (module.RECHECK_DAYS + 1, True),
        2: (module.RECHECK_DAYS + 1, False),
        3: (module.RECHECK_DAYS, True),
        4: (1, False),
        5: (0, False),
    }
    lake = FileLake(path=str(tmp_path / "lake.duckdb"))
    with lake.connect() as con:
        con.execute("CREATE SCHEMA raw")
        con.execute(
            "CREATE TABLE raw.sitting_days (dates DATE, term INTEGER, partition_key VARCHAR)"
        )
        con.execute("CREATE TABLE raw.statements (_dagster_partition_key VARCHAR)")
        con.execute(
            "CREATE TABLE raw.statement_checks (sitting_day_key VARCHAR, term BIGINT, "
            "statements_count BIGINT, _loaded_at TIMESTAMPTZ, "
            "_dagster_partition_key VARCHAR)"
        )
        for sitting, (age, is_loaded) in days.items():
            day = today - timedelta(days=age)
            key = f"10_{sitting}_{day}"
            con.execute("INSERT INTO raw.sitting_days VALUES (?, 10, ?)", [day, key])
            if is_loaded:
                con.execute("INSERT INTO raw.statements VALUES (?)", [key])

    # The API has nothing yet for the day before today.
    monkeypatch.setattr(
        module,
        "list_statements",
        lambda _, key: pl.DataFrame({"num": [] if key.startswith("10_4_") else [0, 1]}),
    )
    result = dg.materialize(
        [module.statement_checks],
        partition_key="10",
        resources={
            "sejm_api": SejmApiResource(),
            "lake": lake,
            "lake_io_manager": PolarsDuckLakeIOManager(lake=lake),
        },
    )
    assert result.success
    with lake.connect() as con:
        rows = con.execute(
            "SELECT split_part(sitting_day_key, '_', 2)::INT, statements_count "
            "FROM raw.statement_checks ORDER BY 1"
        ).fetchall()
    assert rows == [(2, 2), (3, 2), (4, 0)]
