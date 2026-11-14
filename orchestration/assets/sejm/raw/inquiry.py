from datetime import datetime, timedelta

import dagster as dg
import sqlalchemy as sa

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import PostgresResource, SejmApiResource
from sejm.ingestion.config import CURRENT_TERM
from sejm.ingestion.inquiry import (
    InquiryKind,
    fetch_inquiry_term,
    find_modified_inquiry_dates,
)


@dg.asset(
    key_prefix="raw",
    group_name="sejm",
    partitions_def=term_partition,
    io_manager_key="postgres_io_manager",
    metadata={
        "postgres_column_renames": {"body": "text_raw"},
        "postgres_write_mode": "upsert",
        "primary_key": "interpellation_key",
    },
    op_tags={"dagster/concurrency_key": "sejm_api"},
)
def interpellations(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    postgres: PostgresResource,
):
    term = int(context.partition_key)
    engine = postgres.get_engine()
    return fetch_inquiry_term(
        sejm_api.client, kind="interpellations", term=term, engine=engine
    )


@dg.asset(
    key_prefix="raw",
    group_name="sejm",
    partitions_def=term_partition,
    io_manager_key="postgres_io_manager",
    metadata={
        "postgres_column_renames": {"body": "text_raw"},
        "postgres_write_mode": "upsert",
        "primary_key": "written_question_key",
    },
    op_tags={"dagster/concurrency_key": "sejm_api"},
)
def written_questions(
    context: dg.AssetExecutionContext,
    sejm_api: SejmApiResource,
    postgres: PostgresResource,
):
    term = int(context.partition_key)
    engine = postgres.get_engine()
    return fetch_inquiry_term(
        sejm_api.client, "writtenQuestions", term=term, engine=engine
    )


def _check_inquiry_freshness(
    context: dg.SensorEvaluationContext,
    sejm_api: SejmApiResource,
    kind: InquiryKind,
    db: PostgresResource,
) -> dg.SkipReason | dg.RunRequest:
    """One modifiedSince query per tick covers both new-day discovery and late-reply re-sync:
    brand-new items (lastModified ~ creation time) and previously-ingested days with new
    replies both surface here, so a single cursor drives both concerns. A sensor (not a cron
    schedule) is used specifically for its built-in cross-run cursor - Dagster schedules
    don't have one."""
    with db.get_engine().connect() as conn:
        last_modified = conn.execute(
            sa.text(f"""
SELECT MAX(last_modified) AS last_modified
FROM {kind}
WHERE term = :term
"""),
            {"kind": kind, "term": CURRENT_TERM},
        ).scalar()
    context.log.info(f"Last modified: {last_modified}")

    if last_modified is not None:
        last_modified = datetime.fromisoformat(last_modified) + timedelta(
            minutes=1
        )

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
    db: PostgresResource,
    sejm_api: SejmApiResource,
):
    return _check_inquiry_freshness(context, sejm_api, "interpellations", db)


@dg.sensor(
    job=written_questions_job,
    minimum_interval_seconds=24 * 60 * 60,
)
def daily_written_questions_check_sensor(
    context: dg.SensorEvaluationContext,
    db: PostgresResource,
    sejm_api: SejmApiResource,
):
    return _check_inquiry_freshness(context, sejm_api, "writtenQuestions", db)
