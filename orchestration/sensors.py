"""What follows the scheduled jobs: the days of the sittings, then dbt (see jobs.py)."""

from collections.abc import Iterable, Iterator
from datetime import date, datetime

import dagster as dg

from orchestration.assets.sejm.partitions import voting_day_partition
from orchestration.jobs import (
    assets_of,
    dbt_build_job,
    ingestion_jobs,
    sittings_job,
    statements_job,
    votings_job,
)
from orchestration.resources import DuckLakeResource
from sejm.ingestion.config import CURRENT_TERM, WARSAW_TZ
from utils.keys import parse_sitting_day_key

# Days whose transcript has a number of statements other than the rows loaded: one published
# since, or one loaded before it was complete. A day with none in the API is not published.
_STATEMENT_DAYS_QUERY = """
WITH latest_checks AS (
    SELECT DISTINCT ON (sitting_day_key)
        sitting_day_key,
        statements_count
    FROM raw.statement_checks
    WHERE term = $term
    ORDER BY sitting_day_key, _loaded_at DESC
),

loaded AS (
    SELECT
        _dagster_partition_key AS sitting_day_key,
        count(*) AS statements_count
    FROM raw.statements
    WHERE term = $term
    GROUP BY 1
)

SELECT c.sitting_day_key
FROM latest_checks AS c
LEFT JOIN loaded AS l USING (sitting_day_key)
WHERE
    c.statements_count > 0
    AND c.statements_count <> coalesce(l.statements_count, 0)
ORDER BY c.sitting_day_key
"""

_UNFINISHED = [
    dg.DagsterRunStatus.QUEUED,
    dg.DagsterRunStatus.NOT_STARTED,
    dg.DagsterRunStatus.STARTING,
    dg.DagsterRunStatus.STARTED,
    dg.DagsterRunStatus.CANCELING,
]


def statement_days_to_load(lake: DuckLakeResource, term: int) -> list[str]:
    with lake.connect() as con:
        rows = con.execute(_STATEMENT_DAYS_QUERY, {"term": term}).fetchall()
    return [day for (day,) in rows]


def voting_days_to_load(
    known: Iterable[str], loaded: Iterable[str], term: int, today: date
) -> list[str]:
    """The API lists only days that have votings, so a known day is one to load. Today is
    left for tomorrow: the day is not over."""

    def is_due(key: str) -> bool:
        key_term, _, day = parse_sitting_day_key(key)
        return int(key_term) == term and day < today

    return sorted(key for key in set(known) - set(loaded) if is_due(key))


@dg.run_status_sensor(
    run_status=dg.DagsterRunStatus.SUCCESS,
    monitored_jobs=[sittings_job],
    request_jobs=[statements_job, votings_job],
    minimum_interval_seconds=3600 * 24,
)
def missing_sitting_days_sensor(
    context: dg.RunStatusSensorContext, lake: DuckLakeResource
) -> Iterator[dg.RunRequest]:
    """Once the calendar is loaded and the transcripts checked, the days of the current term
    to load. A day that failed is tried again the next day. The days of an ended term are
    loaded by hand."""
    today = datetime.now(tz=WARSAW_TZ).date()
    voting_days = voting_days_to_load(
        known=voting_day_partition.get_partition_keys(
            dynamic_partitions_store=context.instance
        ),
        loaded=context.instance.get_materialized_partitions(
            dg.AssetKey(["raw", "voting_day"])
        ),
        term=CURRENT_TERM,
        today=today,
    )
    for job, days in (
        (statements_job, statement_days_to_load(lake, CURRENT_TERM)),
        (votings_job, voting_days),
    ):
        for key in days:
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
