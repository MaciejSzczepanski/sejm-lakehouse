"""Every job. A job is an asset group: an asset joins a job by its group_name, and
definitions.py refuses an asset no job materializes.

    05:07  daily_lake_cleanup      deletes the old versions of the tables
    05:37  api_documentation_check
    06:07  daily_snapshots         deputies, clubs and their members, as they are today
           legislation_ingestion   bills, prints, processes -> cover letters
           committees_ingestion    committees, their sittings and records -> utterances
           inquiries_ingestion     interpellations, written questions -> texts, duplicates
           sittings_ingestion      the calendar: registers sitting and voting days, checks
                                   which transcripts are published, then
                                   missing_sitting_days_sensor runs, a day each,
             statements_ingestion    statements -> utterances, interjections
             votings_ingestion       votings
    Sun    bilateral_groups_ingestion
    then   dbt_build               dbt_build_sensor, once nothing runs and there is new data
    by hand  term_end_snapshots    the state at the end of a term, taken once

A job holds a source's raw and derived assets, as they share the partitions. dbt is one job
of its own, not a part of each: the facts join the sources (a bill with its votings, clubs
and committees), and a partitioned job would build the models once per partition.

The schedules (schedules.py) load the current term; an ended one is loaded by hand, with the
same jobs.
"""

import operator
from collections.abc import Iterable
from functools import reduce

import dagster as dg


def _group_job(name: str, *groups: str) -> dg.UnresolvedAssetJobDefinition:
    return dg.define_asset_job(name, selection=dg.AssetSelection.groups(*groups))


lake_cleanup_job = _group_job("daily_lake_cleanup", "lake_cleanup")
api_documentation_job = _group_job("api_documentation_check", "api_documentation")

snapshots_job = _group_job("daily_snapshots", "snapshots")
legislation_job = _group_job("legislation_ingestion", "legislation")
committees_job = _group_job("committees_ingestion", "committees")
inquiries_job = _group_job("inquiries_ingestion", "inquiries")
sittings_job = _group_job("sittings_ingestion", "sittings")
statements_job = _group_job("statements_ingestion", "statements")
votings_job = _group_job("votings_ingestion", "votings")
bilateral_groups_job = _group_job("bilateral_groups_ingestion", "bilateral_groups")
term_end_job = _group_job("term_end_snapshots", "term_end")

# The groups of the dbt models are their schemas (dbt_assets.py).
dbt_build_job = _group_job("dbt_build", "seeds", "staging", "int", "marts")

# The jobs that load what dbt reads.
ingestion_jobs = [
    snapshots_job,
    legislation_job,
    committees_job,
    inquiries_job,
    sittings_job,
    statements_job,
    votings_job,
    bilateral_groups_job,
    term_end_job,
]

jobs = [lake_cleanup_job, api_documentation_job, *ingestion_jobs, dbt_build_job]


def assets_of(jobs: Iterable[dg.UnresolvedAssetJobDefinition]) -> dg.AssetSelection:
    return reduce(operator.or_, (job.selection for job in jobs))
