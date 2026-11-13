import dagster as dg

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import SejmApiResource
from src.sejm.ingestion.prints import fetch_print_details, fetch_prints


@dg.asset(
    name="prints",
    io_manager_key="postgres_io_manager",
    group_name="sejm",
    key_prefix="raw",
    partitions_def=term_partition,
)
def prints(context: dg.AssetExecutionContext, sejm_api: SejmApiResource):
    term = int(context.partition_key)
    prints = fetch_prints(sejm_api.client, term=term)
    return prints
