"""The sensors on assets that stand in for the real ones: same keys, groups and partitions."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path

import dagster as dg
import pytest

from orchestration.assets.sejm.partitions import (
    sitting_day_partition,
    term_partition,
    voting_day_partition,
)
from orchestration.jobs import (
    dbt_build_job,
    sittings_job,
    statements_job,
    votings_job,
)
from orchestration.sensors import (
    dbt_build_sensor,
    missing_sitting_days_sensor,
    statement_days_to_load,
    voting_days_to_load,
)
from sejm.ingestion.config import CURRENT_TERM, WARSAW_TZ
from tests.orchestration.fakes import FileLake

TODAY = date(2026, 12, 16)


def stand_in(
    schema: str,
    name: str,
    group: str,
    partitions_def: dg.PartitionsDefinition | None = None,
) -> dg.AssetsDefinition:
    @dg.asset(key=[schema, name], group_name=group, partitions_def=partitions_def)
    def asset() -> None: ...

    return asset


SITTINGS = stand_in("raw", "sittings", "sittings", term_partition)
STATEMENTS = stand_in("raw", "statements", "statements", sitting_day_partition)
VOTING_DAY = stand_in("raw", "voting_day", "votings", voting_day_partition)
DOCUMENTATION = stand_in("raw", "api_documentation", "api_documentation")
MODEL = stand_in("staging", "stg_sejm__statements", "staging")

DEFS = dg.Definitions(
    assets=[SITTINGS, STATEMENTS, VOTING_DAY, DOCUMENTATION, MODEL],
    jobs=[sittings_job, statements_job, votings_job, dbt_build_job],
)


@pytest.fixture
def instance() -> Iterator[dg.DagsterInstance]:
    with dg.DagsterInstance.ephemeral() as instance:
        yield instance


@pytest.fixture
def lake(tmp_path: Path) -> FileLake:
    lake = FileLake(path=str(tmp_path / "lake.duckdb"))
    with lake.connect() as con:
        con.execute("CREATE SCHEMA raw")
        con.execute(
            "CREATE TABLE raw.statement_checks (sitting_day_key VARCHAR, term BIGINT, "
            "statements_count BIGINT, _loaded_at TIMESTAMPTZ)"
        )
        con.execute(
            "CREATE TABLE raw.statements (term BIGINT, _dagster_partition_key VARCHAR)"
        )
    return lake


def check_day(lake: FileLake, key: str, *counts: int) -> None:
    """The checks of a sitting day, one a day: how many statements the API listed."""
    with lake.connect() as con:
        for n, count in enumerate(counts):
            con.execute(
                "INSERT INTO raw.statement_checks VALUES ($key, $term, $count, "
                "TIMESTAMPTZ '2026-12-01 06:07+01' + to_days($n))",
                {"key": key, "term": int(key[:2]), "count": count, "n": n},
            )


def load_day(lake: FileLake, key: str, statements: int) -> None:
    with lake.connect() as con:
        con.execute(
            "INSERT INTO raw.statements SELECT $term, $key FROM range($n)",
            {"key": key, "term": int(key[:2]), "n": statements},
        )


@pytest.mark.parametrize(
    ("listed", "loaded", "to_load"),
    [
        ([0], 0, False),
        ([0, 0, 197], 0, True),
        ([120, 197], 120, True),
        ([120, 197], 197, False),
        # The list is empty for a moment: what is loaded stays.
        ([197, 0], 197, False),
    ],
    ids=["not published", "published", "published in parts", "loaded", "gone"],
)
def test_statement_day_is_loaded_when_the_api_has_other_statements(
    lake: FileLake, listed: list[int], loaded: int, to_load: bool
):
    day = "10_71_2026-12-04"
    check_day(lake, day, *listed)
    load_day(lake, day, loaded)
    check_day(lake, "10_70_2026-12-03", 0)
    assert statement_days_to_load(lake, term=10) == ([day] if to_load else [])
    assert statement_days_to_load(lake, term=11) == []


def test_voting_days_to_load_are_past_not_loaded_and_of_the_term():
    known = [
        "9_81_2023-08-30",
        "10_71_2026-12-15",
        "10_71_2026-12-14",
        "10_70_2026-12-03",
        "10_71_2026-12-16",
    ]
    days = voting_days_to_load(known, ["10_70_2026-12-03"], term=10, today=TODAY)
    assert days == ["10_71_2026-12-14", "10_71_2026-12-15"]


def test_loaded_calendar_starts_the_days_to_load(
    instance: dg.DagsterInstance, lake: FileLake
):
    yesterday = datetime.now(tz=WARSAW_TZ).date() - timedelta(days=1)
    loaded, missing = (
        f"{CURRENT_TERM}_{n}_{yesterday - timedelta(days=2 - n)}" for n in (1, 2)
    )
    check_day(lake, loaded, 2)
    load_day(lake, loaded, 2)
    check_day(lake, missing, 2)
    instance.add_dynamic_partitions("sitting_day", [loaded, missing])
    instance.add_dynamic_partitions("voting_day", [loaded, missing])
    dg.materialize([VOTING_DAY], partition_key=loaded, instance=instance)

    run = DEFS.resolve_job_def(sittings_job.name).execute_in_process(
        partition_key=str(CURRENT_TERM), instance=instance
    )
    requests = missing_sitting_days_sensor(
        dg.build_run_status_sensor_context(
            sensor_name="missing_sitting_days_sensor",
            dagster_instance=instance,
            dagster_run=run.dagster_run,
            dagster_event=run.get_run_success_event(),
        ),
        lake=lake,
    )
    assert [(r.job_name, r.partition_key) for r in requests] == [
        (statements_job.name, missing),
        (votings_job.name, missing),
    ]


def tick(instance: dg.DagsterInstance) -> dg.RunRequest | dg.SkipReason:
    return dbt_build_sensor(
        dg.build_sensor_context(
            instance=instance, repository_def=DEFS.get_repository_def()
        )
    )


def test_dbt_is_built_once_per_new_data(instance: dg.DagsterInstance):
    dg.materialize([DOCUMENTATION], instance=instance)
    assert isinstance(tick(instance), dg.SkipReason), "dbt doesn't read it"

    dg.materialize([SITTINGS], partition_key="10", instance=instance)
    first = tick(instance)
    assert isinstance(first, dg.RunRequest)

    dg.materialize([MODEL], instance=instance)
    second = tick(instance)
    assert isinstance(second, dg.RunRequest)
    assert second.run_key == first.run_key, "Dagster starts one run per key"

    dg.materialize([SITTINGS], partition_key="10", instance=instance)
    third = tick(instance)
    assert isinstance(third, dg.RunRequest)
    assert third.run_key != first.run_key


@pytest.mark.parametrize(
    "status", [dg.DagsterRunStatus.NOT_STARTED, dg.DagsterRunStatus.STARTED]
)
def test_dbt_waits_for_every_run(
    instance: dg.DagsterInstance, status: dg.DagsterRunStatus
):
    dg.materialize([SITTINGS], partition_key="10", instance=instance)
    instance.create_run_for_job(
        DEFS.resolve_job_def(votings_job.name),
        status=status,
        tags={"dagster/partition": "10_1_2026-12-01"},
    )
    skipped = tick(instance)
    assert isinstance(skipped, dg.SkipReason)
    assert skipped.skip_message == f"waiting for {votings_job.name}"
