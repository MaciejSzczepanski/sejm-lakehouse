import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo

import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import SEJM_API_POOL, DuckLakeResource, SejmApiResource
from sejm.ingestion.client import SejmApiNotFound  # the class the client raises
from src.sejm.ingestion.committees import (
    fetch_committee_details,
    fetch_committee_htmls,
    fetch_committee_members,
    fetch_committee_sittings,
    fetch_committees_list,
    schema_committee_members,
)
from utils.hashing import to_sha256
from utils.polars_schema import to_snake

WARSAW_TZ = ZoneInfo("Europe/Warsaw")

# Columns of raw.committee_sitting_html written by the asset; _loaded_at and
# _dagster_partition_key are added by the IO manager.
_COMMITTEE_SITTING_HTML_SCHEMA = pl.Schema(
    {
        "committee_sitting_key": pl.String,
        "term": pl.Int64,
        "code": pl.String,
        "num": pl.Int64,
        "http_status": pl.Int16,
        "attempts": pl.Int32,
        "first_attempt_at": pl.Datetime(time_zone="Europe/Warsaw"),
        "last_attempt_at": pl.Datetime(time_zone="Europe/Warsaw"),
        "html": pl.String,
    }
)


# Committees and their subcommittees of a term, as stored by the `committees` asset.
_COMMITTEE_CODES_QUERY = """
SELECT code FROM raw.committees WHERE term = $term
    UNION
SELECT unnest(from_json(sub_committees, '["VARCHAR"]')) AS code
FROM raw.committees WHERE term = $term
"""


def _committee_codes(lake: DuckLakeResource, term: int) -> list[str]:
    with lake.connect() as con:
        rows = con.execute(_COMMITTEE_CODES_QUERY, {"term": term}).fetchall()
    return sorted(code for (code,) in rows)


class CommitteeSittingHtmlConfig(dg.Config):
    # A sitting whose HTML is still 404 this many days after the sitting date is no longer
    # asked for; the record is taken as never published.
    retry_404_days: int = 60
    batch_size: int = 5


@dg.asset(
    kinds={"python", "polars"},
    name="committees",
    io_manager_key="lake_io_manager",
    group_name="committees",
    key_prefix="raw",
    partitions_def=term_partition,
    pool=SEJM_API_POOL,
)
def committees(context: dg.AssetExecutionContext, sejm_api: SejmApiResource):
    term = int(context.partition_key)
    main_committees = fetch_committees_list(
        sejm_api.client, term=int(context.partition_key)
    )
    sub_committees = [
        committee
        for sublist in main_committees["sub_committees"].unique().to_list()
        if sublist
        for committee in sublist
    ]
    all_committtees = main_committees["code"].to_list() + sub_committees

    committees_details = []
    for c in all_committtees:
        print(f"starting fetching {c} details")
        c_details = fetch_committee_details(sejm_api.client, c, term)
        committees_details.append(c_details)
        print(c_details)
        print(f"fetched {c} details\n----------------")
    return pl.concat(committees_details).with_columns(term=pl.lit(term))


@dg.asset(
    kinds={"python", "polars"},
    name="committees_sittings",
    io_manager_key="lake_io_manager",
    group_name="committees",
    key_prefix="raw",
    partitions_def=term_partition,
    deps=[committees],
    pool=SEJM_API_POOL,
)
def commmittes_sittings(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
):
    term = int(context.partition_key)
    codes = _committee_codes(lake, term)
    output = []
    for c in codes:
        output.append(fetch_committee_sittings(sejm_api.client, c, term))
        print(output)

    return (
        pl.concat(output)
        .with_columns(
            term=pl.lit(term),
        )
        .with_columns(
            committee_sitting_key=pl.concat_str(
                "code", "num", "term", separator="|"
            ).map_elements(to_sha256, pl.String),
        )
    )


