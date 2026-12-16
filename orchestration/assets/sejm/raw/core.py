from datetime import date, datetime
from zoneinfo import ZoneInfo

import dagster as dg
import pendulum
import polars as pl

from orchestration.assets.sejm.partitions import (
    daily_ingestion_partition,
    term_partition,
)
from orchestration.resources import SEJM_API_POOL, SejmApiResource
from sejm.ingestion.core import (
    extract_sitting_days,
    fetch_deputies,
    fetch_sittings,
)

WARSAW_TZ = ZoneInfo("Europe/Warsaw")


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="snapshots",
    partitions_def=daily_ingestion_partition,
    io_manager_key="lake_io_manager",
    # Every snapshot is kept, a second one of the same day too: the history of the deputies'
    # attributes (education, profession, ...), which the API doesn't have. Staging takes
    # the latest record of each deputy.
    metadata={"write_mode": "append"},
    pool=SEJM_API_POOL,
)
def deputies(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
):
    ingestion_date = date.fromisoformat(context.partition_key)
    if ingestion_date != datetime.now(tz=WARSAW_TZ).date():
        raise dg.Failure(
            "deputies is snapshot-only; backfilling past dates is disabled."
        )
    df = fetch_deputies(sejm_api.client).with_columns(
        _loaded_at=datetime.now(tz=WARSAW_TZ),
    )
    return df


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="sittings",
    partitions_def=term_partition,
    io_manager_key="lake_io_manager",
    pool=SEJM_API_POOL,
)
def sittings(context: dg.AssetExecutionContext, sejm_api: SejmApiResource):
    term = int(context.partition_key)
    df = fetch_sittings(sejm_api.client, term=term)
    return df.with_columns(_loaded_at=pl.lit(pendulum.now()))


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="sittings",
    partitions_def=term_partition,
    io_manager_key="lake_io_manager",
)
def sitting_days(context: dg.AssetExecutionContext, sittings: pl.DataFrame):
    term = int(context.partition_key)
    days = extract_sitting_days(sittings, term=term)
    context.instance.add_dynamic_partitions(
        "sitting_day", days["partition_key"].to_list()
    )
    return days.with_columns(_loaded_at=datetime.now(tz=WARSAW_TZ))
