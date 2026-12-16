"""Clubs and their members - daily snapshots of the current term.

The API has no history of clubs: clubs lists the clubs that exist on the day, and
clubs/{club}/members the members of such a club over the term (with join and leave dates).
A club dissolved during the term disappears with its members - so the only record of it is a
snapshot taken while it existed. Both assets are therefore partitioned by day and take the
state of today only, like raw.deputies, appended - every snapshot is kept, a second one of the
same day too; staging puts the snapshots together (the lifetime of every club and membership,
with the attributes of its latest record). Ended terms are taken once, at their end - see
term_end.py.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import daily_ingestion_partition
from orchestration.resources import SEJM_API_POOL, SejmApiResource
from sejm.ingestion.config import CURRENT_TERM
from src.sejm.ingestion.clubs import fetch_club_detailed_members, fetch_clubs

WARSAW_TZ = ZoneInfo("Europe/Warsaw")


def _require_today(context: dg.AssetExecutionContext) -> None:
    if date.fromisoformat(context.partition_key) != datetime.now(tz=WARSAW_TZ).date():
        raise dg.Failure(
            f"{context.asset_key.to_user_string()} is snapshot-only; backfilling past "
            "dates is disabled."
        )


@dg.asset(
    kinds={"python", "polars"},
    name="clubs",
    io_manager_key="lake_io_manager",
    metadata={"write_mode": "append"},
    pool=SEJM_API_POOL,
    partitions_def=daily_ingestion_partition,
    group_name="snapshots",
    key_prefix="raw",
)
def clubs(context: dg.AssetExecutionContext, sejm_api: SejmApiResource):
    _require_today(context)
    return fetch_clubs(sejm_api.client, term=CURRENT_TERM)


@dg.asset(
    kinds={"python", "polars"},
    name="clubs_members",
    io_manager_key="lake_io_manager",
    metadata={"write_mode": "append"},
    pool=SEJM_API_POOL,
    partitions_def=daily_ingestion_partition,
    group_name="snapshots",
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
    _require_today(context)
    return fetch_members_of_clubs(sejm_api, clubs, CURRENT_TERM)


def fetch_members_of_clubs(
    sejm_api: SejmApiResource, clubs: pl.DataFrame, term: int
) -> pl.DataFrame:
    """Members over the term of every club in `clubs` (an output of fetch_clubs)."""
    output = [
        fetch_club_detailed_members(sejm_api.client, club, term)
        for club in clubs["name_short"].to_list()
    ]
    return pl.concat(output).with_columns(term=pl.lit(term))
