from datetime import datetime
from zoneinfo import ZoneInfo

import dagster as dg

zone = ZoneInfo("Europe/Warsaw")

daily_ingestion_partition = dg.DailyPartitionsDefinition(
    start_date=datetime(2026, 8, 1, tzinfo=zone), end_offset=1
)

term_partition = dg.StaticPartitionsDefinition(["9", "10"])

sitting_day_partition = dg.DynamicPartitionsDefinition(name="sitting_day")

voting_day_partition = dg.DynamicPartitionsDefinition(name="voting_day")
