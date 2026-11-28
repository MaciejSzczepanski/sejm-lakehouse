from datetime import datetime
from zoneinfo import ZoneInfo

import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import DuckLakeResource, SejmApiResource
from src.sejm.ingestion.committees import (
    fetch_committee_details,
    fetch_committee_html,
    fetch_committee_sittings,
    fetch_committees_list,
)
from utils.hashing import to_sha256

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


class CommitteeSittingHtmlConfig(dg.Config):
    # A sitting whose HTML is still 404 this many days after the sitting date is no longer
    # asked for; the record is taken as never published.
    retry_404_days: int = 60


@dg.asset(
    kinds={"python", "polars"},
    name="committees",
    io_manager_key="lake_io_manager",
    group_name="sejm",
    key_prefix="raw",
    partitions_def=term_partition,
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
    group_name="sejm",
    key_prefix="raw",
    partitions_def=term_partition,
    deps=[committees],
)
def commmittes_sittings(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
):
    term = int(context.partition_key)
    with lake.connect() as con:
        query = """
SELECT code FROM raw.committees WHERE term = $term
    UNION
SELECT unnest(from_json(sub_committees, '["VARCHAR"]')) AS code
FROM raw.committees WHERE term = $term
"""
        codes = [c[0] for c in con.execute(query, {"term": term}).fetchall()]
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
    name="committee_sitting_html",
    io_manager_key="lake_io_manager",
    op_tags={"dagster/concurrency_key": "sejm_api"},
    partitions_def=term_partition,
    group_name="sejm",
    key_prefix="raw",
    metadata={
        "write_mode": "upsert",
        "primary_key": "committee_sitting_key",
    },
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
    and the sitting is left with its last 404. The upsert keeps one row per sitting holding
    the latest attempt (html NULL while http_status is 404).
    """
    term = int(context.partition_key)
    # The key comes from raw.committees_sittings, so both tables always hash it the same way.
    query = """
SELECT
    s.committee_sitting_key,
    s.term,
    s.code,
    s.num,
    h.attempts,
    h.first_attempt_at
FROM raw.committees_sittings AS s
LEFT JOIN raw.committee_sitting_html AS h USING (committee_sitting_key)
WHERE
    s.term = $term
    AND (
        h.committee_sitting_key IS NULL
        OR (h.http_status = 404 AND s.date >= current_date - $retry_404_days)
    )
"""
    with lake.connect() as con:
        rows = (
            con.execute(
                query, {"term": term, "retry_404_days": config.retry_404_days}
            )
            .pl()
            .to_dicts()
        )
    context.log.info(f"{len(rows)} committee sittings to fetch the HTML of")

    output = []
    for row in rows:
        attempted_at = datetime.now(tz=WARSAW_TZ)
        html = fetch_committee_html(
            sejm_api.client, row["code"], row["num"], term
        )
        output.append(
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
        )
    # Explicit schema: an empty run still yields a frame with the table's columns.
    return pl.DataFrame(output, schema=_COMMITTEE_SITTING_HTML_SCHEMA)
