import dagster as dg

from orchestration.assets.sejm.partitions import sitting_day_partition
from orchestration.resources import SEJM_API_POOL, SejmApiResource
from src.sejm.ingestion.statements import fetch_statements_for_day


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
