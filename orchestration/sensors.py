"""What follows the scheduled jobs: the days of the sittings, then dbt (see jobs.py)."""

from collections.abc import Iterable, Iterator
from datetime import date, datetime

import dagster as dg

from orchestration.assets.sejm.partitions import (
    sitting_day_partition,
    voting_day_partition,
)
from orchestration.jobs import (
    assets_of,
    dbt_build_job,
    ingestion_jobs,
    sittings_job,
    statements_job,
    votings_job,
)
from sejm.ingestion.config import CURRENT_TERM, WARSAW_TZ
from utils.keys import parse_sitting_day_key

# The jobs of one day each: their partitions and the asset that tells a loaded day.
_DAY_JOBS = [
    (statements_job, sitting_day_partition, dg.AssetKey(["raw", "statements"])),
    (votings_job, voting_day_partition, dg.AssetKey(["raw", "voting_day"])),
]

_UNFINISHED = [
    dg.DagsterRunStatus.QUEUED,
    dg.DagsterRunStatus.NOT_STARTED,
    dg.DagsterRunStatus.STARTING,
    dg.DagsterRunStatus.STARTED,
    dg.DagsterRunStatus.CANCELING,
]


def missing_days(
    known: Iterable[str], loaded: Iterable[str], term: int, today: date
) -> list[str]:
    """Keys of the term's days to load. Today is left for tomorrow: the day is not over."""

    def is_due(key: str) -> bool:
        key_term, _, day = parse_sitting_day_key(key)
        return int(key_term) == term and day < today

    return sorted(key for key in set(known) - set(loaded) if is_due(key))


@dg.run_status_sensor(
    run_status=dg.DagsterRunStatus.SUCCESS,
    monitored_jobs=[sittings_job],
    request_jobs=[job for job, _, _ in _DAY_JOBS],
)
def missing_sitting_days_sensor(
    context: dg.RunStatusSensorContext,
) -> Iterator[dg.RunRequest]:
    """Once the calendar is loaded, every past day of the current term not loaded yet. A day
    that failed is tried again the next day. The days of an ended term are loaded by hand."""
    today = datetime.now(tz=WARSAW_TZ).date()
    for job, partitions_def, asset_key in _DAY_JOBS:
        known = partitions_def.get_partition_keys(
            dynamic_partitions_store=context.instance
        )
        loaded = context.instance.get_materialized_partitions(asset_key)
        for key in missing_days(known, loaded, CURRENT_TERM, today):
            yield dg.RunRequest(
                job_name=job.name,
                partition_key=key,
                run_key=f"{job.name}:{key}:{today}",
            )


@dg.sensor(job=dbt_build_job, minimum_interval_seconds=5 * 60)
def dbt_build_sensor(
    context: dg.SensorEvaluationContext,
) -> dg.RunRequest | dg.SkipReason:
    """Builds dbt when no run of any job is in progress or queued and an ingestion asset has
    been materialized since the last build.

    A failed ingestion run doesn't hold the build back. A failed build is not repeated until
    something new is loaded: the run key is the newest materialization, and Dagster starts
    one run per key."""
    unfinished = context.instance.get_runs(
        filters=dg.RunsFilter(statuses=_UNFINISHED), limit=1
    )
    if unfinished:
        return dg.SkipReason(f"waiting for {unfinished[0].job_name}")

    assert context.repository_def is not None
    ingested = assets_of(ingestion_jobs).resolve(context.repository_def.asset_graph)
    newest = max(
        (
            record.asset_entry.last_materialization_storage_id or 0
            for record in context.instance.get_asset_records(list(ingested))
        ),
        default=0,
    )
    if not newest:
        return dg.SkipReason("nothing has been loaded yet")
    return dg.RunRequest(run_key=str(newest))


sensors = [missing_sitting_days_sensor, dbt_build_sensor]
