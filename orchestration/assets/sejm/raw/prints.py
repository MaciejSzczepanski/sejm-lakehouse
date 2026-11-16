import dagster as dg
import polars as pl
import sqlalchemy as sa

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import PostgresResource, SejmApiResource
from src.sejm.ingestion.prints import (
    fetch_prints,
    fetch_process_details,
    fetch_processes_list,
    process_details_schema,
)
from utils.polars_schema import align_to_schema


@dg.asset(
    name="prints",
    io_manager_key="postgres_io_manager",
    group_name="sejm",
    key_prefix="raw",
    partitions_def=term_partition,
    metadata={"postgres_write_mode": "append"},
)
def prints(
    context: dg.AssetExecutionContext, sejm_api: SejmApiResource
) -> pl.DataFrame:
    term = int(context.partition_key)
    prints = fetch_prints(sejm_api.client, term=term)
    return prints


@dg.asset(
    name="process_details",
    io_manager_key="postgres_io_manager",
    group_name="sejm",
    key_prefix="raw",
    partitions_def=term_partition,
)
def process_details(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    postgres: PostgresResource,
) -> pl.DataFrame:
    term = context.partition_key
    engine = postgres.get_engine()

    with engine.connect() as conn:
        # last_modified = conn.execute(
        #     sa.select(sa.func.max("change_date")).select_from(
        #         sa.table("raw.process_details")
        #     )
        # ).scalar_one()
        last_modified = conn.execute(
            sa.text("""
SELECT MAX(change_date) FROM raw.process_details
""")
        ).scalar_one()
    context.log.info(last_modified)
    processes = fetch_processes_list(
        sejm_api.client, term=int(term), last_modified=last_modified
    )
    details = [
        fetch_process_details(sejm_api.client, term, process)
        for process in processes["number"].to_list()
    ]
    if not details:
        return align_to_schema(pl.DataFrame(), process_details_schema)
    return pl.concat(details, how="vertical")
