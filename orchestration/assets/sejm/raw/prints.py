import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import SEJM_API_POOL, DuckLakeResource, SejmApiResource
from src.sejm.ingestion.prints import (
    fetch_prints,
    fetch_process_details,
    fetch_processes_list,
    process_details_schema,
)
from utils.polars_schema import from_json


@dg.asset(
    kinds={"python", "polars"},
    name="prints",
    io_manager_key="lake_io_manager",
    group_name="sejm",
    key_prefix="raw",
    partitions_def=term_partition,
    metadata={"write_mode": "append"},
    pool=SEJM_API_POOL,
)
def prints(
    context: dg.AssetExecutionContext, sejm_api: SejmApiResource
) -> pl.DataFrame:
    term = int(context.partition_key)
    prints = fetch_prints(sejm_api.client, term=term)
    return prints


@dg.asset(
    kinds={"python", "polars"},
    name="process_details",
    io_manager_key="lake_io_manager",
    group_name="sejm",
    key_prefix="raw",
    partitions_def=term_partition,
    pool=SEJM_API_POOL,
)
def process_details(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
) -> pl.DataFrame:
    term = context.partition_key

    with lake.connect() as con:
        (last_modified,) = con.execute(
            "SELECT MAX(change_date) FROM raw.process_details"
        ).fetchone()
    context.log.info(last_modified)
    processes = fetch_processes_list(
        sejm_api.client, term=int(term), last_modified=last_modified
    )
    details = [
        fetch_process_details(sejm_api.client, term, process)
        for process in processes["number"].to_list()
    ]
    if not details:
        return from_json([], process_details_schema)
    return pl.concat(details, how="vertical")
