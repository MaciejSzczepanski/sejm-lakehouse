"""Daily snapshots of the API lists that have no history - deputies, clubs, club members.

Each run takes today's state into today's partition (the assets refuse any other day), so a
missed day is a gap in the history that cannot be filled later: the schedule runs every day.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import dagster as dg

from orchestration.assets.sejm.partitions import daily_ingestion_partition
from orchestration.assets.sejm.raw.clubs import club_members, clubs
from orchestration.assets.sejm.raw.core import deputies

WARSAW_TZ = ZoneInfo("Europe/Warsaw")

snapshots_job = dg.define_asset_job(
    name="daily_snapshots",
    selection=dg.AssetSelection.assets(deputies, clubs, club_members),
    partitions_def=daily_ingestion_partition,
)


@dg.schedule(
    job=snapshots_job,
    cron_schedule="7 6 * * *",
    execution_timezone="Europe/Warsaw",
)
def daily_snapshots_schedule(context: dg.ScheduleEvaluationContext):
    today = datetime.now(tz=WARSAW_TZ).date().isoformat()
    return dg.RunRequest(partition_key=today, run_key=today)
