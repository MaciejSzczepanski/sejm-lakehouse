"""Statements of the sitting days, and the daily check whether their transcripts are published.

A sitting day is in the calendar from the start, its transcript comes later, and the API does
not say when, nor whether it comes whole. So statement_checks counts every day what the API
lists, and sensors.py requests `statements` for a day whose count differs from the rows
loaded: one just published, or one loaded before it was complete.
"""

from datetime import datetime

import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import sitting_day_partition, term_partition
from orchestration.assets.sejm.raw.core import sitting_days
from orchestration.resources import SEJM_API_POOL, DuckLakeResource, SejmApiResource
from sejm.ingestion.config import WARSAW_TZ
from src.sejm.ingestion.statements import fetch_statements_for_day, list_statements

# How long after a day already loaded is still compared with the API.
RECHECK_DAYS = 14

_DAYS_TO_CHECK_QUERY = """
SELECT d.partition_key
FROM raw.sitting_days AS d
WHERE
    d.term = $term
    AND d.dates < $today
    AND (
        d.dates >= $today - $recheck_days
        OR NOT EXISTS (
            SELECT 1 FROM raw.statements AS s
            WHERE s._dagster_partition_key = d.partition_key
        )
    )
ORDER BY d.dates
"""


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="sittings",
    partitions_def=term_partition,
    io_manager_key="lake_io_manager",
    # A log: a row per check of a day, never changed.
    metadata={"write_mode": "append", "allow_empty": True},
    # Only the table has to be there - the days to check are queried.
    deps=[sitting_days],
    pool=SEJM_API_POOL,
)
def statement_checks(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
) -> pl.DataFrame:
    """How many statements the API lists for the past sitting days that have none loaded or
    are at most RECHECK_DAYS old; 0 means the transcript is not published yet."""
    term = int(context.partition_key)
    params = {
        "term": term,
        "today": datetime.now(tz=WARSAW_TZ).date(),
        "recheck_days": RECHECK_DAYS,
    }
    with lake.connect() as con:
        days = [day for (day,) in con.execute(_DAYS_TO_CHECK_QUERY, params).fetchall()]
    counts = [list_statements(sejm_api.client, day).height for day in days]
    context.add_output_metadata({"not_published": counts.count(0)})
    return pl.DataFrame(
        {"sitting_day_key": days, "statements_count": counts},
        schema={"sitting_day_key": pl.String, "statements_count": pl.Int64},
    ).with_columns(term=pl.lit(term, dtype=pl.Int64))


@dg.asset(
    kinds={"python", "polars"},
    name="statements",
    group_name="statements",
    key_prefix="raw",
    partitions_def=sitting_day_partition,
    io_manager_key="lake_io_manager",
    metadata={"column_renames": {"statement": "text_raw"}},
    pool=SEJM_API_POOL,
)
def statements(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
):
    sitting_day = context.partition_key
    context.log.info(f"Fetching statements for sitting day: {sitting_day}")
    return fetch_statements_for_day(sejm_api.client, sitting_day)
