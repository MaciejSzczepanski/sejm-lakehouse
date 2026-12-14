"""The state of ended terms for the assets whose API has no history - deputies, clubs, club
members.

During a term these are taken as daily snapshots of the current term (core.deputies,
clubs.clubs, clubs.club_members). An ended term no longer changes: the API serves its state
at the end, so it is taken once per term (closed_term_partition), into the same raw tables as
the daily snapshots - its partition key is the term ("9"), theirs a day. Staging reads both
the same way; for a term key the snapshot day is the day it was loaded. Unlike the daily
snapshots, which are appended, the state at the end of a term is final: taking a term again
replaces it (write_mode replace, stated explicitly since the daily assets append to these
tables).

dbt sees the raw tables as sources of the daily assets only, so these assets show no dbt
models downstream in the Dagster lineage.
"""

import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import closed_term_partition
from orchestration.assets.sejm.raw.clubs import fetch_members_of_clubs
from orchestration.resources import SEJM_API_POOL, SejmApiResource
from sejm.ingestion.clubs import fetch_clubs
from sejm.ingestion.core import fetch_deputies

_COMMON = {
    "kinds": {"python", "polars"},
    "key_prefix": "raw",
    "group_name": "sejm",
    "partitions_def": closed_term_partition,
    "io_manager_key": "lake_io_manager",
    "pool": SEJM_API_POOL,
}


@dg.asset(
    name="deputies_term_end",
    metadata={"table": "deputies", "write_mode": "replace"},
    **_COMMON,
)
def deputies_term_end(context: dg.AssetExecutionContext, sejm_api: SejmApiResource):
    return fetch_deputies(sejm_api.client, term=int(context.partition_key))


@dg.asset(
    name="clubs_term_end",
    metadata={"table": "clubs", "write_mode": "replace"},
    **_COMMON,
)
def clubs_term_end(context: dg.AssetExecutionContext, sejm_api: SejmApiResource):
    return fetch_clubs(sejm_api.client, term=int(context.partition_key))


@dg.asset(
    name="clubs_members_term_end",
    metadata={"table": "clubs_members", "write_mode": "replace"},
    ins={"clubs": dg.AssetIn(key=clubs_term_end.key)},
    **_COMMON,
)
def clubs_members_term_end(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    clubs: pl.DataFrame,
):
    return fetch_members_of_clubs(sejm_api, clubs, int(context.partition_key))


term_end_job = dg.define_asset_job(
    name="term_end_snapshots",
    selection=dg.AssetSelection.assets(
        deputies_term_end, clubs_term_end, clubs_members_term_end
    ),
    partitions_def=closed_term_partition,
)
