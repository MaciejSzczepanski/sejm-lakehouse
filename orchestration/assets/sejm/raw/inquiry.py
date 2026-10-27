from datetime import datetime, timedelta

import dagster as dg

from orchestration.assets.sejm.partitions import (
    interpellation_day_partition,
    written_question_day_partition,
)
from orchestration.resources import SejmApiResource
from sejm.ingestion.config import CURRENT_TERM, WARSAW_TZ
from sejm.ingestion.inquiry import (
    InquiryKind,
    fetch_inquiry_day,
    find_modified_inquiry_dates,
    list_inquiry_sent_dates,
)
from utils.keys import parse_term_date_key

# kind -> the dynamic partition set ("term_date" keys) that tracks its known sent-dates.
_PARTITION_SET_BY_KIND: dict[InquiryKind, str] = {
    "interpellations": "interpellation_day",
    "writtenQuestions": "written_question_day",
}


@dg.asset(
    key_prefix="raw",
    group_name="sejm",
    partitions_def=interpellation_day_partition,
    io_manager_key="postgres_io_manager",
    metadata={"postgres_column_renames": {"body": "text_raw"}},
    op_tags={"dagster/concurrency_key": "sejm_api"},
)
def interpellations(
    context: dg.AssetExecutionContext, sejm_api: SejmApiResource
):
    term, sent_date = parse_term_date_key(context.partition_key)
    return fetch_inquiry_day(
        sejm_api.client, "interpellations", term=term, sent_date=sent_date
    )


@dg.asset(
    key_prefix="raw",
    group_name="sejm",
    partitions_def=written_question_day_partition,
    io_manager_key="postgres_io_manager",
    metadata={"postgres_column_renames": {"body": "text_raw"}},
    op_tags={"dagster/concurrency_key": "sejm_api"},
)
def written_questions(
    context: dg.AssetExecutionContext, sejm_api: SejmApiResource
):
    term, sent_date = parse_term_date_key(context.partition_key)
    return fetch_inquiry_day(
        sejm_api.client, "writtenQuestions", term=term, sent_date=sent_date
    )


def sync_inquiry_partitions(
    instance: dg.DagsterInstance,
    sejm_api: SejmApiResource,
    kind: InquiryKind,
    term: int,
    filter_past: bool = False,
) -> list[str]:
    """Diff the API's known sent-dates for `term`/`kind` against registered 'term_date'
    dynamic partitions and register whatever's new. Returns the newly-registered keys. A
    full-term scan, so it's for one-off historical backfill/seeding (see
    seed_inquiry_partitions below) - the daily freshness sensors use a lighter
    modifiedSince-scoped check instead."""
    partition_set = _PARTITION_SET_BY_KIND[kind]
    known = set(instance.get_dynamic_partitions(partition_set))
    current = {
        f"{term}_{d.isoformat()}"
        for d in list_inquiry_sent_dates(
            sejm_api.client, kind, term, filter_past=filter_past
        )
    }
    new_keys = sorted(current - known)
    if new_keys:
        instance.add_dynamic_partitions(partition_set, new_keys)
    return new_keys


def _check_inquiry_freshness(
    context: dg.SensorEvaluationContext,
    sejm_api: SejmApiResource,
    kind: InquiryKind,
):
    """One modifiedSince query per tick covers both new-day discovery and late-reply re-sync:
    brand-new items (lastModified ~ creation time) and previously-ingested days with new
    replies both surface here, so a single cursor drives both concerns. A sensor (not a cron
    schedule) is used specifically for its built-in cross-run cursor - Dagster schedules
    don't have one."""
    partition_set = _PARTITION_SET_BY_KIND[kind]
    since = (
        context.cursor
        or (datetime.now(tz=WARSAW_TZ) - timedelta(days=7))
        .replace(tzinfo=None)
        .isoformat()
    )

    changed_dates = find_modified_inquiry_dates(
        sejm_api.client, kind, CURRENT_TERM, modified_since=since
    )
    keys = {f"{CURRENT_TERM}_{d.isoformat()}" for d in changed_dates}

    new_keys = keys - set(
        context.instance.get_dynamic_partitions(partition_set)
    )
    if new_keys:
        context.instance.add_dynamic_partitions(partition_set, sorted(new_keys))

    context.update_cursor(
        datetime.now(tz=WARSAW_TZ).replace(tzinfo=None).isoformat()
    )

    if not keys:
        return dg.SkipReason(f"no {kind} modified since last check")
    return [
        dg.RunRequest(partition_key=key, run_key=f"{key}:{since}")
        for key in sorted(keys)
    ]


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
    required_resource_keys={"sejm_api"},
)
def daily_interpellations_check_sensor(context: dg.SensorEvaluationContext):
    return _check_inquiry_freshness(
        context, context.resources.sejm_api, "interpellations"
    )


@dg.sensor(
    job=written_questions_job,
    minimum_interval_seconds=24 * 60 * 60,
    required_resource_keys={"sejm_api"},
)
def daily_written_questions_check_sensor(context: dg.SensorEvaluationContext):
    return _check_inquiry_freshness(
        context, context.resources.sejm_api, "writtenQuestions"
    )


@dg.op(config_schema={"kind": str, "term": int, "filter_past": bool})
def seed_inquiry_partitions(
    context: dg.OpExecutionContext, sejm_api: SejmApiResource
):
    """Manually-triggerable backfill entrypoint: registers all known sent-date partitions for
    an arbitrary term/kind (historical backfill of e.g. term 9, or onboarding a future term)."""
    kind = context.op_config["kind"]
    if kind not in _PARTITION_SET_BY_KIND:
        raise dg.Failure(
            f"kind must be one of {sorted(_PARTITION_SET_BY_KIND)}, got {kind!r}"
        )
    term = context.op_config["term"]
    filter_past = context.op_config["filter_past"]
    new_keys = sync_inquiry_partitions(
        context.instance, sejm_api, kind, term, filter_past=filter_past
    )
    context.log.info(
        f"registered {len(new_keys)} {_PARTITION_SET_BY_KIND[kind]} partitions for term {term}"
    )


@dg.job
def seed_inquiry_partitions_job():
    seed_inquiry_partitions()
