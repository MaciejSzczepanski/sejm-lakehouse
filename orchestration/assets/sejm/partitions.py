from datetime import datetime
from zoneinfo import ZoneInfo

import dagster as dg

zone = ZoneInfo("Europe/Warsaw")

daily_ingestion_partition = dg.DailyPartitionsDefinition(
    start_date=datetime(2026, 8, 1, tzinfo=zone), end_offset=1
)

term_partition = dg.StaticPartitionsDefinition(["9", "10"])

# Composite "{term}_{sittingNumber}_{date}" keys, seeded at runtime by the sitting_days
# asset (see core.py) / sync_voting_partitions (see voting.py) - not known statically.
sitting_day_partition = dg.DynamicPartitionsDefinition(name="sitting_day")
voting_day_partition = dg.DynamicPartitionsDefinition(name="voting_day")

# Composite "{term}_{date}" keys (sentDate, not tied to a sitting) - seeded at runtime by
# sync_inquiry_partitions / daily_*_check_sensor (see inquiry.py).
interpellation_day_partition = dg.DynamicPartitionsDefinition(name="interpellation_day")
written_question_day_partition = dg.DynamicPartitionsDefinition(
    name="written_question_day"
)

# Composite "{kind}_{term}_{date}" keys, consumed by intermediate/inquiries. Both raw
# inquiry tables land in one intermediate table, so the kind has to be part of the key -
# otherwise materializing interpellations for a given day would delete that day's written
# questions, which share the plain "{term}_{date}" key. Seeded from what actually reached
# raw (see sync_inquiry_day_partitions), not from the API.
#
# The name is a named constant because DagsterInstance.get_dynamic_partitions() takes the
# set name as a plain str, while DynamicPartitionsDefinition.name is typed str | None.
INQUIRY_DAY_PARTITION_SET = "inquiry_day"
inquiry_day_partition = dg.DynamicPartitionsDefinition(name=INQUIRY_DAY_PARTITION_SET)
