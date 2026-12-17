from datetime import datetime

import dagster as dg

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import (
    SEJM_API_POOL,
    DuckLakeResource,
    SejmApiResource,
)
from sejm.ingestion.inquiry import (
    INQUIRY_TABLES,
    InquiryKind,
    fetch_inquiry_term,
)


def _max_last_modified(
    lake: DuckLakeResource, kind: InquiryKind, term: int
) -> datetime | None:
    with lake.connect() as con:
        row = con.execute(
            f"SELECT MAX(last_modified) FROM raw.{INQUIRY_TABLES[kind]} WHERE term = $term",
            {"term": term},
        ).fetchone()
    return row[0] if row else None


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="inquiries",
    partitions_def=term_partition,
    io_manager_key="lake_io_manager",
    metadata={
        "column_renames": {"body": "text_raw"},
        # Incremental: only inquiries modified since the last load are fetched, each one
        # appended as a new version; staging keeps the latest (last_modified, then load).
        "write_mode": "append",
    },
    pool=SEJM_API_POOL,
)
def interpellations(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
):
    term = int(context.partition_key)
    return fetch_inquiry_term(
        sejm_api.client,
        "interpellations",
        term=term,
        last_modified=_max_last_modified(lake, "interpellations", term),
        on_progress=lambda done, total: context.log.info(
            f"Fetched {done}/{total} interpellations"
        ),
    )


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="inquiries",
    partitions_def=term_partition,
    io_manager_key="lake_io_manager",
    metadata={
        "column_renames": {"body": "text_raw"},
        # Incremental: only inquiries modified since the last load are fetched, each one
        # appended as a new version; staging keeps the latest (last_modified, then load).
        "write_mode": "append",
    },
    pool=SEJM_API_POOL,
)
def written_questions(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    lake: DuckLakeResource,
):
    term = int(context.partition_key)
    return fetch_inquiry_term(
        sejm_api.client,
        "writtenQuestions",
        term=term,
        last_modified=_max_last_modified(lake, "writtenQuestions", term),
        on_progress=lambda done, total: context.log.info(
            f"Fetched {done}/{total} written questions"
        ),
    )
