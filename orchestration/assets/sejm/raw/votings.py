import dagster as dg

from orchestration.assets.sejm.partitions import (
    term_partition,
    voting_day_partition,
)
from orchestration.resources import SejmApiResource
from sejm.ingestion.config import CURRENT_TERM
from src.sejm.ingestion.votings import (
    fetch_voting_day,
    list_voting_days,
)
from src.utils.keys import parse_sitting_day_key


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="sejm",
    partitions_def=voting_day_partition,
    io_manager_key="lake_io_manager",
    op_tags={"dagster/concurrency_key": "sejm_api"},
)
def voting_day(context: dg.AssetExecutionContext, sejm_api: SejmApiResource):
    term, sitting, voting_date = parse_sitting_day_key(context.partition_key)
    return fetch_voting_day(
        sejm_api.client, term=term, sitting=sitting, voting_date=voting_date
    )


def sync_voting_partitions(
    instance: dg.DagsterInstance,
    sejm_api: SejmApiResource,
    term: int,
    filter_past: bool = False,
) -> list[str]:
    """Diff the API's currently known voting days against already-registered dynamic
    partitions and register whatever's new. Returns the newly-registered keys."""
    known = set(instance.get_dynamic_partitions("voting_day"))
    current = set(
        list_voting_days(sejm_api.client, term, filter_past=filter_past)
    )
    new_keys = sorted(current - known)
    if new_keys:
        instance.add_dynamic_partitions("voting_day", new_keys)
    return new_keys


@dg.asset(
    kinds={"python"},
    key_prefix="raw",
    group_name="sejm",
    partitions_def=term_partition,
    op_tags={"dagster/concurrency_key": "sejm_api"},
)
def voting_days(
    context: dg.AssetExecutionContext, sejm_api: SejmApiResource
) -> dg.MaterializeResult:
    """Register all known voting-day dynamic partitions for a term (e.g. for backfilling)."""
    term = int(context.partition_key)
    new_keys = sync_voting_partitions(
        context.instance, sejm_api, term=term, filter_past=True
    )
    return dg.MaterializeResult(
        metadata={
            "term": term,
            "new_partitions_count": len(new_keys),
            "new_partitions": new_keys,
        }
    )


voting_job = dg.define_asset_job(
    name="votings_ingestion", selection=dg.AssetSelection.assets(voting_day)
)


@dg.schedule(
    job=voting_job,
    cron_schedule="23 10 * * *",
    execution_timezone="Europe/Warsaw",
    required_resource_keys={"sejm_api"},
)
def daily_voting_check_schedule(context: dg.ScheduleEvaluationContext):
    sejm_api: SejmApiResource = context.resources.sejm_api
    new_keys = sync_voting_partitions(
        context.instance, sejm_api, CURRENT_TERM, filter_past=True
    )
    for key in new_keys:
        yield dg.RunRequest(partition_key=key, run_key=key)
