"""When the jobs start; jobs.py has the whole flow.

The daily ingestion starts at one time and queues for the Sejm API pool, so that dbt, which
waits for all of it, is built once.
"""

from datetime import datetime

import dagster as dg

from orchestration.jobs import (
    api_documentation_job,
    bilateral_groups_job,
    committees_job,
    inquiries_job,
    lake_cleanup_job,
    legislation_job,
    sittings_job,
    snapshots_job,
)
from sejm.ingestion.config import CURRENT_TERM, WARSAW_TZ

TIMEZONE = "Europe/Warsaw"
DAILY_INGESTION = "7 6 * * *"


def _current_term_schedule(
    name: str, job: dg.UnresolvedAssetJobDefinition, cron_schedule: str
) -> dg.ScheduleDefinition:
    return dg.ScheduleDefinition(
        name=name,
        job=job,
        cron_schedule=cron_schedule,
        execution_timezone=TIMEZONE,
        execution_fn=lambda _: dg.RunRequest(partition_key=str(CURRENT_TERM)),
    )


# Deputies, clubs and their members have no history in the API: each run takes today's state
# into today's partition (the assets refuse any other day), so a missed day is a gap that
# cannot be filled later.
@dg.schedule(
    job=snapshots_job,
    cron_schedule=DAILY_INGESTION,
    execution_timezone=TIMEZONE,
)
def daily_snapshots_schedule(_: dg.ScheduleEvaluationContext):
    today = datetime.now(tz=WARSAW_TZ).date().isoformat()
    return dg.RunRequest(partition_key=today, run_key=today)


schedules = [
    dg.ScheduleDefinition(
        name="daily_lake_cleanup_schedule",
        job=lake_cleanup_job,
        cron_schedule="7 5 * * *",
        execution_timezone=TIMEZONE,
    ),
    dg.ScheduleDefinition(
        name="daily_api_documentation_schedule",
        job=api_documentation_job,
        cron_schedule="37 5 * * *",
        execution_timezone=TIMEZONE,
    ),
    daily_snapshots_schedule,
    _current_term_schedule(
        "daily_legislation_schedule", legislation_job, DAILY_INGESTION
    ),
    _current_term_schedule(
        "daily_committees_schedule", committees_job, DAILY_INGESTION
    ),
    _current_term_schedule("daily_inquiries_schedule", inquiries_job, DAILY_INGESTION),
    _current_term_schedule("daily_sittings_schedule", sittings_job, DAILY_INGESTION),
    _current_term_schedule(
        "weekly_bilateral_groups_schedule", bilateral_groups_job, "7 6 * * 0"
    ),
]
