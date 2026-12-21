"""Interpellations and written questions: the listings and the texts.

A term's listing is loaded whole every day and replaces the previous one. A text is a request
of its own and doesn't change once published, so each is fetched once, into a table that is
only added to.
"""

import dagster as dg
import polars as pl

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import (
    SEJM_API_POOL,
    DuckLakeResource,
    SejmApiResource,
)
from sejm.ingestion.inquiry import (
    INQUIRY_CODES,
    INQUIRY_TABLES,
    InquiryKind,
    fetch_inquiries,
    fetch_inquiry_bodies,
)

_MISSING_BODIES_QUERY = """
SELECT i.num
FROM raw.{table} AS i
WHERE
    i.term = $term
    -- linked only once the text is published
    AND list_contains(json_extract_string(i.links, '$[*].rel'), 'body')
    AND NOT EXISTS (
        SELECT 1 FROM raw.inquiry_bodies AS b
        WHERE b.kind = $kind AND b.term = i.term AND b.num = i.num
    )
ORDER BY i.num
"""


def _load_listing(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
    kind: InquiryKind,
) -> pl.DataFrame:
    """The listing ends at the first empty page, so one the API leaves empty by mistake would
    cut it short, and replacing the table would drop the rest: refused when it has fewer
    inquiries than stored. An inquiry the Sejm removed would stop the loads as well, but none
    has been: the numbers of a term have no gaps."""
    term = int(context.partition_key)
    table = INQUIRY_TABLES[kind]
    listing = fetch_inquiries(sejm_api.client, kind, term)
    with lake.connect() as con:
        [(stored,)] = con.execute(
            f"SELECT count(*) FROM raw.{table} WHERE term = $term", {"term": term}
        ).fetchall()
    if listing.height < stored:
        raise dg.Failure(
            f"the API lists {listing.height} {table} and {stored} are stored - "
            "what the table has stays as it was"
        )
    return listing


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="inquiries",
    partitions_def=term_partition,
    io_manager_key="lake_io_manager",
    pool=SEJM_API_POOL,
)
def interpellations(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
) -> pl.DataFrame:
    return _load_listing(context, sejm_api, lake, "interpellations")


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="inquiries",
    partitions_def=term_partition,
    io_manager_key="lake_io_manager",
    pool=SEJM_API_POOL,
)
def written_questions(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
) -> pl.DataFrame:
    return _load_listing(context, sejm_api, lake, "writtenQuestions")


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="inquiries",
    partitions_def=term_partition,
    io_manager_key="lake_io_manager",
    metadata={"write_mode": "append", "allow_empty": True},
    # Only the tables have to be there - which texts are missing is queried.
    deps=[interpellations, written_questions],
    pool=SEJM_API_POOL,
)
def inquiry_bodies(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
) -> pl.DataFrame:
    """Body HTML of the inquiries that have none stored yet. A text the Sejm would correct
    later stays as it was first published."""
    term = int(context.partition_key)
    bodies: list[pl.DataFrame] = []
    for kind, table in INQUIRY_TABLES.items():
        with lake.connect() as con:
            missing = con.execute(
                _MISSING_BODIES_QUERY.format(table=table),
                {"term": term, "kind": INQUIRY_CODES[kind]},
            ).fetchall()
        bodies.append(
            fetch_inquiry_bodies(
                sejm_api.client,
                kind,
                term,
                [num for (num,) in missing],
                on_progress=lambda done, total, table=table: context.log.info(
                    f"Fetched {done}/{total} texts of {table}"
                ),
            )
        )
    return pl.concat(bodies)
