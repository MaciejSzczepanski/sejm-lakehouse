import dagster as dg

from orchestration.assets.sejm.partitions import (
    term_partition,
    voting_day_partition,
)
from orchestration.resources import SEJM_API_POOL, SejmApiResource
from src.sejm.ingestion.votings import (
    fetch_voting_day,
    list_voting_days,
)
from src.utils.keys import parse_sitting_day_key


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="votings",
    partitions_def=voting_day_partition,
    io_manager_key="lake_io_manager",
    pool=SEJM_API_POOL,
)
def voting_day(context: dg.AssetExecutionContext, sejm_api: SejmApiResource):
    term, sitting, voting_date = parse_sitting_day_key(context.partition_key)
    return fetch_voting_day(
        sejm_api.client, term=term, sitting=sitting, voting_date=voting_date
    )


@dg.asset(
    kinds={"python"},
    key_prefix="raw",
    group_name="sittings",
    partitions_def=term_partition,
    pool=SEJM_API_POOL,
)
def voting_days(
    context: dg.AssetExecutionContext, sejm_api: SejmApiResource
) -> dg.MaterializeResult:
    """Registers the term's past voting days the API reports as partitions of voting_day;
    sensors.py then requests the ones of the current term that are not loaded yet."""
    term = int(context.partition_key)
    known = context.instance.get_dynamic_partitions("voting_day")
    reported = list_voting_days(sejm_api.client, term, filter_past=True)
    new_keys = sorted(set(reported) - set(known))
    if new_keys:
        context.instance.add_dynamic_partitions("voting_day", new_keys)
    return dg.MaterializeResult(
        metadata={
            "term": term,
            "new_partitions_count": len(new_keys),
            "new_partitions": new_keys,
        }
    )
