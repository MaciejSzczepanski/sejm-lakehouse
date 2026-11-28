import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import SejmApiResource
from src.sejm.ingestion.clubs import fetch_club_detailed_members, fetch_clubs


@dg.asset(
    kinds={"python", "polars"},
    name="clubs",
    io_manager_key="lake_io_manager",
    op_tags={"dagster/concurrency_key": "sejm_api"},
    partitions_def=term_partition,
    group_name="sejm",
    key_prefix="raw",
)
def clubs(context: dg.AssetExecutionContext, sejm_api: SejmApiResource):
    return fetch_clubs(sejm_api.client, term=int(context.partition_key))


@dg.asset(
    kinds={"python", "polars"},
    name="clubs_members",
    io_manager_key="lake_io_manager",
    op_tags={"dagster/concurrency_key": "sejm_api"},
    partitions_def=term_partition,
    group_name="sejm",
    key_prefix="raw",
    # key_prefix is not applied to inputs inferred from parameter names - without an
    # explicit AssetIn the `clubs` parameter would resolve to AssetKey(["clubs"]).
    ins={"clubs": dg.AssetIn(key=clubs.key)},
)
def club_members(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    clubs: pl.DataFrame,
):
    term = int(context.partition_key)
    output = []
    for club in clubs["name_short"].to_list():
        output.append(fetch_club_detailed_members(sejm_api.client, club, term))
    return pl.concat(output).with_columns(term=pl.lit(term))
