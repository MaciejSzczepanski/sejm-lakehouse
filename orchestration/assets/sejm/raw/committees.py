import dagster as dg
import polars as pl
import sqlalchemy as sa

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import PostgresResource, SejmApiResource
from src.sejm.ingestion.committees import (
    fetch_committee_details,
    fetch_committee_html,
    fetch_committee_sittings,
    fetch_committees_list,
)
from utils.hashing import to_sha256


@dg.asset(
    name="committees",
    io_manager_key="postgres_io_manager",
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
    for c in all_committtees[:5]:
        print(f"starting fetching {c} details")
        c_details = fetch_committee_details(sejm_api.client, c, term)
        committees_details.append(c_details)
        print(c_details)
        print(f"fetched {c} details\n----------------")
    return pl.concat(committees_details).with_columns(term=pl.lit(term))


@dg.asset(
    name="committees_sittings",
    io_manager_key="postgres_io_manager",
    group_name="sejm",
    key_prefix="raw",
    partitions_def=term_partition,
    deps=[committees],
)
def commmittes_sittings(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    postgres: PostgresResource,
):
    term = int(context.partition_key)
    engine = postgres.get_engine()
    with engine.connect() as con:
        query = sa.text("""
SELECT code FROM raw.committees WHERE term = :term
    UNION
SELECT jsonb_array_elements_text(sub_committees) code FROM raw.committees WHERE term = :term
        
""")
        codes_result = con.execute(query, {"term": term})
        codes = codes_result.fetchall()
        codes = [c[0] for c in codes]
        output = []
        for c in codes[:5]:  # TODO del limit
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
    name="committee_sitting_html",
    io_manager_key="postgres_io_manager",
    op_tags={"dagster/concurrency_key": "sejm_api"},
    partitions_def=term_partition,
    group_name="sejm",
    key_prefix="raw",
)
def committe_sitting_html(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    postgres: PostgresResource,
    committees_sittings: pl.DataFrame,
):
    term = int(context.partition_key)
    query = sa.text("""
SELECT
    sit.code,
    sit.num
FROM raw.committees_sittings AS sit
WHERE
    NOT EXISTS (
        SELECT 1 FROM raw.committee_sitting_html AS html
        WHERE sit.committee_sitting_key = html.committee_sitting_key
    ) LIMIT 5
    """)  # TODO del LIMIT
    with postgres.get_engine().connect() as conn:
        result = conn.execute(query, {"term": term})
        rows = result.fetchall()
        output = []
        for row in rows:
            key = "|".join([row.code, str(row.num), str(term)])
            output.append(
                {
                    "committee_sitting_key": key,
                    "html": fetch_committee_html(
                        sejm_api.client, row.code, row.num, term
                    ),
                }
            )
    return pl.DataFrame(output)