@dg.asset(
    kinds={"python", "polars"},
    name="committees_members",
    io_manager_key="lake_io_manager",
    pool=SEJM_API_POOL,
    group_name="committees",
    key_prefix="raw",
    partitions_def=term_partition,
    # Only the table has to be there - the codes are queried, as in committees_sittings.
    deps=[committees],
)
def committees_members(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
) -> pl.DataFrame:
    """Members of every committee and subcommittee over the whole term, one row per
    membership period (a deputy who left and rejoined has a row per period).

    raw.committees.members holds only the current composition; this is what lets a committee
    sitting be matched with the composition on its date.
    """
    term = int(context.partition_key)
    codes = _committee_codes(lake, term)
    context.log.info(f"fetching members of {len(codes)} committees")

    output = []
    for code in codes:
        try:
            output.append(fetch_committee_members(sejm_api.client, code, term))
        except SejmApiNotFound:
            context.log.warning(f"no members endpoint for committee {code}")
    if not output:
        raise dg.Failure(f"no committee members fetched for term {term}")
    # Explicit columns: a committee with no members gives a frame without rows, and
    # concat needs the same layout everywhere.
    columns = ["committee_code", *(to_snake(c) for c in schema_committee_members)]
    return pl.concat([df.select(columns) for df in output]).with_columns(
        term=pl.lit(term)
    )


@dg.asset(
    kinds={"python", "polars"},
    name="committee_sitting_html",
    io_manager_key="lake_io_manager",
    pool=SEJM_API_POOL,
    partitions_def=term_partition,
    group_name="committees",
    key_prefix="raw",
    # A log of fetch attempts: a row per attempt, never changed (see the docstring).
    metadata={"write_mode": "append", "allow_empty": True},
    # Only the table has to be there - the sittings to fetch are queried below, so loading
    # the partition through the IO manager would be wasted.
    deps=[commmittes_sittings],
)
def committe_sitting_html(
    context: dg.AssetExecutionContext,
    config: CommitteeSittingHtmlConfig,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
) -> pl.DataFrame:
    """HTML record of every committee sitting of the term, with the state of fetching it.

    The API publishes the record days or weeks after the sitting and answers 404 until then.
    Each run fetches the sittings with no row yet, and those that got a 404 last time while
    they're at most `retry_404_days` old - after that the record is taken as never published
    and the sitting is left with its last 404.

    Every attempt is appended as a row (html NULL while http_status is 404) carrying the
    running state - attempts so far, first and this attempt's time - so the latest row of a
    sitting is its state, and the earlier ones are the history of how it got there.
    """
    term = int(context.partition_key)
    # The key comes from raw.committees_sittings, so both tables always hash it the same way.
    query = """
WITH latest_attempts AS (
    SELECT DISTINCT ON (committee_sitting_key)
        committee_sitting_key,
        http_status,
        attempts,
        first_attempt_at
    FROM raw.committee_sitting_html
    WHERE term = $term
    ORDER BY committee_sitting_key, _loaded_at DESC
)

SELECT
    s.committee_sitting_key,
    s.term,
    s.code,
    s.num,
    h.attempts,
    h.first_attempt_at
FROM raw.committees_sittings AS s
LEFT JOIN latest_attempts AS h USING (committee_sitting_key)
WHERE
    s.term = $term
    AND (
        h.committee_sitting_key IS NULL
        OR (h.http_status = 404 AND s.date >= current_date - $retry_404_days)
    )
"""
    with lake.connect() as con:
        rows = (
            con.sql(
                query,
                params={"term": term, "retry_404_days": config.retry_404_days},
            )
            .pl()
            .to_dicts()
        )
    context.log.info(f"{len(rows)} committee sittings to fetch the HTML of")
    if not rows:
        return pl.DataFrame([], schema=_COMMITTEE_SITTING_HTML_SCHEMA)

    def log_progress(completed: int, total: int) -> None:
        if completed % 100 == 0 or completed == total:
            context.log.info(f"Fetched {completed}/{total} committee sittings")

    sittings = [(row["code"], row["num"]) for row in rows]
    htmls = asyncio.run(
        fetch_committee_htmls(
            sejm_api.client,
            sittings,
            term,
            batch_size=config.batch_size,
            on_progress=log_progress,
        )
    )

    attempted_at = datetime.now(tz=WARSAW_TZ)
    output = [
        {
            "committee_sitting_key": row["committee_sitting_key"],
            "term": row["term"],
            "code": row["code"],
            "num": row["num"],
            "http_status": 404 if html is None else 200,
            "attempts": (row["attempts"] or 0) + 1,
            "first_attempt_at": row["first_attempt_at"] or attempted_at,
            "last_attempt_at": attempted_at,
            "html": html,
        }
        for row, html in zip(rows, htmls, strict=True)
    ]
    # Explicit schema: an empty run still yields a frame with the table's columns.
    return pl.DataFrame(output, schema=_COMMITTEE_SITTING_HTML_SCHEMA)
