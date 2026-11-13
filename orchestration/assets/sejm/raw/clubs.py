import dagster as dg

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import SejmApiResource
from src.sejm.ingestion.clubs import fetch_clubs


@dg.asset(
    name="clubs",
    io_manager_key="postgres_io_manager",
    op_tags={"dagster/concurrency_key": "sejm_api"},
    partitions_def=term_partition,
    group_name="sejm",
    key_prefix="raw",
)
def clubs(context: dg.AssetExecutionContext, sejm_api: SejmApiResource):
    return fetch_clubs(sejm_api.client, term=int(context.partition_key))
