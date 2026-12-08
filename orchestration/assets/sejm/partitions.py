from datetime import datetime
from zoneinfo import ZoneInfo

import dagster as dg

from sejm.ingestion.config import CURRENT_TERM

zone = ZoneInfo("Europe/Warsaw")

daily_ingestion_partition = dg.DailyPartitionsDefinition(
    start_date=datetime(2026, 8, 1, tzinfo=zone), end_offset=1
)

term_partition = dg.StaticPartitionsDefinition(["9", "10"])

# The terms of term_partition that have ended: their state no longer changes, so the assets
# with no history in the API (deputies, clubs) take it once, as it stands at the end.
closed_term_partition = dg.StaticPartitionsDefinition(
    [t for t in term_partition.get_partition_keys() if int(t) < CURRENT_TERM]
)

sitting_day_partition = dg.DynamicPartitionsDefinition(name="sitting_day")

voting_day_partition = dg.DynamicPartitionsDefinition(name="voting_day")
