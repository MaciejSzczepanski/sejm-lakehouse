import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import SEJM_API_POOL, SejmApiResource
from src.sejm.ingestion.groups import (
    get_bilateral_group_details,
    get_bilateral_groups,
)


@dg.asset(
    kinds={"python", "polars"},
    name="bilateral_groups",
    partitions_def=term_partition,
    key_prefix="raw",
    group_name="sejm",
    io_manager_key="lake_io_manager",
    pool=SEJM_API_POOL,
)
def billateral_groups(
    context: dg.AssetExecutionContext, sejm_api: SejmApiResource
):
    client = sejm_api.client
    term = int(context.partition_key)
    groups = get_bilateral_groups(client=client, term=term)
    groups_data = []
    for group in groups.iter_rows(named=True):
        groups_data.append(
            get_bilateral_group_details(client, group["id"], term)
        )
    return pl.concat(groups_data)
