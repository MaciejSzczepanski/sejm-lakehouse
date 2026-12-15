from datetime import datetime, timedelta

import dagster as dg

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import (
    SEJM_API_POOL,
    DuckLakeResource,
    SejmApiResource,
)
from sejm.ingestion.config import CURRENT_TERM
from sejm.ingestion.inquiry import (
    INQUIRY_TABLES,
    InquiryKind,
    fetch_inquiry_term,
    find_modified_inquiry_dates,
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
    group_name="sejm",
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
    )


@dg.asset(
    kinds={"python", "polars"},
    key_prefix="raw",
    group_name="sejm",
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
    )


def _check_inquiry_freshness(
    context: dg.SensorEvaluationContext,
    sejm_api: SejmApiResource,
    kind: InquiryKind,
    lake: DuckLakeResource,
) -> dg.SkipReason | dg.RunRequest:
    """One modifiedSince query per tick covers both new-day discovery and late-reply re-sync:
    brand-new items (lastModified ~ creation time) and previously-ingested days with new
    replies both surface here, so a single cursor drives both concerns. A sensor (not a cron
    schedule) is used specifically for its built-in cross-run cursor - Dagster schedules
    don't have one."""
    last_modified = _max_last_modified(lake, kind, CURRENT_TERM)
    context.log.info(f"Last modified: {last_modified}")

    if last_modified is not None:
        last_modified = last_modified + timedelta(minutes=1)

        is_new_record = bool(
            find_modified_inquiry_dates(
                sejm_api.client, kind, CURRENT_TERM, last_modified
            )
        )
        if is_new_record:
            return dg.RunRequest(
                partition_key=str(CURRENT_TERM),
                run_key=f"{kind}_{CURRENT_TERM}_{last_modified}",
            )
        else:
            return dg.SkipReason("No new data, skipping")
    else:
        return dg.SkipReason("No data in database, skipping")


interpellations_job = dg.define_asset_job(
    name="interpellations_ingestion",
    selection=dg.AssetSelection.assets(interpellations),
)
written_questions_job = dg.define_asset_job(
    name="written_questions_ingestion",
    selection=dg.AssetSelection.assets(written_questions),
)


@dg.sensor(
    job=interpellations_job,
    minimum_interval_seconds=24 * 60 * 60,
)
def daily_interpellations_check_sensor(
    context: dg.SensorEvaluationContext,
    lake: DuckLakeResource,
    sejm_api: SejmApiResource,
):
    return _check_inquiry_freshness(context, sejm_api, "interpellations", lake)


@dg.sensor(
    job=written_questions_job,
    minimum_interval_seconds=24 * 60 * 60,
)
def daily_written_questions_check_sensor(
    context: dg.SensorEvaluationContext,
    lake: DuckLakeResource,
    sejm_api: SejmApiResource,
):
    return _check_inquiry_freshness(context, sejm_api, "writtenQuestions", lake)
