"""Bills and draft resolutions submitted to the Sejm (projekty wniesione), one partition per term.

The API serves only the current state of each submission (status, withdrawn date, public
consultation) and has no change date to load from, so each run takes the whole list of the
term and replaces its partition.
"""

import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import SEJM_API_POOL, SejmApiResource
from sejm.ingestion.bills import fetch_bills


@dg.asset(
    kinds={"python", "polars"},
    name="bills",
    io_manager_key="lake_io_manager",
    group_name="legislation",
    key_prefix="raw",
    partitions_def=term_partition,
    pool=SEJM_API_POOL,
)
def bills(context: dg.AssetExecutionContext, sejm_api: SejmApiResource) -> pl.DataFrame:
    bills = fetch_bills(sejm_api.client, term=int(context.partition_key))
    context.log.info(f"{bills.height} bills in term {context.partition_key}")
    return bills
