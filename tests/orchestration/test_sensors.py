"""The sensors on assets that stand in for the real ones: same keys, groups and partitions."""

from collections.abc import Iterator
from datetime import date, datetime, timedelta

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
    missing_days,
    missing_sitting_days_sensor,
)
from sejm.ingestion.config import CURRENT_TERM, WARSAW_TZ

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


def test_missing_days_are_past_not_loaded_and_of_the_term():
    known = [
        "9_81_2023-08-30",
        "10_71_2026-12-15",
        "10_71_2026-12-14",
        "10_70_2026-12-03",
        "10_71_2026-12-16",
    ]
    assert missing_days(known, ["10_70_2026-12-03"], term=10, today=TODAY) == [
        "10_71_2026-12-14",
        "10_71_2026-12-15",
    ]


def test_loaded_calendar_starts_the_missing_days(instance: dg.DagsterInstance):
    yesterday = datetime.now(tz=WARSAW_TZ).date() - timedelta(days=1)
    loaded, missing = (
        f"{CURRENT_TERM}_{n}_{yesterday - timedelta(days=2 - n)}" for n in (1, 2)
    )
    instance.add_dynamic_partitions("sitting_day", [loaded, missing])
    instance.add_dynamic_partitions("voting_day", [loaded])
    dg.materialize([STATEMENTS], partition_key=loaded, instance=instance)

    run = DEFS.resolve_job_def(sittings_job.name).execute_in_process(
        partition_key=str(CURRENT_TERM), instance=instance
    )
    requests = missing_sitting_days_sensor(
        dg.build_run_status_sensor_context(
            sensor_name="missing_sitting_days_sensor",
            dagster_instance=instance,
            dagster_run=run.dagster_run,
            dagster_event=run.get_run_success_event(),
        )
    )
    assert [(r.job_name, r.partition_key) for r in requests] == [
        (statements_job.name, missing),
        (votings_job.name, loaded),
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
